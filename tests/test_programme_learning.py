#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_programme_learning.py
# Description: Programme learning with time remaining (1.14.0). The traces are
#              the washing machine's own, from SQL Logger history (see
#              washer_traces.py); QUICK is invented and says so there.
# Author:      CliveS & Claude Sonnet 5.5
# Date:        10-12-2026
# Version:     1.0

import json
import os
import types

import pytest

import sys

from conftest import SERVER_PLUGIN

if SERVER_PLUGIN not in sys.path:
    sys.path.insert(0, SERVER_PLUGIN)
import programmes as prog_mod   # noqa: E402
from washer_traces import CYCLE_A, CYCLE_B, QUICK

T0 = 1784600000


# ------------------------------------------------------------------ drivers

@pytest.fixture
def clock(plugin_mod, monkeypatch):
    class Clock:
        now = T0

        def advance(self, seconds):
            self.now += seconds
    c = Clock()
    monkeypatch.setattr(plugin_mod.time, "time", lambda: c.now)
    return c


def tick(plugin, dev, meter, clock, watts):
    meter.states["powerWatts"] = float(watts)
    clock.advance(20)
    plugin._tick_device(dev)


def run_minutes(plugin, dev, meter, clock, values):
    for watts in values:
        for _ in range(3):
            tick(plugin, dev, meter, clock, watts)


def stop_power(plugin, dev, meter, clock, ticks):
    for _ in range(ticks):
        tick(plugin, dev, meter, clock, 0.0)


def full_cycle(plugin, dev, meter, clock, profile):
    """Run a profile, then let the cycle end and the appliance return to idle."""
    run_minutes(plugin, dev, meter, clock, profile)
    stop_power(plugin, dev, meter, clock, 9 + 3)        # debounce, then door ready
    stop_power(plugin, dev, meter, clock, 100)          # past the socket reminder
    assert dev.states["cycleState"] == "idle"


@pytest.fixture
def learner(plugin, appliance, meter):
    appliance.pluginProps["learnProgrammes"] = True
    plugin.deviceStartComm(appliance)
    return appliance


def store_of(plugin, dev):
    return plugin.prog_data[dev.id]["store"]


# ------------------------------------------------------- the pure module

def test_two_real_runs_of_one_programme_look_alike():
    store = prog_mod.new_store()
    prog_mod.learn(store, CYCLE_A, 63, 0.9)
    assert prog_mod.score_finished(CYCLE_B, store["programmes"][0]) <= prog_mod.MATCH_MAX


def test_a_different_programme_does_not_look_alike():
    store = prog_mod.new_store()
    prog_mod.learn(store, CYCLE_A, 63, 0.9)
    assert prog_mod.score_finished(QUICK, store["programmes"][0]) > prog_mod.MATCH_MAX


def test_a_short_programme_with_the_same_opening_is_kept_apart_by_its_length():
    store = prog_mod.new_store()
    prog_mod.learn(store, CYCLE_A, 63, 0.9)
    prog_mod.learn(store, QUICK, len(QUICK), 0.3)
    assert len(store["programmes"]) == 2


def test_same_programme_joins_and_averages():
    store = prog_mod.new_store()
    prog_mod.learn(store, CYCLE_A, 63, 0.9)
    prog, created, before = prog_mod.learn(store, CYCLE_B, 63, 1.1)
    assert (created, before, prog["count"]) == (False, 1, 2)
    assert prog["kwh"] == pytest.approx(1.0)
    assert len(store["programmes"]) == 1


def test_a_cycle_that_runs_far_longer_is_a_new_programme():
    store = prog_mod.new_store()
    prog_mod.learn(store, CYCLE_A, 63, 0.9)
    _p, created, _b = prog_mod.learn(store, CYCLE_A * 2, 126, 1.8)
    assert created is True


def _bins(profile, upto):
    bins = {}
    for i, watts in enumerate(profile[:upto]):
        prog_mod.add_sample(bins, i * 60 + 10, watts)
    return bins


def test_running_match_needs_a_programme_seen_twice():
    store = prog_mod.new_store()
    prog_mod.learn(store, CYCLE_A, 63)
    assert prog_mod.match_running(_bins(CYCLE_B, 20), 20 * 60 + 5, store) is None
    prog_mod.learn(store, CYCLE_A, 63)
    assert prog_mod.match_running(_bins(CYCLE_B, 20), 20 * 60 + 5, store) is not None


def test_running_match_says_nothing_in_the_first_ten_minutes():
    store = prog_mod.new_store()
    prog_mod.learn(store, CYCLE_A, 63)
    prog_mod.learn(store, CYCLE_A, 63)
    assert prog_mod.match_running(_bins(CYCLE_B, 9), 9 * 60 + 5, store) is None


def test_time_remaining_is_the_programmes_length_less_the_time_so_far():
    store = prog_mod.new_store()
    prog_mod.learn(store, CYCLE_A, 63)
    prog_mod.learn(store, CYCLE_A, 63)
    found = prog_mod.match_running(_bins(CYCLE_B, 20), 20 * 60 + 5, store)
    assert found["remaining_minutes"] == 43
    assert found["progress"] == 31


def test_two_programmes_that_both_fit_give_no_answer():
    store = prog_mod.new_store()
    for _ in range(2):
        prog_mod.learn(store, CYCLE_A, 63)
    twin = json.loads(json.dumps(store["programmes"][0]))
    twin["id"], twin["name"] = 2, "Programme 2"
    store["programmes"].append(twin)
    assert prog_mod.match_running(_bins(CYCLE_B, 20), 20 * 60 + 5, store) is None


def test_a_cycle_past_a_programmes_length_is_not_that_programme():
    store = prog_mod.new_store()
    prog_mod.learn(store, QUICK, len(QUICK))
    prog_mod.learn(store, QUICK, len(QUICK))
    assert prog_mod.match_running(_bins(CYCLE_A, 60), 60 * 60 + 5, store) is None


def test_a_trace_with_a_long_gap_is_not_learned_from():
    bins = {}
    for i in range(0, 20):
        prog_mod.add_sample(bins, i * 60, 100)
    assert prog_mod.finished_profile(bins, 63) is None


def test_a_short_gap_is_filled():
    bins = _bins(CYCLE_A, 63)
    del bins["30"], bins["31"]
    profile = prog_mod.finished_profile(bins, 63)
    assert len(profile) == 63 and profile[30] == profile[29]


def test_the_tail_after_the_cycle_ended_is_dropped():
    bins = _bins(CYCLE_A + [0] * 5, 68)
    assert len(prog_mod.finished_profile(bins, 63)) == 63


def test_programme_cap():
    # A full store of named programmes takes no more (a full store of one-offs
    # makes room instead: see test_review_batch_a).
    store = prog_mod.new_store()
    for n in range(prog_mod.MAX_PROGRAMMES):
        length = round(30 * 1.4 ** n)          # each longer than the last by more than the tolerance
        prog_mod.learn(store, [500] * length, length)
    for p in store["programmes"]:
        p["name"] = f"Named {p['id']}"
    assert len(store["programmes"]) == prog_mod.MAX_PROGRAMMES
    prog, created, _b = prog_mod.learn(store, [5000] * 30, 30)
    assert prog is None and created is False


def test_a_damaged_file_is_set_aside_not_fatal(tmp_path):
    path = tmp_path / "p" / "programmes.json"
    path.parent.mkdir()
    path.write_text("{not json")
    data, problem = prog_mod.load_file(str(path))
    assert data == {} and "starting with none" in problem
    assert (tmp_path / "p" / "programmes.json.bad").exists()


def test_save_then_load_round_trips(tmp_path):
    path = str(tmp_path / "x" / "programmes.json")
    store = prog_mod.new_store()
    prog_mod.learn(store, CYCLE_A, 63, 0.9)
    prog_mod.save_file(path, {"7": {"store": store, "inflight": None}})
    data, problem = prog_mod.load_file(path)
    assert problem is None and data["7"]["store"]["programmes"][0]["minutes"] == 63.0
    assert not os.path.exists(path + ".tmp")


# ------------------------------------------------------- in the plugin

def test_with_learning_off_nothing_is_learned_or_written(
        plugin, appliance, meter, clock, indigo_mod, plugin_mod):
    plugin.deviceStartComm(appliance)
    full_cycle(plugin, appliance, meter, clock, CYCLE_A)
    assert not os.path.exists(plugin._programme_path())
    assert plugin.prog_data == {}
    assert appliance.states.get("programmeName") == ""
    assert appliance.states.get("minutesRemaining") == -1
    assert "lastCycleProgramme" not in appliance.states
    _t, body = plugin_mod._build_message(appliance, "doorReady")
    assert "programme" not in body


def test_the_first_cycle_starts_a_programme_but_does_not_name_it(
        plugin, learner, meter, clock, plugin_mod):
    full_cycle(plugin, learner, meter, clock, CYCLE_A)
    store = store_of(plugin, learner)
    assert len(store["programmes"]) == 1 and store["programmes"][0]["count"] == 1
    assert learner.states["lastCycleProgramme"] == ""
    assert learner.states["learnedProgrammes"] == 1
    assert "Programme 1 (1 cycle" in learner.states["programmeSummary"]
    _t, body = plugin_mod._build_message(learner, "doorReady")
    assert "programme" not in body


def test_the_second_cycle_joins_it_and_the_message_names_it(
        plugin, learner, meter, clock, plugin_mod):
    full_cycle(plugin, learner, meter, clock, CYCLE_A)
    full_cycle(plugin, learner, meter, clock, CYCLE_B)
    store = store_of(plugin, learner)
    assert len(store["programmes"]) == 1 and store["programmes"][0]["count"] == 2
    assert learner.states["lastCycleProgramme"] == "Programme 1"
    _t, body = plugin_mod._build_message(learner, "doorReady")
    assert body.startswith("The test has finished programme 1 after ")


def test_a_named_programme_reads_as_its_name(plugin, learner, meter, clock, plugin_mod):
    learner.states["lastCycleProgramme"] = "Cottons 40"
    learner.states["lastCycleMinutes"] = 63
    _t, body = plugin_mod._build_message(learner, "doorReady")
    assert body.startswith("The test has finished its Cottons 40 programme after 63 minutes")


def test_the_third_cycle_is_recognised_with_time_remaining(
        plugin, learner, meter, clock):
    full_cycle(plugin, learner, meter, clock, CYCLE_A)
    full_cycle(plugin, learner, meter, clock, CYCLE_B)
    assert learner.states["minutesRemaining"] == -1          # idle: nothing to say
    run_minutes(plugin, learner, meter, clock, CYCLE_B[:20])
    assert learner.states["programmeName"] == "Programme 1"
    assert 38 <= learner.states["minutesRemaining"] <= 46
    assert learner.states["minutesRemaining.ui"].startswith("about ")
    prog = store_of(plugin, learner)["programmes"][0]
    assert learner.states["expectedFinishAt"] == (learner.states["cycleStartedAt"]
                                                  + round(prog["minutes"] * 60))
    assert 25 <= learner.states["progressPercent"] <= 35
    assert 0 < learner.states["programmeConfidence"] <= 100
    # and it is forgotten when the cycle ends
    stop_power(plugin, learner, meter, clock, 12)
    assert learner.states["programmeName"] == ""
    assert learner.states["minutesRemaining"] == -1


def test_a_different_programme_is_not_mistaken_for_a_known_one(
        plugin, learner, meter, clock):
    full_cycle(plugin, learner, meter, clock, CYCLE_A)
    full_cycle(plugin, learner, meter, clock, CYCLE_B)
    run_minutes(plugin, learner, meter, clock, QUICK)
    assert learner.states["programmeName"] == ""
    assert learner.states["minutesRemaining"] == -1


def test_programmes_survive_a_restart(plugin, plugin_mod, learner, meter, clock):
    full_cycle(plugin, learner, meter, clock, CYCLE_A)
    again = plugin_mod.Plugin("com.clives.indigoplugin.appliancemonitor",
                              "Appliance Monitor", "1.14.0", {})
    again.deviceStartComm(learner)
    assert len(again.prog_data[learner.id]["store"]["programmes"]) == 1
    assert learner.states["learnedProgrammes"] == 1


def test_a_restart_mid_cycle_keeps_the_trace_and_still_learns(
        plugin, plugin_mod, learner, meter, clock):
    run_minutes(plugin, learner, meter, clock, CYCLE_A[:20])    # > 5 minutes: saved
    again = plugin_mod.Plugin("com.clives.indigoplugin.appliancemonitor",
                              "Appliance Monitor", "1.14.0", {})
    again.deviceStartComm(learner)
    assert learner.id in again.trace
    run_minutes(again, learner, meter, clock, CYCLE_A[20:])
    stop_power(again, learner, meter, clock, 12)
    assert len(store_of(again, learner)["programmes"]) == 1


def test_a_cycle_with_no_trace_is_not_learned_and_says_so(
        plugin, learner, meter, clock, caplog):
    import logging
    run_minutes(plugin, learner, meter, clock, CYCLE_A[:10])
    plugin.trace.clear()                                         # as after a restart with no file
    run_minutes(plugin, learner, meter, clock, CYCLE_A[10:])
    with caplog.at_level(logging.INFO):
        stop_power(plugin, learner, meter, clock, 12)
    assert store_of(plugin, learner)["programmes"] == []
    assert "was not kept from the start" in caplog.text


def test_a_cycle_thrown_away_as_too_short_is_not_learned(plugin, learner, meter, clock):
    learner.pluginProps["minCycleMinutes"] = "30"
    run_minutes(plugin, learner, meter, clock, QUICK[:10])
    stop_power(plugin, learner, meter, clock, 12)
    assert store_of(plugin, learner)["programmes"] == []


def test_a_reset_by_hand_learns_nothing(plugin, learner, meter, clock):
    run_minutes(plugin, learner, meter, clock, CYCLE_A[:20])
    plugin.actionResetToIdle(types.SimpleNamespace(deviceId=learner.id, props={}))
    assert store_of(plugin, learner)["programmes"] == []
    assert learner.id not in plugin.trace


def test_naming_a_programme(plugin, learner, meter, clock):
    full_cycle(plugin, learner, meter, clock, CYCLE_A)
    act = types.SimpleNamespace(deviceId=learner.id, props={"programme": "1", "newName": "Cottons 40"})
    plugin.actionNameProgramme(act)
    assert store_of(plugin, learner)["programmes"][0]["name"] == "Cottons 40"
    assert "Cottons 40" in learner.states["programmeSummary"]
    data, _p = prog_mod.load_file(plugin._programme_path())
    assert data[str(learner.id)]["store"]["programmes"][0]["name"] == "Cottons 40"


def test_a_name_already_in_use_is_refused(plugin, learner, meter, clock, caplog):
    full_cycle(plugin, learner, meter, clock, CYCLE_A)
    full_cycle(plugin, learner, meter, clock, QUICK)
    plugin.actionNameProgramme(types.SimpleNamespace(
        deviceId=learner.id, props={"programme": "1", "newName": "Quick"}))
    plugin.actionNameProgramme(types.SimpleNamespace(
        deviceId=learner.id, props={"programme": "2", "newName": "quick"}))
    names = [p["name"] for p in store_of(plugin, learner)["programmes"]]
    assert names == ["Quick", "Programme 2"]
    assert "already called" in caplog.text


def test_forgetting_one_or_all(plugin, learner, meter, clock):
    full_cycle(plugin, learner, meter, clock, CYCLE_A)
    full_cycle(plugin, learner, meter, clock, QUICK)
    plugin.actionForgetProgramme(types.SimpleNamespace(deviceId=learner.id, props={"programme": "1"}))
    assert [p["id"] for p in store_of(plugin, learner)["programmes"]] == [2]
    plugin.actionForgetProgramme(types.SimpleNamespace(deviceId=learner.id, props={"programme": "all"}))
    assert store_of(plugin, learner)["programmes"] == []
    assert learner.states["learnedProgrammes"] == 0
    assert learner.states["programmeSummary"] == "none yet"


def test_the_action_menu_lists_programmes_and_all_for_forget(plugin, learner, meter, clock):
    full_cycle(plugin, learner, meter, clock, CYCLE_A)
    names = plugin.programmeMenuList(typeId="nameProgramme", targetId=learner.id)
    assert names == [("1", "Programme 1 (1 cycles)")]
    forget = plugin.programmeMenuList(typeId="forgetProgramme", targetId=learner.id)
    assert forget[-1] == ("all", "All programmes")


def test_action_dialog_is_validated(plugin):
    ok, _v, errs = plugin.validateActionConfigUi({"programme": "", "newName": ""}, "nameProgramme", 1)
    assert not ok and set(errs) == {"programme", "newName"}
    ok, _v = plugin.validateActionConfigUi({"programme": "1", "newName": "Eco"}, "nameProgramme", 1)
    assert ok
