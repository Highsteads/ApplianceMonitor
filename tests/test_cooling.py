#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_cooling.py
# Description: Fridge and freezer health (1.15.0): the pure logic in cooling.py
#              against a real fridge-freezer's readings (fridge_traces.py) and
#              built days, and the coolingMonitor device wired into plugin.py.
# Author:      CliveS & Claude Opus 5.5
# Date:        16-12-2026
# Version:     1.1 (review: gaps, plug off, restarts, meter faults, six weeks)

import json
import os
import sys
import time
from datetime import date, datetime, timedelta

import pytest

from conftest import SERVER_PLUGIN, FakeDevice, FakePushoverPlugin, FakeTrigger

if SERVER_PLUGIN not in sys.path:
    sys.path.insert(0, SERVER_PLUGIN)
import cooling  # noqa: E402
from fridge_traces import FRIDGE_15_16_DEC  # noqa: E402
from fridge_six_weeks import FRIDGE_SIX_WEEKS  # noqa: E402

RUN_W = 20.0


def midnight(d):
    return datetime(d.year, d.month, d.day).timestamp()


def replay(hist, rows, t0, step=20, until=None):
    """Feed recorded readings to `hist` one tick at a time, each reading
    holding until the next, as the plugin reads a plug's last value."""
    i, cur, t = 0, None, 0
    end = rows[-1][0] if until is None else until
    while t <= end:
        while i < len(rows) and rows[i][0] <= t:
            cur = rows[i][1]
            i += 1
        if cur is not None:
            hist.observe(t0 + t, cur, RUN_W)
        t += step
    return t0 + end


def build_day(hist, day, on_fraction=0.30, runs=27, step=20):
    """A whole local day of evenly spread runs, ticking every `step` s."""
    start, end = cooling.local_day_bounds(day)
    period = (end - start) / runs
    run_len = period * on_fraction
    t = start
    while t < end:
        phase = (t - start) % period
        hist.observe(t, 70.0 if phase < run_len else 0.5, RUN_W)
        t += step
    return end


def build_days(hist, first, count, **kw):
    end = None
    for n in range(count):
        end = build_day(hist, first + timedelta(days=n), **kw)
    return end


# ==================================================================
# Run counting on the real readings
# ==================================================================

class TestRealTrace:
    T0 = 1797300000

    def test_runs_and_share_match_the_recording(self):
        h = cooling.History()
        end = replay(h, FRIDGE_15_16_DEC, self.T0)
        w = h.window(self.T0, end)
        assert len(h.runs) == 47
        assert 0.34 < w["fraction"] < 0.37
        assert 16 * 60 < w["meanRun"] < 19 * 60
        assert 40 * 60 < w["longestRun"] < 43 * 60
        assert all(r[2] == 0 for r in h.runs)          # watched throughout

    def test_start_surge_is_part_of_the_run_not_a_run_of_its_own(self):
        # The trace's runs start with a reading of 600-1300 W for one report.
        h = cooling.History()
        replay(h, FRIDGE_15_16_DEC, self.T0)
        assert min(r[1] - r[0] for r in h.runs) > 10 * 60

    def test_usual_rest_between_runs(self):
        h = cooling.History()
        end = replay(h, FRIDGE_15_16_DEC, self.T0)
        rest = cooling._median(h.rests(self.T0, end))
        assert 25 * 60 < rest < 40 * 60

    def test_no_problem_raised_over_the_recording(self):
        h = cooling.History()
        rows, i, cur, t = FRIDGE_15_16_DEC, 0, None, 0
        seen = set()
        while t <= rows[-1][0]:
            while i < len(rows) and rows[i][0] <= t:
                cur = rows[i][1]
                i += 1
            h.observe(self.T0 + t, cur, RUN_W)
            health, _ = cooling.verdict(h, self.T0 + t, {"days": 0})
            seen.add(health)
            t += 20
        assert seen == {"learning"}


class TestSixWeeks:
    """Six weeks of the same fridge-freezer, judged as the plugin judges it:
    learned limits, working harder, and an hour's silence as a meter fault."""
    T0 = 1793902805            # 5-Nov-2026 18:20:05 UTC, the first reading

    def test_no_false_alarm_in_six_weeks(self):
        rows = FRIDGE_SIX_WEEKS
        h = cooling.History()
        i, cur, last_read, t = 0, None, None, 0
        seen = []
        while t <= rows[-1][0]:
            while i < len(rows) and rows[i][0] <= t:
                cur, last_read = rows[i][1], rows[i][0]
                i += 1
            ok = last_read is not None and t - last_read < 3600
            now = self.T0 + t
            if ok:
                h.observe(now, cur, RUN_W)
            if t % 600 == 0:
                base = cooling.baseline(h, now)
                health, _ = cooling.verdict(h, now, base, meter_ok=ok, prev=h.last_health,
                                            power_loss=True)
                h.note_health(now, health, base)
                if not seen or seen[-1][1] != health:
                    seen.append((t, health))
            t += 20
        kinds = {k for _, k in seen}
        assert kinds <= {"learning", "ok", "meterFault"}, seen
        assert seen[-1][1] == "ok"
        base = cooling.baseline(h, self.T0 + rows[-1][0])
        assert base["days"] == 14
        assert 0.28 < base["fraction"] < 0.32
        assert 35 * 60 < base["longestSeconds"] < 45 * 60
        assert not h.bad_days and cooling.runs_judged(h, self.T0 + rows[-1][0], base)
        # The longest run in six weeks was 48 minutes; the limit is well above.
        assert cooling.limits(base)[0] > 75 * 60


# ==================================================================
# History bookkeeping
# ==================================================================

class TestHistory:
    def test_a_blip_is_not_a_run(self):
        h = cooling.History()
        h.observe(1000, 0.5, RUN_W)
        h.observe(1020, 400.0, RUN_W)
        h.observe(1040, 0.5, RUN_W)
        assert h.runs == [] and h.open is None

    def test_started_and_ended_events(self):
        h = cooling.History()
        assert h.observe(1000, 0.5, RUN_W) is None
        assert h.observe(1020, 70.0, RUN_W) == ("started", 1020)
        for t in range(1040, 2000, 20):
            h.observe(t, 70.0, RUN_W)
        ev = h.observe(2000, 0.3, RUN_W)
        assert ev == ("ended", [1020, 2000, 0])

    def test_a_gap_cuts_the_run_and_flags_both_ends(self):
        h = cooling.History()
        h.observe(1000, 70.0, RUN_W)          # running when watching began
        assert h.open_flags == cooling.START_UNKNOWN
        h.observe(1020, 70.0, RUN_W)
        h.observe(1020 + 600, 70.0, RUN_W)    # ten minutes unseen
        assert h.runs[0][:2] == [1000, 1020]
        assert h.runs[0][2] == cooling.START_UNKNOWN | cooling.END_UNKNOWN
        assert h.open == 1620 and h.open_flags == cooling.START_UNKNOWN
        assert len(h.watched) == 2

    def test_flagged_runs_count_for_time_not_for_length(self):
        h = cooling.History()
        h.runs = [[0, 600, cooling.START_UNKNOWN], [1000, 2000, 0]]
        h.watched = [[0, 3600]]
        w = h.window(0, 3600)
        assert w["on"] == 1600 and w["meanRun"] == 1000 and w["runs"] == 2

    def test_a_rest_across_a_gap_is_not_a_rest(self):
        h = cooling.History()
        h.runs = [[0, 600, 0], [4000, 4600, 0], [5000, 5600, 0]]
        h.watched = [[0, 1000], [3900, 6000]]
        assert h.rests(0, 6000) == [400]

    def test_running_time_never_exceeds_watched_time(self):
        h = cooling.History()
        h.runs = [[0, 3600, 0]]
        h.watched = [[0, 600]]
        w = h.window(0, 3600)
        assert w["on"] == 600 and w["fraction"] == 1.0

    def test_unwatched_time_gives_no_share(self):
        h = cooling.History()
        assert h.window(0, 3600)["fraction"] is None

    def test_share_is_of_watched_time_only(self):
        h = cooling.History()
        h.watched = [[0, 1800]]
        h.runs = [[0, 900, 0]]
        assert h.window(0, 3600)["fraction"] == pytest.approx(0.5)

    def test_run_in_progress_counts_up_to_now(self):
        h = cooling.History()
        h.watched = [[0, 1200]]
        h.open = 600
        w = h.window(0, 1200, 1200)
        assert w["on"] == 600 and w["runs"] == 1
        # Unwatched time after the last reading is not counted as running.
        assert h.window(0, 3600, 3600)["on"] == 600

    def test_a_small_step_back_of_the_clock_is_ignored(self):
        h = cooling.History()
        h.observe(5000, 0.5, RUN_W)
        assert h.observe(4900, 70.0, RUN_W) is None
        assert h.open is None and h.watched == [[5000, 5000]]
        assert h.clock_back == 0

    def test_the_clock_going_back_drops_the_future_and_watching_carries_on(self):
        # Review 17-12-2026: every reading used to be dropped until time
        # caught up with the last one recorded, with nothing said.
        h = cooling.History()
        t = 0
        while t <= 10000:
            h.observe(t, 70.0 if 3000 <= t < 4000 or t >= 9000 else 0.5, RUN_W)
            t += 20
        assert h.open == 9000
        h.observe(5000, 0.5, RUN_W)          # the clock went back 5000 s
        assert h.clock_back == pytest.approx(5000)
        assert h.open is None
        assert h.runs == [[3000, 4000, 0]]
        assert h.last_watched() == 5000
        assert h.observe(5020, 70.0, RUN_W) == ("started", 5020)

    def test_round_trip_and_damage(self):
        h = cooling.History()
        h.runs = [[10, 20, 0]]
        h.watched = [[0, 100]]
        h.open = 90
        again = cooling.History.from_dict(json.loads(json.dumps(h.to_dict())))
        assert again.to_dict() == h.to_dict()
        h.last_health = "notRunning"
        assert cooling.History.from_dict(h.to_dict()).last_health == "notRunning"
        assert cooling.History.from_dict(dict(h.to_dict(), lastHealth="meterFault")).last_health is None
        bad = cooling.History.from_dict({
            "runs": [[1, "x"], "junk", [30, 20], [40, 50, 9], [1e400, 2]],
            "watched": [[0, 10], [5, 20], ["a", 1], [30, 25]],
            "open": 500,
        })
        assert bad.runs == [[40, 50, 1]]
        assert bad.watched == [[0, 20]]
        assert bad.open is None                 # after the last watched time
        assert cooling.History.from_dict("nonsense").runs == []

    def test_prune_keeps_35_days(self):
        h = cooling.History()
        now = 100 * 86400
        h.runs = [[now - 40 * 86400, now - 40 * 86400 + 600, 0], [now - 86400, now - 86000, 0]]
        h.watched = [[now - 50 * 86400, now]]
        h.prune(now)
        assert len(h.runs) == 1
        assert h.watched == [[now - 35 * 86400, now]]


# ==================================================================
# The usual pattern
# ==================================================================

class TestBaseline:
    def test_learning_until_five_whole_days(self):
        h = cooling.History()
        first = date(2026, 11, 2)
        end = build_days(h, first, 4)
        base = cooling.baseline(h, end + 3600)
        assert base["days"] == 4 and base["yesterday"] == "counted"
        assert not cooling.learned(base)
        end = build_day(h, first + timedelta(days=4))
        base = cooling.baseline(h, end + 3600)
        assert base["days"] == 5 and cooling.learned(base)
        assert base["fraction"] == pytest.approx(0.30, abs=0.01)
        assert base["runsPerDay"] == pytest.approx(27, abs=0.5)
        assert base["runSeconds"] == pytest.approx(86400 / 27 * 0.30, rel=0.03)

    def test_a_part_watched_day_and_today_do_not_count(self):
        h = cooling.History()
        first = date(2026, 11, 2)
        build_days(h, first, 5)
        # A sixth day watched for only 60% of it.
        start, _ = cooling.local_day_bounds(first + timedelta(days=5))
        t = start
        while t < start + 0.6 * 86400:
            h.observe(t, 70.0 if (t // 600) % 3 == 0 else 0.5, RUN_W)
            t += 20
        assert cooling.baseline(h, start + 43200)["days"] == 5
        assert cooling.baseline(h, start + 7 * 86400)["days"] == 5

    def test_a_whole_day_without_a_run_is_left_out(self):
        h = cooling.History()
        first = date(2026, 11, 2)
        build_days(h, first, 5)
        d6 = first + timedelta(days=5)
        start, end = cooling.local_day_bounds(d6)
        t = start
        while t < end:
            h.observe(t, 0.4, RUN_W)
            t += 20
        assert cooling.baseline(h, end + 60)["days"] == 5

    def test_clock_change_days_are_23_and_25_hours(self):
        old = os.environ.get("TZ")
        os.environ["TZ"] = "Europe/London"
        time.tzset()
        try:
            s, e = cooling.local_day_bounds(date(2026, 3, 29))
            assert e - s == 23 * 3600
            s, e = cooling.local_day_bounds(date(2026, 10, 25))
            assert e - s == 25 * 3600
        finally:
            if old is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = old
            time.tzset()


# ==================================================================
# Verdicts
# ==================================================================

def learned_history(days=7, **kw):
    h = cooling.History()
    end = build_days(h, date(2026, 11, 2), days, **kw)
    return h, end


class TestVerdict:
    def test_ok_after_learning(self):
        h, end = learned_history()
        build_day(h, date(2026, 11, 9))
        health, facts = cooling.verdict(h, end + 86000, cooling.baseline(h, end + 86000))
        assert health == "ok"

    def test_a_run_that_never_ends(self):
        h, end = learned_history()
        base = cooling.baseline(h, end + 1)
        long_s, _ = cooling.limits(base)
        assert long_s == pytest.approx(max(3600, 4 * base["runSeconds"]))
        t = end
        while t < end + long_s - 60:
            h.observe(t, 70.0, RUN_W)
            t += 20
        assert cooling.verdict(h, t, base)[0] == "ok"
        while t < end + long_s + 60:
            h.observe(t, 70.0, RUN_W)
            t += 20
        health, facts = cooling.verdict(h, t, base)
        assert health == "runningLong" and facts["runningFor"] >= long_s

    def test_long_run_while_learning_waits_two_hours(self):
        h = cooling.History()
        t = 0
        while t < 2400:          # seen resting first, so the run's start is known
            h.observe(t, 0.5, RUN_W)
            t += 20
        start = t
        while t < start + 7100:
            h.observe(t, 70.0, RUN_W)
            t += 20
        assert cooling.verdict(h, t, {"days": 0})[0] == "learning"
        while t < start + 7300:
            h.observe(t, 70.0, RUN_W)
            t += 20
        assert cooling.verdict(h, t, {"days": 0})[0] == "runningLong"

    def test_first_run_after_watching_starts_may_pull_down_for_three_hours(self):
        h = cooling.History()
        t = 0
        while t < 2400:                        # one ordinary run, then the plug is off
            h.observe(t, 70.0 if 600 <= t < 1800 else 0.5, RUN_W)
            t += 20
        t += 3600
        start = t
        while t < start + 3 * 3600 - 60:
            h.observe(t, 70.0, RUN_W)          # warm fridge, just switched on
            t += 20
        assert cooling.verdict(h, t, {"days": 0})[0] == "learning"
        while t < start + 3 * 3600 + 60:
            h.observe(t, 70.0, RUN_W)
            t += 20
        assert cooling.verdict(h, t, {"days": 0})[0] == "runningLong"

    def test_long_run_limit_uses_the_usual_longest_run(self):
        base = {"days": 7, "fraction": 0.3, "runSeconds": 16 * 60,
                "longestSeconds": 42 * 60, "restSeconds": 40 * 60}
        assert cooling.limits(base)[0] == 84 * 60

    def test_a_long_run_stays_long_across_a_restart(self):
        h, end = learned_history()
        base = cooling.baseline(h, end + 1)
        t = end
        while t < end + 2400:
            h.observe(t, 0.5, RUN_W)
            t += 20
        while t < end + 2400 + 2 * 3600:
            h.observe(t, 75.0, RUN_W)
            t += 20
        health, _ = cooling.verdict(h, t, base)
        assert health == "runningLong"
        t += 180                                # restart: three minutes unseen
        h.observe(t, 75.0, RUN_W)
        health, facts = cooling.verdict(h, t, base, prev="runningLong")
        assert health == "runningLong"
        assert facts["runningFor"] > 2 * 3600 and not facts["startKnown"]
        assert "at least" in cooling.describe("fridge", health, facts)
        h.observe(t + 20, 0.4, RUN_W)
        assert cooling.verdict(h, t + 20, base, prev="runningLong")[0] == "ok"

    def test_not_running(self):
        h, end = learned_history()
        base = cooling.baseline(h, end + 1)
        _, quiet_s = cooling.limits(base)
        assert quiet_s == pytest.approx(max(7200, 4 * base["restSeconds"]))
        t = end
        while t < end + quiet_s + 120:
            h.observe(t, 0.4, RUN_W)
            t += 20
        health, facts = cooling.verdict(h, t, base)
        assert health == "notRunning" and facts["quietSinceRun"]

    def test_no_run_stays_no_run_across_a_restart(self):
        h, end = learned_history()
        base = cooling.baseline(h, end + 1)
        _, quiet_s = cooling.limits(base)
        t = end
        while t < end + quiet_s + 60:
            h.observe(t, 0.4, RUN_W)
            t += 20
        assert cooling.verdict(h, t, base)[0] == "notRunning"
        t += 180                                # restart
        h.observe(t, 0.4, RUN_W)
        health, facts = cooling.verdict(h, t, base, prev="notRunning")
        assert health == "notRunning" and facts["quietFor"] > quiet_s
        assert "at least" in cooling.describe("fridge", health, facts)
        # It has to run for a minute before it counts as running again.
        for step in (20, 40):
            h.observe(t + step, 70.0, RUN_W)
            assert cooling.verdict(h, t + step, base, prev="notRunning")[0] == "notRunning"
        h.observe(t + 80, 70.0, RUN_W)
        assert cooling.verdict(h, t + 80, base, prev="notRunning")[0] == "ok"

    def test_a_silent_meter_past_the_quiet_limit_is_a_problem(self):
        h, end = learned_history()
        base = cooling.baseline(h, end + 1)
        _, quiet_s = cooling.limits(base)
        health, facts = cooling.verdict(h, end + 600, base, meter_ok=False)
        assert health == "meterFault" and not facts["silentLong"]
        health, facts = cooling.verdict(h, end + quiet_s + 60, base, meter_ok=False)
        assert facts["silentLong"]
        title, body = cooling.message("fridge", health, "", facts)
        assert title == "The fridge may have lost power"
        assert "far longer than the fridge usually rests" in body

    def test_after_a_gap_the_quiet_clock_starts_from_watching_again(self):
        h = cooling.History()
        t = 0
        while t < 1200:
            h.observe(t, 70.0, RUN_W)
            t += 20
        h.observe(t, 0.4, RUN_W)            # the run ends at 1200
        t += 3 * 3600                        # three hours unwatched
        stop = t + 1800
        while t < stop:
            h.observe(t, 0.4, RUN_W)
            t += 20
        health, facts = cooling.verdict(h, t, {"days": 0})
        assert health == "learning" and facts["quietFor"] < 1900

    def test_a_gap_restarts_the_quiet_clock(self):
        h = cooling.History()
        h.observe(0, 0.4, RUN_W)
        t = 20
        while t < 3 * 3600:
            h.observe(t, 0.4, RUN_W)
            t += 20
        assert cooling.verdict(h, t, {"days": 0})[0] == "notRunning"
        t += 3600                          # the plugin was stopped for an hour
        h.observe(t, 0.4, RUN_W)
        health, facts = cooling.verdict(h, t, {"days": 0})
        assert health == "learning" and not facts["quietSinceRun"]

    def test_working_harder_and_its_two_bars(self):
        h, end = learned_history(days=6)
        last = build_day(h, date(2026, 11, 8), on_fraction=0.45)
        base = cooling.baseline(h, last - 3600)     # learned before the hard day
        assert base["fraction"] == pytest.approx(0.30, abs=0.01)
        assert cooling.verdict(h, last, base)[0] == "workingHarder"
        # 40%: under the 42% needed to start, over the 37.5% needed to stop.
        h2, _ = learned_history(days=6)
        last2 = build_day(h2, date(2026, 11, 8), on_fraction=0.40)
        assert cooling.verdict(h2, last2, base)[0] == "ok"
        assert cooling.verdict(h2, last2, base, prev="workingHarder")[0] == "workingHarder"
        h3, _ = learned_history(days=6)
        last3 = build_day(h3, date(2026, 11, 8), on_fraction=0.36)
        assert cooling.verdict(h3, last3, base, prev="workingHarder")[0] == "ok"

    def test_working_harder_needs_most_of_a_day_watched(self):
        h, end = learned_history(days=6)
        base = cooling.baseline(h, end + 1)
        t = end + 20 * 3600                 # a long gap, then only six hours
        stop = t + 6 * 3600
        while t < stop:
            h.observe(t, 70.0 if (t // 300) % 2 else 0.4, RUN_W)
            t += 20
        assert cooling.verdict(h, t, base)[0] != "workingHarder"

    def test_order_of_problems(self):
        h, end = learned_history()
        base = cooling.baseline(h, end + 1)
        assert cooling.verdict(h, end, base, meter_ok=False, plug_on=False)[0] == "meterFault"
        assert cooling.verdict(h, end, base, plug_on=False)[0] == "plugOff"

    def test_settings_win_over_the_worked_out_limits(self):
        h, end = learned_history()
        base = cooling.baseline(h, end + 1)
        assert cooling.limits(base, long_run_minutes=45, quiet_minutes=90) == (2700, 5400)


# ==================================================================
# Words
# ==================================================================

def _assert_clean(text):
    assert text.isascii(), text
    assert "|" not in text and "=" not in text, text
    assert "  " not in text, text


class TestWords:
    def test_minutes(self):
        assert cooling.say_minutes(60) == "1 minute"
        assert cooling.say_minutes(17 * 60) == "17 minutes"
        assert cooling.say_minutes(60 * 60) == "1 hour"
        assert cooling.say_minutes(80 * 60) == "1 hour and 20 minutes"
        assert cooling.say_minutes(181 * 60) == "3 hours and 1 minute"
        assert cooling.say_minutes(5 * 3600 + 600) == "5 hours"

    def _facts(self, health):
        h, end = learned_history()
        base = cooling.baseline(h, end + 1)
        build_day(h, date(2026, 11, 9))
        _, facts = cooling.verdict(h, end + 86400, base)
        facts["runningFor"] = 75 * 60
        facts["quietFor"] = 190 * 60
        facts["quietSinceRun"] = True
        return facts

    @pytest.mark.parametrize("health", ["meterFault", "plugOff", "runningLong",
                                        "notRunning", "workingHarder"])
    def test_every_problem_has_a_message_and_a_way_back(self, health):
        facts = self._facts(health)
        title, body = cooling.message("fridge-freezer", health, "ok", facts)
        _assert_clean(title)
        _assert_clean(body)
        assert body.endswith(".")
        assert title.startswith("The fridge-freezer") or title.startswith("Cannot watch")
        back = cooling.message("fridge-freezer", "ok", health, facts)
        assert back is not None
        _assert_clean(back[0])
        assert back[1].endswith(".")

    def test_running_long_words(self):
        title, body = cooling.message("fridge-freezer", "runningLong", "ok",
                                      self._facts("runningLong"))
        assert title == "The fridge-freezer has been running for 1 hour and 15 minutes"
        assert "usually runs for about" in body and "door is shut" in body

    def test_a_run_seen_from_the_middle_says_at_least(self):
        facts = self._facts("runningLong")
        facts["startKnown"] = False
        assert "for at least 1 hour" in cooling.describe("fridge", "runningLong", facts)

    def test_quiet_changes_and_learning_send_nothing(self):
        facts = self._facts("ok")
        assert cooling.message("fridge", "ok", "learning", facts) is None
        assert cooling.message("fridge", "learning", "ok", facts) is None
        assert cooling.message("fridge", "ok", "ok", facts) is None
        assert cooling.message("fridge", "runningLong", "runningLong", facts) is None

    def test_one_problem_turning_into_another_says_so(self):
        facts = self._facts("notRunning")
        title, _ = cooling.message("fridge", "notRunning", "runningLong", facts)
        assert "has not run for" in title

    def test_stopped_and_running_again_titles(self):
        facts = self._facts("ok")
        assert cooling.message("fridge", "ok", "runningLong", facts)[0] == "The fridge's long run has ended"
        assert cooling.message("fridge", "ok", "notRunning", facts)[0] == "The fridge is running again"

    def test_singular_run(self):
        facts = self._facts("ok")
        facts["day"] = dict(facts["day"], runs=1)
        facts["base"] = dict(facts["base"], runsPerDay=1)
        text = cooling.describe("fridge", "ok", facts)
        assert "in 1 run," in text and "about 1 run." in text

    def test_learning_words(self):
        text = cooling.describe("fridge", "learning", {"base": {"days": 2}, "day": {}})
        assert text == "Still learning how the fridge usually runs: 2 of the 5 whole days it needs."
        assert cooling.short_status("learning", {"base": {"days": 2}}) == "Learning (2 of 5 days)"

    def test_source_is_ascii(self):
        with open(os.path.join(SERVER_PLUGIN, "cooling.py"), encoding="utf-8") as fh:
            assert fh.read().isascii()


# ==================================================================
# The device in the plugin
# ==================================================================

COOL_PROPS = {
    "sourceDeviceId": "300",
    "sourceStateKey": "",
    "runThresholdWatts": "20",
    "longRunMinutes": "0",
    "quietMinutes": "0",
    "harderPercent": "40",
    "sourceStaleMinutes": "60",
    "notifyProblems": True,
    "notifyRecovered": True,
    "notifyMeterFault": False,
    "friendlyName": "fridge-freezer",
}


@pytest.fixture
def clock(plugin_mod, monkeypatch):
    class Clock:
        now = midnight(date(2026, 11, 2))

        def advance(self, seconds):
            self.now += seconds
    c = Clock()
    monkeypatch.setattr(plugin_mod.time, "time", lambda: c.now)
    return c


class FakeRelay(FakeDevice):
    """A plug: Indigo's RelayDevice."""


@pytest.fixture
def fridge(indigo_mod, plugin, clock):
    indigo_mod.RelayDevice = FakeRelay
    plug = FakeRelay(300, "Fridge Plug", states={"power": 0.4, "onOffState": True})
    plug.lastSuccessfulComm = datetime.fromtimestamp(clock.now)
    dev = FakeDevice(150, "Utility Room Fridge-Freezer", props=dict(COOL_PROPS),
                     states={})
    dev.deviceTypeId = "coolingMonitor"
    indigo_mod.devices[150] = dev
    indigo_mod.devices[300] = plug
    pushover = FakePushoverPlugin()
    indigo_mod.server.plugins["io.thechad.indigoplugin.pushover"] = pushover
    plugin.deviceStartComm(dev)
    return dev


def run_for(plugin, clock, dev, plug, seconds, watts):
    end = clock.now + seconds
    while clock.now < end:
        plug.states["power"] = watts
        plug.lastSuccessfulComm = datetime.fromtimestamp(clock.now)
        plugin._cool_tick(dev)
        clock.advance(20)


def sent(indigo_mod):
    return indigo_mod.server.plugins["io.thechad.indigoplugin.pushover"].sent


class TestDevice:
    def test_start_sets_learning_and_is_watched(self, plugin, fridge):
        assert fridge.states["health"] == "learning"
        assert 150 in plugin.cool_devices and 150 not in plugin.devices

    def test_runs_reach_the_states(self, plugin, clock, fridge, indigo_mod):
        plug = indigo_mod.devices[300]
        run_for(plugin, clock, fridge, plug, 600, 0.4)
        run_for(plugin, clock, fridge, plug, 900, 72.0)
        assert fridge.states["runState"] == "running"
        assert fridge.states["currentWatts"] == 72.0
        run_for(plugin, clock, fridge, plug, 60, 0.3)
        assert fridge.states["runState"] == "resting"
        assert fridge.states["lastRunMinutes"] == pytest.approx(15, abs=0.5)
        assert fridge.states["onPercentLast24h"] == -1        # not a day yet
        assert fridge.states["status"].startswith("Learning")
        assert sent(indigo_mod) == []

    def test_a_long_run_messages_once_and_again_when_it_stops(self, plugin, clock,
                                                              fridge, indigo_mod, trigger_for):
        plug = indigo_mod.devices[300]
        problem = FakeTrigger(1, "coolingProblem", "150")
        back = FakeTrigger(2, "coolingRecovered", "150")
        plugin.event_triggers = {1: problem, 2: back}
        run_for(plugin, clock, fridge, plug, 2400, 0.4)
        run_for(plugin, clock, fridge, plug, 2 * 3600 + 60, 75.0)
        msgs = sent(indigo_mod)
        assert len(msgs) == 1
        assert msgs[0][1]["msgTitle"].startswith("The fridge-freezer has been running for 2 hours")
        assert fridge.states["health"] == "runningLong"
        assert indigo_mod.trigger.executed == [problem]
        run_for(plugin, clock, fridge, plug, 600, 75.0)      # still running: no repeat
        assert len(sent(indigo_mod)) == 1
        run_for(plugin, clock, fridge, plug, 60, 0.4)
        assert len(sent(indigo_mod)) == 2
        assert sent(indigo_mod)[1][1]["msgTitle"] == "The fridge-freezer's long run has ended"
        assert indigo_mod.trigger.executed == [problem, back]

    def test_plug_switched_off(self, plugin, clock, fridge, indigo_mod):
        plug = indigo_mod.devices[300]
        run_for(plugin, clock, fridge, plug, 60, 0.4)
        plug.states["onOffState"] = False
        run_for(plugin, clock, fridge, plug, 40, 0.0)
        assert fridge.states["health"] == "plugOff"
        assert sent(indigo_mod)[0][1]["msgTitle"] == "The fridge-freezer's plug is off"

    def test_a_silent_meter_is_not_counted_and_not_messaged_by_default(self, plugin, clock,
                                                                      fridge, indigo_mod):
        plug = indigo_mod.devices[300]
        run_for(plugin, clock, fridge, plug, 600, 0.4)
        watched_before = plugin.cool_hist[150].watched[-1][1]
        clock.advance(61 * 60)                 # the plug says nothing for an hour
        plugin._cool_tick(fridge)
        assert fridge.states["health"] == "meterFault"
        assert fridge.errorState == "meter silent"
        assert plugin.cool_hist[150].watched[-1][1] == watched_before
        assert sent(indigo_mod) == []

    def test_the_meter_fault_message_when_asked_for(self, plugin, clock, fridge, indigo_mod):
        fridge.pluginProps["notifyMeterFault"] = True
        plug = indigo_mod.devices[300]
        run_for(plugin, clock, fridge, plug, 60, 0.4)
        del plug.states["power"]
        plugin._cool_tick(fridge)
        assert sent(indigo_mod)[0][1]["msgTitle"] == "Cannot watch the fridge-freezer"

    def test_a_new_device_on_a_plug_that_is_off_says_so(self, plugin, clock, indigo_mod):
        indigo_mod.RelayDevice = FakeRelay
        plug = FakeRelay(301, "Plug", states={"power": 0.0, "onOffState": False})
        plug.lastSuccessfulComm = datetime.fromtimestamp(clock.now)
        dev = FakeDevice(151, "Freezer", props=dict(COOL_PROPS, sourceDeviceId="301"))
        dev.deviceTypeId = "coolingMonitor"
        indigo_mod.devices[151] = dev
        indigo_mod.devices[301] = plug
        indigo_mod.server.plugins["io.thechad.indigoplugin.pushover"] = FakePushoverPlugin()
        dev.states.pop("health", None)
        plugin.cool_devices[151] = True
        plugin._cool_tick(dev)
        assert dev.states["health"] == "plugOff"
        assert sent(indigo_mod)[0][1]["msgTitle"] == "The fridge-freezer's plug is off"
        plugin._cool_tick(dev)
        assert len(sent(indigo_mod)) == 1

    def test_history_survives_a_restart(self, plugin, plugin_mod, clock, fridge, indigo_mod):
        plug = indigo_mod.devices[300]
        run_for(plugin, clock, fridge, plug, 300, 0.4)
        run_for(plugin, clock, fridge, plug, 900, 70.0)
        run_for(plugin, clock, fridge, plug, 60, 0.4)
        plugin.deviceStopComm(fridge)
        path = plugin._cool_path()
        assert os.path.exists(path)
        again = plugin_mod.Plugin("com.clives.indigoplugin.appliancemonitor",
                                  "Appliance Monitor", "1.15.0", {})
        again.deviceStartComm(fridge)
        assert len(again.cool_hist[150].runs) == 1

    def test_a_damaged_file_starts_again_and_is_kept(self, plugin, plugin_mod, clock, fridge,
                                                     indigo_mod):
        path = plugin._cool_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write("{not json")
        again = plugin_mod.Plugin("com.clives.indigoplugin.appliancemonitor",
                                  "Appliance Monitor", "1.15.0", {})
        again.deviceStartComm(fridge)
        assert again.cool_hist[150].runs == []
        with open(path + ".bad") as fh:
            assert fh.read() == "{not json"

    def test_deleting_forgets_it(self, plugin, clock, fridge, indigo_mod):
        plug = indigo_mod.devices[300]
        run_for(plugin, clock, fridge, plug, 300, 0.4)
        plugin.deviceDeleted(fridge)
        with open(plugin._cool_path()) as fh:
            assert "150" not in json.load(fh)["devices"]

    def test_save_waits_five_minutes(self, plugin, clock, fridge, indigo_mod):
        plugin._cool_save(force=True)
        stamp = os.path.getmtime(plugin._cool_path())
        os.utime(plugin._cool_path(), (stamp - 100, stamp - 100))
        clock.advance(60)
        plugin._cool_save()
        assert os.path.getmtime(plugin._cool_path()) == stamp - 100
        clock.advance(300)
        plugin._cool_save()
        assert os.path.getmtime(plugin._cool_path()) != stamp - 100

    def test_the_power_state_is_found_or_named(self, plugin, indigo_mod, fridge):
        plug = indigo_mod.devices[300]
        assert plugin._cool_power_key(plug, {"sourceStateKey": ""}) == "power"
        assert plugin._cool_power_key(plug, {"sourceStateKey": "watts"}) is None
        plug.states["powerWatts"] = 1.0
        assert plugin._cool_power_key(plug, {}) == "powerWatts"

    def test_validation(self, plugin, indigo_mod, fridge):
        ok = plugin.validateDeviceConfigUi(dict(COOL_PROPS), "coolingMonitor", 150)
        assert ok[0] is True
        bad = plugin.validateDeviceConfigUi(
            dict(COOL_PROPS, sourceDeviceId="150", harderPercent="5", runThresholdWatts="0",
                 quietMinutes="-3", emailRecipients="nobody"),
            "coolingMonitor", 150)
        assert bad[0] is False
        assert set(bad[2]) == {"sourceDeviceId", "harderPercent", "runThresholdWatts",
                               "quietMinutes", "emailRecipients"}
        named = plugin.validateDeviceConfigUi(dict(COOL_PROPS, sourceStateKey="watts"),
                                              "coolingMonitor", 150)
        assert "sourceStateKey" in named[2]

    def test_washing_machines_are_untouched(self, plugin, appliance):
        plugin.deviceStartComm(appliance)
        assert 100 in plugin.devices and 100 not in plugin.cool_devices

    def test_plug_off_then_on_is_not_taken_for_a_stopped_fridge(self, plugin, clock,
                                                                fridge, indigo_mod):
        plug = indigo_mod.devices[300]
        run_for(plugin, clock, fridge, plug, 2400, 0.4)
        plug.states["onOffState"] = False
        run_for(plugin, clock, fridge, plug, 4 * 3600, 0.0)
        plug.states["onOffState"] = True
        run_for(plugin, clock, fridge, plug, 40, 0.0)      # power a tick behind
        run_for(plugin, clock, fridge, plug, 1800, 90.0)
        titles = [m[1]["msgTitle"] for m in sent(indigo_mod)]
        assert titles == ["The fridge-freezer's plug is off",
                          "The fridge-freezer is switched back on"]
        assert fridge.states["health"] == "learning"

    def test_a_restart_does_not_clear_a_stopped_fridge(self, plugin, plugin_mod, clock,
                                                       fridge, indigo_mod):
        plug = indigo_mod.devices[300]
        run_for(plugin, clock, fridge, plug, 3 * 3600 + 120, 0.4)
        assert fridge.states["health"] == "notRunning"
        plugin.deviceStopComm(fridge)
        clock.advance(180)
        again = plugin_mod.Plugin("com.clives.indigoplugin.appliancemonitor",
                                  "Appliance Monitor", "1.15.0", {})
        again.deviceStartComm(fridge)
        run_for(again, clock, fridge, plug, 600, 0.4)
        assert fridge.states["health"] == "notRunning"
        assert [m[1]["msgTitle"] for m in sent(indigo_mod)] == [
            "The fridge-freezer has not run for 3 hours"]
        assert indigo_mod.trigger.executed == []
        run_for(again, clock, fridge, plug, 100, 80.0)
        assert sent(indigo_mod)[-1][1]["msgTitle"] == "The fridge-freezer is running again"

    def test_a_passing_meter_fault_does_not_repeat_the_alarm(self, plugin, clock,
                                                             fridge, indigo_mod):
        plug = indigo_mod.devices[300]
        run_for(plugin, clock, fridge, plug, 2400, 0.4)
        run_for(plugin, clock, fridge, plug, 2 * 3600 + 60, 75.0)
        assert len(sent(indigo_mod)) == 1
        plug.states["deviceOnline"] = False
        run_for(plugin, clock, fridge, plug, 40, 75.0)
        assert fridge.states["health"] == "meterFault"
        plug.states["deviceOnline"] = True
        run_for(plugin, clock, fridge, plug, 60, 75.0)
        assert fridge.states["health"] == "runningLong"
        assert len(sent(indigo_mod)) == 1
        run_for(plugin, clock, fridge, plug, 60, 0.4)
        assert sent(indigo_mod)[-1][1]["msgTitle"] == "The fridge-freezer's long run has ended"

    def test_a_long_silence_is_told_even_with_meter_messages_off(self, plugin, clock,
                                                                 fridge, indigo_mod):
        plug = indigo_mod.devices[300]
        run_for(plugin, clock, fridge, plug, 1200, 0.4)
        clock.advance(3 * 3600 + 120)
        plugin._cool_tick(fridge)
        assert sent(indigo_mod)[0][1]["msgTitle"] == "The fridge-freezer may have lost power"
        run_for(plugin, clock, fridge, plug, 60, 80.0)
        assert sent(indigo_mod)[-1][1]["msgTitle"] == "The fridge-freezer can be watched again"

    def test_a_sensor_saying_off_is_not_a_plug_switched_off(self, plugin, clock, indigo_mod):
        indigo_mod.RelayDevice = FakeRelay
        meter = FakeDevice(302, "Power sensor", states={"power": 0.4, "onOffState": False})
        meter.lastSuccessfulComm = datetime.fromtimestamp(clock.now)
        dev = FakeDevice(152, "Garage Freezer", props=dict(COOL_PROPS, sourceDeviceId="302"))
        dev.deviceTypeId = "coolingMonitor"
        indigo_mod.devices[152] = dev
        indigo_mod.devices[302] = meter
        indigo_mod.server.plugins["io.thechad.indigoplugin.pushover"] = FakePushoverPlugin()
        plugin.deviceStartComm(dev)
        run_for(plugin, clock, dev, meter, 120, 0.4)
        assert dev.states["health"] == "learning"

    def test_a_meter_fault_does_not_wipe_a_stopped_fridge(self, plugin, clock, fridge,
                                                          indigo_mod):
        plug = indigo_mod.devices[300]
        run_for(plugin, clock, fridge, plug, 3 * 3600 + 120, 0.4)
        assert fridge.states["health"] == "notRunning"
        plug.states["deviceOnline"] = False
        run_for(plugin, clock, fridge, plug, 600, 0.4)
        plug.states["deviceOnline"] = True
        run_for(plugin, clock, fridge, plug, 120, 0.4)
        assert fridge.states["health"] == "notRunning"
        assert [m[1]["msgTitle"] for m in sent(indigo_mod)] == [
            "The fridge-freezer has not run for 3 hours"]
