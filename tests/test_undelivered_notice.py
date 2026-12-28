#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_undelivered_notice.py
# Description: v1.16.2 -- a fridge or freezer message nobody took is kept and
#              tried again, and never leaves an all-clear as the first news.
# Author:      CliveS & Claude Opus 5.6
# Date:        28-12-2026
# Version:     1.0
# ruff: noqa: F811  (pytest fixtures imported by name)

import json

import pytest

from conftest import FakeTrigger
from test_cooling import run_for, sent
from test_cooling import clock, fridge  # noqa: F401  (fixtures)

PUSHOVER = "io.thechad.indigoplugin.pushover"
QUIET = 3 * 3600 + 120          # long enough without a run to be "not running"


@pytest.fixture
def rig(plugin, clock, fridge, indigo_mod):
    class Rig:
        plug = indigo_mod.devices[300]
        push = indigo_mod.server.plugins[PUSHOVER]
        dev = fridge
        p = plugin

        def up(self, ok):
            self.push._enabled = ok

        def run(self, seconds, watts=0.4):
            run_for(plugin, clock, fridge, self.plug, seconds, watts)

        def titles(self):
            return [m[1]["msgTitle"] for m in sent(indigo_mod)]

        def bodies(self):
            return [m[1]["msgBody"] for m in sent(indigo_mod)]
    r = Rig()
    r.clock = clock
    r.server = indigo_mod.server
    r.triggers = [FakeTrigger(1, "coolingProblem", "150"), FakeTrigger(2, "coolingRecovered", "150")]
    plugin.event_triggers = {t.id: t for t in r.triggers}
    r.fired = indigo_mod.trigger.executed
    return r


def waiting(dev):
    raw = dev.states.get("undeliveredNotice")
    return json.loads(raw)["items"] if raw else []


@pytest.mark.parametrize("how", ["disabled", "raises"])
def test_a_missed_warning_is_sent_once_pushover_is_back(rig, how):
    if how == "disabled":
        rig.up(False)
    else:
        rig.push.raises = True
    rig.run(QUIET + 600)
    assert rig.titles() == [] and len(waiting(rig.dev)) == 1
    rig.up(True)
    rig.push.raises = False
    rig.run(1200)
    assert len(rig.titles()) == 1 and "has not run for" in rig.titles()[0]
    assert "first noticed at 3" in rig.bodies()[0]
    assert waiting(rig.dev) == []
    assert rig.fired == [rig.triggers[0]]          # the trigger ran once, not once a try


def test_recovery_during_the_outage_tells_the_whole_story(rig):
    rig.up(False)
    rig.run(QUIET)
    rig.run(600, 80.0)
    assert rig.dev.states["health"] not in ("notRunning",)
    rig.up(True)
    rig.run(1200, 80.0)
    assert rig.titles() == ["The fridge-freezer had a problem earlier"]
    body = rig.bodies()[0]
    assert "has not run for" in body and " until " in body
    assert rig.fired == rig.triggers


def test_recovery_with_pushover_back_is_not_a_bare_all_clear(rig):
    rig.up(False)
    rig.run(QUIET)
    rig.up(True)
    rig.dev.pluginProps["notifyRecovered"] = False
    # the compressor starts before the next retry is due
    items = json.loads(rig.p.owed_mem[150])
    items["items"][0]["next"] = int(rig.clock.now) + 800
    rig.p.owed_mem[150] = json.dumps(items)
    rig.run(200, 80.0)
    assert rig.titles() == ["The fridge-freezer had a problem earlier"]


def test_a_missed_all_clear_is_sent_late(rig):
    rig.run(QUIET)
    rig.up(False)
    rig.run(600, 80.0)
    rig.up(True)
    rig.run(1200, 80.0)
    assert len(rig.titles()) == 2 and rig.titles()[1] == "The fridge-freezer is running again"
    assert "the message did not get through then" in rig.bodies()[1]


def test_it_outlives_a_restart(rig):
    rig.up(False)
    rig.run(QUIET)
    rig.p.owed_mem.clear()                         # as after a restart: only the state is left
    rig.up(True)
    rig.run(1200)
    assert len(rig.titles()) == 1 and rig.fired == [rig.triggers[0]]


def test_an_email_taken_does_not_stop_a_failed_pushover_being_tried(rig, monkeypatch):
    """Email+ says yes before it has sent anything; the email goes only once."""
    mails = []
    monkeypatch.setattr(rig.server, "sendEmailTo", lambda *a, **k: mails.append(a))
    rig.dev.pluginProps["emailRecipients"] = "a@example.com"
    rig.push.raises = True
    rig.run(QUIET + 600)
    assert len(mails) == 1 and len(waiting(rig.dev)) == 1
    rig.push.raises = False
    rig.run(1200)
    assert len(rig.titles()) == 1 and len(mails) == 1 and waiting(rig.dev) == []


def test_email_alone_is_enough(rig, indigo_mod):
    rig.up(False)
    rig.dev.pluginProps["emailRecipients"] = "a@example.com"
    rig.run(QUIET + 1200)
    assert waiting(rig.dev) == []


def test_no_channel_switched_on_means_nothing_waits(rig):
    rig.dev.pluginProps["pushoverEnabled"] = False
    rig.run(QUIET + 1200)
    assert waiting(rig.dev) == [] and rig.fired == [rig.triggers[0]]


def test_retries_slow_down_and_a_finished_problem_is_given_up(rig):
    rig.up(False)
    tries = []
    real = rig.p._send_pushover
    rig.p._send_pushover = lambda *a, **k: (tries.append(rig.clock.now), real(*a, **k))[1]
    rig.run(QUIET + 6 * 3600)
    assert 10 < len(tries) < 40
    rig.run(600, 80.0)
    assert waiting(rig.dev)[0]["kind"] == "history"
    rig.dev.states["health"] = "ok"
    rig.clock.advance(2 * 86400 + 60)
    rig.p._cool_send_owed(rig.dev, "ok", {}, "fridge-freezer")
    assert waiting(rig.dev) == []


def test_turning_the_messages_off_drops_what_waits(rig):
    rig.up(False)
    rig.run(QUIET)
    rig.dev.pluginProps["notifyProblems"] = False
    rig.up(True)
    rig.run(1200)
    assert rig.titles() == [] and waiting(rig.dev) == []


def test_a_damaged_record_is_dropped_and_does_not_stop_the_watching(rig):
    rig.dev.states["undeliveredNotice"] = "{broken"
    rig.run(QUIET)
    assert len(rig.titles()) == 1


def test_the_state_is_declared():
    import os
    from conftest import SERVER_PLUGIN
    with open(os.path.join(SERVER_PLUGIN, "Devices.xml"), encoding="utf-8") as fh:
        assert 'id="undeliveredNotice"' in fh.read()


def test_one_missed_problem_turning_into_another_is_still_told(rig):
    """notRunning is missed, then the meter falls silent, then all is well."""
    rig.up(False)
    rig.run(QUIET)
    started = json.loads(rig.p.owed_mem[150])["items"][0]["since"]
    rig.p._cool_notify(rig.dev, "workingHarder", {}, "fridge-freezer")
    kinds = [(i["kind"], i["key"]) for i in waiting(rig.dev)]
    assert kinds == [("history", "notRunning"), ("problem", "workingHarder")]
    assert waiting(rig.dev)[0]["since"] == started
    rig.up(True)
    rig.clock.advance(900)
    rig.p._cool_notify(rig.dev, "workingHarder", {}, "fridge-freezer")
    assert len(rig.titles()) == 2 and "has not run for" in rig.bodies()[0]


def test_one_failed_send_ends_the_pass(rig):
    rig.up(False)
    rig.run(QUIET)
    rig.p._cool_notify(rig.dev, "workingHarder", {}, "fridge-freezer")
    rig.clock.advance(900)
    tries = []
    rig.p._send_pushover = lambda *a, **k: tries.append(1) or 0
    rig.p._cool_send_owed(rig.dev, "workingHarder", {}, "fridge-freezer")
    assert len(tries) == 1 and len(waiting(rig.dev)) == 2


def test_an_old_message_is_tried_before_it_is_given_up(rig):
    rig.up(False)
    rig.run(QUIET)
    rig.run(600, 80.0)
    rig.clock.advance(3 * 86400)
    rig.up(True)
    rig.p._cool_send_owed(rig.dev, "ok", {}, "fridge-freezer")
    assert rig.titles() == ["The fridge-freezer had a problem earlier"]


def test_switching_every_channel_off_drops_it_without_saying_sent(rig, caplog):
    rig.up(False)
    rig.run(QUIET)
    rig.dev.pluginProps["pushoverEnabled"] = False
    rig.run(1200)
    assert waiting(rig.dev) == []
    assert "has now been sent" not in caplog.text


def test_a_fault_asking_for_the_pushover_plugin_does_not_lose_it(rig, monkeypatch):
    def broken(*_a):
        raise RuntimeError("server busy")
    with monkeypatch.context() as m:
        m.setattr(rig.server, "getPlugin", broken)
        rig.run(QUIET)
        assert len(waiting(rig.dev)) == 1
    rig.run(1200)
    assert len(rig.titles()) == 1


def test_an_owed_pushover_waits_for_a_pushover_plugin_that_is_restarting(rig, monkeypatch):
    mails = []
    monkeypatch.setattr(rig.server, "sendEmailTo", lambda *a, **k: mails.append(a))
    rig.dev.pluginProps["emailRecipients"] = "a@example.com"
    rig.push.raises = True
    rig.run(QUIET)
    rig.up(False)
    rig.run(1200)
    assert len(waiting(rig.dev)) == 1
    rig.push.raises = False
    rig.up(True)
    rig.run(1200)
    assert len(rig.titles()) == 1 and len(mails) == 1 and waiting(rig.dev) == []
