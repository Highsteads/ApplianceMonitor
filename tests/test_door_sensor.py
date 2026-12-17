#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_door_sensor.py
# Description: The optional door sensor (1.14.0): door state, "emptied" when the
#              door is opened after a finished cycle, and reminders to empty the
#              appliance. Built from the documents: the sensor is a FakeDevice
#              with an onOffState, the shape the estate's Zigbee2MQTT contact
#              sensors present. Nothing here has run against a real door.
# Author:      CliveS & Claude Sonnet 5.5
# Date:        10-12-2026
# Version:     1.0

import logging

import pytest

from conftest import FakeDevice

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


@pytest.fixture
def door(indigo_mod):
    d = FakeDevice(300, "Washer Door", states={"onOffState": False})
    indigo_mod.devices[300] = d
    return d


@pytest.fixture
def fitted(plugin, appliance, door):
    """An appliance with the door sensor set and no reminders."""
    appliance.pluginProps.update({"doorSensorDeviceId": "300", "doorSensorStateKey": "onOffState",
                                  "doorSensorOpenWhen": "true", "debounceMinutes": "3"})
    plugin.deviceStartComm(appliance)
    return appliance


def tick(plugin, dev, meter, clock, watts, seconds=20):
    meter.states["powerWatts"] = float(watts)
    clock.advance(seconds)
    plugin._tick_device(dev)


def run_to_finishing(plugin, dev, meter, clock):
    for _ in range(6):
        tick(plugin, dev, meter, clock, 800)
    assert dev.states["cycleState"] == "running"
    tick(plugin, dev, meter, clock, 0)
    assert dev.states["cycleState"] == "finishing"


def run_to_door_wait(plugin, dev, meter, clock):
    run_to_finishing(plugin, dev, meter, clock)
    for _ in range(9):
        tick(plugin, dev, meter, clock, 0)
    assert dev.states["cycleState"] == "doorWait"


def events(indigo_mod):
    return [t.pluginTypeId for t in indigo_mod.trigger.executed]


# -------------------------------------------------------- reading the door

@pytest.mark.parametrize("value, open_when, want", [
    (True, True, "open"), (False, True, "closed"),
    (True, False, "closed"), (False, False, "open"),
    ("true", True, "open"), ("false", True, "closed"),
    ("open", True, "open"), ("Closed", True, "closed"),
    ("open", False, "open"),              # the words mean what they say
    (None, True, None), ("", True, None), ("unavailable", True, None),
])
def test_reading_a_door(plugin_mod, value, open_when, want):
    assert plugin_mod._door_reading(value, open_when) == want


# ------------------------------------------------------ no sensor, no change

def test_without_a_sensor_the_door_is_ignored(plugin, appliance, meter, clock, door, indigo_mod):
    plugin.deviceStartComm(appliance)
    run_to_door_wait(plugin, appliance, meter, clock)
    door.states["onOffState"] = True
    tick(plugin, appliance, meter, clock, 0)
    assert "doorState" not in appliance.states
    assert "loadEmptied" not in appliance.states
    assert "loadEmptied" not in events(indigo_mod)


# ---------------------------------------------------------------- the states

def test_door_state_follows_the_sensor(plugin, fitted, meter, clock, door):
    tick(plugin, fitted, meter, clock, 0)
    assert fitted.states["doorState"] == "closed"
    door.states["onOffState"] = True
    tick(plugin, fitted, meter, clock, 0)
    assert fitted.states["doorState"] == "open"


def test_an_unreadable_sensor_is_unknown_and_warned_about_once(
        plugin, fitted, meter, clock, door, caplog):
    door.states["onOffState"] = "unavailable"
    with caplog.at_level(logging.WARNING):
        for _ in range(5):
            tick(plugin, fitted, meter, clock, 0)
    assert fitted.states["doorState"] == "unknown"
    assert caplog.text.count("not open or closed") == 1


def test_a_deleted_sensor_does_not_crash_and_is_named(
        plugin, fitted, meter, clock, indigo_mod, caplog):
    del indigo_mod.devices[300]
    with caplog.at_level(logging.WARNING):
        tick(plugin, fitted, meter, clock, 0)
    assert "no longer exists" in caplog.text
    assert fitted.states["doorState"] == "unknown"


def test_an_unknown_door_is_never_taken_as_emptied(plugin, fitted, meter, clock, door, indigo_mod):
    run_to_door_wait(plugin, fitted, meter, clock)
    door.states["onOffState"] = "unavailable"
    tick(plugin, fitted, meter, clock, 0)
    assert fitted.states["loadEmptied"] is False
    assert "loadEmptied" not in events(indigo_mod)


# -------------------------------------------------------------- emptied

def test_opening_the_door_after_the_cycle_empties_it(plugin, fitted, meter, clock, door, indigo_mod, trigger_for):
    trigger_for("loadEmptied", fitted.id)
    run_to_door_wait(plugin, fitted, meter, clock)
    tick(plugin, fitted, meter, clock, 0)                       # door seen shut
    door.states["onOffState"] = True
    tick(plugin, fitted, meter, clock, 0)
    assert fitted.states["loadEmptied"] is True
    assert fitted.states["loadEmptiedAt"] == clock.now
    assert events(indigo_mod) == ["loadEmptied"]
    tick(plugin, fitted, meter, clock, 0)                       # still open: not fired again
    assert events(indigo_mod) == ["loadEmptied"]


def test_opening_the_door_mid_cycle_does_not_empty_it(plugin, fitted, meter, clock, door, indigo_mod, trigger_for):
    trigger_for("loadEmptied", fitted.id)
    for _ in range(4):
        tick(plugin, fitted, meter, clock, 800)
    door.states["onOffState"] = False
    tick(plugin, fitted, meter, clock, 800)
    door.states["onOffState"] = True                            # a pause to add a sock
    tick(plugin, fitted, meter, clock, 800)
    assert fitted.states["loadEmptied"] is False
    assert events(indigo_mod) == []


def test_a_door_opened_while_the_end_is_being_confirmed_counts_when_the_cycle_ends(
        plugin, fitted, meter, clock, door, indigo_mod, trigger_for):
    trigger_for("loadEmptied", fitted.id)
    run_to_finishing(plugin, fitted, meter, clock)
    tick(plugin, fitted, meter, clock, 0)                       # shut, in finishing
    door.states["onOffState"] = True
    tick(plugin, fitted, meter, clock, 0)                       # opened, still finishing
    assert events(indigo_mod) == []
    for _ in range(9):
        tick(plugin, fitted, meter, clock, 0)
    assert fitted.states["cycleState"] == "doorWait"
    assert fitted.states["loadEmptied"] is True
    assert events(indigo_mod) == ["loadEmptied"]


def test_a_door_opened_during_a_pause_that_ends_in_more_power_is_not_emptied(
        plugin, fitted, meter, clock, door, indigo_mod, trigger_for):
    trigger_for("loadEmptied", fitted.id)
    run_to_finishing(plugin, fitted, meter, clock)
    tick(plugin, fitted, meter, clock, 0)
    door.states["onOffState"] = True
    tick(plugin, fitted, meter, clock, 0)
    tick(plugin, fitted, meter, clock, 900)                     # power returns
    assert fitted.states["cycleState"] == "running"
    door.states["onOffState"] = False
    for _ in range(3):
        tick(plugin, fitted, meter, clock, 900)
    for _ in range(10):
        tick(plugin, fitted, meter, clock, 0)
    assert fitted.states["cycleState"] == "doorWait"
    assert fitted.states["loadEmptied"] is False
    assert events(indigo_mod) == []


def test_a_new_cycle_starts_unemptied(plugin, fitted, meter, clock, door):
    run_to_door_wait(plugin, fitted, meter, clock)
    tick(plugin, fitted, meter, clock, 0)
    door.states["onOffState"] = True
    tick(plugin, fitted, meter, clock, 0)
    assert fitted.states["loadEmptied"] is True
    door.states["onOffState"] = False
    for _ in range(3):
        tick(plugin, fitted, meter, clock, 800)
    assert fitted.states["cycleState"] == "running"
    assert fitted.states["loadEmptied"] is False
    assert fitted.states["unloadReminderCount"] == 0


def test_the_sensor_polarity_setting_is_honoured(plugin, fitted, meter, clock, door):
    fitted.pluginProps["doorSensorOpenWhen"] = "false"
    door.states["onOffState"] = False
    tick(plugin, fitted, meter, clock, 0)
    assert fitted.states["doorState"] == "open"


# ------------------------------------------------------------ reminders

@pytest.fixture
def reminded(fitted, pushover):
    fitted.pluginProps.update({"unloadReminderMinutes": "10", "unloadReminderMax": "3",
                               "notifyUnloadReminder": True, "friendlyName": "washing machine"})
    return fitted


def minutes_after_finish(plugin, dev, meter, clock, minutes):
    """Tick at 0 W until `minutes` have passed since the cycle ended."""
    target = dev.states["cycleFinishedAt"] + minutes * 60
    while clock.now < target:
        tick(plugin, dev, meter, clock, 0)


def test_reminders_repeat_until_the_limit_and_then_stop(plugin, reminded, meter, clock, pushover, indigo_mod, trigger_for):
    trigger_for("unloadReminder", reminded.id)
    run_to_door_wait(plugin, reminded, meter, clock)
    minutes_after_finish(plugin, reminded, meter, clock, 11)
    assert reminded.states["unloadReminderCount"] == 0           # first is door delay 2 + 10 = 12
    minutes_after_finish(plugin, reminded, meter, clock, 13)
    assert reminded.states["unloadReminderCount"] == 1
    minutes_after_finish(plugin, reminded, meter, clock, 23)
    assert reminded.states["unloadReminderCount"] == 2
    minutes_after_finish(plugin, reminded, meter, clock, 33)
    assert reminded.states["unloadReminderCount"] == 3
    minutes_after_finish(plugin, reminded, meter, clock, 80)
    assert reminded.states["unloadReminderCount"] == 3           # never a fourth
    sent = [p["msgTitle"] for _a, p in pushover.sent if p["msgTitle"].startswith("Empty")]
    assert sent == ["Empty the washing machine"] * 3
    assert events(indigo_mod).count("unloadReminder") == 3


def test_the_reminder_words_are_plain_and_ascii(plugin, plugin_mod, reminded, meter, clock):
    run_to_door_wait(plugin, reminded, meter, clock)
    _t, body = plugin_mod._build_message(reminded, "unloadReminder")
    assert body.startswith("The washing machine finished at ") and body.endswith("has not been emptied yet.")
    assert body.isascii() and "|" not in body and "=" not in body


def test_emptying_it_stops_the_reminders(plugin, reminded, meter, clock, door, pushover):
    run_to_door_wait(plugin, reminded, meter, clock)
    tick(plugin, reminded, meter, clock, 0)
    door.states["onOffState"] = True
    tick(plugin, reminded, meter, clock, 0)
    minutes_after_finish(plugin, reminded, meter, clock, 60)
    assert reminded.states["unloadReminderCount"] == 0
    assert not [p for _a, p in pushover.sent if p["msgTitle"].startswith("Empty")]


def test_the_appliance_waits_for_the_last_reminder_before_going_idle(plugin, reminded, meter, clock):
    run_to_door_wait(plugin, reminded, meter, clock)
    minutes_after_finish(plugin, reminded, meter, clock, 31)     # past the 30 min socket reminder
    assert reminded.states["socketNotified"] is True
    assert reminded.states["cycleState"] == "doorWait"           # more reminders to come
    minutes_after_finish(plugin, reminded, meter, clock, 33)
    tick(plugin, reminded, meter, clock, 0)
    assert reminded.states["cycleState"] == "idle"


def test_emptying_early_still_gives_the_socket_reminder_then_idle(plugin, reminded, meter, clock, door, pushover):
    run_to_door_wait(plugin, reminded, meter, clock)
    tick(plugin, reminded, meter, clock, 0)
    door.states["onOffState"] = True
    tick(plugin, reminded, meter, clock, 0)
    minutes_after_finish(plugin, reminded, meter, clock, 31)
    assert any(p["msgTitle"].startswith("Switch off") for _a, p in pushover.sent)
    assert reminded.states["cycleState"] == "idle"


def test_a_new_cycle_cancels_pending_reminders(plugin, reminded, meter, clock):
    run_to_door_wait(plugin, reminded, meter, clock)
    for _ in range(3):
        tick(plugin, reminded, meter, clock, 800)
    assert reminded.states["cycleState"] == "running"
    assert reminded.states["unloadReminderCount"] == 0


def test_no_reminders_without_an_interval(plugin, fitted, meter, clock, pushover):
    run_to_door_wait(plugin, fitted, meter, clock)
    minutes_after_finish(plugin, fitted, meter, clock, 90)
    assert fitted.states["unloadReminderCount"] == 0
    assert fitted.states["cycleState"] == "idle"


# ------------------------------------------------------------ validation

def valid_values(**over):
    v = {"sourceDeviceId": "200", "sourceStateKey": "powerWatts", "sourceEnergyStateKey": "energyKwhToday",
         "runThresholdWatts": "5", "idleThresholdWatts": "2", "debounceMinutes": "3",
         "doorDelayMinutes": "2", "socketReminderMinutes": "30"}
    v.update(over)
    return v


def test_validation_accepts_the_old_settings_unchanged(plugin, appliance, meter):
    ok, *_ = plugin.validateDeviceConfigUi(valid_values(), "applianceMonitor", 100)
    assert ok


def test_validation_accepts_a_good_sensor(plugin, appliance, meter, door):
    ok, *_ = plugin.validateDeviceConfigUi(
        valid_values(doorSensorDeviceId="300", doorSensorStateKey="onOffState",
                     unloadReminderMinutes="15", unloadReminderMax="2"), "applianceMonitor", 100)
    assert ok


@pytest.mark.parametrize("over, field", [
    ({"doorSensorDeviceId": "999"}, "doorSensorDeviceId"),
    ({"doorSensorDeviceId": "100"}, "doorSensorDeviceId"),
    ({"doorSensorDeviceId": "300", "doorSensorStateKey": "nope"}, "doorSensorStateKey"),
    # 1.16.0: reminders no longer need a door sensor (Mark as Emptied stops
    # them), so unloadReminderMinutes 10 alone is accepted now; see
    # test_rival_features.py.
    ({"unloadReminderMinutes": "-5"}, "unloadReminderMinutes"),
    ({"doorSensorDeviceId": "300", "unloadReminderMinutes": "10", "unloadReminderMax": "0"}, "unloadReminderMax"),
])
def test_validation_refuses(plugin, appliance, meter, door, over, field):
    ok, _v, errors = plugin.validateDeviceConfigUi(valid_values(**over), "applianceMonitor", 100)
    assert not ok and field in errors


def test_a_door_first_seen_open_is_not_taken_as_emptied(plugin, fitted, meter, clock, door, indigo_mod):
    """After a restart the plugin has not seen the door shut, so it cannot say it was opened."""
    run_to_door_wait(plugin, fitted, meter, clock)
    plugin.door_rt.clear()                                        # as after a restart
    door.states["onOffState"] = True
    tick(plugin, fitted, meter, clock, 0)
    assert fitted.states["loadEmptied"] is False
    assert "loadEmptied" not in events(indigo_mod)
