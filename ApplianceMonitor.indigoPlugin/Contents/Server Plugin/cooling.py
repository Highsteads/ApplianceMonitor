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
# Version:     1.2 (deep review 17-12-2026: one reading over the line never
#              clears "not running"; days spent working harder are never learned
#              as usual; a compressor that never stops is not judged on its run
#              lengths; the clock going back, a meter that froze, the meter
#              swapped and the silence after the plugin's own downtime are all
#              handled; plainer titles)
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
# A compressor that hardly ever stops (an inverter model, which slows down
# rather than switching off) cannot be judged on how long its runs last.
CONTINUOUS_FRACTION = 0.9           # usually on this much of the day
CONTINUOUS_RUN_S = 12 * 3600        # or, while learning, one run this long

PROBLEMS = ("meterFault", "plugOff", "runningLong", "notRunning", "workingHarder")
HEALTH_VALUES = ("learning", "ok") + PROBLEMS
# What was last told about (the notifiedProblem state): a problem, or
# "meterSilent" for a meter fault that has lasted longer than the appliance
# rests, which is told even when the shorter meter fault was told already.
TOLD_KEYS = PROBLEMS + ("meterSilent",)
BASE_KEYS = ("days", "fraction", "runsPerDay", "runSeconds", "longestSeconds",
             "restSeconds")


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


def _day_key(epoch):
    return datetime.fromtimestamp(epoch).date().isoformat()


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
        # Local days ("YYYY-MM-DD") spent working harder than usual. They are
        # left out of the usual pattern, so a lasting fault is never learned
        # as the new normal.
        self.bad_days = set()
        # The last usual pattern learned, used if leaving those days out
        # leaves too few to learn from.
        self.base_hold = None
        # The meter the history was learned from (its device id).
        self.source = None
        # Seconds the clock went back at the last reading, for the plugin to
        # log once. Not saved.
        self.clock_back = 0.0

    # -- persistence -------------------------------------------------

    def to_dict(self):
        return {"runs": [list(r) for r in self.runs],
                "watched": [list(w) for w in self.watched],
                "open": self.open, "openFlags": self.open_flags,
                "lastHealth": self.last_health,
                "badDays": sorted(self.bad_days),
                "baseHold": dict(self.base_hold) if self.base_hold else None,
                "source": self.source}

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
        for d in data.get("badDays") or []:
            try:
                h.bad_days.add(datetime.strptime(str(d), "%Y-%m-%d").date().isoformat())
            except ValueError:
                continue
        hold = data.get("baseHold")
        if isinstance(hold, dict) and _num(hold.get("fraction")) is not None:
            h.base_hold = {k: _num(hold.get(k)) for k in BASE_KEYS}
            h.base_hold["days"] = int(h.base_hold["days"] or 0)
        src = _num(data.get("source"))
        h.source = int(src) if src is not None and src > 0 else None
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

    def trim_after(self, t):
        """Forget everything recorded after `t` (the clock went back past it).
        A run cut at `t` keeps its time but not its length."""
        self.runs = [[s, min(e, t), f | (END_UNKNOWN if e > t else 0)]
                     for s, e, f in self.runs if s <= t]
        self.watched = [[s, min(e, t)] for s, e in self.watched if s <= t]
        if self.open is not None and self.open > t:
            self.open, self.open_flags = None, 0

    def rewind_to(self, t):
        """Take back the watching counted after `t`: the meter stopped
        reporting then, and its last value was read as if it were live."""
        self.watched = [[s, min(e, t)] for s, e in self.watched if s <= t]
        if self.open is not None and self.open > t:
            self.open, self.open_flags = None, 0

    def note_health(self, now, health, base=None):
        """Remember the verdict the plugin acted on. A day spent working
        harder (and the day before, which the last 24 hours also covered) is
        marked so it is never learned as usual."""
        if health == "meterFault":
            return
        self.last_health = health
        if health == "workingHarder":
            self.bad_days.add(_day_key(now))
            self.bad_days.add(_day_key(now - WINDOW_SECONDS))
        if learned(base) and not base.get("held"):
            self.base_hold = {k: base.get(k) for k in BASE_KEYS}

    def observe(self, now, watts, run_watts):
        """Record one good reading. Returns ("started", start), ("ended", run)
        or None. `watts` must be a number; an unreadable meter is not a
        reading and is not passed here."""
        events = []
        last = self.last_watched()
        if last is not None and now < last:
            if last - now <= GAP_SECONDS:
                return None         # a small step back: ignore the reading
            # The clock went back further: what was recorded "in the future"
            # cannot be right, so drop it and carry on watching from now.
            self.trim_after(now)
            self.clock_back = last - now
            last = self.last_watched()
        resumed = last is None or now - last > GAP_SECONDS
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
        oldest = _day_key(cut)
        self.bad_days = {d for d in self.bad_days if d >= oldest}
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
    "days" (how many whole days it has) while still learning.

    A day marked as spent working harder is skipped and does not use up one
    of the `days`, so the pattern comes from the days before the fault. If
    too few are left, the last pattern learned is used ("held").

    "yesterday" says what became of yesterday: "counted", "partWatched",
    "noRun", "problem" or None (not watched at all)."""
    today = datetime.fromtimestamp(now).date()
    fractions, runs, lengths, longest, rests = [], [], [], [], []
    yesterday = None
    looked, back = 0, 0
    while looked < days and back < KEEP_DAYS:
        back += 1
        day = today - timedelta(days=back)
        if day.isoformat() in hist.bad_days:
            if back == 1:
                yesterday = "problem"
            continue
        looked += 1
        start, end = local_day_bounds(day)
        w = hist.window(start, end)
        if w["watched"] < FULL_DAY_FRACTION * (end - start):
            if back == 1 and w["watched"] > 0:
                yesterday = "partWatched"
            continue
        if not w["runs"] and w["on"] < 0.5 * w["watched"]:
            # A whole day with no run at all is a fault (or a meter that sent
            # nothing new), not what the appliance is like: a working fridge
            # or freezer always runs. Counting it would lower "usual" and make
            # the next ordinary day look like hard work. A day spent running
            # without a break (a compressor that never switches off) counts.
            if back == 1:
                yesterday = "noRun"
            continue
        if back == 1:
            yesterday = "counted"
        fractions.append(w["fraction"])
        runs.append(w["runs"] * 86400.0 / (end - start))
        if w["meanRun"] is not None:
            lengths.append(w["meanRun"])
            longest.append(w["longestRun"])
        rests.extend(hist.rests(start, end))
    out = {"days": len(fractions), "yesterday": yesterday}
    if len(fractions) < min_days:
        if hist.bad_days and hist.base_hold and hist.base_hold.get("fraction") is not None:
            held = dict(hist.base_hold)
            held.update({"held": True, "yesterday": yesterday})
            return held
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


def runs_judged(hist, now, base, long_run_minutes=0):
    """Whether the length of a run can be judged. Not for a compressor that
    usually runs 90% of the day or more, and, while learning, not for a run
    that was already going when watching began if the compressor has never
    been seen to stop: an inverter compressor slows down rather than
    switching off, and would otherwise sit in "running too long" for good.
    A long-run limit set by hand is always used."""
    if long_run_minutes and long_run_minutes > 0:
        return True
    if learned(base):
        return base["fraction"] < CONTINUOUS_FRACTION
    if hist.open is not None and hist.open_flags & START_UNKNOWN:
        return any(not r[2] for r in hist.runs)
    return True


def _quiet_facts(hist, now, prev, stretch_start, facts):
    """How long since the compressor last ran, into facts. Returns the
    seconds."""
    last_end = hist.runs[-1][1] if hist.runs else None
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
    return quiet_for


def verdict(hist, now, base, *, plug_on=None, meter_ok=True, prev=None,
            long_run_minutes=0, quiet_minutes=0, harder_percent=40,
            watch_from=None, power_loss=True):
    """(health, facts). health is one of HEALTH_VALUES; facts carries the
    figures the words are built from.

    `prev` is the last verdict that was not "cannot read the meter"
    (History.last_health). A run that was too long stays too long until it
    ends, and no run stays no run until a run has lasted MIN_RUN_SECONDS: a
    restart, a gap in watching or one reading over the line is no evidence
    the fault has gone. Working harder needs a lower bar to clear than to
    set, so it does not come and go on the line.

    `watch_from` is when the plugin began listening (its start): a meter's
    silence is only counted from then, so the plugin's own downtime is never
    taken for the plug going quiet. `power_loss` says the fault is one where
    the plug itself has gone quiet (offline, or nothing new), so a long one
    may mean lost power; other faults (a state missing) are only "not
    watched"."""
    day = hist.window(now - WINDOW_SECONDS, now, now)
    long_s, quiet_s = limits(base, long_run_minutes, quiet_minutes)
    facts = {"day": day, "base": base, "longLimit": long_s, "quietLimit": quiet_s,
             "now": now}
    stretch_start = hist.watched[-1][0] if hist.watched else None
    if not meter_ok:
        seen = hist.last_watched()
        if seen is not None and watch_from is not None:
            seen = max(seen, watch_from)
        silent = (now - seen) if seen is not None else None
        facts["silentFor"] = silent
        facts["silentLong"] = silent is not None and silent >= quiet_s
        facts["powerLoss"] = bool(power_loss)
        return "meterFault", facts
    if plug_on is False:
        return "plugOff", facts
    judged = runs_judged(hist, now, base, long_run_minutes)
    facts["runsJudged"] = judged
    facts["continuous"] = not judged and (
        (learned(base) and base["fraction"] >= CONTINUOUS_FRACTION)
        or (hist.open is not None and now - hist.open >= CONTINUOUS_RUN_S))
    if hist.open is not None:
        running_for = now - hist.open
        if (prev == "notRunning" and stretch_start is not None
                and running_for < MIN_RUN_SECONDS):
            # One reading over the line (a spike, a compressor that tries to
            # start and fails) is not the fridge running again.
            _quiet_facts(hist, now, prev, stretch_start, facts)
            return "notRunning", facts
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
        if judged and (running_for >= limit or prev == "runningLong"):
            return "runningLong", facts
    else:
        if stretch_start is not None:
            quiet_for = _quiet_facts(hist, now, prev, stretch_start, facts)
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


def first_judged(facts):
    """The date working harder can first be judged on, while learning, or
    None: one whole day is added each midnight that is watched for most of
    the day."""
    base = facts.get("base") or {}
    now = facts.get("now")
    if learned(base) or now is None:
        return None
    need = max(1, MIN_BASELINE_DAYS - int(base.get("days") or 0))
    return datetime.fromtimestamp(now).date() + timedelta(days=need)


def say_date(day):
    """'Monday 22 December'."""
    return f"{day.strftime('%A')} {day.day} {day.strftime('%B')}"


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


def told_key(health, facts):
    """What a verdict is recorded as once told (the notifiedProblem state):
    the health, or "meterSilent" for a meter fault that has gone on longer
    than the appliance rests."""
    if health == "meterFault" and (facts or {}).get("silentLong"):
        return "meterSilent"
    return health


def describe(name, health, facts):
    """One plain sentence or two on where the appliance stands, for the
    healthText state and the bottom of every message."""
    day = facts.get("day") or {}
    base = facts.get("base") or {}
    usual = base.get("fraction")
    if health == "meterFault":
        if facts.get("silentLong"):
            if facts.get("powerLoss", True):
                return (f"The {name}'s plug has said nothing for "
                        f"{say_minutes(facts.get('silentFor'))}, far longer than the {name} "
                        f"usually rests, so it may have lost power.")
            return (f"The {name}'s power meter has not been readable for "
                    f"{say_minutes(facts.get('silentFor'))}, so the {name} has not been "
                    f"watched for far longer than it usually rests.")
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
    lead = ""
    if facts.get("continuous"):
        lead = (f"The {name} runs almost without stopping, as a fridge or freezer with an "
                f"inverter compressor does, so how long each run lasts cannot be judged. ")
    if day.get("fraction") is None or day.get("watched", 0) < MIN_WINDOW_WATCHED:
        if health == "learning":
            return lead + _learning_words(name, facts)
        return lead + (f"Nothing is wrong with the {name} that can be seen. The figures for "
                       f"the last day need 20 hours of watching first.")
    runs = day.get("runs", 0)
    now_part = (f"Over the last day the {name} ran {say_percent(day['fraction'])} of the time, "
                f"in {runs} run{'s' if runs != 1 else ''}")
    if usual is None:
        return lead + now_part + ". " + _learning_words(name, facts)
    usual_runs = int(round(base.get("runsPerDay") or 0))
    if usual_runs < 1:
        return lead + now_part + f", against its usual {say_percent(usual)}."
    return lead + (now_part + f", against its usual {say_percent(usual)} in about "
                   f"{usual_runs} run{'s' if usual_runs != 1 else ''}.")


def _learning_words(name, facts):
    """How far learning has got, the day it should finish, and why yesterday
    did not count when it did not."""
    base = facts.get("base") or {}
    got = int(base.get("days") or 0)
    text = (f"Still learning how the {name} usually runs: {got} of the "
            f"{MIN_BASELINE_DAYS} whole days it needs.")
    when = first_judged(facts)
    if when is not None:
        text += f" If all goes well it will be judged from {say_date(when)}."
    why = {
        "partWatched": "it was not watched for most of the day",
        "noRun": "the compressor did not run at all",
        "problem": f"the {name} was working harder than usual",
    }.get(base.get("yesterday"))
    if why:
        text += f" Yesterday was not counted because {why}."
    return text


def message(name, health, prev, facts):
    """(title, body) for a change of health, or None when it is not worth a
    message. `prev` is what was last told about (a TOLD_KEYS value, "" or
    None for none). A problem starting or changing gets one; a problem
    ending gets one saying so; learning turning into OK gets none. A meter
    fault that was told as a long silence is not told again as a short one."""
    key = told_key(health, facts)
    now_bad = health in PROBLEMS
    was_bad = prev in TOLD_KEYS
    detail = describe(name, health, facts)
    if now_bad and key != prev:
        if health == "meterFault":
            if facts.get("silentLong"):
                if facts.get("powerLoss", True):
                    return (f"The {name} may have lost power",
                            detail + " Check it has power and is still cold inside.")
                return (f"The {name} has not been watched for "
                        f"{say_minutes(facts.get('silentFor'))}",
                        detail + " Check the plug is chosen properly and still reporting.")
            if prev == "meterSilent":
                return None
            return (f"Cannot watch the {name}",
                    detail + " Check the plug is powered and still reporting.")
        if health == "plugOff":
            return (f"The {name}'s plug is off",
                    detail + " Switch it back on unless it was turned off on purpose.")
        if health == "runningLong":
            least = "at least " if not facts.get("startKnown", True) else ""
            return (f"The {name} has been running for {least}"
                    f"{say_minutes(facts.get('runningFor'))}",
                    detail + " Check the door is shut properly and nothing is blocking the vent.")
        if health == "notRunning":
            least = "at least " if facts.get("quietAcrossGap") else ""
            return (f"The {name} has not run for {least}{say_minutes(facts.get('quietFor'))}",
                    detail + " It may have stopped cooling, so check it is still cold inside.")
        if health == "workingHarder":
            return (f"The {name} is working harder than usual",
                    detail + " That can mean a door seal letting warm air in, dust on the coils "
                             "at the back, or a warm room.")
    if was_bad and not now_bad:
        if prev == "runningLong":
            if facts.get("continuous"):
                title = f"The {name} runs almost without stopping"
            else:
                title = f"The {name}'s long run has ended"
        elif prev == "notRunning":
            title = f"The {name} is running again"
        elif prev == "plugOff":
            title = f"The {name} is switched back on"
        elif prev in ("meterFault", "meterSilent"):
            title = f"The {name} can be watched again"
        else:
            title = f"The {name} is back to normal"
        return title, detail
    return None
