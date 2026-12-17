#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    programmes.py
# Description: Programme learning for Appliance Monitor. Keeps a per-minute
#              power profile of each finished cycle, groups cycles that look
#              alike into programmes, and matches a cycle still running to the
#              programme it most resembles, so the plugin can say how long is
#              left. Pure Python: no Indigo, so tests run with no hardware.
# Author:      CliveS & Claude Sonnet 5.5
# Date:        10-12-2026
# Version:     1.1 (deep review 17-12-2026: a cycle under ten minutes is not
#              learned; a programme seen once counts as a rival; an unreadable
#              reading is skipped; a full store makes room by dropping the
#              oldest one-off; the profile follows the programme's length;
#              the in-flight trace is checked on load; usual energy shown)
#
# How it works, in plain terms:
#  * While a cycle runs, each power reading is averaged into a one-minute bin.
#  * Bins are compared in blocks of five minutes, so a heater that comes on a
#    couple of minutes earlier or later than last time does not hide a match.
#  * Two blocks differ by |a-b| / (max(a,b) + 30 W), a number from 0 (same) to
#    just under 1 (completely different). The score is the mean over blocks.
#  * A finished cycle that scores below MATCH_MAX against a programme, and has
#    about the same length, joins it. Otherwise it starts a new programme.
#  * A running cycle is matched on the blocks it has so far. A programme is only
#    named when it is clearly the best: a second programme within AMBIGUOUS_GAP
#    of it means "not sure yet", which is honest early in a wash, when every
#    programme begins by filling the drum.

import json
import math
import os

BIN_SECONDS          = 60
BLOCK_BINS           = 5
MATCH_MAX            = 0.35    # score at or below which two profiles are the same programme
AMBIGUOUS_GAP        = 0.05    # runner-up this close to the best means no answer yet
LENGTH_TOLERANCE     = 0.25    # a finished cycle must be within this of the programme's length
MIN_MATCH_BLOCKS     = 2       # blocks a running cycle needs before it is matched (10 min)
MIN_CYCLES_TO_MATCH  = 2       # a programme must have been seen this often to be offered
MAX_PROGRAMMES       = 10      # per appliance; more than this is almost certainly noise
MAX_MISSING_FRACTION = 0.2     # a trace with more gaps than this is not learned from
FLOOR_WATTS          = 30.0    # keeps two near-zero blocks from looking different
MAX_BINS             = 24 * 60 # a profile is never longer than a day
# A cycle shorter than two blocks can never be compared, so it is not learned.
MIN_LEARN_MINUTES    = MIN_MATCH_BLOCKS * BLOCK_BINS
FILE_VERSION         = 1


# ------------------------------------------------------------
# Tracing a cycle
# ------------------------------------------------------------

def add_sample(bins, elapsed_seconds, watts):
    """Average one power reading into its one-minute bin. bins is {str(idx): [sum, n]}.

    A reading that is not a finite number is skipped; a negative one counts as 0 W.
    """
    if elapsed_seconds < 0:
        return
    try:
        watts = float(watts)
    except (TypeError, ValueError):
        return
    if not math.isfinite(watts):
        return
    watts = max(0.0, watts)
    idx = int(elapsed_seconds // BIN_SECONDS)
    if idx >= MAX_BINS:
        return
    cell = bins.setdefault(str(idx), [0.0, 0])
    cell[0] += watts
    cell[1] += 1


def _bin_means(bins):
    out = {}
    for key, cell in bins.items():
        try:
            idx = int(key)
            total, n = float(cell[0]), int(cell[1])
        except (TypeError, ValueError, IndexError):
            continue
        if n > 0:
            out[idx] = total / n
    return out


def finished_profile(bins, minutes):
    """List of mean watts per minute for a finished cycle, or None when too much is missing.

    minutes is the cycle's length. Bins after it (the quiet tail while the plugin
    waited out the end-of-cycle debounce) are dropped. A short gap, such as a
    plugin restart, is filled from the nearest reading; a long one means the
    trace cannot be trusted, so nothing is learned.
    """
    if minutes < 1:
        return None
    means = _bin_means(bins)
    length = min(int(minutes), MAX_BINS)
    present = [i for i in range(length) if i in means]
    if not present or (length - len(present)) > MAX_MISSING_FRACTION * length:
        return None
    out = []
    last = means[present[0]]
    for i in range(length):
        if i in means:
            last = means[i]
        out.append(round(last, 1))
    return out


# ------------------------------------------------------------
# Comparing
# ------------------------------------------------------------

def _blocks(values_by_index, n_bins):
    """Mean of each complete five-minute block; None where fewer than three bins exist."""
    out = []
    for b in range(n_bins // BLOCK_BINS):
        got = [values_by_index[i] for i in range(b * BLOCK_BINS, (b + 1) * BLOCK_BINS)
               if i in values_by_index]
        out.append(sum(got) / len(got) if len(got) >= 3 else None)
    return out


def _profile_blocks(profile):
    """Blocks of a stored profile, counting a short last block when it has 3 or more bins."""
    by_idx = {i: v for i, v in enumerate(profile)}
    out = _blocks(by_idx, len(profile) - (len(profile) % BLOCK_BINS))
    tail = len(profile) % BLOCK_BINS
    if tail >= 3:
        part = profile[len(profile) - tail:]
        out.append(sum(part) / len(part))
    return out


def _score(blocks_a, blocks_b):
    """Mean block difference over the blocks both have, or None if they share none."""
    diffs = []
    for a, b in zip(blocks_a, blocks_b):
        if a is None or b is None:
            continue
        diffs.append(abs(a - b) / (max(a, b) + FLOOR_WATTS))
    if not diffs:
        return None
    return sum(diffs) / len(diffs)


def score_finished(profile, programme):
    """How different a finished cycle is from a programme (0 same, near 1 different)."""
    return _score(_profile_blocks(profile), _profile_blocks(programme["profile"]))


def learnable(minutes, profile=None):
    """Whether a finished cycle is long enough to learn from: two whole blocks."""
    if minutes is None or minutes < MIN_LEARN_MINUTES:
        return False
    if profile is not None and not any(b is not None for b in _profile_blocks(profile)):
        return False
    return True


def length_fits(minutes, programme):
    mean = float(programme.get("minutes") or 0)
    if mean <= 0:
        return False
    return abs(minutes - mean) <= LENGTH_TOLERANCE * mean


# ------------------------------------------------------------
# The store
# ------------------------------------------------------------

def _num(value, minimum=None):
    """A finite float, or None when value is not a usable number (a bool is not)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    if not math.isfinite(value) or (minimum is not None and value < minimum):
        return None
    return value


def clean_programme(prog):
    """A sound copy of a stored programme, or None when any field is malformed."""
    if not isinstance(prog, dict):
        return None
    pid, count = prog.get("id"), prog.get("count")
    if isinstance(pid, bool) or not isinstance(pid, int):
        return None
    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        return None
    minutes = _num(prog.get("minutes"))
    if minutes is None or minutes <= 0:
        return None
    name = prog.get("name")
    if not isinstance(name, str) or not name.strip():
        return None
    profile = prog.get("profile")
    if not isinstance(profile, list) or not profile or len(profile) > MAX_BINS:
        return None
    clean_profile = []
    for v in profile:
        v = _num(v, 0.0)
        if v is None:
            return None
        clean_profile.append(v)
    kwh = _num(prog.get("kwh", 0.0), 0.0)
    kwh_n = prog.get("kwh_n", 0)
    if kwh is None or isinstance(kwh_n, bool) or not isinstance(kwh_n, int) or kwh_n < 0:
        return None
    # When it was last seen (added in 1.1; older files have none, read as 0).
    last = _num(prog.get("last", 0.0), 0.0)
    return {"id": pid, "name": name, "count": count, "minutes": minutes,
            "kwh": kwh, "kwh_n": kwh_n, "profile": clean_profile,
            "last": last if last is not None else 0.0}


def clean_inflight(inflight):
    """A sound copy of a saved in-flight trace, or None when it is malformed."""
    if not isinstance(inflight, dict) or not isinstance(inflight.get("bins"), dict):
        return None
    started = inflight.get("started")
    if isinstance(started, bool) or not isinstance(started, (int, float)):
        return None
    bins = {}
    for key, cell in inflight["bins"].items():
        try:
            idx = int(key)
        except (TypeError, ValueError):
            return None
        if (not isinstance(cell, list) or len(cell) != 2 or idx < 0 or idx >= MAX_BINS
                or _num(cell[0], 0.0) is None or isinstance(cell[1], bool)
                or not isinstance(cell[1], int) or cell[1] < 0):
            return None
        bins[str(idx)] = [float(cell[0]), cell[1]]
    return {"started": started, "bins": bins}


def clean_store(store):
    """Check a store read from the file. Returns (store, dropped).

    A programme with a missing or malformed field is dropped and counted, so one
    bad entry cannot stop the rest, or the appliance, from working. A store that
    is not a dict with a programme list raises ValueError.
    """
    if not isinstance(store, dict) or not isinstance(store.get("programmes"), list):
        raise ValueError("no programme list")
    good, dropped, seen = [], 0, set()
    for prog in store["programmes"]:
        fixed = clean_programme(prog)
        if fixed is None or fixed["id"] in seen:
            dropped += 1
            continue
        seen.add(fixed["id"])
        good.append(fixed)
    next_id = store.get("next_id")
    floor = max([p["id"] for p in good], default=0) + 1
    if isinstance(next_id, bool) or not isinstance(next_id, int) or next_id < floor:
        next_id = floor
    return {"version": FILE_VERSION, "next_id": next_id, "programmes": good}, dropped


def new_store():
    return {"version": FILE_VERSION, "next_id": 1, "programmes": []}


def default_name(programme_id):
    return f"Programme {programme_id}"


def is_default_name(name):
    return str(name).startswith("Programme ") and str(name)[10:].isdigit()


def learn(store, profile, minutes, kwh=None, now=None):
    """Add a finished cycle to the store. Returns (programme, created, matched_before).

    matched_before is the programme's cycle count before this one joined it, so a
    caller can tell a programme it already knew (>= 1) from one it has just made (0).
    A cycle too short to compare (see learnable) is never added: (None, False, 0).
    When the store is full, the programme seen once longest ago and never named
    makes way for the new one; only when there is none is (None, False, 0) returned.
    """
    if not learnable(minutes, profile):
        return None, False, 0
    best, best_score = None, None
    for prog in store["programmes"]:
        if not length_fits(minutes, prog):
            continue
        s = score_finished(profile, prog)
        if s is not None and s <= MATCH_MAX and (best_score is None or s < best_score):
            best, best_score = prog, s
    if best is not None:
        before = best["count"]
        n = best["count"]
        best["minutes"] = (best["minutes"] * n + minutes) / (n + 1)
        old = best["profile"]
        merged = []
        for i in range(max(len(old), len(profile))):
            if i < len(old) and i < len(profile):
                merged.append(round((old[i] * n + profile[i]) / (n + 1), 1))
            elif i < len(old):
                merged.append(old[i])
            else:
                merged.append(profile[i])
        # The profile follows the programme's usual length, not its longest run.
        best["profile"] = merged[:max(1, min(len(merged), int(round(best["minutes"]))))]
        if now is not None:
            best["last"] = float(now)
        if kwh is not None and kwh > 0:
            kn = best.get("kwh_n", 0)
            best["kwh"] = (best.get("kwh", 0.0) * kn + kwh) / (kn + 1)
            best["kwh_n"] = kn + 1
        best["count"] = n + 1
        return best, False, before
    if len(store["programmes"]) >= MAX_PROGRAMMES:
        spare = [p for p in store["programmes"]
                 if p["count"] == 1 and is_default_name(p["name"])]
        if not spare:
            return None, False, 0
        oldest = min(spare, key=lambda p: p.get("last") or 0.0)
        store["programmes"].remove(oldest)
    pid = store["next_id"]
    store["next_id"] = pid + 1
    prog = {
        "id": pid,
        "name": default_name(pid),
        "count": 1,
        "minutes": float(minutes),
        "kwh": float(kwh) if kwh is not None and kwh > 0 else 0.0,
        "kwh_n": 1 if kwh is not None and kwh > 0 else 0,
        "profile": list(profile),
        "last": float(now) if now is not None else 0.0,
    }
    store["programmes"].append(prog)
    return prog, True, 0


def match_running(bins, elapsed_seconds, store):
    """Best programme for a cycle still running, or None when not (yet) clear.

    Returns {"programme", "score", "remaining_minutes", "progress", "confidence"}
    or None. Only programmes seen MIN_CYCLES_TO_MATCH times are offered, but
    every programme counts as a rival: if the closest is one seen only once, or
    any other comes within AMBIGUOUS_GAP of the best, there is no answer yet.
    """
    elapsed_bins = int(elapsed_seconds // BIN_SECONDS)
    if elapsed_bins < MIN_MATCH_BLOCKS * BLOCK_BINS:
        return None
    run_blocks = _blocks(_bin_means(bins), elapsed_bins)
    scored = []
    for prog in store["programmes"]:
        mean = float(prog["minutes"])
        # A cycle already well past a programme's length is not that programme.
        if elapsed_seconds / 60.0 > mean * (1 + LENGTH_TOLERANCE) + BLOCK_BINS:
            continue
        s = _score(run_blocks, _profile_blocks(prog["profile"]))
        if s is not None and s <= MATCH_MAX:
            scored.append((s, prog))
    if not scored:
        return None
    scored.sort(key=lambda item: item[0])
    best_score, best = scored[0]
    if best["count"] < MIN_CYCLES_TO_MATCH:
        return None
    if len(scored) > 1 and scored[1][0] - best_score < AMBIGUOUS_GAP:
        return None
    elapsed_min = elapsed_seconds / 60.0
    mean = float(best["minutes"])
    return {
        "programme":         best,
        "score":             best_score,
        "remaining_minutes": max(0, int(round(mean - elapsed_min))),
        "progress":          max(0, min(99, int(100 * elapsed_min / mean))) if mean > 0 else 0,
        "confidence":        max(0, min(100, int(round(100 * (1 - best_score / MATCH_MAX))))),
    }


def summary(store, limit=240):
    """One line for a dashboard: 'Cottons 40 (5 cycles, about 62 min, about 0.9 kWh); ...'."""
    parts = []
    for prog in store["programmes"]:
        cycles = "1 cycle" if prog["count"] == 1 else f"{prog['count']} cycles"
        energy = ""
        if prog.get("kwh_n", 0) >= 1 and prog.get("kwh", 0) > 0:
            energy = f", about {prog['kwh']:.1f} kWh"
        parts.append(f"{prog['name']} ({cycles}, about {int(round(prog['minutes']))} min{energy})")
    text = "; ".join(parts)
    return text if len(text) <= limit else text[:limit - 3] + "..."


# ------------------------------------------------------------
# The file
# ------------------------------------------------------------

def load_file(path):
    """The whole file as a dict {device id string: {"store": ..., "inflight": ...}}.

    Returns (data, problem). A missing file is normal and gives ({}, None). A file
    that cannot be read is moved aside as <name>.bad so it is kept for inspection,
    and problem says what happened, so the caller can log it.
    """
    if not os.path.exists(path):
        return {}, None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict) or not isinstance(data.get("devices"), dict):
            raise ValueError("not a programmes file")
        return data["devices"], None
    except (OSError, ValueError) as exc:
        aside = path + ".bad"
        try:
            os.replace(path, aside)
            moved = f" The file was kept as {os.path.basename(aside)}."
        except OSError:
            moved = ""
        return {}, f"could not read {os.path.basename(path)} ({exc}); starting with none.{moved}"


def save_file(path, devices):
    """Write the file by writing a neighbour and renaming it, so a crash never half-writes it."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"version": FILE_VERSION, "devices": devices}, fh, allow_nan=False)
    os.replace(tmp, path)
