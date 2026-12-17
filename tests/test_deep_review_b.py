#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_deep_review_b.py
# Description: Regression tests for batch B (cycle, energy, notifications and
#              actions) of the Appliance Monitor deep review of 17-12-2026. Each
#              test names its finding number, and each was checked to fail with
#              its fix taken out.
# Author:      CliveS & Claude Opus 5.5
# Date:        17-12-2026
# Version:     1.0

import logging
import math
import threading
import types
from datetime import datetime, timedelta

import pytest

from conftest import FakeDevice, FakeVariable

T0 = 1784600000


@pytest.fixture
def clock(plugin_mod, monkeypatch):
    class Clock:
        now = T0

        def advance(self, seconds):
            self.now += seconds
    c = Clock()
    monkeypatch.setattr(plugin_mod.time, "time", lambda: c.now)
    return c


def tick(plugin, dev, meter, watts, *, online=True, clock=None, seconds=20):
    if clock is not None:
        clock.advance(seconds)
    meter.states["powerWatts"] = watts
    meter.states["deviceOnline"] = online
    plugin._tick_device(dev)
    return dev.states["cycleState"]


def start_running(plugin, dev, meter, clock, watts=2000.0):
    tick(plugin, dev, meter, watts, clock=clock)
    assert tick(plugin, dev, meter, watts, clock=clock) == "running"


def to_door_wait(plugin, dev, meter, clock):
    dev.pluginProps["debounceMinutes"] = "0"
    start_running(plugin, dev, meter, clock)
    clock.advance(1800)
    tick(plugin, dev, meter, 0.0, clock=clock)          # -> finishing
    assert tick(plugin, dev, meter, 0.0, clock=clock) == "doorWait"


def action_for(device_id):
    return types.SimpleNamespace(deviceId=device_id, props={})


def events(indigo_mod):
    return [t.pluginTypeId for t in indigo_mod.trigger.executed]


@pytest.fixture
def all_events(plugin, appliance):
    """One trigger per event on the appliance, so every fired event is seen."""
    from conftest import FakeTrigger
    for n, ev in enumerate(("cycleStarted", "doorReady", "socketReminder", "cycleOverrun",
                            "unloadReminder", "loadEmptied")):
        plugin.triggerStartProcessing(FakeTrigger(8000 + n, ev, "100"))


# 1 ------------------------------------------------------------------------

def test_01_a_fault_shown_on_a_restarted_device_clears_on_a_good_reading(
        plugin, appliance, meter, clock):
    plugin.deviceStartComm(appliance)
    del meter.states["powerWatts"]
    plugin._tick_device(appliance)
    assert appliance.errorState == "no power state"
    plugin.deviceStopComm(appliance)               # the dialog fix restarts it
    meter.states["powerWatts"] = 0.0
    plugin.deviceStartComm(appliance)
    tick(plugin, appliance, meter, 0.0, clock=clock)
    assert appliance.errorState is None


def test_01_someone_elses_error_text_is_left_alone(plugin, appliance, meter, clock):
    appliance.errorState = "set by a script"
    tick(plugin, appliance, meter, 0.0, clock=clock)
    assert appliance.errorState == "set by a script"


# 2 and 16 -----------------------------------------------------------------

@pytest.mark.parametrize("bad", [None, "", "unavailable", "nan", float("nan"), float("inf")])
def test_02_an_unreadable_power_value_is_not_0_watts(plugin, appliance, meter, clock, bad):
    start_running(plugin, appliance, meter, clock)
    for _ in range(3):
        assert tick(plugin, appliance, meter, bad, clock=clock) == "running"
    assert appliance.errorState == "unreadable power"
    assert appliance.states["currentWatts"] == 2000.0      # not overwritten with 0 or nan


def test_02_unreadable_while_the_meter_says_offline_is_not_a_fault(
        plugin, appliance, meter, clock):
    assert tick(plugin, appliance, meter, None, online=False, clock=clock) == "off"
    assert appliance.errorState is None


def test_02_a_nan_threshold_is_refused_in_the_dialog(plugin, appliance, meter):
    values = dict(appliance.pluginProps, runThresholdWatts="nan")
    ok, _values, errors = plugin.validateDeviceConfigUi(values, "applianceMonitor", 100)
    assert not ok and "runThresholdWatts" in errors


def test_16_a_nan_energy_reading_is_not_recorded_as_nan_kwh(plugin, appliance, meter, clock):
    meter.states["energyKwhToday"] = float("nan")
    to_door_wait(plugin, appliance, meter, clock)
    assert appliance.states["lastCycleEnergyKwh.ui"] == "n/a"


# 3 ------------------------------------------------------------------------

def test_03_one_reading_in_doorwait_starts_nothing_and_keeps_the_alerts(
        plugin, appliance, meter, clock, indigo_mod, all_events):
    to_door_wait(plugin, appliance, meter, clock)
    assert tick(plugin, appliance, meter, 10.0, clock=clock) == "doorWait"
    assert "cycleStarted" not in events(indigo_mod)[1:]
    clock.advance(180)
    tick(plugin, appliance, meter, 0.0, clock=clock)
    assert "doorReady" in events(indigo_mod)


def test_03_two_readings_in_doorwait_do_start_a_cycle(plugin, appliance, meter, clock):
    to_door_wait(plugin, appliance, meter, clock)
    tick(plugin, appliance, meter, 10.0, clock=clock)
    assert tick(plugin, appliance, meter, 10.0, clock=clock) == "running"


# 4 ------------------------------------------------------------------------

def test_04_a_counter_reset_that_climbs_back_is_caught(plugin, appliance, meter, clock):
    meter.states["energyKwhToday"] = 0.05
    appliance.pluginProps["debounceMinutes"] = "0"
    start_running(plugin, appliance, meter, clock)
    meter.states["energyKwhToday"] = 0.0                # midnight
    tick(plugin, appliance, meter, 2000.0, clock=clock, seconds=1800)
    meter.states["energyKwhToday"] = 0.60
    tick(plugin, appliance, meter, 2000.0, clock=clock, seconds=1800)
    tick(plugin, appliance, meter, 0.0, clock=clock)
    tick(plugin, appliance, meter, 0.0, clock=clock)
    assert appliance.states["cycleState"] == "doorWait"
    assert appliance.states["lastCycleEnergyKwh.ui"] == "n/a"
    assert appliance.states["lastCycleEnergyKwh"] == 0.0


def test_04_the_reset_is_remembered_across_a_restart(plugin, appliance, meter, clock):
    meter.states["energyKwhToday"] = 0.05
    appliance.pluginProps["debounceMinutes"] = "0"
    plugin.deviceStartComm(appliance)
    start_running(plugin, appliance, meter, clock)
    meter.states["energyKwhToday"] = 0.0
    tick(plugin, appliance, meter, 2000.0, clock=clock)
    plugin.deviceStopComm(appliance)
    plugin.deviceStartComm(appliance)
    meter.states["energyKwhToday"] = 0.60
    tick(plugin, appliance, meter, 0.0, clock=clock)
    tick(plugin, appliance, meter, 0.0, clock=clock)
    assert appliance.states["lastCycleEnergyKwh.ui"] == "n/a"


def test_04_an_ordinary_rising_counter_is_still_measured(plugin, appliance, meter, clock):
    meter.states["energyKwhToday"] = 1.0
    appliance.pluginProps["debounceMinutes"] = "0"
    start_running(plugin, appliance, meter, clock)
    meter.states["energyKwhToday"] = 1.4
    tick(plugin, appliance, meter, 2000.0, clock=clock, seconds=1800)
    tick(plugin, appliance, meter, 0.0, clock=clock)
    tick(plugin, appliance, meter, 0.0, clock=clock)
    assert appliance.states["lastCycleEnergyKwh"] == pytest.approx(0.4)


# 5 and 22 -----------------------------------------------------------------

def test_05_a_long_stop_mid_cycle_makes_the_length_unknown(plugin, appliance, meter, clock):
    plugin.deviceStartComm(appliance)
    start_running(plugin, appliance, meter, clock)
    plugin.deviceStopComm(appliance)
    clock.advance(3 * 3600)
    plugin.deviceStartComm(appliance)
    assert appliance.states["cycleStartedAt"] == 0


def test_05_a_short_restart_keeps_the_start(plugin, appliance, meter, clock):
    plugin.deviceStartComm(appliance)
    start_running(plugin, appliance, meter, clock)
    started = appliance.states["cycleStartedAt"]
    plugin.deviceStopComm(appliance)
    clock.advance(60)
    plugin.deviceStartComm(appliance)
    assert appliance.states["cycleStartedAt"] == started


def test_22_alerts_due_during_a_long_stop_are_not_sent_together(
        plugin, appliance, meter, clock, indigo_mod, all_events):
    to_door_wait(plugin, appliance, meter, clock)
    indigo_mod.trigger.executed.clear()
    clock.advance(5 * 3600)                         # plugin down for hours
    assert tick(plugin, appliance, meter, 0.0, clock=clock) == "idle"
    assert events(indigo_mod) == []


def test_22_a_reminder_for_yesterday_says_so(plugin_mod, appliance, clock):
    yesterday = datetime.fromtimestamp(clock.now) - timedelta(days=1)
    appliance.states["cycleFinishedAt"] = int(yesterday.replace(hour=16, minute=0).timestamp())
    _title, body = plugin_mod._build_message(appliance, "socketReminder")
    assert "finished at 4pm yesterday" in body


# 6 and 7 ------------------------------------------------------------------

def test_06_one_offline_reading_in_finishing_does_not_split_the_cycle(
        plugin, appliance, meter, clock):
    start_running(plugin, appliance, meter, clock)
    tick(plugin, appliance, meter, 0.0, clock=clock)            # -> finishing
    assert tick(plugin, appliance, meter, 0.0, online=False, clock=clock) == "finishing"
    assert tick(plugin, appliance, meter, 2000.0, clock=clock) == "running"


def test_07_a_meter_offline_for_hours_mid_cycle_is_warned_about_once(
        plugin, appliance, meter, clock, caplog):
    start_running(plugin, appliance, meter, clock)
    with caplog.at_level(logging.WARNING, logger="appliancemonitor.test"):
        for _ in range(5):
            tick(plugin, appliance, meter, 2000.0, online=False, clock=clock, seconds=3600)
    warned = [r for r in caplog.records if "while a cycle was running" in r.getMessage()]
    assert len(warned) == 1
    assert appliance.states["cycleState"] == "running"


# 8 and 9 ------------------------------------------------------------------

@pytest.fixture
def door(indigo_mod):
    d = FakeDevice(300, "Washer Door", states={"onOffState": False})
    indigo_mod.devices[300] = d
    return d


@pytest.mark.parametrize("door_value", [None, True])     # unreadable, standing open
def test_08_no_empty_it_reminder_unless_the_door_reads_closed(
        plugin, appliance, meter, clock, door, indigo_mod, all_events, door_value):
    appliance.pluginProps.update({"doorSensorDeviceId": "300", "unloadReminderMinutes": "5",
                                  "socketReminderMinutes": "120"})
    to_door_wait(plugin, appliance, meter, clock)
    plugin.door_rt.clear()                                       # as after a restart
    door.states["onOffState"] = door_value
    for _ in range(40):
        tick(plugin, appliance, meter, 0.0, clock=clock, seconds=60)
    assert "unloadReminder" not in events(indigo_mod)


def test_09_held_for_reminders_with_the_sensor_since_removed_goes_idle(
        plugin, appliance, meter, clock):
    appliance.states.update({"cycleState": "doorWait", "cycleFinishedAt": clock.now - 3600,
                             "doorNotified": True, "socketNotified": True})
    assert tick(plugin, appliance, meter, 0.0, clock=clock) == "idle"


# 10 and 11 ----------------------------------------------------------------

def test_10_a_power_state_name_with_spaces_is_read(plugin, appliance, meter, clock):
    appliance.pluginProps["sourceStateKey"] = "powerWatts "
    tick(plugin, appliance, meter, 0.0, clock=clock)
    assert appliance.errorState is None


def test_10_the_dialog_saves_the_names_stripped(plugin, appliance, meter):
    values = dict(appliance.pluginProps, sourceStateKey=" powerWatts ",
                  sourceEnergyStateKey="energyKwhToday ", sourceOnlineStateKey=" deviceOnline")
    ok, saved = plugin.validateDeviceConfigUi(values, "applianceMonitor", 100)
    assert ok
    assert (saved["sourceStateKey"], saved["sourceEnergyStateKey"],
            saved["sourceOnlineStateKey"]) == ("powerWatts", "energyKwhToday", "deviceOnline")


@pytest.mark.parametrize("word, expect", [("online", "running"), ("Available", "running"),
                                          ("offline", "running"), ("false", "running")])
def test_11_online_words(plugin, appliance, meter, clock, word, expect):
    """Online words keep the cycle; offline ones are ignored while running too."""
    start_running(plugin, appliance, meter, clock)
    assert tick(plugin, appliance, meter, 2000.0, online=word, clock=clock) == expect


@pytest.mark.parametrize("word, expect", [("online", "idle"), ("connected", "idle"),
                                          ("offline", "off"), ("unavailable", "off")])
def test_11_online_words_in_idle(plugin, appliance, meter, clock, word, expect):
    assert tick(plugin, appliance, meter, 0.0, online=word, clock=clock) == expect


def test_11_an_unknown_word_counts_as_online_and_is_said_once(
        plugin, appliance, meter, clock, caplog):
    with caplog.at_level(logging.WARNING, logger="appliancemonitor.test"):
        for _ in range(3):
            assert tick(plugin, appliance, meter, 0.0, online="sleeping", clock=clock) == "idle"
    assert len([r for r in caplog.records if "neither online nor offline" in r.getMessage()]) == 1


# 12 -----------------------------------------------------------------------

def test_12_a_disabled_meter_is_a_fault(plugin, appliance, meter, clock):
    meter.enabled = False
    tick(plugin, appliance, meter, 0.0, clock=clock)
    assert appliance.errorState == "meter disabled"


def test_12_the_overrun_watchdog_runs_during_a_fault(plugin, appliance, meter, clock,
                                                    indigo_mod, all_events):
    appliance.pluginProps["maxCycleMinutes"] = "60"
    start_running(plugin, appliance, meter, clock)
    meter.enabled = False
    tick(plugin, appliance, meter, 2000.0, clock=clock, seconds=7200)
    assert "cycleOverrun" in events(indigo_mod)


# 13 -----------------------------------------------------------------------

def test_13_a_standing_tick_fault_logs_its_traceback_once(plugin, appliance, caplog):
    plugin.devices[appliance.id] = appliance

    def boom(dev):
        raise ValueError("broken")
    plugin._tick_device = boom
    with caplog.at_level(logging.DEBUG, logger="appliancemonitor.test"):
        for _ in range(5):
            try:
                plugin._tick_device(appliance)
            except Exception:
                plugin._tick_failed(appliance.id, "tick failed for device 100")
    assert len([r for r in caplog.records if r.exc_info]) == 1
    with caplog.at_level(logging.INFO, logger="appliancemonitor.test"):
        plugin._tick_ok(appliance.id)
    assert any("ticking properly again" in r.getMessage() for r in caplog.records)


# 14 and 15 ----------------------------------------------------------------

def test_14_a_baseline_from_another_meter_is_dropped(plugin, appliance, meter, clock):
    plugin.deviceStartComm(appliance)
    meter.states["energyKwhToday"] = 3.0
    start_running(plugin, appliance, meter, clock)
    plugin.deviceStopComm(appliance)
    other = FakeDevice(201, "Other Meter", states={"powerWatts": 2000.0, "energyKwhToday": 3.2,
                                                   "deviceOnline": True})
    plugin_indigo = __import__("indigo")
    plugin_indigo.devices[201] = other
    appliance.pluginProps["sourceDeviceId"] = "201"
    plugin.deviceStartComm(appliance)
    assert plugin.runtime[appliance.id]["kwh_start"] is None


def test_14_an_old_baseline_with_no_record_of_its_meter_is_kept(plugin, appliance):
    appliance.states.update({"cycleState": "running", "cycleStateVersion": 1,
                             "cycleKwhStart": 2.5})
    plugin.deviceStartComm(appliance)
    assert plugin.runtime[appliance.id]["kwh_start"] == 2.5


def test_15_finishing_with_no_low_time_still_ends(plugin, appliance, meter, clock):
    appliance.states.update({"cycleState": "finishing", "lowSince": 0,
                             "cycleStartedAt": clock.now - 3600})
    for _ in range(15):
        tick(plugin, appliance, meter, 0.0, clock=clock)
    assert appliance.states["cycleState"] == "doorWait"


def test_15_finishing_with_a_low_time_in_the_future_still_ends(plugin, appliance, meter, clock):
    appliance.states.update({"cycleState": "finishing", "lowSince": clock.now + 7200,
                             "cycleStartedAt": clock.now - 3600})
    for _ in range(15):
        tick(plugin, appliance, meter, 0.0, clock=clock)
    assert appliance.states["cycleState"] == "doorWait"


# 17 -----------------------------------------------------------------------

def test_17_house_variables_are_checked(plugin, appliance, meter, indigo_mod):
    indigo_mod.variables["house_kwh"] = FakeVariable("house_kwh", "100")
    values = dict(appliance.pluginProps, houseKwhVariableName="house_kwh")
    ok, _v, errors = plugin.validateDeviceConfigUi(values, "applianceMonitor", 100)
    assert not ok and "houseCostVariableName" in errors
    values["houseCostVariableName"] = "house_cost_typo"
    ok, _v, errors = plugin.validateDeviceConfigUi(values, "applianceMonitor", 100)
    assert not ok and errors["houseCostVariableName"] == "No Indigo variable with that name."
    indigo_mod.variables["house_cost_typo"] = FakeVariable("house_cost_typo", "20")
    assert plugin.validateDeviceConfigUi(values, "applianceMonitor", 100)[0]


# 20 -----------------------------------------------------------------------

def test_20_reset_waits_for_a_tick_in_progress(plugin, appliance, meter, clock):
    plugin.deviceStartComm(appliance)
    plugin.cycle_lock.acquire()
    done = threading.Event()
    worker = threading.Thread(target=lambda: (plugin.actionResetToIdle(action_for(100)),
                                              done.set()))
    worker.start()
    assert not done.wait(0.3)          # held off while the "tick" holds the lock
    plugin.cycle_lock.release()
    assert done.wait(2)
    worker.join()


# 21 -----------------------------------------------------------------------

def test_21_the_empty_programme_menu_keeps_its_reason(plugin, appliance):
    entries = plugin.programmeMenuList(typeId="nameProgramme", targetId=100)
    assert entries == [("none", "No programmes learned yet")]
    ok, _v, errors = plugin.validateActionConfigUi({"programme": "none", "newName": "x"},
                                                   "nameProgramme", 100)
    assert not ok and errors["programme"] == "No programmes have been learned yet."


# 24 -----------------------------------------------------------------------

def test_24_an_overrun_sends_an_alert_only_when_ticked(plugin, appliance, meter, clock, pushover):
    appliance.pluginProps["maxCycleMinutes"] = "60"
    start_running(plugin, appliance, meter, clock)
    pushover.sent.clear()                      # the cycle-started alert
    tick(plugin, appliance, meter, 2000.0, clock=clock, seconds=4000)
    assert pushover.sent == []
    appliance.pluginProps["notifyCycleOverrun"] = True
    appliance.states["overrunNotified"] = False
    tick(plugin, appliance, meter, 2000.0, clock=clock)
    assert len(pushover.sent) == 1
    body = pushover.sent[0][1]["msgBody"]
    assert "longer than the 60 minutes set for it" in body
    assert body.isascii() and "|" not in body and "=" not in body


# 25 -----------------------------------------------------------------------

def test_25_finish_cycle_now_records_the_cycle(plugin, appliance, meter, clock, indigo_mod,
                                               all_events):
    plugin.deviceStartComm(appliance)
    start_running(plugin, appliance, meter, clock)
    clock.advance(1200)
    plugin.actionFinishCycleNow(action_for(100))
    assert appliance.states["cycleState"] == "doorWait"
    assert appliance.states["lastCycleMinutes"] == 20
    clock.advance(180)
    tick(plugin, appliance, meter, 0.0, clock=clock)
    assert "doorReady" in events(indigo_mod)


def test_25_finish_cycle_now_does_nothing_when_idle(plugin, appliance, meter, clock):
    plugin.actionFinishCycleNow(action_for(100))
    assert appliance.states["cycleState"] == "idle"
    assert "lastCycleMinutes" not in appliance.states


# 26 and 28 ----------------------------------------------------------------

def test_26_the_cycle_age_is_shown_and_cleared(plugin, appliance, meter, clock):
    appliance.pluginProps["debounceMinutes"] = "0"
    start_running(plugin, appliance, meter, clock)
    tick(plugin, appliance, meter, 2000.0, clock=clock, seconds=600)
    assert appliance.states["cycleElapsedMinutes"] == 10
    tick(plugin, appliance, meter, 0.0, clock=clock)
    tick(plugin, appliance, meter, 0.0, clock=clock)
    assert appliance.states["cycleElapsedMinutes"] == 0


def test_28_cycles_are_counted_and_the_month_totals_kept(plugin, appliance, meter, clock,
                                                         indigo_mod):
    indigo_mod.variables["rate"] = FakeVariable("rate", "25")
    appliance.pluginProps["rateVariableName"] = "rate"
    meter.states["energyKwhToday"] = 1.0
    to_door_wait(plugin, appliance, meter, clock)
    meter.states["energyKwhToday"] = 1.0       # same reading, so no energy
    assert appliance.states["cycleCount"] == 1
    assert appliance.states["monthCycleCount"] == 1
    assert appliance.states["totalsMonth"] == datetime.fromtimestamp(clock.now).strftime("%Y-%m")
    month = appliance.states["totalsMonth"]
    appliance.states["totalsMonth"] = "1999-01"
    tick(plugin, appliance, meter, 0.0, clock=clock)
    assert appliance.states["totalsMonth"] == month and appliance.states["monthCycleCount"] == 0


def test_28_energy_and_cost_are_added(plugin, appliance, meter, clock, indigo_mod):
    indigo_mod.variables["rate"] = FakeVariable("rate", "25")
    appliance.pluginProps["rateVariableName"] = "rate"
    appliance.pluginProps["debounceMinutes"] = "0"
    meter.states["energyKwhToday"] = 1.0
    start_running(plugin, appliance, meter, clock)
    meter.states["energyKwhToday"] = 2.0
    tick(plugin, appliance, meter, 2000.0, clock=clock, seconds=3600)
    tick(plugin, appliance, meter, 0.0, clock=clock)
    tick(plugin, appliance, meter, 0.0, clock=clock)
    assert appliance.states["monthEnergyKwh"] == pytest.approx(1.0)
    assert appliance.states["monthCostGbp"] == pytest.approx(0.25)


# 27 and 34 ----------------------------------------------------------------

def test_27_the_dump_survives_a_missing_device_and_shows_the_cost(plugin, appliance, indigo_mod):
    plugin.deviceStartComm(appliance)
    appliance.states["lastCycleCostGbp"] = 0.31
    plugin.devices[555] = object()             # a device that cannot be read
    plugin.menuDumpState()
    logged = " ".join(m for m, _ in indigo_mod.server.lines)
    assert "cost=0.31" in logged and "could not be read" in logged


# 29 -----------------------------------------------------------------------

def test_29_an_action_aimed_at_another_plugins_device_does_nothing(plugin, appliance,
                                                                   indigo_mod):
    stranger = FakeDevice(400, "Someone Else", states={"cycleState": "running"})
    stranger.pluginId = "com.example.other"
    indigo_mod.devices[400] = stranger
    plugin.actionResetToIdle(action_for(400))
    assert stranger.states["cycleState"] == "running"


def test_29_a_fridge_monitor_is_refused_by_reset(plugin, indigo_mod):
    fridge = FakeDevice(401, "Fridge", states={"cycleState": "running"})
    fridge.deviceTypeId = "coolingMonitor"
    indigo_mod.devices[401] = fridge
    plugin.actionResetToIdle(action_for(401))
    assert fridge.states["cycleState"] == "running"


# 30 and 31 ----------------------------------------------------------------

def test_30_no_socket_reminder_when_the_plug_is_already_off(plugin, appliance, meter, clock,
                                                            indigo_mod, all_events):
    class Relay(FakeDevice):
        pass
    indigo_mod.RelayDevice = Relay
    relay = Relay(200, "Test Meter", states=dict(meter.states, onOffState=True))
    indigo_mod.devices[200] = relay
    to_door_wait(plugin, appliance, relay, clock)
    tick(plugin, appliance, relay, 0.0, clock=clock, seconds=180)       # door ready
    assert "doorReady" in events(indigo_mod)
    relay.states["onOffState"] = False
    tick(plugin, appliance, relay, 0.0, clock=clock, seconds=1700)
    assert "socketReminder" not in events(indigo_mod)
    assert appliance.states["cycleState"] == "idle"


def test_31_pushover_can_be_switched_off(plugin, appliance, indigo_mod, caplog):
    appliance.pluginProps["pushoverEnabled"] = False
    with caplog.at_level(logging.WARNING, logger="appliancemonitor.test"):
        assert plugin._send_pushover(appliance, "t", "b") == 0     # no Pushover plugin at all
    assert caplog.records == []


# _f -----------------------------------------------------------------------

def test_f_rejects_non_finite(plugin_mod):
    assert plugin_mod._f("nan", -1) == -1
    assert plugin_mod._f(float("inf"), None) is None
    assert plugin_mod._f("2.5", 0) == 2.5
    assert not math.isnan(plugin_mod._f(float("nan"), 0.0))
