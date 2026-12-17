#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_merge_1_16_0.py
# Description: Tests that only work once deep review batches A and B are
#              merged (1.16.0): batch B's Send by Pushover switch and online
#              words, on batch A's fridge and freezer monitor.
# Author:      CliveS & Claude Opus 5.5
# Date:        17-12-2026
# Version:     1.0

from test_cooling import run_for, sent
from test_cooling import clock, fridge  # noqa: F401  (fixtures)


def test_a_fridge_with_pushover_switched_off_sends_no_pushover(plugin, clock, fridge,
                                                              indigo_mod):
    plug = indigo_mod.devices[300]
    fridge.pluginProps["pushoverEnabled"] = False
    run_for(plugin, clock, fridge, plug, 3 * 3600 + 120, 0.4)
    assert fridge.states["health"] == "notRunning"     # the alarm was raised
    assert sent(indigo_mod) == []                      # but not by Pushover


def test_a_fridge_with_pushover_left_on_still_sends(plugin, clock, fridge, indigo_mod):
    plug = indigo_mod.devices[300]
    fridge.pluginProps["pushoverEnabled"] = "true"     # as a saved dialog stores it
    run_for(plugin, clock, fridge, plug, 3 * 3600 + 120, 0.4)
    assert len(sent(indigo_mod)) == 1


def test_a_fridge_meter_that_says_online_in_words_is_online(plugin, clock, fridge,
                                                           indigo_mod):
    plug = indigo_mod.devices[300]
    fridge.pluginProps["sourceOnlineStateKey"] = "status"
    plug.states["status"] = "online"
    run_for(plugin, clock, fridge, plug, 40, 0.4)
    assert fridge.states["health"] != "meterFault"
    plug.states["status"] = "unavailable"
    run_for(plugin, clock, fridge, plug, 40, 0.4)
    assert fridge.states["health"] == "meterFault" and fridge.errorState == "meter offline"


def test_a_fridge_meter_word_that_says_neither_is_online_and_said_once(plugin, clock,
                                                                      fridge, indigo_mod):
    plug = indigo_mod.devices[300]
    fridge.pluginProps["sourceOnlineStateKey"] = "status"
    plug.states["status"] = "sleeping"
    run_for(plugin, clock, fridge, plug, 120, 0.4)
    assert fridge.states["health"] != "meterFault"
    assert (fridge.id, "online-word:sleeping") in plugin.noted


def test_stopping_a_fridge_forgets_its_tick_error(plugin, clock, fridge):
    plugin.tick_errors[("cool", fridge.id)] = {"text": "boom", "logged": 0.0}
    plugin.deviceStopComm(fridge)
    assert ("cool", fridge.id) not in plugin.tick_errors
