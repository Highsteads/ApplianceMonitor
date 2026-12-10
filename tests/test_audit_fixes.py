#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_audit_fixes.py
# Description: Fixes from the audit of 1.14.0: the door sensor menu, damaged
#              programme entries, learning faults never stopping detection,
#              lastCycleProgramme with learning off, the reminder cap, the
#              five-minute save throttle and removing a deleted appliance.
# Author:      CliveS & Claude Sonnet 5.5
# Date:        10-12-2026
# Version:     1.0

import json
import logging
import os
import re
import sys

import pytest

from conftest import FakeDevice, SERVER_PLUGIN
from test_door_sensor import (clock, door, fitted, tick, run_to_door_wait,  # noqa: F401
                              minutes_after_finish, events, reminded)
from test_programme_learning import (learner, run_minutes, stop_power,  # noqa: F401
                                     full_cycle, store_of)
from washer_traces import CYCLE_A

if SERVER_PLUGIN not in sys.path:
    sys.path.insert(0, SERVER_PLUGIN)
import programmes as prog_mod   # noqa: E402

PLUGIN_ID = "com.clives.indigoplugin.appliancemonitor"


def prog_file(indigo_mod):
    return os.path.join(indigo_mod.server.install_folder, "Preferences", "Plugins",
                        PLUGIN_ID, "programmes.json")


def good_prog(pid=1, **over):
    p = {"id": pid, "name": f"Programme {pid}", "count": 2, "minutes": 60.0,
         "kwh": 1.0, "kwh_n": 2, "profile": [100.0] * 60}
    p.update(over)
    return p


# ------------------------------------------------------- 1. the door menu

def test_the_door_menu_is_one_dynamic_list_with_none_first(plugin, appliance, meter, door):
    xml = open(os.path.join(SERVER_PLUGIN, "Devices.xml"), encoding="utf-8").read()
    field = re.search(r'<Field id="doorSensorDeviceId".*?</Field>', xml, re.S).group(0)
    assert field.count("<List") == 1
    assert 'class="self"' in field and 'method="doorSensorMenuList"' in field
    items = plugin.doorSensorMenuList(targetId=100)
    assert items[0] == ("0", "- none -")
    ids = [i for i, _n in items]
    assert "300" in ids and "200" in ids
    assert "100" not in ids                      # never itself


def test_none_and_blank_both_mean_no_sensor(plugin_mod, appliance):
    for value in ("0", "", None, 0):
        appliance.pluginProps["doorSensorDeviceId"] = value
        assert plugin_mod._door_config(appliance) is None


# ------------------------------------------- 3. damaged programme entries

@pytest.mark.parametrize("bad", [
    {"id": 2, "name": "x", "profile": [1.0]},                     # no count or minutes
    good_prog(2, count="many"),
    good_prog(2, minutes=None),
    good_prog(2, minutes=float("inf")),
    good_prog(2, minutes=0),
    good_prog(2, profile=[]),
    good_prog(2, profile=["a"]),
    good_prog(2, name=""),
    "not a dict",
])
def test_clean_store_drops_a_bad_entry_and_keeps_the_good(bad):
    store, dropped = prog_mod.clean_store(
        {"next_id": 1, "programmes": [good_prog(1), bad]})
    assert dropped == 1
    assert [p["id"] for p in store["programmes"]] == [1]
    assert store["next_id"] >= 2


def test_a_damaged_entry_in_the_file_warns_once_and_detection_still_works(
        plugin, plugin_mod, indigo_mod, appliance, meter, clock, caplog):
    path = prog_file(indigo_mod)
    os.makedirs(os.path.dirname(path))
    bad = {"id": 2, "name": "Programme 2"}                        # no count, minutes, profile
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"version": 1, "devices": {"100": {
            "store": {"version": 1, "next_id": 3, "programmes": [good_prog(1), bad]},
            "inflight": None}}}, fh)
    appliance.pluginProps["learnProgrammes"] = True
    with caplog.at_level(logging.WARNING):
        plugin.deviceStartComm(appliance)
        for _ in range(8):
            tick(plugin, appliance, meter, clock, 800)
    assert caplog.text.count("damaged programme") == 1
    assert [p["id"] for p in store_of(plugin, appliance)["programmes"]] == [1]
    assert appliance.states["cycleState"] == "running"


# --------------------------- 3. a learning fault never stops detection

@pytest.mark.parametrize("broken, label", [
    ("add_sample", "failed (trace start)"),
    ("match_running", "failed (trace)"),
    ("learn", "could not learn from this cycle"),
])
def test_a_learning_fault_is_logged_once_and_the_cycle_still_runs_and_ends(
        plugin, plugin_mod, learner, meter, clock, caplog, monkeypatch, broken, label):
    def boom(*a, **k):
        raise KeyError("minutes")
    monkeypatch.setattr(plugin_mod.programmes, broken, boom)
    with caplog.at_level(logging.ERROR):
        run_minutes(plugin, learner, meter, clock, CYCLE_A[:20])
        assert learner.states["cycleState"] == "running"
        run_minutes(plugin, learner, meter, clock, CYCLE_A[20:])
        stop_power(plugin, learner, meter, clock, 12)
    assert learner.states["cycleState"] in ("doorWait", "idle")
    assert learner.states["lastCycleMinutes"] > 0
    assert caplog.text.count(label) == 1


# ----------------------------------- 4. lastCycleProgramme, learning off

def test_with_learning_off_no_programme_is_named(plugin, plugin_mod, appliance, meter, clock):
    appliance.states["lastCycleProgramme"] = "Cottons 40"       # left from when it was on
    plugin.deviceStartComm(appliance)
    for _ in range(6):
        tick(plugin, appliance, meter, clock, 800)
    for _ in range(14):
        tick(plugin, appliance, meter, clock, 0)
    assert appliance.states["lastCycleProgramme"] == ""
    appliance.states["lastCycleProgramme"] = "Cottons 40"
    _t, body = plugin_mod._build_message(appliance, "doorReady")
    assert "Cottons" not in body


# ----------------------------------------------- 5. the reminder cap

@pytest.mark.parametrize("limit, want", [("1", 1), ("2", 2), ("", 3)])
def test_the_reminder_cap_is_honoured(plugin, reminded, meter, clock, indigo_mod,
                                      trigger_for, limit, want):
    reminded.pluginProps["unloadReminderMax"] = limit
    trigger_for("unloadReminder", reminded.id)
    run_to_door_wait(plugin, reminded, meter, clock)
    minutes_after_finish(plugin, reminded, meter, clock, 200)
    assert reminded.states["unloadReminderCount"] == want
    assert events(indigo_mod).count("unloadReminder") == want


def test_the_appliance_leaves_the_wait_once_the_cap_is_spent(plugin, reminded, meter, clock):
    reminded.pluginProps["unloadReminderMax"] = "1"
    run_to_door_wait(plugin, reminded, meter, clock)
    minutes_after_finish(plugin, reminded, meter, clock, 200)
    assert reminded.states["cycleState"] == "idle"


# ---------------------------------------- 5. the five-minute save throttle

def test_the_trace_is_saved_at_most_every_five_minutes(plugin, learner, meter, clock, monkeypatch):
    saves = []
    monkeypatch.setattr(plugin, "_save_programmes", lambda: saves.append(clock.now))
    for _ in range(3 * 4):                       # four minutes of ticks (20 s each)
        tick(plugin, learner, meter, clock, 800)
    assert saves == []
    for _ in range(3 * 2):                       # past five minutes
        tick(plugin, learner, meter, clock, 800)
    assert len(saves) == 1
    for _ in range(3 * 4):                       # four more minutes
        tick(plugin, learner, meter, clock, 800)
    assert len(saves) == 1
    for _ in range(3 * 2):
        tick(plugin, learner, meter, clock, 800)
    assert len(saves) == 2
    assert saves[1] - saves[0] >= 300


# ------------------------------------------- 6. a deleted appliance

def test_deleting_an_appliance_removes_its_programmes_from_the_file(
        plugin, plugin_mod, indigo_mod, learner, meter, clock):
    full_cycle(plugin, learner, meter, clock, CYCLE_A)
    path = prog_file(indigo_mod)
    assert "100" in json.load(open(path, encoding="utf-8"))["devices"]
    plugin.deviceDeleted(learner)
    assert "100" not in json.load(open(path, encoding="utf-8"))["devices"]
    assert learner.id not in plugin.prog_data


def test_deleting_one_appliance_keeps_the_others(plugin, indigo_mod, learner, meter, clock):
    full_cycle(plugin, learner, meter, clock, CYCLE_A)
    plugin.prog_data[101] = {"store": prog_mod.new_store(), "inflight": None}
    plugin._save_programmes()
    plugin.deviceDeleted(learner)
    assert list(json.load(open(prog_file(indigo_mod), encoding="utf-8"))["devices"]) == ["101"]
