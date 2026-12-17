#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_house_energy_cost.py
# Description: A cycle priced at what the house's energy cost while it ran
#              (1.13.0), from the running totals an energy manager publishes,
#              falling back to the import rate when they cannot be trusted.
#              Live case 28-11-2026: a wash on battery energy bought at 15.5p
#              was priced at the 25.6p grid rate.
# Author:      CliveS & Claude Opus 5.5
# Date:        28-11-2026
# Version:     1.0

import logging

import pytest

from conftest import FakeVariable

T0 = 1784600000


def _setup(indigo_mod, dev, rate="25.63", kwh_total="100.0", gbp_total="20.0"):
    indigo_mod.variables["rate_var"]  = FakeVariable("rate_var", rate)
    indigo_mod.variables["house_kwh"] = FakeVariable("house_kwh", kwh_total)
    indigo_mod.variables["house_gbp"] = FakeVariable("house_gbp", gbp_total)
    dev.pluginProps["rateVariableName"]      = "rate_var"
    dev.pluginProps["houseKwhVariableName"]  = "house_kwh"
    dev.pluginProps["houseCostVariableName"] = "house_gbp"


def _run_cycle(plugin, indigo_mod, dev, src, kwh=1.1, minutes=62,
               end_kwh_total="102.0", end_gbp_total="20.3094"):
    src.states["energyKwhToday"] = 0.0
    plugin._enter_running(dev, T0, src=src, energy_key="energyKwhToday", watts=2000.0)
    indigo_mod.variables["house_kwh"] = FakeVariable("house_kwh", end_kwh_total)
    indigo_mod.variables["house_gbp"] = FakeVariable("house_gbp", end_gbp_total)
    src.states["energyKwhToday"] = kwh
    plugin._enter_door_wait(dev, finished_at=T0 + minutes * 60,
                            src=src, energy_key="energyKwhToday")
    return dev.states


def test_a_cycle_on_battery_energy_is_priced_at_what_it_cost(
        plugin, appliance, meter, indigo_mod):
    _setup(indigo_mod, appliance)
    # The house used 2 kWh during the cycle and that energy cost 30.94p: 15.47p a kWh.
    states = _run_cycle(plugin, indigo_mod, appliance, meter, kwh=1.1)
    assert states["lastCycleRateP"] == pytest.approx(15.47, abs=0.01)
    assert states["lastCycleCostGbp"] == pytest.approx(1.1 * 15.47 / 100, abs=0.001)
    assert states["lastCycleRateBasis"] == "house"
    assert "15.5p house energy cost" in " ".join(m for m, _ in indigo_mod.server.lines)


def test_a_free_cycle_says_it_cost_nothing_and_names_no_cause(plugin, appliance, meter, indigo_mod, plugin_mod):
    _setup(indigo_mod, appliance)
    states = _run_cycle(plugin, indigo_mod, appliance, meter, end_gbp_total="20.0")
    assert states["lastCycleCostGbp"] == 0.0
    assert states["lastCycleCostGbp.ui"] == "£0.00"
    assert states["lastCycleRateBasis"] == "house"
    _title, body = plugin_mod._build_message(appliance, "doorReady")
    # The house's cost total did not rise: solar, or a free hour on the
    # tariff. Only the fact is said (deep review 17-12-2026).
    assert "and it cost nothing" in body
    assert "solar" not in body


def test_the_message_names_the_price_paid(plugin, appliance, meter, indigo_mod, plugin_mod):
    _setup(indigo_mod, appliance)
    _run_cycle(plugin, indigo_mod, appliance, meter, kwh=1.1)
    _title, body = plugin_mod._build_message(appliance, "doorReady")
    assert "which cost about 17p at what the house's energy cost during the cycle (15p a kWh)" in body
    assert body.isascii() or "£" in body
    assert "|" not in body and "=" not in body


@pytest.mark.parametrize("end_kwh, end_gbp, why", [
    ("100.1", "20.01",  "rose only"),                       # less than half the appliance's own use
    ("99.0",  "20.30",  "went down"),                       # totals went backwards
    ("1000.0", "120.0", "more than the house can use"),     # a start reading that was not real
    ("102.0", "25.0",   "worked out at"),                   # 250p a kWh
    ("oops",  "20.3",   "could not be read"),
])
def test_untrustworthy_totals_fall_back_to_the_import_rate(
        plugin, appliance, meter, indigo_mod, end_kwh, end_gbp, why, caplog):
    caplog.set_level(logging.INFO)
    _setup(indigo_mod, appliance)
    states = _run_cycle(plugin, indigo_mod, appliance, meter,
                        end_kwh_total=end_kwh, end_gbp_total=end_gbp)
    assert states["lastCycleRateP"] == pytest.approx(25.63)
    assert states["lastCycleRateBasis"] == "rate"
    assert why in caplog.text


def test_no_reading_at_the_start_falls_back(plugin, appliance, meter, indigo_mod):
    _setup(indigo_mod, appliance, kwh_total="not yet")
    states = _run_cycle(plugin, indigo_mod, appliance, meter)
    assert states["cycleHouseKwhStart"] == -1.0
    assert states["lastCycleRateBasis"] == "rate"
    assert states["lastCycleRateP"] == pytest.approx(25.63)


def test_without_the_house_variables_nothing_changes(plugin, appliance, meter, indigo_mod, caplog):
    caplog.set_level(logging.INFO)
    indigo_mod.variables["rate_var"] = FakeVariable("rate_var", "25.63")
    appliance.pluginProps["rateVariableName"] = "rate_var"
    states = _run_cycle(plugin, indigo_mod, appliance, meter)
    assert states["lastCycleRateP"] == pytest.approx(25.63)
    assert states["lastCycleRateBasis"] == "rate"
    assert "house's energy cost" not in caplog.text
    assert "house energy cost" not in " ".join(m for m, _ in indigo_mod.server.lines)


def test_house_totals_alone_price_the_cycle_without_a_rate_variable(
        plugin, appliance, meter, indigo_mod):
    _setup(indigo_mod, appliance)
    appliance.pluginProps["rateVariableName"] = ""
    states = _run_cycle(plugin, indigo_mod, appliance, meter)
    assert states["lastCycleRateBasis"] == "house"
    assert states["lastCycleRateP"] == pytest.approx(15.47, abs=0.01)


def test_the_baseline_is_cleared_after_the_cycle(plugin, appliance, meter, indigo_mod):
    _setup(indigo_mod, appliance)
    states = _run_cycle(plugin, indigo_mod, appliance, meter)
    assert states["cycleHouseKwhStart"] == -1.0
    assert states["cycleHouseCostStart"] == -1.0
