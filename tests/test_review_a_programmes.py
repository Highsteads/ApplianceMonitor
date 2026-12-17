#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_review_a_programmes.py
# Description: Regression tests for the programme-learning findings of the
#              17-Dec-2026 deep review (batch A). Each test names the finding
#              it guards and fails with the fix taken out.
# Author:      CliveS & Claude Opus 5.5
# Date:        17-12-2026
# Version:     1.0

import json
import logging
import os
import types

import pytest

from test_programme_learning import (CYCLE_A, CYCLE_B, QUICK, full_cycle, prog_mod, run_minutes,
                                     stop_power, store_of)
from test_programme_learning import clock, learner  # noqa: F401  (fixtures)


# ------------------------------------------------------------------
# A3 and A29: a cycle too short to compare is not learned
# ------------------------------------------------------------------

def test_short_cycles_never_become_programmes():
    store = prog_mod.new_store()
    for _ in range(12):
        prog, created, _b = prog_mod.learn(store, [400.0, 300.0], 2)
        assert prog is None and not created
    assert store["programmes"] == []
    # a real cycle can still be learned afterwards
    prog, created, _b = prog_mod.learn(store, CYCLE_A, len(CYCLE_A))
    assert created


def test_the_plugin_says_a_short_cycle_was_too_short(plugin, learner, meter, clock, caplog):
    with caplog.at_level(logging.INFO):
        for _ in range(3):
            full_cycle(plugin, learner, meter, clock, [400.0, 400.0])
    assert store_of(plugin, learner)["programmes"] == []
    assert "too short to learn from" in caplog.text
    assert "too many gaps" not in caplog.text
    assert "programmes are already learned" not in caplog.text


# ------------------------------------------------------------------
# A4: a programme seen once is a rival
# ------------------------------------------------------------------

def test_a_second_run_of_a_new_programme_is_not_named_as_another():
    store = prog_mod.new_store()
    long_wash = [60, 25] + [1850] * 12 + [300] * 20
    quick = [60, 25] + [1850] * 12 + [300] * 8
    for _ in range(3):
        prog_mod.learn(store, long_wash, len(long_wash))
    prog_mod.learn(store, quick, len(quick))       # quick seen once
    bins = {}
    for i, w in enumerate(quick):
        for k in range(3):
            prog_mod.add_sample(bins, i * 60 + k * 20, w)
    assert prog_mod.match_running(bins, len(quick) * 60 - 60, store) is None


# ------------------------------------------------------------------
# A14, A26, A27: a steady finish time, as a clock time, and two events
# ------------------------------------------------------------------

def test_expected_finish_is_steady_readable_and_the_events_fire_once(
        plugin, learner, meter, clock, indigo_mod, trigger_for):
    full_cycle(plugin, learner, meter, clock, CYCLE_A)
    full_cycle(plugin, learner, meter, clock, CYCLE_B)
    seen = trigger_for("programmeRecognised", learner.id)
    nearly = trigger_for("nearlyFinished", learner.id)
    finishes = set()
    for watts in CYCLE_B:
        for _ in range(3):
            meter.states["powerWatts"] = float(watts)
            clock.advance(20)
            plugin._tick_device(learner)
            if learner.states.get("programmeName"):
                finishes.add(learner.states["expectedFinishAt"])
    assert len(finishes) == 1
    finish = finishes.pop()
    assert learner.states["expectedFinishAt.ui"] == indigo_mod_say_time(plugin, finish)
    executed = indigo_mod.trigger.executed
    assert executed.count(seen) == 1 and executed.count(nearly) == 1


def indigo_mod_say_time(plugin, epoch):
    import plugin as plugin_module
    return plugin_module._say_time(epoch)


# ------------------------------------------------------------------
# A15: a restart early in a cycle keeps its trace
# ------------------------------------------------------------------

def test_a_restart_in_the_first_five_minutes_keeps_the_trace(
        plugin, plugin_mod, learner, meter, clock):
    run_minutes(plugin, learner, meter, clock, CYCLE_A[:3])      # under five minutes
    plugin.deviceStopComm(learner)
    plugin.shutdown()
    again = plugin_mod.Plugin("com.clives.indigoplugin.appliancemonitor",
                              "Appliance Monitor", "1.15.0", {})
    again.deviceStartComm(learner)
    assert learner.id in again.trace
    run_minutes(again, learner, meter, clock, CYCLE_A[3:])
    stop_power(again, learner, meter, clock, 12)
    assert len(store_of(again, learner)["programmes"]) == 1


# ------------------------------------------------------------------
# A16: an unreadable reading
# ------------------------------------------------------------------

def test_a_reading_that_is_not_a_number_is_skipped():
    bins = {}
    prog_mod.add_sample(bins, 0, 100.0)
    prog_mod.add_sample(bins, 10, float("nan"))
    prog_mod.add_sample(bins, 20, float("inf"))
    prog_mod.add_sample(bins, 30, "junk")
    prog_mod.add_sample(bins, 40, -50.0)
    assert bins == {"0": [100.0, 2]}


def test_the_file_never_holds_nan(tmp_path):
    path = str(tmp_path / "x" / "programmes.json")
    with pytest.raises(ValueError):
        prog_mod.save_file(path, {"1": {"store": {"bad": float("nan")}}})


# ------------------------------------------------------------------
# A17: one lock for the programme store
# ------------------------------------------------------------------

class _Watched(dict):
    """A dict that notes whether the programme lock was held at each change."""
    def __init__(self, data, lock, log):
        super().__init__(data)
        self._lock, self._log = lock, log

    def __setitem__(self, key, value):
        self._log.append((key, self._lock._is_owned()))
        super().__setitem__(key, value)


def test_every_change_to_the_store_holds_the_programme_lock(plugin, learner, meter, clock):
    full_cycle(plugin, learner, meter, clock, CYCLE_A)
    log = []
    entry = plugin.prog_data[learner.id]
    store = _Watched(entry["store"], plugin.prog_lock, log)
    store["programmes"] = [_Watched(p, plugin.prog_lock, log) for p in store["programmes"]]
    entry["store"] = store
    log.clear()
    plugin.actionNameProgramme(types.SimpleNamespace(
        deviceId=learner.id, props={"programme": "1", "newName": "Cottons"}))
    full_cycle(plugin, learner, meter, clock, CYCLE_B)            # joins it: learn() changes it
    plugin.actionForgetProgramme(types.SimpleNamespace(
        deviceId=learner.id, props={"programme": "all"}))
    keys = {k for k, _held in log}
    assert {"name", "count", "programmes"} <= keys
    assert all(held for _k, held in log), log


def test_a_malformed_in_flight_trace_in_the_file_is_not_picked_up(plugin, plugin_mod, learner,
                                                                    meter, clock):
    run_minutes(plugin, learner, meter, clock, CYCLE_A[:3])
    started = learner.states["cycleStartedAt"]
    path = plugin._programme_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        json.dump({"version": 1, "devices": {str(learner.id): {
            "store": prog_mod.new_store(),
            "inflight": {"started": started, "bins": {"0": "x"}}}}}, fh)
    again = plugin_mod.Plugin("com.clives.indigoplugin.appliancemonitor",
                              "Appliance Monitor", "1.15.0", {})
    again.deviceStartComm(learner)
    assert learner.id not in again.trace


# ------------------------------------------------------------------
# A18: a damaged store is kept, a damaged in-flight trace is dropped
# ------------------------------------------------------------------

def test_a_partly_damaged_file_is_kept_before_it_is_written_over(plugin, learner, meter,
                                                                 clock):
    path = plugin._programme_path()
    good = prog_mod.new_store()
    prog_mod.learn(good, CYCLE_A, len(CYCLE_A))
    good["programmes"].append({"id": 9, "name": "Broken"})
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        json.dump({"version": 1, "devices": {str(learner.id): {"store": good,
                                                                "inflight": None}}}, fh)
    original = open(path).read()
    plugin.prog_file_read = False
    plugin.prog_data = {}
    full_cycle(plugin, learner, meter, clock, CYCLE_B)
    assert open(path + ".bad").read() == original


def test_a_malformed_in_flight_trace_is_dropped():
    assert prog_mod.clean_inflight({"started": 5, "bins": {"0": [1.0, 1]}}) == {
        "started": 5, "bins": {"0": [1.0, 1]}}
    assert prog_mod.clean_inflight({"started": 5, "bins": {"0": "x"}}) is None
    assert prog_mod.clean_inflight({"started": "5", "bins": {}}) is None
    assert prog_mod.clean_inflight({"started": 5, "bins": {"a": [1.0, 1]}}) is None
    assert prog_mod.clean_inflight(None) is None


# ------------------------------------------------------------------
# A19: names
# ------------------------------------------------------------------

def test_names_like_a_default_or_not_plain_text_are_refused(plugin, learner, meter, clock):
    full_cycle(plugin, learner, meter, clock, CYCLE_A)
    for bad in ("Programme 7", "Café wash"):
        ok, _v, errs = plugin.validateActionConfigUi({"programme": "1", "newName": bad},
                                                     "nameProgramme", learner.id)
        assert not ok and "newName" in errs, bad
        plugin.actionNameProgramme(types.SimpleNamespace(
            deviceId=learner.id, props={"programme": "1", "newName": bad}))
        assert store_of(plugin, learner)["programmes"][0]["name"] == "Programme 1"


# ------------------------------------------------------------------
# A20: a full store of one-offs makes room
# ------------------------------------------------------------------

def test_the_oldest_unnamed_one_off_makes_way():
    store = prog_mod.new_store()
    for n in range(prog_mod.MAX_PROGRAMMES):
        length = round(30 * 1.4 ** n)
        prog_mod.learn(store, [500] * length, length, now=1000 + n)
    store["programmes"][0]["name"] = "Kept"           # named: never dropped
    prog, created, _b = prog_mod.learn(store, [5000] * 30, 30, now=5000)
    assert created and prog["last"] == 5000
    ids = [p["id"] for p in store["programmes"]]
    assert 1 in ids and 2 not in ids and len(ids) == prog_mod.MAX_PROGRAMMES


def test_an_old_file_without_last_seen_loads():
    old = {"id": 1, "name": "Programme 1", "count": 1, "minutes": 30.0,
           "kwh": 0.0, "kwh_n": 0, "profile": [500.0] * 30}
    clean = prog_mod.clean_programme(old)
    assert clean is not None and clean["last"] == 0.0


# ------------------------------------------------------------------
# A21: the profile follows the programme's length
# ------------------------------------------------------------------

def test_the_profile_is_trimmed_to_the_usual_length():
    store = prog_mod.new_store()
    prog_mod.learn(store, [1000.0] * 60, 60)
    prog_mod.learn(store, [1000.0] * 48, 48)
    p = store["programmes"][0]
    assert p["count"] == 2 and len(p["profile"]) == round(p["minutes"]) == 54


# ------------------------------------------------------------------
# A28: usual energy in the summary
# ------------------------------------------------------------------

def test_the_summary_says_the_usual_energy():
    store = prog_mod.new_store()
    prog_mod.learn(store, CYCLE_A, len(CYCLE_A), kwh=0.94)
    assert "about 0.9 kWh" in prog_mod.summary(store)
    store["programmes"][0]["kwh_n"] = 0
    assert "kWh" not in prog_mod.summary(store)


def test_quick_wash_is_still_learned():
    store = prog_mod.new_store()
    prog, created, _b = prog_mod.learn(store, QUICK, len(QUICK))
    assert created
