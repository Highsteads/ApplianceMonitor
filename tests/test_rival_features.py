#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_rival_features.py
# Description: The small features rivals have, added in 1.16.0: quiet hours,
#              Mark as Emptied and reminders without a door sensor, the
#              almost-done and programme-recognised messages, joining a restart
#              into the same cycle, a cycle cut short, and Show All Appliances.
#              Every one is off or unchanged by default, so the tests also prove
#              that an appliance with none of the new settings behaves as before.
#              Built from the documents (rivals' descriptions in the 17-Dec-2026
#              review, no rival code); nothing here has run on a real appliance.
# Author:      CliveS & Claude Opus 5.5
# Date:        17-12-2026
# Version:     1.0

import json
import re
import types
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from conftest import FakeDevice
from test_programme_learning import CYCLE_A, CYCLE_B, full_cycle

LONDON = ZoneInfo("Europe/London")


def london(y, mo, d, h, mi, s=0):
    return int(datetime(y, mo, d, h, mi, s, tzinfo=LONDON).timestamp())


# Power drops at 2:10:20am on 18-Dec-2026 (London time) with the drivers below.
T0 = london(2026, 12, 18, 2, 8, 0)


@pytest.fixture(autouse=True)
def washer_name(appliance):
    appliance.pluginProps["friendlyName"] = "washer"


@pytest.fixture
def clock(plugin_mod, monkeypatch):
    class Clock:
        now = T0

        def advance(self, seconds):
            self.now += seconds
    c = Clock()
    monkeypatch.setattr(plugin_mod.time, "time", lambda: c.now)
    return c


def tick(plugin, dev, meter, clock, watts, seconds=20):
    meter.states["powerWatts"] = float(watts)
    clock.advance(seconds)
    plugin._tick_device(dev)


def run(plugin, dev, meter, clock, ticks=6, watts=800.0, kwh_each=0.0):
    for _ in range(ticks):
        meter.states["energyKwhToday"] = meter.states.get("energyKwhToday", 0.0) + kwh_each
        tick(plugin, dev, meter, clock, watts)


def stop(plugin, dev, meter, clock, ticks):
    for _ in range(ticks):
        tick(plugin, dev, meter, clock, 0.0)


def events(indigo_mod):
    return [t.pluginTypeId for t in indigo_mod.trigger.executed]


@pytest.fixture
def all_events(plugin, appliance):
    """A trigger on every event this plugin fires, for this appliance."""
    from conftest import FakeTrigger
    ids = ("cycleStarted", "doorReady", "socketReminder", "loadEmptied", "unloadReminder",
           "programmeRecognised", "nearlyFinished", "cycleOverrun", "cycleInterrupted")
    for n, event_id in enumerate(ids):
        plugin.triggerStartProcessing(FakeTrigger(7000 + n, event_id, str(appliance.id)))


def bodies(pushover):
    return [p["msgBody"] for _a, p in pushover.sent]


def titles(pushover):
    return [p["msgTitle"] for _a, p in pushover.sent]


def check_wording(text):
    """The house rules for a message (see test_message_wording.py)."""
    assert text.replace("£", "").isascii(), text
    bare = re.sub(r"\d{1,2}:\d{2}(am|pm)", "TIME", text)
    for mark in ("|", "=", ":", "~", "(", "[", "  "):
        assert mark not in bare, (mark, text)
    assert len(text) < 1024


# ======================================================================
# 1. Quiet hours
# ======================================================================

QUIET = {"quietStart": "22:00", "quietEnd": "07:00", "quietTimeZone": "Europe/London"}


def held_events(dev):
    raw = dev.states.get("heldNotice") or ""
    return [i["event"] for i in json.loads(raw)["items"]] if raw else []


@pytest.fixture
def quiet(plugin, appliance):
    appliance.pluginProps.update(QUIET)
    appliance.pluginProps["notifySocketReminder"] = False
    plugin.deviceStartComm(appliance)
    return appliance


@pytest.mark.parametrize("hour, minute, inside", [
    (21, 59, False), (22, 0, True), (23, 30, True), (0, 30, True),
    (6, 59, True), (7, 0, False), (12, 0, False),
])
def test_a_window_that_crosses_midnight(plugin_mod, appliance, hour, minute, inside):
    appliance.pluginProps.update(QUIET)                   # named zone: London
    day = 18 if hour >= 12 else 19
    assert plugin_mod._in_quiet(appliance, london(2026, 12, day, hour, minute)) is inside


def test_a_window_inside_one_day_and_summer_time(plugin_mod, appliance):
    appliance.pluginProps.update({"quietStart": "13:00", "quietEnd": "14:30",
                                  "quietTimeZone": "Europe/London"})
    assert plugin_mod._in_quiet(appliance, london(2026, 7, 1, 13, 45))      # BST
    assert not plugin_mod._in_quiet(appliance, london(2026, 7, 1, 14, 30))
    assert not plugin_mod._in_quiet(appliance, london(2026, 7, 1, 12, 59))


def test_quiet_hours_are_off_by_default(plugin_mod, appliance):
    assert plugin_mod._quiet_window(appliance) is None
    assert not plugin_mod._in_quiet(appliance, T0)
    appliance.pluginProps.update({"quietStart": "22:00", "quietEnd": ""})
    assert not plugin_mod._in_quiet(appliance, T0)


def test_without_quiet_hours_a_night_finish_is_sent_at_once(plugin, appliance, meter, clock,
                                                           pushover):
    plugin.deviceStartComm(appliance)
    run(plugin, appliance, meter, clock)
    stop(plugin, appliance, meter, clock, 12)
    assert titles(pushover) == ["Washer started", "Washer finished"]
    assert not appliance.states.get("heldNotice")


def test_a_finish_in_quiet_hours_is_held_and_sent_when_they_end(
        plugin, quiet, meter, clock, pushover, indigo_mod, all_events):
    run(plugin, quiet, meter, clock)
    stop(plugin, quiet, meter, clock, 12)
    assert "doorReady" in events(indigo_mod)          # the event is not held
    assert pushover.sent == []                       # the started message was not sent
    assert held_events(quiet) == ["doorReady"]
    clock.now = london(2026, 12, 18, 6, 59, 20)
    stop(plugin, quiet, meter, clock, 1)
    assert pushover.sent == []
    stop(plugin, quiet, meter, clock, 1)              # 7:00am
    assert titles(pushover) == ["Washer finished"]
    assert bodies(pushover)[0].startswith("The washer finished at 2:10am after ")
    check_wording(bodies(pushover)[0])
    assert not quiet.states["heldNotice"]
    stop(plugin, quiet, meter, clock, 3)
    assert len(pushover.sent) == 1                   # sent once only


def test_the_finished_message_is_kept_beside_the_latest_reminder(plugin, quiet, meter, clock,
                                                                pushover):
    quiet.pluginProps.update({"notifySocketReminder": True, "unloadReminderMinutes": "5",
                              "unloadReminderMax": "2"})
    run(plugin, quiet, meter, clock)
    stop(plugin, quiet, meter, clock, 12 + 90)       # door ready, two reminders, the socket
    assert held_events(quiet) == ["doorReady", "socketReminder"]
    clock.now = london(2026, 12, 18, 7, 0, 0)
    stop(plugin, quiet, meter, clock, 1)
    assert titles(pushover) == ["Washer finished", "Switch off the washer socket"]
    assert "finished at 2:10am" in bodies(pushover)[0]
    assert "finished at 2:10am" in bodies(pushover)[1]


def test_a_held_message_survives_a_restart(plugin, plugin_mod, quiet, meter, clock, pushover):
    run(plugin, quiet, meter, clock)
    stop(plugin, quiet, meter, clock, 12)
    plugin.deviceStopComm(quiet)
    again = plugin_mod.Plugin("com.clives.indigoplugin.appliancemonitor",
                              "Appliance Monitor", "1.16.0", {})
    again.deviceStartComm(quiet)
    clock.now = london(2026, 12, 18, 7, 0, 0)
    stop(again, quiet, meter, clock, 1)
    assert titles(pushover) == ["Washer finished"]


def test_a_held_message_older_than_a_day_is_dropped(plugin, quiet, meter, clock, pushover):
    run(plugin, quiet, meter, clock)
    stop(plugin, quiet, meter, clock, 12)
    clock.now = london(2026, 12, 19, 7, 0, 0)
    stop(plugin, quiet, meter, clock, 1)
    assert pushover.sent == [] and not quiet.states["heldNotice"]


def test_a_blank_zone_is_the_macs_own(plugin_mod, appliance, monkeypatch):
    appliance.pluginProps.update({"quietStart": "22:00", "quietEnd": "07:00"})
    assert plugin_mod._quiet_zone(appliance) is None
    late = london(2026, 12, 18, 23, 0)
    local_minute = (datetime.fromtimestamp(late).hour * 60 + datetime.fromtimestamp(late).minute)
    expected = local_minute >= 22 * 60 or local_minute < 7 * 60
    assert plugin_mod._in_quiet(appliance, late) is expected


def test_the_start_minute_is_inside_and_the_end_minute_is_not(plugin_mod, appliance):
    appliance.pluginProps.update({"quietStart": "13:00", "quietEnd": "14:00",
                                  "quietTimeZone": "Europe/London"})
    assert plugin_mod._in_quiet(appliance, london(2026, 12, 18, 13, 0))
    assert not plugin_mod._in_quiet(appliance, london(2026, 12, 18, 12, 59, 59))
    assert not plugin_mod._in_quiet(appliance, london(2026, 12, 18, 14, 0))
    appliance.pluginProps.update({"quietStart": "22:00", "quietEnd": "07:00"})
    assert plugin_mod._in_quiet(appliance, london(2026, 12, 18, 22, 0))
    assert not plugin_mod._in_quiet(appliance, london(2026, 12, 18, 21, 59, 59))


def test_a_held_socket_reminder_is_not_sent_once_the_plug_is_off(plugin, quiet, meter, clock,
                                                                 pushover):
    """H2: finished 10:50pm in quiet hours, the plug then went offline."""
    quiet.pluginProps["notifySocketReminder"] = True
    clock.now = london(2026, 12, 18, 22, 48, 0)
    run(plugin, quiet, meter, clock)
    stop(plugin, quiet, meter, clock, 12 + 90)       # socket reminder held at about 11:20pm
    assert held_events(quiet) == ["doorReady", "socketReminder"]
    meter.states["deviceOnline"] = False
    stop(plugin, quiet, meter, clock, 2)
    assert quiet.states["cycleState"] == "off"
    assert held_events(quiet) == ["doorReady"]
    clock.now = london(2026, 12, 19, 7, 0, 0)
    stop(plugin, quiet, meter, clock, 1)
    assert titles(pushover) == ["Washer finished"]      # no socket reminder


def test_at_release_a_socket_reminder_is_skipped_when_the_plug_is_off(
        plugin, quiet, meter, clock, pushover, indigo_mod):
    class Relay(FakeDevice):
        pass
    indigo_mod.RelayDevice = Relay
    relay = Relay(200, "Test Meter", states=dict(meter.states, onOffState=True))
    indigo_mod.devices[200] = relay
    quiet.pluginProps["notifySocketReminder"] = True
    run(plugin, quiet, relay, clock)
    stop(plugin, quiet, relay, clock, 12 + 90)
    assert "socketReminder" in held_events(quiet)
    relay.states["onOffState"] = False
    clock.now = london(2026, 12, 18, 7, 0, 0)
    stop(plugin, quiet, relay, clock, 1)
    assert titles(pushover) == ["Washer finished"]


def test_emptying_keeps_a_held_socket_reminder(plugin, quiet, meter, clock, pushover):
    quiet.pluginProps.update({"notifySocketReminder": True})
    run(plugin, quiet, meter, clock)
    stop(plugin, quiet, meter, clock, 12 + 90)
    assert held_events(quiet) == ["doorReady", "socketReminder"]
    plugin.actionMarkEmptied(act(quiet))
    assert held_events(quiet) == ["socketReminder"]
    clock.now = london(2026, 12, 18, 7, 0, 0)
    stop(plugin, quiet, meter, clock, 1)
    assert titles(pushover) == ["Switch off the washer socket"]


def test_opening_the_door_keeps_a_held_socket_reminder(plugin, quiet, meter, clock, pushover,
                                                       indigo_mod):
    door = FakeDevice(300, "Washer Door", states={"onOffState": False})
    indigo_mod.devices[300] = door
    quiet.pluginProps.update({"notifySocketReminder": True, "doorSensorDeviceId": "300",
                              "doorSensorStateKey": "onOffState", "unloadReminderMinutes": "60",
                              "unloadReminderMax": "1"})
    plugin.deviceStartComm(quiet)
    run(plugin, quiet, meter, clock)
    stop(plugin, quiet, meter, clock, 12 + 90)       # held in doorWait for the reminder
    assert quiet.states["cycleState"] == "doorWait"
    assert held_events(quiet) == ["doorReady", "socketReminder"]
    door.states["onOffState"] = True                 # opened: emptied
    stop(plugin, quiet, meter, clock, 1)
    assert quiet.states["loadEmptied"] is True
    assert held_events(quiet) == ["socketReminder"]


def test_a_sent_message_is_not_then_said_to_be_withdrawn(plugin, quiet, meter, clock, indigo_mod):
    """Real Indigo may not refresh dev.states in the tick, so the release must
    not be followed by a 'withdrawn' line for the message it has just sent."""
    run(plugin, quiet, meter, clock)
    stop(plugin, quiet, meter, clock, 12)
    stale = dict(quiet.states)
    clock.now = london(2026, 12, 18, 7, 0, 0)
    indigo_mod.server.lines.clear()
    plugin._release_held(quiet, clock.now)
    quiet.states["heldNotice"] = stale["heldNotice"]     # Indigo has not caught up
    plugin._withdraw_held(quiet, "the appliance has started again")
    said = " ".join(m for m, _l in indigo_mod.server.lines)
    assert "was sent" in said and "withdrawn" not in said


def test_switching_quiet_hours_off_sends_the_held_message(plugin, quiet, meter, clock, pushover):
    run(plugin, quiet, meter, clock)
    stop(plugin, quiet, meter, clock, 12)
    quiet.pluginProps.update({"quietStart": "", "quietEnd": ""})
    stop(plugin, quiet, meter, clock, 1)
    assert titles(pushover) == ["Washer finished"]


def test_a_new_cycle_withdraws_the_held_message(plugin, quiet, meter, clock, pushover):
    run(plugin, quiet, meter, clock)
    stop(plugin, quiet, meter, clock, 12)
    run(plugin, quiet, meter, clock)
    assert not quiet.states["heldNotice"]


def test_a_fault_is_never_held(plugin, quiet, meter, clock, pushover):
    quiet.pluginProps.update({"maxCycleMinutes": "5", "notifyCycleOverrun": True})
    run(plugin, quiet, meter, clock, ticks=20)
    assert titles(pushover) == ["Washer still running"]


def test_the_quiet_hours_settings_are_checked(plugin, appliance, meter):
    from test_door_sensor import valid_values
    for over, field in (({"quietStart": "22:00"}, "quietEnd"),
                        ({"quietStart": "25:00", "quietEnd": "07:00"}, "quietStart"),
                        ({"quietStart": "10pm", "quietEnd": "07:00"}, "quietStart"),
                        ({"quietStart": "07:00", "quietEnd": "7:00"}, "quietEnd"),
                        ({"quietStart": "22:00", "quietEnd": "7:00",
                          "quietTimeZone": "Mars/Base"}, "quietTimeZone")):
        result = plugin.validateDeviceConfigUi(valid_values(**over), "applianceMonitor", 100)
        assert result[0] is False and field in result[2], over
    ok, *_ = plugin.validateDeviceConfigUi(
        valid_values(quietStart=" 22:00 ", quietEnd="7:00", quietTimeZone="Europe/Paris"),
        "applianceMonitor", 100)
    assert ok


# ======================================================================
# 2. Mark as Emptied, and reminders without a door sensor
# ======================================================================

def act(dev):
    return types.SimpleNamespace(deviceId=dev.id, props={})


@pytest.fixture
def reminded(plugin, appliance):
    appliance.pluginProps.update({"unloadReminderMinutes": "5", "unloadReminderMax": "3",
                                  "notifyUnloadReminder": True})
    plugin.deviceStartComm(appliance)
    return appliance


def test_reminders_work_without_a_door_sensor(plugin, reminded, meter, clock, pushover,
                                              indigo_mod, all_events):
    run(plugin, reminded, meter, clock)
    stop(plugin, reminded, meter, clock, 12 + 15 * 3)
    assert events(indigo_mod).count("unloadReminder") == 3
    body = [b for t, b in zip(titles(pushover), bodies(pushover)) if t.startswith("Empty")][0]
    assert body.endswith("Use Mark as Emptied once it is, and these reminders stop.")
    check_wording(body)
    stop(plugin, reminded, meter, clock, 60)
    assert events(indigo_mod).count("unloadReminder") == 3          # at most the number set
    assert reminded.states["cycleState"] == "idle"


def test_mark_as_emptied_stops_the_reminders(plugin, reminded, meter, clock, indigo_mod,
                                            all_events):
    run(plugin, reminded, meter, clock)
    stop(plugin, reminded, meter, clock, 12 + 15)           # the first reminder
    assert events(indigo_mod).count("unloadReminder") == 1
    plugin.actionMarkEmptied(act(reminded))
    assert reminded.states["loadEmptied"] is True
    assert "loadEmptied" in events(indigo_mod)
    stop(plugin, reminded, meter, clock, 100)
    assert events(indigo_mod).count("unloadReminder") == 1
    assert reminded.states["cycleState"] == "idle"


def test_the_menu_item_marks_it_and_asks_when_nothing_is_chosen(plugin, reminded, meter, clock,
                                                               indigo_mod, all_events):
    result = plugin.menuMarkEmptied({"appliance": ""}, "markEmptied")
    assert result[0] is False and "appliance" in result[2]
    meter.pluginId = "com.example.meters"            # another plugin's device
    assert plugin.menuMarkEmptied({"appliance": str(meter.id)}, "markEmptied")[0] is False
    run(plugin, reminded, meter, clock)
    stop(plugin, reminded, meter, clock, 12)
    assert plugin.menuMarkEmptied({"appliance": str(reminded.id)}, "markEmptied") is True
    assert reminded.states["loadEmptied"] is True


def test_marking_while_finishing_counts_once_the_cycle_ends(plugin, reminded, meter, clock,
                                                           indigo_mod, all_events):
    run(plugin, reminded, meter, clock)
    stop(plugin, reminded, meter, clock, 1)
    assert reminded.states["cycleState"] == "finishing"
    plugin.actionMarkEmptied(act(reminded))
    stop(plugin, reminded, meter, clock, 12 + 30)
    assert reminded.states["loadEmptied"] is True
    assert "unloadReminder" not in events(indigo_mod)


def test_marking_an_idle_appliance_does_nothing(plugin, reminded, indigo_mod, all_events, caplog):
    plugin.actionMarkEmptied(act(reminded))
    assert "loadEmptied" not in events(indigo_mod)
    assert not reminded.states.get("loadEmptied")


def test_marking_it_withdraws_a_held_message(plugin, reminded, meter, clock, pushover):
    reminded.pluginProps.update(QUIET)
    run(plugin, reminded, meter, clock)
    stop(plugin, reminded, meter, clock, 12)
    assert reminded.states["heldNotice"]
    plugin.actionMarkEmptied(act(reminded))
    assert not reminded.states["heldNotice"]
    clock.now = london(2026, 12, 18, 7, 0, 0)
    stop(plugin, reminded, meter, clock, 1)
    assert pushover.sent == []


def test_no_reminders_without_the_setting(plugin, appliance, meter, clock, indigo_mod, all_events):
    plugin.deviceStartComm(appliance)
    run(plugin, appliance, meter, clock)
    stop(plugin, appliance, meter, clock, 120)
    assert "unloadReminder" not in events(indigo_mod)
    assert "loadEmptied" not in appliance.states


def test_reminders_without_a_sensor_are_accepted_by_the_dialog(plugin, appliance, meter):
    from test_door_sensor import valid_values
    ok, *_ = plugin.validateDeviceConfigUi(valid_values(unloadReminderMinutes="10"),
                                           "applianceMonitor", 100)
    assert ok


# ======================================================================
# 3. Almost done, and the programme-recognised message
# ======================================================================

@pytest.fixture
def learner(plugin, appliance, meter):
    appliance.pluginProps["learnProgrammes"] = True
    plugin.deviceStartComm(appliance)
    return appliance


def test_almost_done_is_sent_once_with_the_finish_time(plugin, learner, meter, clock, pushover,
                                                       indigo_mod, trigger_for):
    full_cycle(plugin, learner, meter, clock, CYCLE_A)
    full_cycle(plugin, learner, meter, clock, CYCLE_B)
    learner.pluginProps.update({"almostDoneMinutes": "15", "notifyProgrammeRecognised": True,
                                "notifyDoorReady": False, "notifySocketReminder": False,
                                "notifyCycleStarted": False})
    nearly = trigger_for("nearlyFinished", learner.id)
    pushover.sent.clear()
    left_when_nearly = []
    for watts in CYCLE_B:
        for _ in range(3):
            meter.states["powerWatts"] = float(watts)
            clock.advance(20)
            before = indigo_mod.trigger.executed.count(nearly)
            plugin._tick_device(learner)
            if indigo_mod.trigger.executed.count(nearly) > before:
                left_when_nearly.append(learner.states["minutesRemaining"])
    assert titles(pushover) == ["Washer programme recognised", "Washer nearly done"]
    recognised, almost = bodies(pushover)
    finish = plugin_say(learner.states.get("expectedFinishAt") or 0)
    assert "looks to be running programme 1 and should finish at about" in recognised
    assert re.search(r"should finish in about \d+ minutes, at about \d{1,2}(:\d{2})?(am|pm), "
                     r"if programme 1 runs as usual\.$", almost), almost
    for text in (recognised, almost):
        check_wording(text)
    assert len(left_when_nearly) == 1 and left_when_nearly[0] <= 15
    assert left_when_nearly[0] > 10                  # the event moved to the setting
    del finish


def plugin_say(epoch):
    import plugin as plugin_module
    return plugin_module._say_time(epoch)


def test_without_the_setting_no_almost_done_message(plugin, learner, meter, clock, pushover,
                                                   indigo_mod, trigger_for):
    full_cycle(plugin, learner, meter, clock, CYCLE_A)
    full_cycle(plugin, learner, meter, clock, CYCLE_B)
    nearly = trigger_for("nearlyFinished", learner.id)
    pushover.sent.clear()
    left = []
    for watts in CYCLE_B:
        for _ in range(3):
            meter.states["powerWatts"] = float(watts)
            clock.advance(20)
            before = indigo_mod.trigger.executed.count(nearly)
            plugin._tick_device(learner)
            if indigo_mod.trigger.executed.count(nearly) > before:
                left.append(learner.states["minutesRemaining"])
    assert not [t for t in titles(pushover) if "nearly" in t or "recognised" in t]
    assert len(left) == 1 and left[0] <= 10          # still at ten minutes


def test_almost_done_needs_learning(plugin, appliance, meter):
    from test_door_sensor import valid_values
    bad = plugin.validateDeviceConfigUi(valid_values(almostDoneMinutes="10"),
                                        "applianceMonitor", 100)
    assert bad[0] is False and "almostDoneMinutes" in bad[2]
    bad = plugin.validateDeviceConfigUi(valid_values(notifyProgrammeRecognised=True),
                                        "applianceMonitor", 100)
    assert bad[0] is False and "notifyProgrammeRecognised" in bad[2]
    ok, *_ = plugin.validateDeviceConfigUi(
        valid_values(almostDoneMinutes="10", learnProgrammes=True), "applianceMonitor", 100)
    assert ok


# ======================================================================
# 4. Rejoin
# ======================================================================

@pytest.fixture
def joiner(plugin, appliance):
    appliance.pluginProps.update({"rejoinMinutes": "10", "rateVariableName": "rate"})
    return appliance


def test_a_restart_within_the_window_is_one_cycle(plugin, joiner, meter, clock, pushover,
                                                 indigo_mod, all_events):
    from conftest import FakeVariable
    indigo_mod.variables["rate"] = FakeVariable("rate", "20")
    plugin.deviceStartComm(joiner)
    run(plugin, joiner, meter, clock, ticks=30, watts=2000.0, kwh_each=0.01)
    stop(plugin, joiner, meter, clock, 12)                            # finished, waiting
    assert joiner.states["cycleState"] == "doorWait"
    assert "doorReady" not in events(indigo_mod)                      # waits for the window
    run(plugin, joiner, meter, clock, ticks=3, kwh_each=0.01)         # anti-crease turn
    assert joiner.states["cycleState"] == "running"
    stop(plugin, joiner, meter, clock, 12 + 30 + 100)
    assert events(indigo_mod).count("cycleStarted") == 1
    assert events(indigo_mod).count("doorReady") == 1
    assert titles(pushover).count("Washer finished") == 1
    assert joiner.states["cycleCount"] == 1 and joiner.states["monthCycleCount"] == 1
    assert joiner.states["lastCycleEnergyKwh"] == pytest.approx(0.29, abs=0.001)
    assert joiner.states["monthEnergyKwh"] == pytest.approx(0.29, abs=0.001)
    assert joiner.states["lastCycleCostGbp"] == pytest.approx(0.058, abs=0.001)
    assert joiner.states["monthCostGbp"] == pytest.approx(0.058, abs=0.001)
    assert joiner.states["lastCycleMinutes"] == 15     # first start to last stop, nearest minute


def test_a_restart_after_the_window_is_a_new_cycle(plugin, joiner, meter, clock, indigo_mod,
                                                  all_events):
    plugin.deviceStartComm(joiner)
    run(plugin, joiner, meter, clock, ticks=30)
    stop(plugin, joiner, meter, clock, 40)                            # past ten minutes
    run(plugin, joiner, meter, clock, ticks=3)
    assert events(indigo_mod).count("cycleStarted") == 2


def test_without_the_setting_a_quick_restart_is_a_new_cycle(plugin, appliance, meter, clock,
                                                           indigo_mod, all_events):
    plugin.deviceStartComm(appliance)
    run(plugin, appliance, meter, clock, ticks=30)
    stop(plugin, appliance, meter, clock, 12)
    run(plugin, appliance, meter, clock, ticks=3)
    stop(plugin, appliance, meter, clock, 12)
    assert events(indigo_mod).count("cycleStarted") == 2
    assert appliance.states["cycleCount"] == 2


def test_an_emptied_load_is_never_joined(plugin, joiner, meter, clock, indigo_mod, all_events):
    joiner.pluginProps["unloadReminderMinutes"] = "5"
    plugin.deviceStartComm(joiner)
    run(plugin, joiner, meter, clock, ticks=30)
    stop(plugin, joiner, meter, clock, 12)
    plugin.actionMarkEmptied(act(joiner))
    run(plugin, joiner, meter, clock, ticks=3)
    assert events(indigo_mod).count("cycleStarted") == 2


def test_a_joined_cycle_survives_a_restart(plugin, plugin_mod, joiner, meter, clock, indigo_mod,
                                          all_events):
    plugin.deviceStartComm(joiner)
    run(plugin, joiner, meter, clock, ticks=30, watts=2000.0, kwh_each=0.01)
    stop(plugin, joiner, meter, clock, 12)
    run(plugin, joiner, meter, clock, ticks=3, kwh_each=0.01)
    plugin.deviceStopComm(joiner)
    again = plugin_mod.Plugin("com.clives.indigoplugin.appliancemonitor",
                              "Appliance Monitor", "1.16.0", {})
    for trig in plugin.event_triggers.values():
        again.triggerStartProcessing(trig)
    again.deviceStartComm(joiner)
    run(again, joiner, meter, clock, ticks=1, kwh_each=0.0)
    stop(again, joiner, meter, clock, 12 + 40)
    assert joiner.states["cycleCount"] == 1
    assert joiner.states["lastCycleEnergyKwh"] == pytest.approx(0.29, abs=0.001)


def test_mark_as_emptied_does_not_switch_rejoin_off_for_good(plugin, appliance, meter, clock,
                                                            indigo_mod, all_events):
    """H1: no door sensor and no reminders; Mark as Emptied after load 1."""
    appliance.pluginProps.update({"rejoinMinutes": "20"})
    plugin.deviceStartComm(appliance)
    run(plugin, appliance, meter, clock, ticks=30)
    stop(plugin, appliance, meter, clock, 12)
    plugin.actionMarkEmptied(act(appliance))
    stop(plugin, appliance, meter, clock, 100)               # back to idle
    run(plugin, appliance, meter, clock, ticks=30)           # load 2
    assert appliance.states["loadEmptied"] is False
    stop(plugin, appliance, meter, clock, 15)                # finished, 5 min ago
    run(plugin, appliance, meter, clock, ticks=3)            # anti-crease turn
    assert appliance.states["rejoinedFrom"]                  # joined
    stop(plugin, appliance, meter, clock, 12 + 70)
    assert appliance.states["cycleCount"] == 2
    assert events(indigo_mod).count("cycleStarted") == 2


def test_a_joined_cycle_is_not_held_to_the_minimums(plugin, joiner, meter, clock):
    joiner.pluginProps["minCyclePeakWatts"] = "500"
    plugin.deviceStartComm(joiner)
    run(plugin, joiner, meter, clock, ticks=30)
    stop(plugin, joiner, meter, clock, 12)
    run(plugin, joiner, meter, clock, ticks=3, watts=100.0)  # a gentle one-minute turn
    assert joiner.states["rejoinedFrom"]
    stop(plugin, joiner, meter, clock, 12)
    assert joiner.states["cycleCount"] == 1
    assert joiner.states["lastCycleMinutes"] >= 10           # recorded, not thrown away


def test_overrun_on_a_joined_cycle_counts_from_the_last_start(plugin, joiner, meter, clock,
                                                             indigo_mod, all_events):
    joiner.pluginProps["maxCycleMinutes"] = "15"
    plugin.deviceStartComm(joiner)
    run(plugin, joiner, meter, clock, ticks=30)              # 10 minutes
    stop(plugin, joiner, meter, clock, 25)                   # about 8 minutes stood
    run(plugin, joiner, meter, clock, ticks=15)              # 5 more minutes
    assert joiner.states["rejoinedFrom"]
    assert "cycleOverrun" not in events(indigo_mod)
    run(plugin, joiner, meter, clock, ticks=35)              # past 15 min from the last start
    assert "cycleOverrun" in events(indigo_mod)


def test_rejoin_must_be_shorter_than_the_socket_reminder(plugin, appliance, meter):
    from test_door_sensor import valid_values
    bad = plugin.validateDeviceConfigUi(valid_values(rejoinMinutes="30"), "applianceMonitor", 100)
    assert bad[0] is False and "rejoinMinutes" in bad[2]
    ok, *_ = plugin.validateDeviceConfigUi(valid_values(rejoinMinutes="10"),
                                           "applianceMonitor", 100)
    assert ok


# ======================================================================
# 5. Cut short
# ======================================================================

@pytest.fixture
def cuttable(plugin, appliance):
    appliance.pluginProps.update({"interruptMinutes": "2", "notifyInterrupted": True})
    plugin.deviceStartComm(appliance)
    return appliance


def test_a_meter_offline_part_way_is_recorded_as_cut_short(plugin, cuttable, meter, clock,
                                                          pushover, indigo_mod, all_events):
    run(plugin, cuttable, meter, clock, ticks=30, watts=2000.0, kwh_each=0.01)
    meter.states["deviceOnline"] = False
    stop(plugin, cuttable, meter, clock, 8)                          # past two minutes offline
    assert cuttable.states["cycleState"] == "off"
    assert cuttable.states["cycleInterrupted"] is True
    assert cuttable.states["lastCycleResult"] == "interrupted"
    assert cuttable.states["lastCycleEnergyKwh"] == pytest.approx(0.28, abs=0.001)
    assert "cycleInterrupted" in events(indigo_mod)
    assert "doorReady" not in events(indigo_mod)
    assert titles(pushover) == ["Washer started", "Washer cut short"]
    body = bodies(pushover)[1]
    # Messages sent at once use the Mac's own clock, as every message did before.
    cut = plugin_say(london(2026, 12, 18, 2, 18, 20))
    assert f"stopped at {cut}, 10 minutes into its cycle" in body
    assert "meter stopped answering" in body and "about 0.3 kWh" in body
    check_wording(body)


def test_a_short_blip_does_not_cut_the_cycle(plugin, cuttable, meter, clock, indigo_mod,
                                             all_events):
    run(plugin, cuttable, meter, clock, ticks=10)
    meter.states["deviceOnline"] = False
    run(plugin, cuttable, meter, clock, ticks=4)
    meter.states["deviceOnline"] = True
    run(plugin, cuttable, meter, clock, ticks=3)
    assert cuttable.states["cycleState"] == "running"
    assert "cycleInterrupted" not in events(indigo_mod)


def test_the_plug_switched_off_part_way_is_cut_short(plugin, appliance, meter, clock, indigo_mod,
                                                     all_events, pushover):
    class Relay(FakeDevice):
        pass
    indigo_mod.RelayDevice = Relay
    relay = Relay(200, "Test Meter", states=dict(meter.states, onOffState=True))
    indigo_mod.devices[200] = relay
    appliance.pluginProps.update({"interruptMinutes": "1", "notifyInterrupted": True})
    plugin.deviceStartComm(appliance)
    run(plugin, appliance, relay, clock, ticks=15)
    relay.states["onOffState"] = False
    stop(plugin, appliance, relay, clock, 5)
    assert appliance.states["lastCycleResult"] == "interrupted"
    assert appliance.states["cycleState"] == "idle"
    assert "because its plug was switched off" in bodies(pushover)[-1]
    stop(plugin, appliance, relay, clock, 100)
    assert "doorReady" not in events(indigo_mod)


def test_without_the_setting_offline_keeps_the_cycle_open(plugin, appliance, meter, clock,
                                                         indigo_mod, all_events):
    plugin.deviceStartComm(appliance)
    run(plugin, appliance, meter, clock, ticks=30)
    meter.states["deviceOnline"] = False
    run(plugin, appliance, meter, clock, ticks=30)            # its last reading stands
    assert appliance.states["cycleState"] == "running"
    assert "cycleInterrupted" not in events(indigo_mod)


def test_a_normal_finish_is_recorded_as_finished(plugin, appliance, meter, clock):
    plugin.deviceStartComm(appliance)
    run(plugin, appliance, meter, clock)
    stop(plugin, appliance, meter, clock, 12)
    assert appliance.states["lastCycleResult"] == "finished"
    assert appliance.states["cycleInterrupted"] is False


def test_a_cut_short_message_is_not_held_for_quiet_hours(plugin, cuttable, meter, clock, pushover):
    cuttable.pluginProps.update(QUIET)
    run(plugin, cuttable, meter, clock, ticks=30)
    meter.states["deviceOnline"] = False
    stop(plugin, cuttable, meter, clock, 8)
    assert titles(pushover) == ["Washer cut short"]


# ======================================================================
# 6. Show All Appliances
# ======================================================================

def test_show_all_appliances_says_where_each_stands(plugin, reminded, meter, clock, indigo_mod):
    fridge = FakeDevice(400, "Garage Freezer Health",
                        props={"friendlyName": "garage freezer"},
                        states={"status": "OK",
                                "healthText": "The garage freezer is running normally."})
    indigo_mod.devices[400] = fridge
    plugin.cool_devices[400] = True
    run(plugin, reminded, meter, clock)
    stop(plugin, reminded, meter, clock, 12)
    indigo_mod.server.lines.clear()
    plugin.menuShowAllAppliances()
    said = [m.split("] ", 1)[1] for m, _l in indigo_mod.server.lines]
    assert said[0] == ("All appliances: no appliances running, one load waiting to be emptied "
                       "and one fridge or freezer watched.")
    finished = plugin_say(london(2026, 12, 18, 2, 10, 20))
    assert said[1] == f"The washer finished at {finished} and has not been emptied yet."
    assert said[2] == "The garage freezer is running normally."
    for line in said:
        check_wording(line.replace("All appliances: ", ""))


def test_a_running_appliance_in_the_summary(plugin, appliance, meter, clock, indigo_mod):
    plugin.deviceStartComm(appliance)
    run(plugin, appliance, meter, clock)
    headline, lines = plugin._summary()
    assert headline == "one appliance running"
    assert lines == [f"The washer is running, since {plugin_say(london(2026, 12, 18, 2, 8, 40))}."]


def test_plugin_info_carries_the_summary(plugin, started, indigo_mod):
    plugin.showPluginInfo()
    text = " ".join(m for m, _l in indigo_mod.server.lines)
    assert "Appliances now:" in text and "no appliances running" in text



# ======================================================================
# Wording of every new message
# ======================================================================

def test_every_new_message_follows_the_house_rules(plugin_mod, appliance):
    appliance.states.update({
        "programmeName": "Cottons 40", "minutesRemaining": 12,
        "expectedFinishAt": london(2026, 12, 18, 11, 40), "cycleStartedAt": T0,
        "cycleFinishedAt": T0 + 600, "lastCycleMinutes": 10, "lastCycleEnergyKwh": 0.42,
        "interruptReason": "offline", "lastCycleCostGbp": 0.1, "lastCycleRateBasis": "rate",
        "lastCycleRateP": 24.0})
    appliance.pluginProps.update({"learnProgrammes": True, "doorDelayMinutes": "2"})
    seen = []
    for event_id in ("almostDone", "programmeRecognised", "cycleInterrupted", "unloadReminder"):
        seen.append(plugin_mod._build_message(appliance, event_id))
        seen.append(plugin_mod._plain_message(appliance, event_id))
    for event_id in ("doorReady", "socketReminder", "unloadReminder"):
        seen.append(plugin_mod._build_message(appliance, event_id, held=True))
    for title, body in seen:
        check_wording(title)
        check_wording(body)
        assert body.endswith("."), body
        assert "None" not in body and "-1" not in body, body
    for reason in ("switched", ""):
        appliance.states["interruptReason"] = reason
        check_wording(plugin_mod._build_message(appliance, "cycleInterrupted")[1])
    appliance.states["minutesRemaining"] = 0
    assert plugin_mod._build_message(appliance, "almostDone")[1] == (
        "The washer should finish about now, if its Cottons 40 programme runs as usual.")


def test_the_new_wording_code_is_ascii_in_the_source():
    import ast
    import pathlib
    path = (pathlib.Path(__file__).resolve().parent.parent / "ApplianceMonitor.indigoPlugin"
            / "Contents" / "Server Plugin" / "plugin.py")
    source = path.read_text(encoding="utf-8")
    wanted = {"_say_count", "_join_and", "_build_message", "_plain_message",
              "_appliance_sentence", "_summary", "_mark_emptied_by_hand", "_hold_notice",
              "_release_held", "_enter_interrupted"}
    found = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.FunctionDef) and node.name in wanted:
            found.add(node.name)
            assert ast.get_source_segment(source, node).isascii(), node.name
    assert found == wanted


def test_counts_and_lists_read_as_words(plugin_mod):
    assert plugin_mod._say_count(0, "appliance") == "no appliances"
    assert plugin_mod._say_count(1, "load") == "one load"
    assert plugin_mod._say_count(12, "load") == "12 loads"
    assert plugin_mod._join_and(["a", "b", "c"]) == "a, b and c"
    assert plugin_mod._join_and(["a"]) == "a"


# ======================================================================
# Audit fixes (feature audit of d1fba91)
# ======================================================================

def test_a_late_month_cycle_does_not_put_the_totals_back(plugin, appliance):
    appliance.states.update({"totalsMonth": "2027-01", "monthCycleCount": 2,
                             "monthEnergyKwh": 1.5, "cycleCount": 40})
    dec_31 = int(datetime(2026, 12, 31, 23, 50).timestamp())
    plugin._add_to_totals(appliance, dec_31, 0.8, 0.2)
    assert appliance.states["totalsMonth"] == "2027-01"
    assert appliance.states["monthCycleCount"] == 2
    assert appliance.states["monthEnergyKwh"] == 1.5
    assert appliance.states["cycleCount"] == 41


def test_a_new_month_still_rolls_forward(plugin, appliance):
    appliance.states.update({"totalsMonth": "2026-11", "monthCycleCount": 9})
    plugin._add_to_totals(appliance, int(datetime(2026, 12, 2, 9, 0).timestamp()), 0.5, None)
    assert appliance.states["totalsMonth"] == "2026-12"
    assert appliance.states["monthCycleCount"] == 1


def test_recognised_near_its_end_sends_one_combined_message(plugin, learner, meter, clock,
                                                           pushover):
    full_cycle(plugin, learner, meter, clock, CYCLE_A)
    full_cycle(plugin, learner, meter, clock, CYCLE_B)
    learner.pluginProps.update({"almostDoneMinutes": "999", "notifyProgrammeRecognised": True,
                                "notifyDoorReady": False, "notifySocketReminder": False,
                                "notifyCycleStarted": False})
    pushover.sent.clear()
    full_cycle(plugin, learner, meter, clock, CYCLE_B)
    assert titles(pushover) == ["Washer nearly done"]
    assert "programme 1" in bodies(pushover)[0]


def test_the_tick_time_is_kept_behind_a_meter_fault(plugin, appliance, meter, clock):
    plugin.deviceStartComm(appliance)
    run(plugin, appliance, meter, clock)
    meter.states["powerWatts"] = "garbage"
    for _ in range(60):                                   # 20 minutes of a fault
        clock.advance(20)
        plugin._tick_device(appliance)
    assert clock.now - appliance.states["lastTickAt"] <= 120
    plugin.deviceStartComm(appliance)                     # a restart now
    assert appliance.states["cycleStartedAt"] > 0         # length still known


def test_the_tick_time_is_kept_while_the_meter_is_offline(plugin, appliance, meter, clock):
    plugin.deviceStartComm(appliance)
    run(plugin, appliance, meter, clock)
    meter.states["deviceOnline"] = False
    meter.states["powerWatts"] = None
    for _ in range(60):
        clock.advance(20)
        plugin._tick_device(appliance)
    assert clock.now - appliance.states["lastTickAt"] <= 120


def test_offline_while_finishing_is_a_finish_not_a_cut(plugin, cuttable, meter, clock,
                                                      indigo_mod, all_events):
    """Offline first seen while finishing (power had already stopped) is the
    old 'switched off at the wall' case, not a cycle cut short."""
    run(plugin, cuttable, meter, clock, ticks=30)
    stop(plugin, cuttable, meter, clock, 2)
    assert cuttable.states["cycleState"] == "finishing"
    meter.states["deviceOnline"] = False
    stop(plugin, cuttable, meter, clock, 4)
    assert cuttable.states["cycleState"] == "off"
    assert cuttable.states["lastCycleResult"] == "finished"
    assert "cycleInterrupted" not in events(indigo_mod)


def test_the_plug_switched_off_needs_three_readings(plugin, appliance, meter, clock, indigo_mod,
                                                   all_events):
    class Relay(FakeDevice):
        pass
    indigo_mod.RelayDevice = Relay
    relay = Relay(200, "Test Meter", states=dict(meter.states, onOffState=True))
    indigo_mod.devices[200] = relay
    appliance.pluginProps.update({"interruptMinutes": "1"})
    plugin.deviceStartComm(appliance)
    run(plugin, appliance, relay, clock, ticks=15)
    relay.states["onOffState"] = False
    tick(plugin, appliance, relay, clock, 0.0)               # first reading off
    tick(plugin, appliance, relay, clock, 0.0, seconds=90)   # long gap: time is up
    assert "cycleInterrupted" not in events(indigo_mod)      # but only two readings
    tick(plugin, appliance, relay, clock, 0.0)
    assert "cycleInterrupted" in events(indigo_mod)


def test_a_door_alert_within_the_debounce_of_the_socket_time_is_not_late(
        plugin, appliance, meter, clock, indigo_mod, all_events):
    plugin.deviceStartComm(appliance)
    appliance.states.update({"cycleState": "doorWait", "cycleFinishedAt": clock.now - 31 * 60,
                             "doorNotified": False, "socketNotified": False,
                             "lowSince": 0})
    tick(plugin, appliance, meter, clock, 0.0)
    assert "doorReady" in events(indigo_mod)                 # 31 min < 30 + 3 debounce


def test_the_tick_runs_under_the_cycle_lock(plugin, appliance, meter, clock):
    import threading
    plugin.deviceStartComm(appliance)
    seen = []
    real = plugin._tick_device_locked

    def probe(dev):
        result = {}

        def other():
            got = plugin.cycle_lock.acquire(blocking=False)
            result["free"] = got
            if got:
                plugin.cycle_lock.release()
        t = threading.Thread(target=other)
        t.start()
        t.join()
        seen.append(result["free"])
        return real(dev)
    plugin._tick_device_locked = probe
    tick(plugin, appliance, meter, clock, 0.0)
    assert seen == [False]
