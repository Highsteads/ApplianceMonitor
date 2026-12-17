#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_review_a_cooling.py
# Description: Regression tests for the fridge and freezer findings of the
#              17-Dec-2026 deep review (batch A). Each test names the finding
#              it guards and fails with the fix taken out.
# Author:      CliveS & Claude Opus 5.5
# Date:        17-12-2026
# Version:     1.0

import json
import os
from datetime import date, datetime, timedelta

import pytest

from conftest import FakeDevice, FakePushoverPlugin, FakeTrigger
from test_cooling import (COOL_PROPS, RUN_W, FakeRelay, build_days, cooling,
                          learned_history, run_for, sent)
from test_cooling import clock, fridge  # noqa: F401  (fixtures)


def tick_until(h, t, stop, watts, step=20):
    while t < stop:
        h.observe(t, watts, RUN_W)
        t += step
    return t


# ------------------------------------------------------------------
# Finding A0 (high): one reading over the line during "not running"
# ------------------------------------------------------------------

class TestSpikeDuringNotRunning:
    def _stopped(self):
        h, end = learned_history()
        base = cooling.baseline(h, end + 1)
        _, quiet_s = cooling.limits(base)
        t = tick_until(h, end, end + quiet_s + 120, 0.4)
        health, _ = cooling.verdict(h, t, base, prev=h.last_health)
        h.note_health(t, health, base)
        assert health == "notRunning"
        return h, base, t

    def test_a_spike_changes_nothing(self):
        h, base, t = self._stopped()
        changes = []
        for n in range(200):
            watts = 300.0 if n in (30, 50, 51) else 0.4     # one and two readings over the line
            h.observe(t, watts, RUN_W)
            health, facts = cooling.verdict(h, t, base, prev=h.last_health)
            h.note_health(t, health, base)
            if health != "notRunning":
                changes.append((n, health))
            t += 20
        assert changes == []
        assert facts["quietSinceRun"]

    def test_a_real_restart_clears_it_once_it_has_run_a_minute(self):
        h, base, t = self._stopped()
        seen = []
        for _ in range(10):
            h.observe(t, 80.0, RUN_W)
            health, _ = cooling.verdict(h, t, base, prev=h.last_health)
            h.note_health(t, health, base)
            seen.append(health)
            t += 20
        assert seen[:3] == ["notRunning"] * 3
        assert seen[3:] == ["ok"] * 7

    def test_on_the_device_no_false_running_again(self, plugin, clock, fridge, indigo_mod):
        plug = indigo_mod.devices[300]
        run_for(plugin, clock, fridge, plug, 3 * 3600 + 120, 0.4)
        assert [m[1]["msgTitle"] for m in sent(indigo_mod)] == [
            "The fridge-freezer has not run for 3 hours"]
        for _ in range(3):
            run_for(plugin, clock, fridge, plug, 20, 400.0)      # the compressor tries to start
            run_for(plugin, clock, fridge, plug, 600, 0.4)
        assert len(sent(indigo_mod)) == 1
        assert fridge.states["health"] == "notRunning"
        run_for(plugin, clock, fridge, plug, 120, 80.0)
        assert [m[1]["msgTitle"] for m in sent(indigo_mod)][1:] == [
            "The fridge-freezer is running again"]


# ------------------------------------------------------------------
# Finding A1: a lasting fault is not learned as the new normal
# ------------------------------------------------------------------

class TestLastingFault:
    def _drive_days(self, h, first, count, fraction):
        """Whole days at `fraction`, judged every ten minutes as the plugin does."""
        seen = []
        for n in range(count):
            day = first + timedelta(days=n)
            start, end = cooling.local_day_bounds(day)
            period = (end - start) / 27
            t = start
            while t < end:
                phase = (t - start) % period
                h.observe(t, 70.0 if phase < period * fraction else 0.5, RUN_W)
                if (t - start) % 600 == 0:
                    base = cooling.baseline(h, t)
                    health, _ = cooling.verdict(h, t, base, prev=h.last_health)
                    h.note_health(t, health, base)
                    seen.append(health)
                t += 20
        return seen

    def test_working_harder_does_not_clear_itself_after_a_week(self):
        h = cooling.History()
        first = date(2026, 11, 2)
        self._drive_days(h, first, 7, 0.30)
        hard = self._drive_days(h, first + timedelta(days=7), 16, 0.45)
        # Once raised it stays for the rest of the fault: no "back to normal".
        raised = hard.index("workingHarder")
        assert set(hard[raised:]) == {"workingHarder"}
        base = cooling.baseline(h, cooling.local_day_bounds(first + timedelta(days=23))[0])
        assert base["fraction"] == pytest.approx(0.30, abs=0.02)
        # Put right: it clears, and the usual figure is still the old one.
        back = self._drive_days(h, first + timedelta(days=23), 2, 0.30)
        assert back[-1] == "ok"

    def test_the_marked_days_and_the_held_pattern_are_saved(self):
        h = cooling.History()
        h.bad_days = {"2026-11-09", "2026-11-10"}
        h.base_hold = {"days": 7, "fraction": 0.3, "runsPerDay": 27.0, "runSeconds": 960.0,
                       "longestSeconds": 2400.0, "restSeconds": 2200.0}
        h.source = 300
        again = cooling.History.from_dict(json.loads(json.dumps(h.to_dict())))
        assert again.bad_days == h.bad_days
        assert again.base_hold == h.base_hold
        assert again.source == 300

    def test_the_held_pattern_is_used_when_too_few_days_are_left(self):
        h, end = learned_history(days=6)
        base = cooling.baseline(h, end + 1)
        h.note_health(end + 1, "ok", base)
        day0 = date(2026, 11, 2)
        h.bad_days = {(day0 + timedelta(days=n)).isoformat() for n in range(3, 6)}
        held = cooling.baseline(h, end + 1)
        assert held.get("held") and held["fraction"] == pytest.approx(base["fraction"])


# ------------------------------------------------------------------
# Finding A2: a compressor that never stops
# ------------------------------------------------------------------

class TestInverter:
    def test_never_running_too_long_and_learns(self):
        h = cooling.History()
        first = date(2026, 11, 2)
        start, _ = cooling.local_day_bounds(first)
        t = start
        seen = set()
        stop = cooling.local_day_bounds(first + timedelta(days=7))[0]
        while t < stop:
            h.observe(t, 45.0, RUN_W)             # running all day, every day
            if (t - start) % 1800 == 0:
                base = cooling.baseline(h, t)
                health, facts = cooling.verdict(h, t, base, prev=h.last_health)
                h.note_health(t, health, base)
                seen.add(health)
            t += 20
        assert "runningLong" not in seen
        assert health == "ok" and cooling.learned(base)
        assert facts["continuous"] and not facts["runsJudged"]
        text = cooling.describe("freezer", health, facts)
        assert "cannot be judged" in text and "in about 0 runs" not in text

    def test_a_long_run_alarm_turns_into_plain_words(self):
        facts = {"continuous": True, "day": {}, "base": {"days": 5, "fraction": 0.97}}
        title, body = cooling.message("freezer", "ok", "runningLong", facts)
        assert title == "The freezer runs almost without stopping"
        assert "cannot be judged" in body

    def test_an_ordinary_fridge_is_still_judged(self):
        h, end = learned_history()
        base = cooling.baseline(h, end + 1)
        assert cooling.runs_judged(h, end + 1, base)


# ------------------------------------------------------------------
# Findings A5, A8: meter silence and its messages
# ------------------------------------------------------------------

class TestMeterSilence:
    def test_silence_counts_only_from_when_the_plugin_began_listening(self):
        h, end = learned_history()
        base = cooling.baseline(h, end + 1)
        _, quiet_s = cooling.limits(base)
        restart = end + 5 * 3600                  # the plugin was down for five hours
        _, facts = cooling.verdict(h, restart + 60, base, meter_ok=False, watch_from=restart)
        assert not facts["silentLong"]
        _, facts = cooling.verdict(h, restart + quiet_s + 60, base, meter_ok=False,
                                   watch_from=restart)
        assert facts["silentLong"]

    def test_a_missing_state_is_not_called_lost_power(self):
        facts = {"silentLong": True, "silentFor": 4 * 3600, "powerLoss": False}
        title, body = cooling.message("fridge", "meterFault", "", facts)
        assert "lost power" not in title + body
        assert title == "The fridge has not been watched for 4 hours"

    def test_the_lost_power_message_follows_the_early_one_when_both_are_asked_for(
            self, plugin, clock, fridge, indigo_mod):
        fridge.pluginProps["notifyMeterFault"] = True
        plug = indigo_mod.devices[300]
        run_for(plugin, clock, fridge, plug, 1200, 0.4)
        plug.states["deviceOnline"] = False
        run_for(plugin, clock, fridge, plug, 60, 0.4)
        run_for(plugin, clock, fridge, plug, 3 * 3600 + 120, 0.4)
        titles = [m[1]["msgTitle"] for m in sent(indigo_mod)]
        assert titles == ["Cannot watch the fridge-freezer",
                          "The fridge-freezer may have lost power"]
        assert fridge.states["notifiedProblem"] == "meterSilent"
        # A restart starts the silence clock again: that is not told as a
        # smaller fault.
        plugin.deviceStopComm(fridge)
        plugin.deviceStartComm(fridge)
        run_for(plugin, clock, fridge, plug, 120, 0.4)
        assert len(sent(indigo_mod)) == 2
        assert fridge.states["notifiedProblem"] == "meterSilent"
        plug.states["deviceOnline"] = True
        run_for(plugin, clock, fridge, plug, 60, 0.4)
        assert sent(indigo_mod)[-1][1]["msgTitle"] == "The fridge-freezer can be watched again"


# ------------------------------------------------------------------
# Findings A6, A9, A10: the meter read
# ------------------------------------------------------------------

class TestMeterRead:
    def test_a_disabled_meter_is_a_fault(self, plugin, clock, fridge, indigo_mod):
        plug = indigo_mod.devices[300]
        run_for(plugin, clock, fridge, plug, 60, 0.4)
        plug.enabled = False
        run_for(plugin, clock, fridge, plug, 40, 0.4)
        assert fridge.states["health"] == "meterFault"
        assert fridge.errorState == "meter disabled"

    def test_a_frozen_reading_is_taken_back_when_the_meter_goes_stale(
            self, plugin, clock, fridge, indigo_mod):
        plug = indigo_mod.devices[300]
        run_for(plugin, clock, fridge, plug, 600, 0.4)
        last_comm = clock.now
        plug.lastSuccessfulComm = datetime.fromtimestamp(last_comm)
        plug.states["power"] = 80.0               # its last value, then silence
        end = clock.now + 61 * 60
        while clock.now < end:
            plugin._cool_tick(fridge)             # lastSuccessfulComm stays put
            clock.advance(20)
        hist = plugin.cool_hist[150]
        assert fridge.states["health"] == "meterFault"
        assert hist.last_watched() <= last_comm + 1
        # The hour of a frozen 80 W is not counted as running.
        assert hist.window(last_comm, clock.now, clock.now)["on"] <= 1

    def test_a_plug_switched_off_for_hours_stays_switched_off(
            self, plugin, clock, fridge, indigo_mod):
        plug = indigo_mod.devices[300]
        run_for(plugin, clock, fridge, plug, 600, 0.4)
        plug.states["onOffState"] = False
        plug.states["power"] = 0.0
        end = clock.now + 5 * 3600                # an off plug says nothing new
        while clock.now < end:
            plugin._cool_tick(fridge)
            clock.advance(20)
        assert fridge.states["health"] == "plugOff"
        assert fridge.states["runState"] == "off"
        assert fridge.states["runStartedAt"] == 0
        assert [m[1]["msgTitle"] for m in sent(indigo_mod)] == [
            "The fridge-freezer's plug is off"]

    def test_run_state_off_while_running_when_switched_off(self, plugin, clock, fridge,
                                                           indigo_mod):
        plug = indigo_mod.devices[300]
        run_for(plugin, clock, fridge, plug, 600, 80.0)
        assert fridge.states["runState"] == "running"
        plug.states["onOffState"] = False
        run_for(plugin, clock, fridge, plug, 40, 0.0)
        assert fridge.states["runState"] == "off"


# ------------------------------------------------------------------
# Findings A7, A11, A13, A22, A23, A24, A12, A25: the device
# ------------------------------------------------------------------

class TestDeviceUpkeep:
    def test_a_red_error_left_from_before_is_cleared_at_start(self, plugin, fridge):
        fridge.errorState = "meter silent"
        plugin.deviceStopComm(fridge)
        plugin.deviceStartComm(fridge)
        assert not fridge.errorState

    def test_the_whole_save_holds_the_lock(self, plugin, clock, fridge, indigo_mod,
                                           plugin_mod, monkeypatch):
        plug = indigo_mod.devices[300]
        run_for(plugin, clock, fridge, plug, 60, 0.4)
        held = []
        real = plugin_mod.json.dump

        def dump(*a, **kw):
            held.append(plugin.cool_lock.locked())
            return real(*a, **kw)
        monkeypatch.setattr(plugin_mod.json, "dump", dump)
        plugin._cool_save(force=True)
        assert held == [True]

    def test_the_clock_going_back_is_logged_once_and_watching_carries_on(
            self, plugin, clock, fridge, indigo_mod):
        plug = indigo_mod.devices[300]
        run_for(plugin, clock, fridge, plug, 3600, 0.4)
        clock.now -= 1800
        run_for(plugin, clock, fridge, plug, 200, 0.4)
        warnings = [m for m in indigo_mod.server.lines if "clock went back" in str(m[0])]
        assert len(warnings) == 1
        assert plugin.cool_hist[150].last_watched() >= clock.now - 40

    def test_usual_figures_are_blank_while_learning(self, plugin, clock, fridge, indigo_mod):
        fridge.states["typicalOnPercent"] = 31.0     # left from before a reset
        run_for(plugin, clock, fridge, plug=indigo_mod.devices[300], seconds=60, watts=0.4)
        assert fridge.states["typicalOnPercent"] == 0
        assert fridge.states["typicalOnPercent.ui"] == "not known yet"

    def test_a_different_plug_starts_afresh_and_an_old_history_is_adopted(
            self, plugin, clock, fridge, indigo_mod):
        plug = indigo_mod.devices[300]
        run_for(plugin, clock, fridge, plug, 300, 0.4)
        run_for(plugin, clock, fridge, plug, 900, 70.0)
        run_for(plugin, clock, fridge, plug, 60, 0.4)
        assert plugin.cool_hist[150].source == 300
        assert len(plugin.cool_hist[150].runs) == 1
        other = FakeRelay(301, "Other Plug", states={"power": 0.4, "onOffState": True})
        other.lastSuccessfulComm = datetime.fromtimestamp(clock.now)
        indigo_mod.devices[301] = other
        fridge.pluginProps["sourceDeviceId"] = "301"
        plugin.deviceStopComm(fridge)
        plugin.deviceStartComm(fridge)
        assert plugin.cool_hist[150].runs == [] and plugin.cool_hist[150].source == 301

    def test_validation_refuses_a_threshold_that_is_not_a_number(self, plugin, fridge):
        for bad in ("inf", "nan", "-inf", "99999"):
            out = plugin.validateDeviceConfigUi(dict(COOL_PROPS, runThresholdWatts=bad),
                                                "coolingMonitor", 150)
            assert out[0] is False and "runThresholdWatts" in out[2], bad

    def test_an_infinite_threshold_saved_earlier_is_not_used(self, plugin, clock, fridge,
                                                             indigo_mod):
        fridge.pluginProps["runThresholdWatts"] = "inf"
        plug = indigo_mod.devices[300]
        run_for(plugin, clock, fridge, plug, 120, 0.4)
        run_for(plugin, clock, fridge, plug, 300, 80.0)
        assert fridge.states["runState"] == "running"

    def test_titles_say_at_least_when_the_start_was_not_seen(self):
        facts = {"runningFor": 3 * 3600, "startKnown": False, "day": {}, "base": {}}
        title, _ = cooling.message("fridge", "runningLong", "", facts)
        assert title == "The fridge has been running for at least 3 hours"

    def test_learning_says_when_it_will_be_judged_and_why_yesterday_did_not_count(self):
        now = datetime(2026, 12, 17, 10, 0).timestamp()
        facts = {"now": now, "day": {}, "base": {"days": 0, "yesterday": "partWatched"}}
        text = cooling.describe("fridge-freezer", "learning", facts)
        assert "judged from Tuesday 22 December" in text
        assert "Yesterday was not counted because it was not watched for most of the day." in text
        assert text.isascii() and "=" not in text and "|" not in text


# ------------------------------------------------------------------
# The live device: a 1.15.0 history file loads and keeps counting
# ------------------------------------------------------------------

def test_a_history_saved_by_1_15_0_loads_and_keeps_counting(plugin, plugin_mod, clock,
                                                            indigo_mod):
    old = cooling.History()
    build_days(old, date(2026, 11, 2), 3)
    saved = old.to_dict()
    for key in ("badDays", "baseHold", "source"):
        saved.pop(key)                        # 1.15.0 wrote none of these
    path = plugin._cool_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        json.dump({"version": 1, "devices": {"150": saved}}, fh)
    clock.now = cooling.local_day_bounds(date(2026, 11, 5))[0]
    indigo_mod.RelayDevice = FakeRelay
    plug = FakeRelay(300, "Fridge Plug", states={"power": 0.4, "onOffState": True})
    plug.lastSuccessfulComm = datetime.fromtimestamp(clock.now)
    dev = FakeDevice(150, "Utility Room Fridge-Freezer", props=dict(COOL_PROPS), states={})
    dev.deviceTypeId = "coolingMonitor"
    indigo_mod.devices[150] = dev
    indigo_mod.devices[300] = plug
    indigo_mod.server.plugins["io.thechad.indigoplugin.pushover"] = FakePushoverPlugin()
    plugin.deviceStartComm(dev)
    hist = plugin.cool_hist[150]
    assert len(hist.runs) == len(old.runs) and hist.source == 300
    run_for(plugin, clock, dev, plug, 600, 0.4)
    assert dev.states["daysLearned"] == 3
    assert dev.states["health"] == "learning"
    plugin._cool_save(force=True)
    with open(path) as fh:
        again = json.load(fh)["devices"]["150"]
    assert again["source"] == 300 and len(again["runs"]) == len(old.runs)


def test_triggers_fire_once_for_the_spike_case(plugin, clock, fridge, indigo_mod):
    plug = indigo_mod.devices[300]
    problem = FakeTrigger(1, "coolingProblem", "150")
    back = FakeTrigger(2, "coolingRecovered", "150")
    plugin.event_triggers = {1: problem, 2: back}
    run_for(plugin, clock, fridge, plug, 3 * 3600 + 120, 0.4)
    run_for(plugin, clock, fridge, plug, 20, 500.0)
    run_for(plugin, clock, fridge, plug, 300, 0.4)
    assert indigo_mod.trigger.executed == [problem]


def test_the_online_state_can_be_named_or_switched_off(plugin, clock, fridge, indigo_mod):
    # Batch B finding 31: the fridge monitor's offline check was fixed to deviceOnline.
    plug = indigo_mod.devices[300]
    plug.states["reachable"] = False
    run_for(plugin, clock, fridge, plug, 40, 0.4)
    assert fridge.states["health"] != "meterFault"      # default key: not this meter's
    fridge.pluginProps["sourceOnlineStateKey"] = "reachable"
    run_for(plugin, clock, fridge, plug, 40, 0.4)
    assert fridge.states["health"] == "meterFault" and fridge.errorState == "meter offline"
    plug.states["deviceOnline"] = False
    fridge.pluginProps["sourceOnlineStateKey"] = ""
    run_for(plugin, clock, fridge, plug, 40, 0.4)
    assert fridge.states["health"] != "meterFault"


def test_the_dialog_has_the_pushover_switch_and_online_state():
    from conftest import SERVER_PLUGIN
    import xml.etree.ElementTree as ET
    root = ET.parse(os.path.join(SERVER_PLUGIN, "Devices.xml")).getroot()
    dev = next(d for d in root.iter("Device") if d.get("id") == "coolingMonitor")
    fields = {f.get("id"): f for f in dev.iter("Field")}
    assert fields["pushoverEnabled"].get("defaultValue") == "true"
    assert fields["sourceOnlineStateKey"].get("defaultValue") == "deviceOnline"
