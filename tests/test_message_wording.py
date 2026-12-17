#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_message_wording.py
# Description: Every message the plugin sends is a plain sentence a person
#              would say: a friendly name rather than the Indigo device name,
#              minutes and kWh in words, a cost only when one was measured,
#              and nothing but ASCII apart from the pound sign.
# Author:      CliveS & Claude Fable 5.2
# Date:        10-11-2026
# Version:     1.0

import ast
import pathlib
import re
import types
from datetime import datetime

import pytest

PLUGIN_PY = (pathlib.Path(__file__).resolve().parent.parent
             / "ApplianceMonitor.indigoPlugin" / "Contents" / "Server Plugin" / "plugin.py")


def _finished(appliance, minutes=62, kwh=0.99, cost=0.0, finished_at=0):
    appliance.states.update({
        "lastCycleMinutes":   minutes,
        "lastCycleEnergyKwh": kwh,
        "lastCycleCostGbp":   cost,
        "cycleFinishedAt":    finished_at,
    })


def _send(plugin, appliance, pushover, event_id):
    pushover.sent.clear()
    plugin._notify(appliance, event_id)
    assert len(pushover.sent) == 1
    props = pushover.sent[0][1]
    return props["msgTitle"], props["msgBody"]


# --------------------------------------------------------- friendly name

@pytest.mark.parametrize("device_name, expected", [
    ("Washing Machine Appliance Monitoring", "washing machine"),
    ("Tumble Dryer Monitor",                 "tumble dryer"),
    ("Dishwasher",                           "dishwasher"),
    ("  Dishwasher   Appliance  Monitor ",   "dishwasher"),
    ("Appliance Monitor",                    "appliance"),
    ("",                                     "appliance"),
    ("LG Washer Monitor",                    "LG washer"),
    ("AEG T8 Dryer",                         "AEG T8 dryer"),
    ("A Washer",                             "a washer"),
])
def test_the_name_is_worked_out_from_the_device_name(plugin_mod, appliance,
                                                     device_name, expected):
    appliance.name = device_name
    assert plugin_mod._friendly_name(appliance) == expected


def test_a_name_typed_in_the_settings_wins_and_keeps_its_capitals(plugin_mod, appliance):
    appliance.name = "Washing Machine Appliance Monitoring"
    appliance.pluginProps["friendlyName"] = "  the Bosch dishwasher "
    assert plugin_mod._friendly_name(appliance) == "Bosch dishwasher"


def test_a_typed_name_of_just_the_counts_as_blank(plugin_mod, appliance):
    appliance.name = "Tumble Dryer Monitor"
    appliance.pluginProps["friendlyName"] = " The "
    assert plugin_mod._friendly_name(appliance) == "tumble dryer"


def test_a_blank_typed_name_falls_back_to_the_device_name(plugin_mod, appliance):
    appliance.name = "Tumble Dryer Monitor"
    appliance.pluginProps["friendlyName"] = "   "
    assert plugin_mod._friendly_name(appliance) == "tumble dryer"


# ------------------------------------------------- numbers as a person says them

@pytest.mark.parametrize("minutes, expected", [
    (1, "1 minute"), (2, "2 minutes"), (62, "62 minutes"), (99, "99 minutes"),
    (120, "2 hours"), (60 + 45 + 60, "2 hours and 45 minutes"),
    (181, "3 hours and 1 minute"),
])
def test_minutes_in_words(plugin_mod, minutes, expected):
    assert plugin_mod._say_minutes(minutes) == expected


@pytest.mark.parametrize("kwh, expected", [
    (0.99, "about 1 kWh"), (0.837, "about 0.8 kWh"), (1.04, "about 1 kWh"),
    (2.46, "about 2.5 kWh"), (12.3, "about 12 kWh"), (0.02, "less than 0.1 kWh"),
])
def test_kwh_in_words(plugin_mod, kwh, expected):
    assert plugin_mod._say_kwh(kwh) == expected


@pytest.mark.parametrize("gbp, expected", [
    (0.354, "about 35p"), (0.004, "less than 1p"), (0.996, "about £1"),
    (1.2, "about £1.20"), (0.01, "about 1p"),
])
def test_money_in_words(plugin_mod, gbp, expected):
    assert plugin_mod._say_money(gbp) == expected


@pytest.mark.parametrize("hour, minute, expected", [
    (11, 31, "11:31am"), (16, 0, "4pm"), (0, 5, "12:05am"), (12, 0, "12pm"),
    (23, 59, "11:59pm"),
])
def test_clock_times_in_words(plugin_mod, hour, minute, expected):
    epoch = datetime(2026, 11, 9, hour, minute).timestamp()
    assert plugin_mod._say_time(epoch) == expected


# ------------------------------------------------------- the three alerts

def test_the_finish_message_is_the_sentence_asked_for(plugin, appliance, pushover):
    appliance.name = "Washing Machine Appliance Monitoring"
    _finished(appliance, minutes=62, kwh=0.99)
    title, body = _send(plugin, appliance, pushover, "doorReady")
    assert body == ("The washing machine has finished after 62 minutes and used "
                    "about 1 kWh. The door should be unlocked now.")
    assert title == "Washing machine finished"


def test_the_cost_is_added_only_when_one_was_measured(plugin, appliance, pushover):
    appliance.name = "Washing Machine Appliance Monitoring"
    _finished(appliance, minutes=58, kwh=0.837, cost=0.30)
    _, body = _send(plugin, appliance, pushover, "doorReady")
    assert body == ("The washing machine has finished after 58 minutes and used "
                    "about 0.8 kWh, which is about 30p at the current rate. "
                    "The door should be unlocked now.")
    _finished(appliance, minutes=58, kwh=0.837, cost=0.0)
    _, body = _send(plugin, appliance, pushover, "doorReady")
    assert "rate" not in body and "p " not in body.replace("ap", "")


# The door sentence belongs only to an appliance with a door lock, which is
# one whose door-ready delay is above nought. The alert goes out once that
# delay has passed, so it says the door should be unlocked, not "unlocking".

@pytest.mark.parametrize("delay", ["0", 0, "", "   ", None, "abc", "-3", "0.4", "nan"])
def test_no_door_sentence_without_a_door_delay(plugin, appliance, pushover, delay):
    appliance.name = "Tumble Dryer Monitor"
    appliance.pluginProps["doorDelayMinutes"] = delay
    _finished(appliance, minutes=62, kwh=0.99, cost=0.30)
    title, body = _send(plugin, appliance, pushover, "doorReady")
    assert body == ("The tumble dryer has finished after 62 minutes and used "
                    "about 1 kWh, which is about 30p at the current rate.")
    assert "door" not in body.lower() and "unlock" not in body.lower()
    assert title == "Tumble dryer finished"


def test_no_door_sentence_when_the_delay_was_never_saved(plugin, appliance, pushover):
    appliance.name = "Dishwasher"
    del appliance.pluginProps["doorDelayMinutes"]
    _finished(appliance, minutes=0, kwh=0.0)
    _, body = _send(plugin, appliance, pushover, "doorReady")
    assert body == "The dishwasher has finished."


@pytest.mark.parametrize("delay", ["1", "2", 2, "30", "2.0"])
def test_the_door_sentence_is_added_when_there_is_a_door_delay(plugin, appliance,
                                                              pushover, delay):
    appliance.name = "Washing Machine Appliance Monitoring"
    appliance.pluginProps["doorDelayMinutes"] = delay
    _finished(appliance, minutes=62, kwh=0.99)
    _, body = _send(plugin, appliance, pushover, "doorReady")
    assert body == ("The washing machine has finished after 62 minutes and used "
                    "about 1 kWh. The door should be unlocked now.")


def test_no_message_says_the_door_is_still_unlocking(plugin, appliance, pushover):
    # The alert is sent after the delay, when "unlocking now" is no longer true.
    for delay in ("0", "2"):
        appliance.pluginProps["doorDelayMinutes"] = delay
        _finished(appliance, minutes=62, kwh=0.99, finished_at=1_800_000_000)
        for event_id in ("cycleStarted", "doorReady", "socketReminder"):
            _, body = _send(plugin, appliance, pushover, event_id)
            assert "unlocking" not in body
            if event_id != "doorReady" or delay == "0":
                assert "door" not in body.lower()


def test_unmeasured_energy_is_left_out_rather_than_shown_as_nought(plugin, appliance,
                                                                  pushover):
    appliance.name = "Dishwasher"
    _finished(appliance, minutes=45, kwh=0.0, cost=0.0)
    _, body = _send(plugin, appliance, pushover, "doorReady")
    assert body == ("The dishwasher has finished after 45 minutes. "
                    "The door should be unlocked now.")


def test_a_cycle_with_no_recorded_length_does_not_say_nought_minutes(plugin, appliance,
                                                                     pushover):
    appliance.name = "Dishwasher"
    _finished(appliance, minutes=0, kwh=0.0)
    _, body = _send(plugin, appliance, pushover, "doorReady")
    assert body == "The dishwasher has finished. The door should be unlocked now."


def test_the_socket_reminder_says_when_the_cycle_finished(plugin, appliance, pushover):
    appliance.name = "Washing Machine Appliance Monitoring"
    _finished(appliance, finished_at=int(datetime.now().replace(
        hour=11, minute=31, second=0, microsecond=0).timestamp()))
    title, body = _send(plugin, appliance, pushover, "socketReminder")
    assert body == ("The washing machine finished at 11:31am and has not started "
                    "another cycle. Please switch its wall socket off.")
    assert title == "Switch off the washing machine socket"


def test_the_socket_reminder_without_a_finish_time(plugin, appliance, pushover):
    appliance.name = "Tumble Dryer Monitor"
    _finished(appliance, finished_at=0)
    _, body = _send(plugin, appliance, pushover, "socketReminder")
    assert body == ("The tumble dryer has not started another cycle. "
                    "Please switch its wall socket off.")


def test_the_start_message(plugin, appliance, pushover):
    appliance.name = "Tumble Dryer Monitor"
    title, body = _send(plugin, appliance, pushover, "cycleStarted")
    assert body == "The tumble dryer has started a cycle."
    assert title == "Tumble dryer started"


def test_a_title_typed_in_the_settings_still_wins(plugin, appliance, pushover):
    appliance.pluginProps["titleDoorReady"] = "Wash Finished"
    _finished(appliance)
    title, _ = _send(plugin, appliance, pushover, "doorReady")
    assert title == "Wash Finished"


def test_the_test_message_uses_the_friendly_name(plugin, appliance, pushover):
    appliance.name = "Washing Machine Appliance Monitoring"
    plugin.actionSendTestNotification(types.SimpleNamespace(deviceId=appliance.id, props={}))
    body = pushover.sent[0][1]["msgBody"]
    assert body == ("This is a test message from Appliance Monitor for the washing "
                    "machine. If you can read it, its notifications are working.")


# ------------------------------------------------------------ house rules

def test_every_message_is_plain_ascii_sentences(plugin, appliance, pushover):
    """ASCII apart from the pound sign, a full stop at the end, and none of the
    marks of a value dump."""
    appliance.name = "Washing Machine Appliance Monitoring"
    _finished(appliance, minutes=131, kwh=1.52, cost=1.37,
              finished_at=int(datetime(2026, 11, 9, 16, 0).timestamp()))
    seen = []
    for event_id in ("cycleStarted", "doorReady", "socketReminder"):
        seen.extend(_send(plugin, appliance, pushover, event_id))
    pushover.sent.clear()
    plugin.actionSendTestNotification(types.SimpleNamespace(deviceId=appliance.id, props={}))
    seen.extend([pushover.sent[0][1]["msgTitle"], pushover.sent[0][1]["msgBody"]])
    for text in seen:
        assert text.replace("£", "").isascii(), text
        # a colon is allowed only inside a clock time such as 11:31am
        bare = re.sub(r"\d{1,2}:\d{2}(am|pm)", "", text)
        for mark in ("|", "=", ":", "~", "(", "[", "  "):
            assert mark not in bare, (mark, text)
        assert "Appliance Monitoring" not in text
    bodies = seen[1::2]
    assert all(b.endswith(".") for b in bodies)
    assert "£1.37" in seen[3]
    assert "2 hours and 11 minutes" in seen[3]
    assert "4pm" in seen[5]


def test_the_source_holds_the_pound_sign_only_as_an_escape_in_messages():
    """The message builders must not carry a literal pound sign or dash: the
    functions that build what is sent stay ASCII in the source."""
    tree = ast.parse(PLUGIN_PY.read_text(encoding="utf-8"))
    wanted = {"_friendly_name", "_say_minutes", "_say_kwh", "_say_money", "_say_time",
              "_build_message", "actionSendTestNotification"}
    found = set()
    source = PLUGIN_PY.read_text(encoding="utf-8")
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in wanted:
            found.add(node.name)
            segment = ast.get_source_segment(source, node)
            assert segment.isascii(), f"{node.name} holds a non-ASCII character"
    assert found == wanted


# ------------------------------------------- a bad figure never loses the message

def test_whole_pounds_have_no_trailing_noughts(plugin_mod):
    assert plugin_mod._say_money(1.0) == "about \u00a31"
    assert plugin_mod._say_money(2.004) == "about \u00a32"
    assert plugin_mod._say_money(1.2) == "about \u00a31.20"


def test_an_absurd_finish_time_gives_the_sentence_without_a_time(plugin, appliance,
                                                                 pushover):
    appliance.name = "Washing Machine Appliance Monitoring"
    _finished(appliance, finished_at=10 ** 18)
    title, body = _send(plugin, appliance, pushover, "socketReminder")
    assert body == ("The washing machine has not started another cycle. "
                    "Please switch its wall socket off.")


@pytest.mark.parametrize("cost", [float("inf"), float("nan")])
def test_an_absurd_cost_is_left_out_and_the_message_still_goes(plugin, appliance,
                                                               pushover, cost):
    appliance.name = "Washing Machine Appliance Monitoring"
    _finished(appliance, cost=cost)
    title, body = _send(plugin, appliance, pushover, "doorReady")
    assert title == "Washing machine finished"
    assert body == ("The washing machine has finished after 62 minutes and used "
                    "about 1 kWh. The door should be unlocked now.")


@pytest.mark.parametrize("kwh", [float("inf"), float("nan")])
def test_an_absurd_energy_figure_is_left_out(plugin, appliance, pushover, kwh):
    appliance.name = "Washing Machine Appliance Monitoring"
    _finished(appliance, kwh=kwh, cost=0.3)
    _, body = _send(plugin, appliance, pushover, "doorReady")
    assert body == ("The washing machine has finished after 62 minutes. "
                    "The door should be unlocked now.")


def test_a_message_that_cannot_be_built_is_still_sent_plainly(plugin, plugin_mod,
                                                              appliance, pushover,
                                                              monkeypatch):
    appliance.name = "Washing Machine Appliance Monitoring"
    def _boom(dev, event_id):
        raise RuntimeError("no")
    monkeypatch.setattr(plugin_mod, "_build_message", _boom)
    for event_id, expected in (
            ("cycleStarted",   "The washing machine has started a cycle."),
            ("doorReady",      "The washing machine has finished."),
            ("socketReminder", "The washing machine has not started another cycle. "
                               "Please switch its wall socket off.")):
        title, body = _send(plugin, appliance, pushover, event_id)
        assert body == expected
        assert title
