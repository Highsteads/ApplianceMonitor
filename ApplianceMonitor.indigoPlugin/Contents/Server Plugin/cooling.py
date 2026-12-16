#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    cooling.py
# Description: Fridge and freezer health for Appliance Monitor (1.15.0). Pure
#              logic, no Indigo: it turns a power reading taken every tick into
#              compressor runs, keeps the runs and the time it was watching for
#              35 days, learns the appliance's usual pattern from whole days,
#              and judges whether it is running too long, not running at all,
#              or working harder than usual. The plugin wires it to a device.
# Author:      CliveS & Claude Opus 5.5
# Date:        16-12-2026 16:10 GMT
# Version:     1.1 (review fixes: a gap or a plug switched off never clears or
#              sets a problem by itself; long-run limit from the usual longest
#              run; a meter silent past the quiet limit is a problem)
#
# Why a fridge needs its own watcher: a fridge-freezer's compressor switches
# on and off all day (here about 27 runs a day, on 30% of the time, measured
# 1-15 Dec 2026 on the Utility Room plug). A failing door seal, dust on the
# coils or a weakening compressor makes it run longer and more often, often
# weeks before the food warms. A run that never ends means a door left open;
# no run for hours means it has stopped cooling.
#
# Gaps are kept honestly. Every tick that reads the meter extends a "watched"
# interval; a tick that cannot (meter silent, plugin stopped) leaves a gap, and
# no figure is ever worked out over time that was not watched. A run that was
# already going when watching began, or was still going when it stopped, is
# kept for the on-time but flagged, and left out of run lengths.

from datetime import datetime, timedelta

# How long between two readings still counts as watching without a break.
# The plugin ticks every 20 s; a missed tick or two is not a gap.
GAP_SECONDS = 120

KEEP_DAYS = 35          # history kept
BASELINE_DAYS = 14      # whole days the usual pattern is learned from
MIN_BASELINE_DAYS = 5   # fewer whole days than this and it is still learning
FULL_DAY_FRACTION = 0.9  # a day counts once it was watched for 90% of it
WINDOW_SECONDS = 24 * 3600
MIN_WINDOW_WATCHED = 20 * 3600  # the last-day figure needs 20 of the 24 hours

# A run shorter than this is a blip (a start-up surge, a lamp), not the
# compressor. Only complete runs are tested: a run cut short by a gap is kept.
MIN_RUN_SECONDS = 60

# Bits in a run's flags.
START_UNKNOWN = 1   # already running when watching began
END_UNKNOWN = 2     # still running when watching stopped

# Auto limits, used when a setting is 0.
LONG_RUN_FLOOR_S = 60 * 60          # never warn of a long run under an hour
LONG_RUN_TIMES_USUAL = 4            # ... or under four times the usual run
LONG_RUN_TIMES_LONGEST = 2          # ... or under twice the usual longest run
# The first run after watching starts again (a restart, a gap, the plug back
# on) may be a warm fridge pulling down, which can run for hours.
PULL_DOWN_WINDOW_S = 30 * 60
PULL_DOWN_LIMIT_S = 180 * 60
LONG_RUN_LEARNING_S = 120 * 60      # while learning
QUIET_FLOOR_S = 120 * 60            # never warn of no run under two hours
QUIET_TIMES_USUAL = 4               # ... or under four times the usual rest
QUIET_LEARNING_S = 180 * 60         # while learning
HARDER_MIN_POINTS = 8               # percentage points above usual, at least
HARDER_CLEAR_RATIO = 1.25           # back below this many times usual clears it

PROBLEMS = ("meterFault", "plugOff", "runningLong", "notRunning", "workingHarder")
HEALTH_VALUES = ("learning", "ok") + PROBLEMS


# ------------------------------------------------------------------
# Small helpers
# ------------------------------------------------------------------

def _num(value, default=None):
    """A finite float, or default. Never raises."""
    try:
        f = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if f != f or f in (float("inf"), float("-inf")):
        return default
    return f


def _median(values):
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    n = len(vals)
    mid = n // 2
    return vals[mid] if n % 2 else (vals[mid - 1] + vals[mid]) / 2.0


def _overlap(a0, a1, b0, b1):
    """Seconds two intervals share."""
    return max(0.0, min(a1, b1) - max(a0, b0))


def local_day_bounds(day):
    """(start, end) epochs of a local calendar day (a date). Handles the two
    days a year the clocks change, which are 23 and 25 hours long."""
    start = datetime(day.year, day.month, day.day).timestamp()
    nxt = day + timedelta(days=1)
    end = datetime(nxt.year, nxt.month, nxt.day).timestamp()
    return start, end


# ------------------------------------------------------------------
# History: the runs and the time spent watching
# ------------------------------------------------------------------

class History:
    """Compressor runs and watched time for one appliance.

    runs:    [[start, end, flags], ...], oldest first, closed runs only.
    watched: [[start, end], ...], oldest first, never overlapping.
    open:    start of the run in progress, or None; open_flags its flags.
    """

    def __init__(self):
        self.runs = []
        self.watched = []
        self.open = None
        self.open_flags = 0
        # The last verdict that was not "cannot read the meter": a problem
        # stays until a reading says otherwise, not until a gap hides it.
        self.last_health = None

    # -- persistence -------------------------------------------------

    def to_dict(self):
        return {"runs": [list(r) for r in self.runs],
                "watched": [list(w) for w in self.watched],
                "open": self.open, "openFlags": self.open_flags,
                "lastHealth": self.last_health}

    @classmethod
    def from_dict(cls, data):
        """Rebuild from a saved dict. Anything damaged is dropped, never
        raised: a bad entry costs one run, not the appliance's history."""
        h = cls()
        if not isinstance(data, dict):
            return h
        for r in data.get("runs") or []:
            if isinstance(r, (list, tuple)) and len(r) >= 2:
                s, e = _num(r[0]), _num(r[1])
                flags = int(_num(r[2], 0)) if len(r) > 2 else 0
                if s is not None and e is not None and e >= s:
                    h.runs.append([s, e, flags & 3])
        for w in data.get("watched") or []:
            if isinstance(w, (list, tuple)) and len(w) == 2:
                s, e = _num(w[0]), _num(w[1])
                if s is not None and e is not None and e >= s:
                    h.watched.append([s, e])
        h.runs.sort(key=lambda r: r[0])
        h.watched.sort(key=lambda w: w[0])
        merged = []
        for w in h.watched:
            if merged and w[0] <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], w[1])
            else:
                merged.append(w)
        h.watched = merged
        h.open = _num(data.get("open"))
        h.open_flags = int(_num(data.get("openFlags"), 0)) & 3
        last = data.get("lastHealth")
        h.last_health = last if last in HEALTH_VALUES and last != "meterFault" else None
        # An open run can only belong to the last watched stretch.
        if h.open is not None and (not h.watched or h.open > h.watched[-1][1] + 1):
            h.open, h.open_flags = None, 0
        return h

    # -- what the plugin calls each tick -----------------------------

    def last_watched(self):
        return self.watched[-1][1] if self.watched else None

    def _close_open(self, end, extra_flags=0):
        start, flags = self.open, self.open_flags | extra_flags
        self.open, self.open_flags = None, 0
        if start is None or end < start:
            return None
        if not flags and end - start < MIN_RUN_SECONDS:
            return None             # a blip
        run = [start, end, flags]
        self.runs.append(run)
        return run

    def observe(self, now, watts, run_watts):
        """Record one good reading. Returns ("started", start), ("ended", run)
        or None. `watts` must be a number; an unreadable meter is not a
        reading and is not passed here."""
        events = []
        last = self.last_watched()
        resumed = last is None or now - last > GAP_SECONDS
        if last is not None and now < last:
            return None             # the clock went back: ignore the reading
        if resumed:
            if self.open is not None:
                # It was running when watching stopped; when it stopped
                # running is unknown, so end it at the last sight of it.
                run = self._close_open(last, END_UNKNOWN)
                if run:
                    events.append(("ended", run))
            self.watched.append([now, now])
        else:
            self.watched[-1][1] = now
        if watts >= run_watts:
            if self.open is None:
                self.open = now
                self.open_flags = START_UNKNOWN if resumed else 0
                events.append(("started", now))
        elif self.open is not None:
            run = self._close_open(now)
            if run:
                events.append(("ended", run))
        return events[-1] if events else None

    def prune(self, now, keep_days=KEEP_DAYS):
        cut = now - keep_days * 86400
        self.runs = [r for r in self.runs if r[1] >= cut]
        kept = []
        for w in self.watched:
            if w[1] < cut:
                continue
            kept.append([max(w[0], cut), w[1]])
        self.watched = kept

    # -- figures -----------------------------------------------------

    def window(self, start, end, now=None):
        """Figures for [start, end). The run in progress counts up to `now`
        (default `end`) for on-time, and is not a finished run."""
        now = end if now is None else now
        watched = sum(_overlap(w[0], w[1], start, end) for w in self.watched)
        on = 0.0
        lengths = []
        starts = 0
        for s, e, flags in self.runs:
            if e < start or s >= end:
                continue
            on += _overlap(s, e, start, end)
            if start <= s < end:
                starts += 1
                if not flags:
                    lengths.append(e - s)
        if self.open is not None and self.open < end:
            # Only up to the last reading: time since is not watched.
            seen_to = min(now, end, self.last_watched() or now)
            on += _overlap(self.open, seen_to, start, end)
            if self.open >= start:
                starts += 1
        on = min(on, watched) if watched else 0.0
        return {
            "watched": watched,
            "on": on,
            "fraction": (on / watched) if watched > 0 else None,
            "runs": starts,
            "meanRun": (sum(lengths) / len(lengths)) if lengths else None,
            "longestRun": max(lengths) if lengths else None,
        }

    def rests(self, start, end):
        """Lengths of the gaps between two complete runs that both started
        inside [start, end) and with no break in watching between them."""
        out = []
        runs = [r for r in self.runs if start <= r[0] < end]
        for a, b in zip(runs, runs[1:]):
            if a[2] & END_UNKNOWN or b[2] & START_UNKNOWN:
                continue
            gap = b[0] - a[1]
            if gap <= 0:
                continue
            if any(w[0] <= a[1] and w[1] >= b[0] for w in self.watched):
                out.append(gap)
        return out


# ------------------------------------------------------------------
# The usual pattern
# ------------------------------------------------------------------

def baseline(hist, now, days=BASELINE_DAYS, min_days=MIN_BASELINE_DAYS):
    """The appliance's usual pattern from the last `days` whole days before
    today that were watched for most of the day, or a dict with only
    "days" (how many whole days it has) while still learning."""
    today = datetime.fromtimestamp(now).date()
    fractions, runs, lengths, longest, rests = [], [], [], [], []
    for back in range(1, days + 1):
        day = today - timedelta(days=back)
        start, end = local_day_bounds(day)
        w = hist.window(start, end)
        if w["watched"] < FULL_DAY_FRACTION * (end - start):
            continue
        if not w["runs"]:
            # A whole day with no run at all is a fault (or a meter that sent
            # nothing new), not what the appliance is like: a working fridge
            # or freezer always runs. Counting it would lower "usual" and make
            # the next ordinary day look like hard work.
            continue
        fractions.append(w["fraction"])
        runs.append(w["runs"] * 86400.0 / (end - start))
        if w["meanRun"] is not None:
            lengths.append(w["meanRun"])
            longest.append(w["longestRun"])
        rests.extend(hist.rests(start, end))
    out = {"days": len(fractions)}
    if len(fractions) < min_days:
        return out
    out.update({
        "fraction": _median(fractions),
        "runsPerDay": _median(runs),
        "runSeconds": _median(lengths),
        "longestSeconds": _median(longest),
        "restSeconds": _median(rests),
    })
    return out


def learned(base):
    return bool(base) and base.get("fraction") is not None


# ------------------------------------------------------------------
# The verdict
# ------------------------------------------------------------------

def limits(base, long_run_minutes=0, quiet_minutes=0):
    """(long run seconds, quiet seconds): a setting above 0 wins, otherwise
    worked out from the usual pattern, or a fixed figure while learning."""
    if long_run_minutes and long_run_minutes > 0:
        long_s = long_run_minutes * 60.0
    elif learned(base) and base.get("runSeconds"):
        long_s = max(LONG_RUN_FLOOR_S, LONG_RUN_TIMES_USUAL * base["runSeconds"],
                     LONG_RUN_TIMES_LONGEST * (base.get("longestSeconds") or 0))
    else:
        long_s = LONG_RUN_LEARNING_S
    if quiet_minutes and quiet_minutes > 0:
        quiet_s = quiet_minutes * 60.0
    elif learned(base) and base.get("restSeconds"):
        quiet_s = max(QUIET_FLOOR_S, QUIET_TIMES_USUAL * base["restSeconds"])
    else:
        quiet_s = QUIET_LEARNING_S
    return long_s, quiet_s


def verdict(hist, now, base, *, plug_on=None, meter_ok=True, prev=None,
            long_run_minutes=0, quiet_minutes=0, harder_percent=40):
    """(health, facts). health is one of HEALTH_VALUES; facts carries the
    figures the words are built from.

    `prev` is the last verdict that was not "cannot read the meter"
    (History.last_health). A run that was too long stays too long until it
    ends, and no run stays no run until one starts: a restart or a gap in
    watching restarts the clocks but is no evidence the fault has gone.
    Working harder needs a lower bar to clear than to set, so it does not
    come and go on the line."""
    day = hist.window(now - WINDOW_SECONDS, now, now)
    long_s, quiet_s = limits(base, long_run_minutes, quiet_minutes)
    facts = {"day": day, "base": base, "longLimit": long_s, "quietLimit": quiet_s}
    stretch_start = hist.watched[-1][0] if hist.watched else None
    if not meter_ok:
        seen = hist.last_watched()
        silent = (now - seen) if seen is not None else None
        facts["silentFor"] = silent
        facts["silentLong"] = silent is not None and silent >= quiet_s
        return "meterFault", facts
    if plug_on is False:
        return "plugOff", facts
    if hist.open is not None:
        running_for = now - hist.open
        if (prev == "runningLong" and hist.open_flags & START_UNKNOWN and hist.runs
                and hist.runs[-1][2] & END_UNKNOWN):
            # Running before the gap and still running after it: say how long
            # since it was first seen running, as "at least".
            running_for = now - hist.runs[-1][0]
        facts["runningFor"] = running_for
        facts["startKnown"] = not (hist.open_flags & START_UNKNOWN)
        limit = long_s
        if (not long_run_minutes and stretch_start is not None
                and hist.open - stretch_start < PULL_DOWN_WINDOW_S):
            limit = max(limit, PULL_DOWN_LIMIT_S)
        facts["longLimit"] = limit
        if running_for >= limit or prev == "runningLong":
            return "runningLong", facts
    else:
        last_end = hist.runs[-1][1] if hist.runs else None
        if stretch_start is not None:
            if prev == "notRunning" and last_end is not None:
                # Still no run: count from the last one, across the gap.
                since = last_end
            elif last_end is not None:
                since = max(last_end, stretch_start)
            else:
                since = stretch_start
            quiet_for = now - since
            facts["quietFor"] = quiet_for
            facts["quietSinceRun"] = last_end is not None and since == last_end
            facts["quietAcrossGap"] = last_end is not None and last_end < stretch_start
            if quiet_for >= quiet_s or prev == "notRunning":
                return "notRunning", facts
    if learned(base) and day["watched"] >= MIN_WINDOW_WATCHED and day["fraction"] is not None:
        usual = base["fraction"]
        ratio = 1.0 + max(0, harder_percent) / 100.0
        bar = max(usual * ratio, usual + HARDER_MIN_POINTS / 100.0)
        if prev == "workingHarder":
            bar = min(bar, max(usual * HARDER_CLEAR_RATIO, usual + HARDER_MIN_POINTS / 200.0))
        if day["fraction"] >= bar:
            return "workingHarder", facts
    return ("ok" if learned(base) else "learning"), facts


# ------------------------------------------------------------------
# Words (ASCII only; no pound signs needed here)
# ------------------------------------------------------------------

def say_minutes(seconds):
    """'about 17 minutes', '1 hour and 20 minutes', '3 hours'."""
    m = int(round((seconds or 0) / 60.0))
    if m < 60:
        return f"{m} minute{'s' if m != 1 else ''}"
    h, m = divmod(m, 60)
    hours = f"{h} hour{'s' if h != 1 else ''}"
    if m == 0 or h >= 4:
        return hours
    return f"{hours} and {m} minute{'s' if m != 1 else ''}"


def say_percent(fraction):
    return f"{int(round((fraction or 0) * 100))}%"


def short_status(health, facts):
    """The few words shown as the device's state in Indigo's device list."""
    base = facts.get("base") or {}
    if health == "learning":
        return f"Learning ({base.get('days', 0)} of {MIN_BASELINE_DAYS} days)"
    return {
        "ok": "OK",
        "meterFault": "Cannot read the meter",
        "plugOff": "Plug switched off",
        "runningLong": "Running for too long",
        "notRunning": "Not running",
        "workingHarder": "Working harder than usual",
    }.get(health, str(health))


def describe(name, health, facts):
    """One plain sentence or two on where the appliance stands, for the
    healthText state and the bottom of every message."""
    day = facts.get("day") or {}
    base = facts.get("base") or {}
    usual = base.get("fraction")
    if health == "meterFault":
        if facts.get("silentLong"):
            return (f"The {name}'s plug has said nothing for {say_minutes(facts.get('silentFor'))}, "
                    f"longer than the {name} ever rests, so it may have lost power.")
        return f"The {name}'s power meter cannot be read, so it is not being watched."
    if health == "plugOff":
        return f"The {name}'s plug is switched off, so it is not cooling."
    if health == "runningLong":
        tail = ""
        if base.get("runSeconds"):
            tail = f" It usually runs for about {say_minutes(base['runSeconds'])} at a time."
        start = "at least " if not facts.get("startKnown", True) else ""
        return (f"The {name} has been running without a break for "
                f"{start}{say_minutes(facts.get('runningFor'))}.{tail}")
    if health == "notRunning":
        tail = ""
        if base.get("restSeconds"):
            tail = f" It usually rests for about {say_minutes(base['restSeconds'])} between runs."
        what = "since it last ran" if facts.get("quietSinceRun") else "since watching began"
        least = "at least " if facts.get("quietAcrossGap") else ""
        return (f"The {name} has not switched on for "
                f"{least}{say_minutes(facts.get('quietFor'))} {what}.{tail}")
    if day.get("fraction") is None or day.get("watched", 0) < MIN_WINDOW_WATCHED:
        if health == "learning":
            return (f"Still learning how the {name} usually runs: "
                    f"{base.get('days', 0)} of the {MIN_BASELINE_DAYS} whole days it needs.")
        return (f"Nothing is wrong with the {name} that can be seen. The figures for the "
                f"last day need 20 hours of watching first.")
    runs = day.get("runs", 0)
    now_part = (f"Over the last day the {name} ran {say_percent(day['fraction'])} of the time, "
                f"in {runs} run{'s' if runs != 1 else ''}")
    if usual is None:
        return (now_part + f". Still learning what is usual for it: "
                f"{base.get('days', 0)} of the {MIN_BASELINE_DAYS} whole days it needs.")
    usual_runs = int(round(base.get("runsPerDay") or 0))
    return (now_part + f", against its usual {say_percent(usual)} in about "
            f"{usual_runs} run{'s' if usual_runs != 1 else ''}.")


def message(name, health, prev, facts):
    """(title, body) for a change of health, or None when it is not worth a
    message. `prev` is the problem last told about ("" or None for none). A
    problem starting or changing gets one; a problem ending gets one saying
    so; learning turning into OK gets none."""
    now_bad = health in PROBLEMS
    was_bad = prev in PROBLEMS
    detail = describe(name, health, facts)
    if now_bad and health != prev:
        if health == "meterFault":
            if facts.get("silentLong"):
                return (f"The {name} may have lost power",
                        detail + " Check it has power and is still cold inside.")
            return (f"Cannot watch the {name}",
                    detail + " Check the plug is powered and still reporting.")
        if health == "plugOff":
            return (f"The {name}'s plug is off",
                    detail + " Switch it back on unless it was turned off on purpose.")
        if health == "runningLong":
            return (f"The {name} has been running for {say_minutes(facts.get('runningFor'))}",
                    detail + " Check the door is shut properly and nothing is blocking the vent.")
        if health == "notRunning":
            return (f"The {name} has not run for {say_minutes(facts.get('quietFor'))}",
                    detail + " It may have stopped cooling, so check it is still cold inside.")
        if health == "workingHarder":
            return (f"The {name} is working harder than usual",
                    detail + " That can mean a door seal letting warm air in, dust on the coils "
                             "at the back, or a warm room.")
    if was_bad and not now_bad:
        if prev == "runningLong":
            title = f"The {name} has stopped running"
        elif prev == "notRunning":
            title = f"The {name} is running again"
        elif prev == "plugOff":
            title = f"The {name} is switched back on"
        elif prev == "meterFault":
            title = f"The {name} can be watched again"
        else:
            title = f"The {name} is back to normal"
        return title, detail
    return None
