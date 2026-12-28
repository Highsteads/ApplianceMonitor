#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    plugin.py
# Description: Appliance Monitor - detect cycle start/end on appliances metered
#              by a power-monitoring device (e.g. Shelly). Sends Pushover
#              notifications directly and also fires three Indigo custom
#              events: cycleStarted, doorReady, socketReminder.
# Author:      CliveS & Claude Opus 5, Claude Opus 5.5, Claude Fable 5.2, Claude Sonnet 5.5; Claude Opus 5.6 (1.16.1)
# Date:        28-12-2026
# Version:     1.16.2
#
# v1.16.0 (17-12-2026): deep review fixes (65 confirmed findings, batches A
#   and B, merged) and new actions. Fridge: a run must last a minute to end
#   "Not running", so one blip no longer gives "running again" then "has not
#   run" again; days spent working harder are not learned as normal; a
#   compressor that hardly stops is not judged on run length; meter silence
#   counts only while the plugin runs; Send by Pushover and a meter online
#   state key (online words read as online). Appliances: a blank, unreadable
#   or non-finite power reading is an "unreadable power" fault, never 0 W, so
#   it cannot end a wash early; a red meter fault clears after a restart once
#   the meter reads; doorWait needs two readings to start a cycle; a kWh
#   counter that falls mid-cycle leaves the energy unrecorded; a long stop
#   mid-cycle makes the length unknown and late door or socket reminders are
#   dropped; off takes about a minute while finishing or waiting for the door.
#   New: Finish Cycle Now action, Programme Recognised and Nearly Finished
#   events, cycleElapsedMinutes, cycle and month counts with kWh and cost,
#   notify-on-overrun option. Cycles under ten minutes are not learned as
#   programmes. Also (rivals' small features, each off by default): quiet
#   hours that hold finished/door/empty-it notices (the Mac's zone, crosses
#   midnight, kept in heldNotice across restarts); Mark as Emptied action and
#   menu, and empty-it reminders without a door sensor; almost-done and
#   programme-recognised notices with the finish time; rejoin a restart within
#   N minutes into the same cycle; a cycle cut short by power loss recorded as
#   interrupted; Show All Appliances menu and a Plugin Info summary line. Built
#   from rivals' descriptions only, no rival code copied. Full notes in
#   docs/changelog.md.
#
# v1.15.0 (16-12-2026): fridge and freezer health. A new device type,
#   Fridge or Freezer Monitor (coolingMonitor), watches a fridge or freezer's
#   plug, counts the compressor's runs, learns what is usual from whole days
#   and says when it runs far too long, stops running, works harder than usual,
#   or its plug is switched off. Logic in cooling.py; history in
#   Preferences/Plugins/<bundle id>/cooling.json. New events coolingProblem and
#   coolingRecovered; Send Test Notification works on it too. Washing machines
#   and the rest are unchanged. Full notes in docs/changelog.md.
#
# v1.14.0 (10-12-2026): programme learning with time remaining, and a door
# sensor. Both are off until their settings are filled in, so an existing
# appliance behaves exactly as before.
# * LEARN PROGRAMMES (new tick box). Each cycle's power is averaged into a
#   one-minute profile (programmes.py). A finished cycle that looks like a
#   programme already known joins it, otherwise it starts a new one ("Programme
#   3", renamed with the Name Programme action). A programme seen twice is then
#   recognised while a later cycle runs, which gives the states programmeName,
#   minutesRemaining, expectedFinishAt, progressPercent and programmeConfidence,
#   and the finished message names it. Profiles live in
#   Preferences/Plugins/<bundle id>/programmes.json. A cycle whose trace has a
#   long gap (a restart part-way through) is not learned from.
# * DOOR SENSOR (new settings). Name a contact sensor on the appliance's door.
#   The plugin shows doorState, notes when the door is opened after a finished
#   cycle (event Load Emptied, state loadEmptied), and can repeat a reminder to
#   empty it (event and alert Unload Reminder) until the door is opened.
# NOT SEEN ON A REAL CYCLE YET. The profile fixtures come from the washing
# machine plug's SQL Logger history of 07-12-2026; the door sensor is built
# from the documents and contract tests alone.
#
# v1.13.0 (28-11-2026): a cycle can be priced at what the house's energy cost
# while it ran. Two new optional settings name the running totals an energy
# manager publishes (SigenEnergyManager 5.149.0: house_energy_kwh_total and
# house_energy_cost_gbp_total); they are read at cycle start and end, and the
# rate is the change in pounds over the change in kWh, so battery energy is
# priced at what charging it cost and solar is free. Checked before use (the
# house must have used at least half what the appliance did, no more than
# 25 kW worth, totals never falling, 0-200p); otherwise the rate variable is
# used as before. New states lastCycleRateBasis, cycleHouseKwhStart and
# cycleHouseCostStart. Found 28-11-2026: a 1.098 kWh wash on battery energy
# bought at 15.47p was priced at the 25.63p grid rate.
#
# v1.12.1 (10-11-2026): the finished-cycle message mentions the door only for
# an appliance with a door lock, which is one whose door-ready delay is above
# 0. With 0 (or a blank or unreadable delay) it says only that the cycle has
# finished. Where it does mention the door it now says "The door should be
# unlocked now.", because the alert goes out after the delay has passed and
# "unlocking now" was no longer true. The rate-variable example in the device
# dialog is a neutral name ("electricity_rate_p").
# A whole-number setting holding "inf" now falls back like any other unreadable
# value instead of raising (_i catches OverflowError).
#
# v1.12.0 (10-11-2026): every message the plugin sends is now a plain sentence.
# "Washing Machine Appliance Monitoring: cycle complete after 62 min (dash) door
# unlocking now. Used 0.99 kWh." becomes "The washing machine has finished after
# 62 minutes and used about 1 kWh. The door is unlocking now." New friendlyName
# setting (blank = worked out from the device name, trailing "Appliance
# Monitor(ing)" dropped). Minutes, kWh, money and clock times are said as a
# person says them; unmeasured figures are left out; the cost is added only
# when a rate was really available. The socket reminder says when the cycle
# finished, so two in one day no longer read the same. Default titles name the
# appliance ("Washing machine finished"); a typed title still wins. The wording
# is built by module-level _build_message and friends, ASCII in the source.
# A worked-out name keeps a brand or model in capitals ("LG washer"), whole
# pounds read without ".00", and a figure that is not a real number (or a
# wording failure of any kind) is left out or falls back to a plain sentence
# from _plain_message, so the message is still sent.
#
# v1.11.0 (27-09-2026): a power-meter fault now stays on the device until the
# meter reads properly again. Every state write goes through _write_state,
# which passes clearErrorState=False, because Indigo's default wiped the red
# error on the next write (the Reset Appliance to Idle action did it) and the
# latched fault never set it again, so Device Health Monitor stopped seeing it.
#
# v1.10.0 (27-09-2026): a Meter online state key the meter does not have is
# ACCEPTED at save time and ignored (one INFO note when the dialog is saved),
# as the dialog help always promised. 1.9.0-1.9.3 refused it, and since the
# field defaults to ShellyDirect's deviceOnline that blocked every other
# meter's owner from saving a new appliance until they cleared it.
#
# v1.9.1 (28-07-2026): ORDERING FIX to the v1.9.0 freshness check, found within
# hours by testing against real hardware once the metering plugs came back.
# The silence check ran BEFORE the online check, so a meter that honestly
# reports itself offline — and is therefore also silent — raised "meter silent"
# and returned, blocking the transition to "off". The appliance stayed stuck in
# its previous state with any socket reminder still pending. A live plug that
# had been off the network for 13 hours was exactly that shape.
# Silence is now only judged while the meter CLAIMS to be online, which is the
# anomaly the check was written for; a reported offline goes down the older and
# better path. Latent in 1.9.0 for anyone who had not set sourceStaleMinutes,
# which is off by default, so nobody was affected in practice.
# Also live-verified this session: both new actions end to end (a real Pushover
# delivered, the state left untouched, the delivered count honest) and the
# source-back-online recovery. The two threshold features remain contract-tested
# only — setting them needs the config dialog.
#
# v1.9.0 (27-07-2026): the four things the deep review deliberately left as
# features rather than defects. Every one is off by default, so an existing
# appliance behaves exactly as it did until someone opts in.
#
# * STUCK-CYCLE WATCHDOG. A meter pinned above the run threshold leaves the
#   appliance reading "running" for ever: the cycle never ends, no door-ready
#   alert ever follows, and nothing looks wrong. New maxCycleMinutes fires the
#   new cycleOverrun event ONCE, and warns naming the elapsed time. It does NOT
#   end the cycle — a cycle that never really finished has no honest duration,
#   peak or energy, and inventing one would put a fabricated figure into the
#   history and the cost. Checked in "finishing" too, because a meter
#   oscillating around the idle threshold flips between the two for ever
#   without either ageing out.
# * SOURCE FRESHNESS. A meter can stop reporting without ever saying it is
#   offline, and the appliance then looks idle for ever. New sourceStaleMinutes
#   raises the existing latched fault instead. It prefers lastSuccessfulComm
#   and falls back to lastChanged, because a meter that writes only a CHANGED
#   value legitimately looks silent whenever the appliance is idle — which is
#   also why it ships off.
# * CONFIGURABLE ONLINE STATE. The offline check was hardcoded to
#   ShellyDirect's `deviceOnline`, so for any other meter it silently never
#   fired. New sourceOnlineStateKey; an absent or blank key means "no opinion"
#   and the appliance counts as online, which is the old behaviour exactly. A
#   key the meter does not have is now refused when the dialog is saved.
# * TWO ACTIONS. Reset Appliance to Idle gets you out of a stuck cycle without
#   editing states, recording nothing for the abandoned cycle. Send Test
#   Notification proves Pushover and email work without waiting for a wash, and
#   reports how many recipients each channel actually reached — _send_pushover
#   and _send_email now return a delivered count rather than nothing.
#
# Tests 160 -> 218, including the areas the review left uncovered: the menu
# handlers and the Pushover recipient de-dupe. NOT EXERCISED AGAINST REAL
# HARDWARE — both source plugs have been off the network since 24-07-2026, so
# every new path here rests on the contract tests alone.
#
# v1.8.2 (21-07-2026): shared plugin_utils.py refreshed to v1.3 — the
# estate-wide propagation of the four Appliance Monitor deep-review fixes.
# * install_timestamp_filter() is idempotent — a second call used to stack a
#   second filter, so every log line came out with two timestamps.
# * `import indigo` is soft, so the module imports outside the Indigo host and
#   can be exercised by offline tests.
# * A malformed log call keeps its arguments in the log instead of dropping
#   them, so a %-placeholder mismatch is visible.
# * New shared as_bool() — a pref re-serialised as the string "false" is
#   truthy, which is exactly the wrong answer.
# The shared copy also picked up the Device Activity Monitor docstring
# corrections, so this bundle's copy changed too.
#
# v1.8.1 (21-07-2026): Deep-review batch 3 — the lows.
# * plugin_utils bumped to 1.3: install_timestamp_filter() is idempotent (a
#   second call used to double-stamp every log line), `import indigo` is soft
#   so the module can be imported offline, and a malformed log call keeps its
#   arguments in the log instead of losing them. That file is SHARED across
#   every CliveS plugin, so the same three fixes need propagating.
# * A malformed email recipient is refused when the settings are saved rather
#   than failing once per notification forever.
# * The door-ready delay is measured from the moment power actually stopped,
#   not from the end of the debounce window. The dialog now says so.
#
# v1.8.0 (21-07-2026): Deep-review batch 3 — the mediums.
# * A cycle is no longer thrown away when the meter goes offline while the
#   plugin is waiting out the end-of-cycle debounce. The duration, peak and
#   energy are written first, then the appliance moves to "off".
# * A missing or deleted source device used to log the same error every 20
#   seconds forever. It is now logged once on entry, repeated at most hourly,
#   marks the appliance device red in the Indigo device list, and clears with
#   a single line when the meter comes back.
# * A mistyped power state name behaved exactly like a meter reading 0 W, so
#   the appliance simply never ran and nothing was ever logged. Both state
#   names are now checked when the config dialog is saved, and a key that
#   disappears at runtime raises the same one-shot fault.
# * A cycle spanning midnight on a daily kWh counter used to swallow the whole
#   reading behind a debug-only line. It now warns for real and reports the
#   energy as unmeasured rather than as a confident 0.000 kWh, so no cost is
#   invented from it.
# * A trigger saved without an appliance chosen quietly fired for EVERY
#   appliance. It is now rejected when the trigger is saved, and an existing
#   one warns once and fires for nothing.
# * One deleted or broken trigger no longer swallows the Pushover, the email
#   and the rest of that appliance's tick.
# * Pushover user keys and email addresses are masked in the log. A Pushover
#   user key is a credential, and event logs get pasted into forum posts.
#
# v1.7.1 (21-07-2026): Deep-review batch 2 — first test suite (87 tests,
# tests/ at the repo root, no Indigo or hardware needed). Writing it found
# two real defects in v1.7.0, both fixed here:
# * validateDeviceConfigUi refused a device whose new optional minimums were
#   absent, which is every device upgraded from an earlier version — it
#   blocked saving the config dialog. Missing/blank now reads as 0 (off).
# * The cycle-energy ceiling was derived from a duration of 0 when the start
#   time was UNKNOWN, collapsing the ceiling and rejecting real cycles. An
#   unknown duration now falls back to the absolute cap.
#
# v1.7.0 (21-07-2026): TRUST NOTHING FROM THE METER. Deep-review batch 1.
# * Cycle energy is now bounded by physics. A cycle cannot use more than its
#   peak draw sustained for its whole duration, so an absurd delta from a
#   glitching source meter is rejected with a WARNING instead of being stored,
#   costed and pushed to the user. Live case: a source reporting a lifetime
#   total in a "today" counter recorded 3446.586 kWh for a 3-minute, 5.2 W
#   cycle, armed to notify "~£912" once a rate variable was configured.
# * Costing is skipped outright whenever the energy figure was not believable,
#   and the import rate must now fall in a sane pence/kWh band.
# * In-flight cycle metrics (peak watts, energy baseline) are now device states
#   as well as in-memory, so a restart part-way through a cycle no longer
#   reports 0.000 kWh and a partial peak.
# * A cycle needs two consecutive above-threshold ticks to start, and can be
#   discarded on completion by new per-appliance minimums (minCycleMinutes,
#   minCyclePeakWatts, both default 0 = off), so a standby blip no longer
#   fires three notifications.
# * log() now maps its level name to a real logging level. Indigo silently
#   ignores a STRING level, so every warning this plugin raised had been
#   logging as a plain Info line.
# * A mistyped energy state key now warns instead of failing silently forever,
#   and the socket reminder must be later than the door-ready delay.
#
# v1.6.0 (15-06-2026): EMAIL ENABLE/SILENCE TOGGLE. New per-appliance
# ConfigUI checkbox emailEnabled (default True). When unticked, the email
# recipients stay saved on the device but NO email is sent — so the email
# channel can be kept on file as a dormant fallback without double-notifying
# alongside Pushover. _send_email returns early when the box is unticked.
# Defaults True so existing installs that rely on emailRecipients are
# unaffected. Read live from pluginProps, so no restart needed.
#
# v1.5.0 (15-06-2026): EXTRA PUSHOVER RECIPIENTS. New optional per-appliance
# ConfigUI field pushoverAlsoNotify — a comma-separated list of additional
# Pushover user keys (or a delivery-group key). Each gets an identical copy
# of every alert ON TOP OF the primary recipient (the override token if set,
# otherwise the Pushover plugin's default user). Use it to add a partner who
# has their own Pushover account without losing your own alerts. _send_pushover
# now loops over the de-duped recipient list, sending one Pushover per key.
# Blank field = primary recipient only (unchanged behaviour). Read live from
# pluginProps, so no restart needed.
#
# v1.4.0 (15-06-2026): EMAIL NOTIFICATIONS. New optional per-appliance
# ConfigUI field emailRecipients — a comma-separated list of email
# addresses. When set, every notification that already goes out by
# Pushover (gated by the same notifyCycleStarted / notifyDoorReady /
# notifySocketReminder checkboxes) is ALSO emailed to those recipients
# via indigo.server.sendEmailTo() — the Email+ plugin's first SMTP
# server. The Pushover title becomes the subject and the Pushover body
# the message. Lets people without the Pushover app (e.g. a partner)
# still get the alerts. Blank field = feature off (Pushover only, no
# behaviour change). Read live from pluginProps, so no restart needed.
#
# v1.3.0 (11-06-2026): COST-PER-CYCLE. New optional ConfigUI field
# rateVariableName — the name of an Indigo variable holding the electricity
# import rate in pence/kWh (e.g. "electricity_rate_p"). When set, every
# finished cycle computes cost = cycle kWh × rate at cycle end, written to
# new states lastCycleCostGbp + lastCycleRateP, appended to the cycle-ended
# log line, and added to the doorReady Pushover ("Used 0.84 kWh (~£0.20)").
# Honest caveat: this is "at today's import rate" — solar/battery homes may
# have drawn some of it free. Unreadable/missing variable logs a WARNING and
# skips costing; blank field = feature off (no behaviour change).
#
# v1.2.5 (30-05-2026): Source-offline detection — when the source
# power-meter (e.g. Shelly) reports deviceOnline=False, the appliance
# has been physically powered off (wall switch / unplugged). AM now
# transitions to a new cycleState "off" (added to VALID_STATES) in
# the non-running states (idle / finishing / doorWait), cancels any
# pending socket-reminder Pushover, and stays there until the source
# comes back online (then reverts to idle, ready to detect the next
# cycle). Mid-cycle (running state) ignores transient offline events
# to avoid false drops on a network blip. No new ConfigUI — the
# behaviour only triggers when the source actually emits
# deviceOnline=False, so devices with no such state are unaffected.
#
# v1.2.4 (30-05-2026): Per-device Pushover title overrides — three new
# ConfigUI fields (titleCycleStarted / titleDoorReady / titleSocketReminder)
# let each appliance customise its own notification titles. Defaults are
# appliance-agnostic ("Cycle started" / "Cycle done" / "Switch off socket"),
# replacing the wash-specific wording that previously came through on
# every appliance (e.g. "Wash done" appearing on Tumble Dryer alerts).
# Empty field falls back to the appliance-agnostic default — existing
# devices upgrade silently with no config touch needed.
#
# v1.2.3 (30-05-2026): debounceMinutes now accepts 0 (disables debounce —
# cycle declared ended on first sub-idle reading). Useful for appliances
# whose final phase never dips below idleThresholdWatts before fully
# stopping (e.g. washing machines whose drain pump finishes >2 W and then
# drops cleanly to 0 W).
#
# v1.2.1 (23-05-2026): Millisecond timestamp [HH:MM:SS.mmm] prefix on every
# log line via plugin_utils.install_timestamp_filter() — matches Device
# Activity Monitor convention. New "Toggle Timestamps in Log" menu item.

try:
    import indigo
except ImportError:
    pass

import logging
import math
import os as _os
import sys as _sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

_sys.path.insert(0, _os.getcwd())
try:
    from plugin_utils import log_startup_banner
except ImportError:
    log_startup_banner = None
try:
    from plugin_utils import install_timestamp_filter
except ImportError:
    install_timestamp_filter = None
import programmes
import cooling
import json
import shutil
import threading
import traceback


# ============================================================
# Constants
# ============================================================

PLUGIN_ID       = "com.clives.indigoplugin.appliancemonitor"
PLUGIN_VERSION  = "1.16.2"
PUSHOVER_PLUGIN = "io.thechad.indigoplugin.pushover"
TICK_SECONDS    = 20

VALID_STATES    = ("idle", "running", "finishing", "doorWait", "off")
# Non-running states where source-offline → "off" is meaningful.
# "running" is excluded so a transient mid-cycle network blip never
# falsely drops cycle tracking.
_OFFLINE_OK_STATES = ("idle", "finishing", "doorWait")

# Cycle-energy plausibility guard (v1.7.0). A cycle cannot use more energy
# than its peak draw sustained for its whole duration, so the measured peak
# and duration give a hard ceiling. SLACK covers metering jitter and a peak
# sampled slightly below the true one.
KWH_PLAUSIBILITY_SLACK = 1.5
# Absolute ceiling for one appliance cycle, used when no usable peak was
# measured (e.g. the peak was lost with a restart part-way through).
MAX_CYCLE_KWH          = 20.0
# Import-rate sanity band in pence/kWh. Outside this the variable almost
# certainly holds something other than pence — pounds, a typo, a sentinel.
MIN_RATE_P             = 0.5
# House energy cost (1.13.0). A house on a 100 A supply cannot use more than
# about 23 kW, so a change in the house's kWh total larger than this over the
# cycle means the starting figure was not a real reading.
MAX_HOUSE_KW           = 25.0
MAX_RATE_P             = 200.0
# Consecutive above-threshold ticks before a cycle is declared, so a single
# stray reading cannot invent one.
START_CONFIRM_TICKS    = 2
# Schema marker for the in-flight cycle states. Bump only when their meaning
# changes and existing values must be discarded rather than trusted.
CYCLE_STATE_VERSION    = 1
# A persistent source fault (missing device, missing state key) is logged once
# when it starts and then at most this often, rather than on every 20 s tick.
FAULT_REPEAT_SECONDS   = 3600
# Fridge and freezer health (1.15.0), device type coolingMonitor.
COOLING_TYPE           = "coolingMonitor"
COOLING_RETRY_SECONDS  = 60           # a message nobody took is tried again this soon ...
COOLING_RETRY_FAST     = 10           # ... this many times, then every COOLING_RETRY_SLOW
COOLING_RETRY_SLOW     = 900
COOLING_OWED_KEEP      = 5            # at most this many messages waiting per fridge
COOLING_OWED_MAX_AGE   = 2 * 86400    # a problem that is over is given up after two days
COOLING_SAVE_SECONDS   = 300          # history saved at most every five minutes
COOLING_POWER_KEYS     = ("powerWatts", "power", "curEnergyLevel")   # tried in turn when blank
NEARLY_FINISHED_MINUTES = 10         # the Nearly Finished event fires this close to the end
COOLING_DEFAULT_STALE  = 60           # minutes the meter may say nothing
# The error texts this plugin sets on a device for a power-meter fault. A device
# restarted while one of these still shows (a fix in its settings restarts it,
# and the restart forgets the latch) has it cleared by its first good reading.
SOURCE_FAULT_TEXTS     = frozenset(("no source device", "no power state", "meter silent",
                                    "meter offline", "unreadable power", "meter disabled"))
# Offline readings in a row before a finishing or doorWait appliance is taken as
# switched off at the wall, so a Wi-Fi blip in a pause does not split a wash.
OFFLINE_CONFIRM_TICKS  = 3
# A meter offline this long while a cycle is running is warned about once.
OFFLINE_RUNNING_WARN_SECONDS = 7200
# While a cycle is in progress the tick time is kept on the device at most this
# often. A restart that finds a gap longer than OUTAGE_SECONDS since then knows
# the plugin missed part of the cycle, so its length cannot be known.
LAST_TICK_SAVE_SECONDS = 120
OUTAGE_SECONDS         = 900
# A socket reminder due longer ago than this (the plugin was not running) is
# not sent: it would arrive about a cycle long over.
LATE_ALERT_SECONDS     = 3600
# A kWh counter reading this much below its last reading has been reset.
KWH_FALL_TOLERANCE     = 0.001
# A tick that keeps failing the same way logs its traceback at most this often.
TICK_ERROR_REPEAT_SECONDS = 3600
APPLIANCE_TYPE         = "applianceMonitor"
COOLING_MAX_RUN_WATTS  = 5000.0       # a run threshold above this is a typing mistake
# Quiet hours (1.16.0). These notices wait for the end of the quiet hours and
# only the latest is sent; these others would be out of date by then and are
# not sent at all (their Indigo events still fire). Faults are never held.
QUIET_HELD_EVENTS      = ("doorReady", "unloadReminder", "socketReminder")
QUIET_DROPPED_EVENTS   = ("cycleStarted", "almostDone", "programmeRecognised")
HELD_MAX_SECONDS       = 86400        # a notice held longer than a day is dropped
# The cycle states a held notice keeps, so it can be worded when it is sent.
HELD_STATE_KEYS        = ("lastCycleMinutes", "lastCycleEnergyKwh", "lastCycleCostGbp",
                          "lastCycleProgramme", "lastCycleRateBasis", "lastCycleRateP",
                          "cycleFinishedAt", "cycleStartedAt")


# ============================================================
# Helpers
# ============================================================

_LOG_LEVELS = {
    "DEBUG":   logging.DEBUG,
    "INFO":    logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR":   logging.ERROR,
}


def log(message, level="INFO"):
    """Log through indigo.server.log with a millisecond timestamp.

    Indigo's level= wants a Python logging level INT. Passing the string
    "WARNING" does not raise — it is silently ignored and the line logs as
    plain Info, which hid every warning this plugin raised until v1.7.0.
    Map the name to the int and fall back to Info for anything unrecognised.
    """
    if not isinstance(level, int):
        level = _LOG_LEVELS.get(str(level).upper(), logging.INFO)
    indigo.server.log(f"[{datetime.now().strftime('%H:%M:%S.%f')[:-3]}] {message}", level=level)


def _f(value, default):
    """A float, or default for a blank, unreadable or non-finite value.

    NaN and infinity count as unreadable: a NaN watts reading fails both
    threshold comparisons and would hold a cycle in running for ever.
    """
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return number if math.isfinite(number) else default


_ONLINE_WORDS  = ("true", "yes", "on", "online", "available", "connected", "up",
                  "reachable", "ok")
_OFFLINE_WORDS = ("false", "no", "off", "offline", "unavailable", "disconnected", "down",
                  "unreachable")


def _online_reading(value):
    """True (online), False (offline) or None (a word that says neither).

    A blank or absent value is True, "no opinion", as before. A word that is
    neither is None, so the caller can say so rather than reading it as
    offline, which is what a bare true/false test did with "online".
    """
    if isinstance(value, bool):
        return value
    if value is None or value == "":
        return True
    if isinstance(value, (int, float)):
        return bool(value)
    word = str(value).strip().lower()
    if word in _ONLINE_WORDS:
        return True
    if word in _OFFLINE_WORDS:
        return False
    try:
        return bool(float(word))
    except (TypeError, ValueError, OverflowError):
        return None


def _is_switched_off(src):
    """True when the meter is a switch (relay or dimmer) whose relay is off.

    Only a switch's on/off means the power is cut; a sensor's onOffState can
    mean something else, so anything else is never taken as off.
    """
    relay_types = tuple(t for t in (getattr(indigo, "RelayDevice", None),
                                    getattr(indigo, "DimmerDevice", None)) if t)
    if not relay_types or not isinstance(src, relay_types) or "onOffState" not in src.states:
        return False
    return _as_bool(src.states.get("onOffState"), True) is False


def _i(value, default):
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        # OverflowError: int(float("inf")). A field holding "inf" used to stop
        # the dialog validating and fail every tick of a device that held it.
        return default


def _as_bool(value, default=False):
    """Coerce an Indigo value to a bool without being fooled by "false".

    Device states and pluginProps can both come back as strings — a state
    published by another plugin, or a checkbox re-serialised when a config
    dialog is saved. bool("false") is True, which is exactly the wrong answer.
    """
    if isinstance(value, bool):
        return value
    if value is None or value == "":
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in ("true", "1", "yes", "on")


def _write_state(dev, key, value, uiValue=None):
    """Write one device state WITHOUT touching the device's error state.

    Indigo's updateStateOnServer clears a device's error state by default. The
    only error this plugin sets is a latched power-meter fault ("no source
    device", "no power state", "meter silent"), set once when the fault starts
    and cleared by _clear_source_fault when the meter reads properly again. Any
    other write, such as the Reset Appliance to Idle action, used to wipe it
    while the fault still stood, and nothing put it back until the fault
    changed. Every state write goes through here so that cannot happen.
    """
    if uiValue is None:
        dev.updateStateOnServer(key, value=value, clearErrorState=False)
    else:
        dev.updateStateOnServer(key, value=value, uiValue=uiValue, clearErrorState=False)


def _source_silence_seconds(src, now=None):
    """How long the meter has been quiet, in seconds, or None if unknowable.

    Prefers `lastSuccessfulComm`, which the owning plugin bumps on every
    successful read whether or not the value changed. `lastChanged` only moves
    when a state actually changes, so on a meter that writes only on change it
    reads as silence whenever the appliance is genuinely idle — which is why it
    is the fallback and not the first choice.

    Returns None when neither timestamp exists, so an unknown age can never be
    mistaken for a fault.
    """
    stamp = getattr(src, "lastSuccessfulComm", None) or getattr(src, "lastChanged", None)
    if stamp is None:
        return None
    try:
        return max(0.0, ((now or datetime.now()) - stamp).total_seconds())
    except (TypeError, ValueError):
        return None


def _mask_key(value):
    """Mask a Pushover user key for the log.

    A Pushover user key is a credential and Indigo event logs get pasted whole
    into forum support posts. The first few characters are enough to tell two
    recipients apart while leaving the key unusable.
    """
    key = (value or "").strip()
    if not key:
        return "default user"
    if len(key) <= 8:
        return f"{key[:2]}..."
    return f"{key[:4]}...{key[-2:]}"


def _mask_email(value):
    """Mask an email address for the log — first character plus the domain."""
    addr = (value or "").strip()
    if "@" not in addr:
        return "(address hidden)"
    local, _, domain = addr.partition("@")
    return f"{local[:1]}...@{domain}"


# ------------------------------------------------------------
# Message wording (v1.12.0). Everything the plugin sends is built here, as
# sentences a person would say. Kept ASCII in the source: the pound sign is
# written as an escape and there are no dashes.
# ------------------------------------------------------------

# Words dropped from the end of an Indigo device name to get the appliance's
# everyday name: "Washing Machine Appliance Monitoring" -> "washing machine".
_NAME_NOISE_WORDS = ("appliance", "monitor", "monitors", "monitoring")


def _friendly_name(dev):
    """The appliance's everyday name, as it reads after the word "the".

    The friendlyName setting wins and keeps its capitals ("Bosch dishwasher").
    Left blank, the name is worked out from the Indigo device name, lower-cased,
    with trailing words such as "Appliance Monitoring" dropped.
    """
    typed = " ".join(str(dev.pluginProps.get("friendlyName") or "").split())
    if typed.lower() == "the":
        typed = ""
    elif typed.lower().startswith("the "):
        typed = typed[4:].strip()
    if typed:
        return typed
    words = str(getattr(dev, "name", "") or "").split()
    while words and words[-1].lower() in _NAME_NOISE_WORDS:
        words.pop()
    # Lower-case word by word, but leave a brand or model alone: a word all
    # in capitals ("LG", "AEG") or holding a digit ("T8") keeps its case.
    return " ".join(w if _keeps_its_case(w) else w.lower() for w in words) or "appliance"


def _keeps_its_case(word):
    return (len(word) > 1 and word.isupper()) or any(c.isdigit() for c in word)


def _plural(count, word):
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def _say_minutes(minutes):
    """62 -> "62 minutes", 165 -> "2 hours and 45 minutes"."""
    minutes = int(minutes)
    if minutes < 100:
        return _plural(minutes, "minute")
    hours, rest = divmod(minutes, 60)
    if rest == 0:
        return _plural(hours, "hour")
    return f"{_plural(hours, 'hour')} and {_plural(rest, 'minute')}"


def _say_kwh(kwh):
    """0.99 -> "about 1 kWh", 0.837 -> "about 0.8 kWh". Never a trailing ".0"."""
    kwh = float(kwh)
    if kwh < 0.05:
        return "less than 0.1 kWh"
    if kwh >= 10:
        return f"about {kwh:.0f} kWh"
    return f"about {f'{kwh:.1f}'.removesuffix('.0')} kWh"


def _say_money(gbp):
    """0.354 -> "about 35p", 1.2 -> "about (pound sign)1.20", 1.0 -> "(pound sign)1".

    Returns None for a figure that is not a real number, so the caller leaves
    the cost out rather than losing the whole message.
    """
    try:
        pence = round(float(gbp) * 100)
    except (TypeError, ValueError, OverflowError):
        return None
    if pence < 1:
        return "less than 1p"
    if pence < 100:
        return f"about {pence}p"
    if pence % 100 == 0:
        return f"about \u00a3{pence // 100}"
    return f"about \u00a3{pence / 100:.2f}"


def _say_pence(rate_p):
    """15.47 -> "15p", 0.4 -> "less than 1p"."""
    try:
        pence = round(float(rate_p))
    except (TypeError, ValueError, OverflowError):
        return "an unknown price"
    return "less than 1p" if pence < 1 else f"{pence}p"


def _say_time(epoch, tz=None):
    """A clock time as a person says it: "11:31am", "4pm".

    Returns None when the figure is not a time the clock can show, so the
    caller uses the sentence without a time. tz is a zoneinfo zone; None is
    the Mac's own time, as everywhere else in the plugin.
    """
    try:
        when = datetime.fromtimestamp(int(epoch), tz)
    except (TypeError, ValueError, OverflowError, OSError):
        return None
    hour = when.hour % 12 or 12
    suffix = "am" if when.hour < 12 else "pm"
    if when.minute == 0:
        return f"{hour}{suffix}"
    return f"{hour}:{when.minute:02d}{suffix}"


def _say_when(epoch, now=None, tz=None):
    """A clock time with the day when it was not today: "4pm", "4pm yesterday",
    "4pm on 15 December". None when the figure is not a time."""
    said = _say_time(epoch, tz)
    if said is None:
        return None
    try:
        when  = datetime.fromtimestamp(int(epoch), tz).date()
        today = datetime.fromtimestamp(time.time() if now is None else now, tz).date()
    except (TypeError, ValueError, OverflowError, OSError):
        return said
    days = (today - when).days
    if days <= 0:
        return said
    if days == 1:
        return f"{said} yesterday"
    return f"{said} on {when.day} {when.strftime('%B')}"


_COUNT_WORDS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight",
                "nine", "ten")


def _say_count(count, word, plural=None):
    """3 -> "three washing machines": a small count in words, as a person says it."""
    count = int(count)
    said  = _COUNT_WORDS[count] if 0 <= count < len(_COUNT_WORDS) else str(count)
    return f"{said} {word if count == 1 else (plural or word + 's')}"


def _join_and(items):
    """["a", "b", "c"] -> "a, b and c"."""
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def _parse_clock(text):
    """"22:00" or "7:30" -> minutes after midnight; "" -> None (not set).

    Raises ValueError for anything else, so the dialog can say what is wrong.
    """
    text = str(text or "").strip()
    if not text:
        return None
    hours, sep, minutes = text.partition(":")
    if not sep or not hours.isdigit() or not minutes.isdigit() or len(minutes) != 2:
        raise ValueError(text)
    hours, minutes = int(hours), int(minutes)
    if hours > 23 or minutes > 59:
        raise ValueError(text)
    return hours * 60 + minutes


def _quiet_zone(dev):
    """The time zone quiet hours are kept in: the device's setting, else None,
    which is the Mac's own zone, as every other time this plugin reads."""
    name = str(dev.pluginProps.get("quietTimeZone") or "").strip()
    if not name:
        return None
    try:
        return ZoneInfo(name)
    except Exception:
        return None


def _quiet_window(dev):
    """(start, end) in minutes after midnight, or None when quiet hours are off.

    Off when either time is blank or unreadable, or the two are the same, so a
    half-filled setting never holds a notice for ever.
    """
    try:
        start = _parse_clock(dev.pluginProps.get("quietStart"))
        end   = _parse_clock(dev.pluginProps.get("quietEnd"))
    except ValueError:
        return None
    if start is None or end is None or start == end:
        return None
    return start, end


def _in_quiet(dev, epoch):
    """True when epoch falls inside this appliance's quiet hours.

    A window that crosses midnight (22:00 to 07:00) is the two pieces either
    side of it. The clock is read in the quiet-hours zone, so the change to and
    from summer time moves the window with the clock on the wall.
    """
    window = _quiet_window(dev)
    if window is None:
        return False
    start, end = window
    local = datetime.fromtimestamp(int(epoch), _quiet_zone(dev))
    minute = local.hour * 60 + local.minute
    if start < end:
        return start <= minute < end
    return minute >= start or minute < end


class _StatesView:
    """A device seen with some of its states replaced, for wording a message
    from figures that are not (or no longer) the device's own states: a held
    notice sent later, or a message worded in the same tick the figures were
    written (real Indigo does not refresh dev.states on a write)."""

    def __init__(self, dev, states):
        self.id          = dev.id
        self.name        = dev.name
        self.pluginProps = dev.pluginProps
        merged = dict(dev.states)
        merged.update(states or {})
        self.states = merged


def _has_door_lock(dev):
    """True when the appliance has a door-ready delay above nought.

    A delay of 0 is how the owner says there is no door lock to wait for (a
    tumble dryer, a dishwasher). A blank or unreadable delay counts as none,
    so the message never claims a lock nobody set.
    """
    try:
        return int(float(dev.pluginProps.get("doorDelayMinutes"))) > 0
    except Exception:
        return False


def _read_house_totals(dev):
    """(house kWh total, house cost total in pounds) from the two variables
    named in the device's settings, or None.

    An energy manager that keeps a running record of what the house's energy
    cost (SigenEnergyManager publishes house_energy_kwh_total and
    house_energy_cost_gbp_total) lets a cycle be priced at what its energy
    really cost: battery energy at what charging it cost, solar free, grid at
    the rate in force. None when either name is blank, missing or not a
    number, so the caller falls back to the plain import rate.
    """
    kwh_name  = (dev.pluginProps.get("houseKwhVariableName") or "").strip()
    cost_name = (dev.pluginProps.get("houseCostVariableName") or "").strip()
    if not kwh_name or not cost_name:
        return None
    try:
        kwh = float(indigo.variables[kwh_name].value)
        gbp = float(indigo.variables[cost_name].value)
    except Exception:
        return None
    if not (math.isfinite(kwh) and math.isfinite(gbp)) or kwh < 0 or gbp < 0:
        return None
    return kwh, gbp


def _house_cycle_rate(start, end, kwh_used, minutes):
    """Pence per kWh the house's energy cost between two readings of its
    totals, or (None, reason) when the readings cannot be trusted.

    Returns (rate_p, None) or (None, reason).
    """
    if start is None:
        return None, "no reading of the house's energy totals when the cycle started"
    if end is None:
        return None, "the house's energy totals could not be read when the cycle ended"
    d_kwh = end[0] - start[0]
    d_gbp = end[1] - start[1]
    hours = max(minutes, 1) / 60.0
    if d_kwh < 0 or d_gbp < 0:
        return None, "the house's energy totals went down during the cycle"
    if d_kwh < max(0.05, 0.5 * kwh_used):
        return None, (f"the house's energy total rose only {d_kwh:.3f} kWh while the "
                      f"appliance used {kwh_used:.3f} kWh")
    if d_kwh > max(1.0, MAX_HOUSE_KW * hours):
        return None, "the house's energy total rose by more than the house can use"
    rate_p = d_gbp * 100.0 / d_kwh
    if not (0.0 <= rate_p <= MAX_RATE_P):
        return None, f"the house's energy worked out at {rate_p:.1f}p a kWh"
    return rate_p, None


def _learning_on(dev):
    """True when this appliance has the Learn programmes box ticked (off by default)."""
    return _as_bool(dev.pluginProps.get("learnProgrammes"), False)


def _door_config(dev):
    """The door sensor settings as a dict, or None when no sensor is chosen.

    {"id": sensor device id, "key": state name, "open_when": True when the state
    reads true while the door is open}. A blank or zero id means no sensor, which
    is how every appliance made before 1.14.0 reads.
    """
    sensor_id = _i(dev.pluginProps.get("doorSensorDeviceId"), 0)
    if not sensor_id:
        return None
    key = (dev.pluginProps.get("doorSensorStateKey") or "").strip() or "onOffState"
    return {
        "id":        sensor_id,
        "key":       key,
        "open_when": _as_bool(dev.pluginProps.get("doorSensorOpenWhen"), True),
    }


def _door_reading(value, open_when):
    """"open", "closed" or None (cannot tell) from a sensor's state value.

    An absent or unrecognised value is None, never "closed": an unknown door
    must not satisfy a comparison either way. The words open and closed are
    taken literally, whatever the setting says; anything else is read as a
    true/false value, where open_when says which of the two means open.
    """
    if value is None or value == "":
        return None
    if isinstance(value, str):
        word = value.strip().lower()
        if word in ("open", "opened"):
            return "open"
        if word in ("closed", "close", "shut"):
            return "closed"
        if word not in ("true", "false", "on", "off", "1", "0", "yes", "no"):
            return None
    truth = _as_bool(value, False)
    return "open" if truth == open_when else "closed"


def _nearly_minutes(dev):
    """Minutes before the end that the Nearly Finished event (and the optional
    almost-done message) go: the appliance's setting, or 10 when it is off."""
    minutes = _i(dev.pluginProps.get("almostDoneMinutes") or 0, 0)
    return minutes if minutes > 0 else NEARLY_FINISHED_MINUTES


def _load_json_state(dev, key):
    """A dict kept as JSON in a String state, or None when blank or damaged."""
    raw = dev.states.get(key)
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _tracks_emptying(dev):
    """True when the plugin follows whether the load has been emptied: a door
    sensor is set, or reminders to empty it are (which work without one from
    1.16.0, until Mark as Emptied)."""
    return (_door_config(dev) is not None
            or _i(dev.pluginProps.get("unloadReminderMinutes") or 0, 0) > 0)


def _programme_name_problem(name):
    """Why a name cannot be given to a programme, or "" when it can. A name
    like 'Programme 7' could later belong to a new programme too, and a name
    that is not plain printable text would reach messages as it is."""
    if programmes.is_default_name(name):
        return ("names like 'Programme 7' are kept for programmes not yet named. "
                "Choose another.")
    if not all(32 <= ord(ch) < 127 for ch in name):
        return "use plain letters, digits and punctuation only."
    return ""


def _programme_phrase(name):
    """"programme 3" for an unnamed one, "its Cottons 40 programme" for a named one."""
    if programmes.is_default_name(name):
        return name[:1].lower() + name[1:]
    return f"its {name} programme"


def _build_message(dev, event_id, held=False):
    """Return (default title, body) for one of the alerts, or None.

    The body is one or two full sentences. A figure appears only when it was
    measured: no "0 minutes", no "0 kWh", and a cost only when a rate was
    really available when the cycle ended.

    held is True for a notice kept through quiet hours and sent at their end:
    it then says when the cycle finished, in the quiet-hours time zone.
    """
    name  = _friendly_name(dev)
    label = name[:1].upper() + name[1:]
    tz    = _quiet_zone(dev) if held else None
    if event_id == "cycleStarted":
        return f"{label} started", f"The {name} has started a cycle."
    if event_id == "doorReady":
        minutes = _i(dev.states.get("lastCycleMinutes"), 0)
        kwh     = _f(dev.states.get("lastCycleEnergyKwh"), 0.0)
        cost    = _f(dev.states.get("lastCycleCostGbp"), 0.0)
        finished_at = _i(dev.states.get("cycleFinishedAt"), 0)
        said_when   = _say_when(finished_at, tz=tz) if (held and finished_at > 0) else None
        body = f"The {name} {'finished' if said_when else 'has finished'}"
        programme = (dev.states.get("lastCycleProgramme") or "").strip() if _learning_on(dev) else ""
        if programme:
            body += f" {_programme_phrase(programme)}"
        if said_when:
            body += f" at {said_when}"
        if minutes > 0:
            body += f" after {_say_minutes(minutes)}"
        if kwh > 0 and math.isfinite(kwh):
            body += f" and used {_say_kwh(kwh)}"
            basis     = dev.states.get("lastCycleRateBasis") or ""
            rate_p    = _f(dev.states.get("lastCycleRateP"), 0.0)
            said_cost = _say_money(cost) if (cost > 0 or basis == "house") else None
            if said_cost and basis == "house":
                if cost <= 0:
                    # Only known: the house's cost total did not rise. That can
                    # be solar, or a free hour on the tariff, so name no cause.
                    body += ", and it cost nothing"
                else:
                    body += (f", which cost {said_cost} at what the house's energy "
                             f"cost during the cycle ({_say_pence(rate_p)} a kWh)")
            elif said_cost:
                body += f", which is {said_cost} at the current rate"
        body += "."
        # Sent once the door-ready delay has passed, so the lock has had its
        # time: say what is true then, and only for an appliance with a lock.
        if _has_door_lock(dev):
            body += " The door should be unlocked now."
        return f"{label} finished", body
    if event_id == "socketReminder":
        finished_at = _i(dev.states.get("cycleFinishedAt"), 0)
        said_time   = _say_when(finished_at, tz=tz) if finished_at > 0 else None
        if said_time:
            body = (f"The {name} finished at {said_time} and has not "
                    f"started another cycle.")
        else:
            body = f"The {name} has not started another cycle."
        return (f"Switch off the {name} socket",
                body + " Please switch its wall socket off.")
    if event_id == "unloadReminder":
        finished_at = _i(dev.states.get("cycleFinishedAt"), 0)
        said_time   = _say_when(finished_at, tz=tz) if finished_at > 0 else None
        if said_time:
            body = f"The {name} finished at {said_time} and has not been emptied yet."
        else:
            body = f"The {name} has not been emptied yet."
        if _door_config(dev) is None:
            # With no door sensor nothing can see it emptied: say how to stop them.
            body += " Use Mark as Emptied once it is, and these reminders stop."
        return f"Empty the {name}", body
    if event_id in ("almostDone", "programmeRecognised"):
        left      = _i(dev.states.get("minutesRemaining"), -1)
        finish    = _i(dev.states.get("expectedFinishAt"), 0)
        programme = (dev.states.get("programmeName") or "").strip()
        said_at   = _say_time(finish) if finish > 0 else None
        if event_id == "almostDone":
            if left > 0:
                body = f"The {name} should finish in about {_say_minutes(left)}"
            else:
                body = f"The {name} should finish about now"
            if said_at and left > 0:
                body += f", at about {said_at}"
            if programme:
                body += f", if {_programme_phrase(programme)} runs as usual"
            return f"{label} nearly done", body + "."
        body = f"The {name} looks to be running"
        body += f" {_programme_phrase(programme)}" if programme else " a programme it knows"
        if said_at:
            body += f" and should finish at about {said_at}"
            if left > 0:
                body += f", in about {_say_minutes(left)}"
        return f"{label} programme recognised", body + "."
    if event_id == "cycleInterrupted":
        started = _i(dev.states.get("cycleStartedAt"), 0)
        cut_at  = _i(dev.states.get("cycleFinishedAt"), 0)
        minutes = _i(dev.states.get("lastCycleMinutes"), 0)
        kwh     = _f(dev.states.get("lastCycleEnergyKwh"), 0.0)
        why     = str(dev.states.get("interruptReason") or "")
        said_at = _say_when(cut_at) if cut_at > 0 else None
        body = f"The {name} stopped"
        if said_at:
            body += f" at {said_at}"
        if started > 0 and minutes > 0:
            body += f", {_say_minutes(minutes)} into its cycle"
        if why == "switched":
            body += ", because its plug was switched off"
        elif why == "offline":
            body += (", because its meter stopped answering, which usually means a "
                     "power cut or the plug switched off")
        body += ", so the cycle did not finish."
        if kwh > 0 and math.isfinite(kwh):
            body += f" It used {_say_kwh(kwh)} before then."
        body += " Check it before you open the door."
        return f"{label} cut short", body
    if event_id == "cycleOverrun":
        started = _i(dev.states.get("cycleStartedAt"), 0)
        limit   = _i(dev.pluginProps.get("maxCycleMinutes"), 0)
        ran     = (int(time.time()) - started) // 60 if started > 0 else 0
        body = f"The {name} has been running"
        if ran > 0:
            body += f" for {_say_minutes(ran)}"
        if limit > 0:
            body += f", longer than the {_say_minutes(limit)} set for it"
        body += (". Its meter may be stuck, so the cycle will not end by itself. Use "
                 "the Finish Cycle Now or Reset Appliance to Idle action to clear it.")
        return f"{label} still running", body
    return None


def _plain_message(dev, event_id):
    """(title, body) with no figures, for when _build_message itself fails.

    A message that says less still beats one that is never sent: the caller
    has already latched its "notified" flag by the time the wording is built.
    """
    try:
        name = _friendly_name(dev)
    except Exception:
        name = "appliance"
    label = name[:1].upper() + name[1:]
    if event_id == "cycleStarted":
        return f"{label} started", f"The {name} has started a cycle."
    if event_id == "socketReminder":
        return (f"Switch off the {name} socket",
                f"The {name} has not started another cycle. "
                f"Please switch its wall socket off.")
    if event_id == "unloadReminder":
        return f"Empty the {name}", f"The {name} has not been emptied yet."
    if event_id == "cycleOverrun":
        return (f"{label} still running",
                f"The {name} has been running longer than the limit set for it.")
    if event_id == "almostDone":
        return f"{label} nearly done", f"The {name} should finish soon."
    if event_id == "programmeRecognised":
        return (f"{label} programme recognised",
                f"The {name} looks to be running a programme it knows.")
    if event_id == "cycleInterrupted":
        return f"{label} cut short", f"The {name} stopped before its cycle finished."
    return f"{label} finished", f"The {name} has finished."


# ============================================================
# Plugin class
# ============================================================

class Plugin(indigo.PluginBase):

    def __init__(self, pluginId, pluginDisplayName, pluginVersion, pluginPrefs):
        super().__init__(pluginId, pluginDisplayName, pluginVersion, pluginPrefs)

        self.debug           = pluginPrefs.get("debug", False)
        self.event_triggers  = {}   # {trigger.id: indigo.trigger}
        self.devices         = {}   # {dev.id: indigo.Device} - tracked appliances
        self.runtime         = {}   # {dev.id: {"peak": float, "kwh_start": float|None}}
                                    # transient per-cycle metrics, reset on every _enter_running
        self.source_faults   = {}   # {dev.id: {"key": str, "logged": float}}
                                    # latched source faults, so a missing meter is
                                    # logged once rather than every 20 seconds
        self.bad_triggers    = set()   # trigger ids already warned about
        self.prog_data       = {}   # {dev.id: {"store": programmes store, "inflight": dict|None}}
        self.prog_file_read  = False
        self.trace           = {}   # {dev.id: {"started": epoch, "bins": {}, "saved": epoch}}
        self.prog_last_name  = {}   # {dev.id: name last announced as identified}
        self.held_mem        = {}   # {dev.id: heldNotice JSON as last written}
        self._push_failed    = False
        self.owed_mem        = {}   # {dev.id: undeliveredNotice JSON as last written}
        self.door_rt         = {}   # {dev.id: {"prev": "open"|"closed"|None, "opened_finishing": bool,
                                    #           "fault": epoch of last door-sensor warning}}
        self.noted           = set()  # (dev.id, feature) already told "not yet proven"
        self.cool_devices    = {}   # {dev.id: True} - fridges and freezers watched (1.15.0)
        self.cool_hist       = {}   # {dev.id: cooling.History}
        self.cool_file_read  = False
        self.cool_saved      = 0.0  # when the history file was last written
        self.cool_lock       = threading.Lock()   # cool_hist is changed from Indigo's threads too
        # One appliance tick and the cycle actions (Reset, Finish, programme
        # actions) never interleave, so an action cannot be overwritten by a
        # tick that read the old state just before it.
        self.cycle_lock      = threading.RLock()
        self.tick_errors     = {}   # {key: {"text": last error line, "logged": epoch}}
        self.cool_since      = {}   # {dev.id: when this run of the plugin began watching it}
        self.cool_stale_from = {}   # {dev.id: when its meter last reported, while it is stale}
        self.prog_lock       = threading.RLock()  # the programme store, from the tick and actions
        self.prog_keep_bad   = False  # keep a copy of a damaged programmes file before saving
        self.timestamp_enabled = _as_bool(pluginPrefs.get("timestampEnabled"), True)

        if install_timestamp_filter:
            self._ts_filter = install_timestamp_filter(self, enabled=self.timestamp_enabled)
        else:
            self._ts_filter = None

        # Startup banner moved to showPluginInfo on demand (revised 25-May-2026 per Jay).

    # --------------------------------------------------------
    # Lifecycle
    # --------------------------------------------------------

    def startup(self):
        self.logger.info("Appliance Monitor started")

    def shutdown(self):
        self._cool_save(force=True)
        if self.prog_file_read:
            self._save_programmes()
        self.logger.info("Appliance Monitor stopped")

    def closedPrefsConfigUi(self, valuesDict, userCancelled):
        if not userCancelled:
            self.debug = valuesDict.get("debug", False)
            self.logger.info(f"Verbose debug = {self.debug}")

    # --------------------------------------------------------
    # Device lifecycle
    # --------------------------------------------------------

    def deviceStartComm(self, dev):
        if getattr(dev, "deviceTypeId", "") == COOLING_TYPE:
            self._cool_start(dev)
            return
        self.logger.info(f"Watching appliance: {dev.name}")
        # New states in v1.2 (lastCyclePeakWatts, lastCycleEnergyKwh) won't
        # appear on devices created before v1.2 until first written —
        # refresh the state list and re-fetch (see global CLAUDE.md gotcha).
        dev.stateListOrDisplayStateIdChanged()
        dev = indigo.devices[dev.id]
        # Seed defaults so the device states are populated even before the
        # first tick (otherwise control pages show blanks).
        if dev.states.get("cycleState") not in VALID_STATES:
            _write_state(dev, "cycleState", value="idle")
        for key in ("cycleStartedAt", "cycleFinishedAt", "lowSince", "lastCycleMinutes"):
            if not dev.states.get(key):
                _write_state(dev, key, value=0)
        for key in ("lastCyclePeakWatts", "lastCycleEnergyKwh",
                    "lastCycleCostGbp", "lastCycleRateP"):
            if dev.states.get(key) in (None, ""):
                _write_state(dev, key, value=0.0, uiValue="0.0")
        for key in ("doorNotified", "socketNotified", "overrunNotified"):
            if dev.states.get(key) is None:
                _write_state(dev, key, value=False)
        self.devices[dev.id] = dev

        # Rebuild the in-flight cycle metrics from the persisted states rather
        # than zeroing them (v1.7.0). cycleState survives a restart, so the
        # peak and energy baseline that belong to it must survive too —
        # otherwise a restart part-way through a wash finishes the cycle
        # reporting 0.000 kWh and a peak measured only from the tail.
        # One-time upgrade for devices created before v1.7.0. A brand-new Number
        # state materialises as 0.0, which is indistinguishable from a genuine
        # energy baseline of zero, so a marker state is the only safe signal.
        # A new Integer state also reads 0, which is exactly what we want here.
        if _i(dev.states.get("cycleStateVersion"), 0) < CYCLE_STATE_VERSION:
            _write_state(dev, "cyclePeakWatts", value=0.0, uiValue="0 W")
            _write_state(dev, "cycleKwhStart",  value=-1.0, uiValue="n/a")
            # Clear any historical cycle energy that this version would reject.
            # Installs upgrading from an earlier version can be carrying an
            # impossible figure from a source meter that misreported, and it
            # would otherwise sit on control pages until the next cycle ends.
            stale_kwh = _f(dev.states.get("lastCycleEnergyKwh"), 0.0)
            if stale_kwh > MAX_CYCLE_KWH:
                log(f"{dev.name}: clearing an impossible stored cycle energy of "
                    f"{stale_kwh:.3f} kWh left by an earlier version", level="WARNING")
                _write_state(dev, "lastCycleEnergyKwh", value=0.0, uiValue="n/a")
                _write_state(dev, "lastCycleCostGbp",   value=0.0, uiValue="—")
                _write_state(dev, "lastCycleRateP",     value=0.0, uiValue="—")
            _write_state(dev, "cycleStateVersion", value=CYCLE_STATE_VERSION)
            peak_so_far, stored_base = 0.0, -1.0
        else:
            peak_so_far = _f(dev.states.get("cyclePeakWatts"), 0.0)
            stored_base = _f(dev.states.get("cycleKwhStart"), -1.0)
        # The baseline belongs to the meter and counter it was read from. One
        # read from another meter (the setting changed mid-cycle) would be
        # subtracted from the new meter's counter. A blank record (a cycle
        # started before this was kept) is trusted, as before.
        base_src = str(dev.states.get("cycleKwhSource") or "")
        now_src  = (f"{_i(dev.pluginProps.get('sourceDeviceId'), 0)}:"
                    f"{(dev.pluginProps.get('sourceEnergyStateKey') or '').strip()}")
        if stored_base >= 0 and base_src and base_src != now_src:
            log(f"{dev.name}: the power meter or its energy state changed part-way through "
                f"this cycle, so its energy cannot be measured and will not be recorded",
                level="WARNING")
            stored_base = -1.0
            _write_state(dev, "cycleKwhStart", value=-1.0, uiValue="n/a")
            _write_state(dev, "cycleKwhSource", value="")
        self.runtime[dev.id] = {
            "peak":      peak_so_far,
            "kwh_start": stored_base if stored_base >= 0 else None,
            "above":     0,
            "kwh_reset": _as_bool(dev.states.get("cycleKwhReset"), False),
        }
        # A long stop part-way through a running cycle (the plugin or server was
        # down) means the cycle's end, and so its length, cannot be known: the
        # outage would count as cycle time. Mark the start unknown. A device
        # that never kept the tick time (lastTickAt 0) is left as before.
        last_tick = _i(dev.states.get("lastTickAt"), 0)
        gap       = int(time.time()) - last_tick if last_tick > 0 else 0
        if (dev.states.get("cycleState") == "running" and gap > OUTAGE_SECONDS
                and _i(dev.states.get("cycleStartedAt"), 0) > 0):
            _write_state(dev, "cycleStartedAt", value=0)
            log(f"{dev.name}: the plugin was not watching for {_say_minutes(gap // 60)} "
                f"part-way through a cycle, so the cycle's length cannot be known and "
                f"will not be reported")
        if dev.states.get("cycleState") == "running":
            self.logger.info(
                f"  {dev.name}: resuming a cycle already in progress "
                f"(peak so far {peak_so_far:.0f} W, energy baseline "
                f"{'recovered' if stored_base >= 0 else 'unavailable — this cycle will not report energy'})"
            )

        self._learning_guard(dev, "start-up", self._start_programme_and_door, dev)

    def deviceDeleted(self, dev):
        """Forget a deleted appliance's learned programmes, so the file does not keep them."""
        try:
            with self.prog_lock:
                self._prog(dev.id)          # makes sure the file has been read first
                if self.prog_data.pop(dev.id, None) is not None:
                    self._save_programmes()
        except Exception:
            self.logger.exception(f"[{dev.name}] could not remove its learned programmes")
        self.trace.pop(dev.id, None)
        self.owed_mem.pop(dev.id, None)
        try:
            self._cool_file()
            self.cool_devices.pop(dev.id, None)
            with self.cool_lock:
                gone = self.cool_hist.pop(dev.id, None) is not None
            if gone:
                self._cool_save(force=True)
        except Exception:
            self.logger.exception(f"[{dev.name}] could not remove its fridge history")
        try:
            super().deviceDeleted(dev)
        except AttributeError:
            pass

    def deviceStopComm(self, dev):
        if self.cool_devices.pop(dev.id, None) is not None:
            self._cool_save(force=True)
            self.source_faults.pop(dev.id, None)
            self.tick_errors.pop(("cool", dev.id), None)
            self.logger.info(f"Stopped watching: {dev.name}")
            return
        self.devices.pop(dev.id, None)
        self.runtime.pop(dev.id, None)
        self.trace.pop(dev.id, None)
        self.door_rt.pop(dev.id, None)
        self.prog_last_name.pop(dev.id, None)
        self.source_faults.pop(dev.id, None)
        self.tick_errors.pop(dev.id, None)
        self.logger.info(f"Stopped watching: {dev.name}")

    @staticmethod
    def didDeviceCommPropertyChange(oldDevice, newDevice):
        """Restart comm only when the monitored source binding changes.

        sourceDeviceId selects which power-meter device to watch;
        sourceStateKey / sourceEnergyStateKey pick the value keys on it.
        Thresholds, debounce minutes and notification settings are re-read
        live by the running monitor — no restart needed.
        """
        keys = ("sourceDeviceId", "sourceStateKey", "sourceEnergyStateKey")
        return any(oldDevice.pluginProps.get(k) != newDevice.pluginProps.get(k) for k in keys)

    def validateDeviceConfigUi(self, valuesDict, typeId, devId):
        if typeId == COOLING_TYPE:
            return self._cool_validate(valuesDict, devId)
        errors = indigo.Dict()
        src_id = _i(valuesDict.get("sourceDeviceId"), 0)
        if src_id == 0 or src_id not in indigo.devices:
            errors["sourceDeviceId"] = "Pick a power-meter device."
        elif devId and src_id == _i(devId, 0):
            errors["sourceDeviceId"] = "An appliance cannot watch itself — pick the power meter."
        else:
            # Both state names are free text, and a typo used to behave exactly
            # like a meter reporting 0 W: the appliance never ran and nothing
            # was ever logged. Check them against the meter's real state list.
            src  = indigo.devices[src_id]
            keys = sorted(str(k) for k in src.states.keys() if not str(k).endswith(".ui"))
            offer = ", ".join(keys[:12]) or "(none)"
            power_key = (valuesDict.get("sourceStateKey") or "").strip()
            # Saved stripped: the tick looks the names up exactly as stored.
            valuesDict["sourceStateKey"] = power_key
            if not power_key:
                errors["sourceStateKey"] = "Name the state on the meter that reports watts."
            elif power_key not in src.states:
                errors["sourceStateKey"] = (
                    f"'{src.name}' has no state called '{power_key}'. Available: {offer}"
                )
            energy_key = (valuesDict.get("sourceEnergyStateKey") or "").strip()
            valuesDict["sourceEnergyStateKey"] = energy_key
            if energy_key and energy_key not in src.states:
                errors["sourceEnergyStateKey"] = (
                    f"'{src.name}' has no state called '{energy_key}'. Leave it blank if the "
                    f"meter has no kWh counter. Available: {offer}"
                )
        rate_var = (valuesDict.get("rateVariableName") or "").strip()
        if rate_var and rate_var not in indigo.variables:
            errors["rateVariableName"] = "No Indigo variable with that name."
        # The two house energy totals work only as a pair, and a typo in either
        # used to price every cycle at the import rate with no word as to why.
        house_kwh  = (valuesDict.get("houseKwhVariableName") or "").strip()
        house_cost = (valuesDict.get("houseCostVariableName") or "").strip()
        if house_kwh and house_kwh not in indigo.variables:
            errors["houseKwhVariableName"] = "No Indigo variable with that name."
        if house_cost and house_cost not in indigo.variables:
            errors["houseCostVariableName"] = "No Indigo variable with that name."
        if house_kwh and not house_cost and "houseCostVariableName" not in errors:
            errors["houseCostVariableName"] = "Fill in both house energy variables, or neither."
        if house_cost and not house_kwh and "houseKwhVariableName" not in errors:
            errors["houseKwhVariableName"] = "Fill in both house energy variables, or neither."
        # A malformed address would otherwise fail once per notification, for
        # ever, with nothing but an exception in the log to show for it.
        bad_addrs = [
            addr.strip()
            for addr in (valuesDict.get("emailRecipients") or "").split(",")
            if addr.strip() and ("@" not in addr or addr.strip().startswith("@")
                                 or addr.strip().endswith("@"))
        ]
        if bad_addrs:
            errors["emailRecipients"] = (
                f"Not a valid email address: {', '.join(bad_addrs)}. Separate several "
                f"addresses with commas."
            )
        run_w  = _f(valuesDict.get("runThresholdWatts"), -1)
        idle_w = _f(valuesDict.get("idleThresholdWatts"), -1)
        if run_w <= 0:
            errors["runThresholdWatts"] = "Must be a positive number of watts."
        if idle_w < 0:
            errors["idleThresholdWatts"] = "Must be zero or a positive number of watts."
        if run_w > 0 and idle_w >= run_w:
            errors["idleThresholdWatts"] = "Idle threshold must be less than run threshold."
        if _i(valuesDict.get("debounceMinutes"), -1) < 0:
            errors["debounceMinutes"] = "Must be zero or a positive integer (minutes); 0 disables debounce."
        if _i(valuesDict.get("doorDelayMinutes"), -1) < 0:
            errors["doorDelayMinutes"] = "Must be zero or a positive integer (minutes)."
        door_min   = _i(valuesDict.get("doorDelayMinutes"), -1)
        socket_min = _i(valuesDict.get("socketReminderMinutes"), -1)
        if socket_min < 1:
            errors["socketReminderMinutes"] = "Must be a positive integer (minutes)."
        elif door_min >= 0 and socket_min <= door_min:
            # Otherwise both notifications land on the same tick and the cycle
            # resets to idle immediately after the door-ready alert.
            errors["socketReminderMinutes"] = (
                "Must be greater than the door-ready delay, otherwise both "
                "notifications fire together."
            )
        # Both minimums are optional and default to 0 (off). Absent or blank is
        # the normal case on a device created before v1.7.0, so it must validate
        # as "off" — treating a missing field as invalid would block every
        # existing user from saving their config after upgrading.
        if _i(valuesDict.get("minCycleMinutes") or 0, -1) < 0:
            errors["minCycleMinutes"] = "Must be zero or a positive integer (minutes); 0 disables the check."
        if _f(valuesDict.get("minCyclePeakWatts") or 0, -1) < 0:
            errors["minCyclePeakWatts"] = "Must be zero or a positive number of watts; 0 disables the check."
        # Also optional and also absent on every device created before v1.9.0,
        # so "missing" has to validate as off for exactly the same reason.
        max_cycle = _i(valuesDict.get("maxCycleMinutes") or 0, -1)
        if max_cycle < 0:
            errors["maxCycleMinutes"] = "Must be zero or a positive integer (minutes); 0 disables the check."
        if _i(valuesDict.get("sourceStaleMinutes") or 0, -1) < 0:
            errors["sourceStaleMinutes"] = "Must be zero or a positive integer (minutes); 0 disables the check."
        # Door sensor (1.14.0). All optional; a blank sensor means none.
        sensor_id = _i(valuesDict.get("doorSensorDeviceId") or 0, 0)
        if sensor_id:
            if sensor_id not in indigo.devices:
                errors["doorSensorDeviceId"] = "No device with that id."
            elif devId and sensor_id == _i(devId, 0):
                errors["doorSensorDeviceId"] = "An appliance cannot be its own door sensor."
            else:
                sensor = indigo.devices[sensor_id]
                door_key = (valuesDict.get("doorSensorStateKey") or "").strip() or "onOffState"
                if door_key not in sensor.states:
                    skeys = ", ".join(sorted(str(k) for k in sensor.states.keys()
                                             if not str(k).endswith(".ui"))[:12]) or "(none)"
                    errors["doorSensorStateKey"] = (
                        f"'{sensor.name}' has no state called '{door_key}'. Available: {skeys}")
        unload_min = _i(valuesDict.get("unloadReminderMinutes") or 0, -1)
        if unload_min < 0:
            errors["unloadReminderMinutes"] = "Must be zero or a positive integer (minutes); 0 means no reminders."
        # 1.16.0 settings. All optional, and absent on every device made before
        # 1.16.0, so a missing field validates as off.
        quiet = {}
        for key in ("quietStart", "quietEnd"):
            try:
                quiet[key] = _parse_clock(valuesDict.get(key))
                valuesDict[key] = str(valuesDict.get(key) or "").strip()
            except ValueError:
                errors[key] = "Type a 24-hour clock time such as 22:00 or 7:30, or leave it blank."
        if not errors.get("quietStart") and not errors.get("quietEnd"):
            if (quiet["quietStart"] is None) != (quiet["quietEnd"] is None):
                missing = "quietEnd" if quiet["quietEnd"] is None else "quietStart"
                errors[missing] = "Fill in both quiet-hours times, or neither."
            elif quiet["quietStart"] is not None and quiet["quietStart"] == quiet["quietEnd"]:
                errors["quietEnd"] = "The quiet hours must end at a different time from when they start."
        zone = str(valuesDict.get("quietTimeZone") or "").strip()
        valuesDict["quietTimeZone"] = zone
        if zone:
            try:
                ZoneInfo(zone)
            except Exception:
                errors["quietTimeZone"] = ("Not a time zone this Mac knows. Use a name such as "
                                           "Europe/London, or leave it blank for this Mac's own zone.")
        almost = _i(valuesDict.get("almostDoneMinutes") or 0, -1)
        if almost < 0:
            errors["almostDoneMinutes"] = "Must be zero or a positive integer (minutes); 0 means no message."
        elif almost > 0 and not _as_bool(valuesDict.get("learnProgrammes"), False):
            errors["almostDoneMinutes"] = "Needs Learn programmes ticked, which gives the time left."
        if (_as_bool(valuesDict.get("notifyProgrammeRecognised"), False)
                and not _as_bool(valuesDict.get("learnProgrammes"), False)):
            errors["notifyProgrammeRecognised"] = "Needs Learn programmes ticked."
        rejoin_min = _i(valuesDict.get("rejoinMinutes") or 0, -1)
        if rejoin_min < 0:
            errors["rejoinMinutes"] = "Must be zero or a positive integer (minutes); 0 means never join."
        elif rejoin_min > 0 and socket_min >= 1 and rejoin_min >= socket_min:
            errors["rejoinMinutes"] = ("Must be shorter than the socket-reminder delay, which "
                                       "ends the wait for the cycle to start again.")
        if _i(valuesDict.get("interruptMinutes") or 0, -1) < 0:
            errors["interruptMinutes"] = "Must be zero or a positive integer (minutes); 0 means never."
        if _i(valuesDict.get("unloadReminderMax") or 3, -1) < 1:
            errors["unloadReminderMax"] = "Must be a whole number of 1 or more."
        # A limit shorter than the debounce would warn about every ordinary
        # cycle, which trains people to ignore the warning.
        debounce_min = _i(valuesDict.get("debounceMinutes"), 0)
        if max_cycle > 0 and max_cycle <= debounce_min:
            errors["maxCycleMinutes"] = (
                f"Must be longer than the {debounce_min} min end-of-cycle debounce, "
                f"otherwise every normal cycle looks like an overrun."
            )
        if errors:
            return (False, valuesDict, errors)
        # The online state key is free text like the others, but unlike them a
        # name the meter does not have is NOT an error. The field defaults to
        # ShellyDirect's deviceOnline and most other meters have no such state,
        # so refusing it (as 1.9.0-1.9.3 did) blocked every non-Shelly user from
        # saving a new appliance until they found and cleared this one field —
        # while the help text promised the opposite. The tick already treats a
        # missing state as "no opinion", so accept it and say so ONCE, here,
        # when the choice is made, rather than on every tick or every restart.
        online_key = (valuesDict.get("sourceOnlineStateKey") or "").strip()
        valuesDict["sourceOnlineStateKey"] = online_key
        if online_key and online_key not in indigo.devices[src_id].states:
            dev_name = indigo.devices[_i(devId, 0)].name if _i(devId, 0) in indigo.devices else "this appliance"
            self.logger.info(
                f"[{dev_name}] meter '{indigo.devices[src_id].name}' has no state called "
                f"'{online_key}', so the offline check is off for this appliance. That is fine "
                f"for a meter that never reports it. Clear the field if you would rather not "
                f"see this note.")
        return (True, valuesDict)

    # --------------------------------------------------------
    # Trigger lifecycle - per CLAUDE.md, the only way to fire events
    # --------------------------------------------------------

    def validateEventConfigUi(self, valuesDict, typeId, eventId):
        """An appliance must actually be chosen.

        A blank selection used to mean "fire for every appliance", silently, so
        a trigger saved before the appliance was picked went off for the whole
        house. Reject it at save time instead.
        """
        errors = indigo.Dict()
        target = str(valuesDict.get("applianceDevice", "") or "").strip()
        if not target.isdigit():
            errors["applianceDevice"] = "Choose which appliance this trigger listens to."
        if errors:
            return (False, valuesDict, errors)
        return (True, valuesDict)

    def triggerStartProcessing(self, trigger):
        self.event_triggers[trigger.id] = trigger

    def triggerStopProcessing(self, trigger):
        self.event_triggers.pop(trigger.id, None)
        self.bad_triggers.discard(trigger.id)

    def _fire_event(self, dev, event_id):
        """Fire every trigger whose pluginTypeId matches event_id AND whose
        applianceDevice points at dev.id.

        Fails closed: a trigger with no appliance chosen fires for nothing and
        warns once, rather than firing for every appliance the plugin ticks.
        Each execute is guarded on its own so one deleted or broken trigger
        cannot swallow the Pushover, the email and the rest of the tick.
        """
        fired = 0
        for trigger in list(self.event_triggers.values()):
            if trigger.pluginTypeId != event_id:
                continue
            target = str(trigger.pluginProps.get("applianceDevice", "") or "").strip()
            if not target.isdigit():
                if trigger.id not in self.bad_triggers:
                    self.bad_triggers.add(trigger.id)
                    self.logger.warning(
                        f"Trigger '{getattr(trigger, 'name', trigger.id)}' has no appliance "
                        f"chosen, so it will never fire. Open it and pick one."
                    )
                continue
            if int(target) != dev.id:
                continue
            try:
                indigo.trigger.execute(trigger)
                fired += 1
            except Exception:
                self.logger.exception(
                    f"[{dev.name}] could not execute trigger "
                    f"'{getattr(trigger, 'name', trigger.id)}' for event {event_id}"
                )
        if self.debug:
            self.logger.debug(f"[{dev.name}] event {event_id} -> {fired} trigger(s)")

    def _send_pushover(self, dev, title, body, quiet=False):
        """Send a Pushover notification using per-device settings.

        Returns the number of recipients the message was handed to the Pushover
        plugin for. That is not proof of delivery: a rejected user key does not
        raise here. A failure is logged, at debug level when quiet (a message
        being tried again, whose first failure was logged in full).

        The pushoverEnabled box (default ticked) switches the channel off for an
        email-only appliance, quietly, instead of warning on every alert.
        """
        self._push_failed = False           # True when a send was tried and nobody took it
        if not _as_bool(dev.pluginProps.get("pushoverEnabled", True), True):
            return 0
        pushover = indigo.server.getPlugin(PUSHOVER_PLUGIN)
        if not pushover or not pushover.isEnabled():
            self.logger.log(
                logging.DEBUG if quiet else logging.WARNING,
                f"[{dev.name}] Pushover plugin not enabled — message not sent: {body}"
            )
            return 0
        props = dev.pluginProps
        base = {
            "msgTitle":    title,
            "msgBody":     body,
            "msgPriority": str(props.get("pushoverPriority", "0") or "0"),
            "msgSound":    props.get("pushoverSound", "vibrate") or "vibrate",
        }
        # Primary recipient: the override token if set, otherwise None — which
        # leaves msgUser off so the Pushover plugin uses its configured default.
        primary = (props.get("pushoverUserToken") or "").strip() or None
        # Extra recipients (e.g. a partner's own user key, or a delivery-group
        # key) each get an identical copy on top of the primary.
        extras = [
            key.strip()
            for key in (props.get("pushoverAlsoNotify") or "").split(",")
            if key.strip()
        ]
        # De-dupe while preserving order; None (the default user) is a distinct
        # recipient and must survive the de-dupe.
        recipients = []
        for r in [primary] + extras:
            if r not in recipients:
                recipients.append(r)
        delivered = 0
        for user in recipients:
            # Masked — a Pushover user key is a credential, and event logs get
            # pasted whole into forum support posts.
            who = _mask_key(user)
            msg = dict(base)
            if user:
                msg["msgUser"] = user
            try:
                pushover.executeAction("send", props=msg)
                delivered += 1
                if self.debug:
                    self.logger.debug(f"[{dev.name}] Pushover sent to {who}: {title} / {body}")
            except Exception:
                self.logger.log(logging.DEBUG if quiet else logging.ERROR,
                                f"[{dev.name}] Pushover send to {who} failed", exc_info=True)
        self._push_failed = delivered == 0
        return delivered

    def _send_email(self, dev, subject, body, quiet=False):
        """Email the same notification to any per-device recipients.

        Returns the number of addresses handed to Email+ (see _send_pushover):
        a later SMTP failure does not raise here.

        Uses indigo.server.sendEmailTo(), which picks the first Email+ SMTP
        device, so no device id is needed. Each address is sent individually
        so one bad address doesn't block the rest. Blank field = no email.

        The emailEnabled checkbox (default True) silences this channel without
        clearing the recipients — untick it to keep the addresses on file as a
        dormant fallback while Pushover does the live notifying.
        """
        if not _as_bool(dev.pluginProps.get("emailEnabled", True), True):
            return 0
        recipients = [
            addr.strip()
            for addr in (dev.pluginProps.get("emailRecipients") or "").split(",")
            if addr.strip()
        ]
        if not recipients:
            return 0
        delivered = 0
        for addr in recipients:
            try:
                indigo.server.sendEmailTo(addr, subject=subject, body=body)
                delivered += 1
                if self.debug:
                    self.logger.debug(
                        f"[{dev.name}] email sent to {_mask_email(addr)}: {subject}")
            except Exception:
                self.logger.log(logging.DEBUG if quiet else logging.ERROR,
                                f"[{dev.name}] email send to {_mask_email(addr)} failed",
                                exc_info=True)
        return delivered

    # Per-event notification settings: the pluginProps key that gates sending,
    # and the key holding a per-device title. The default title and the body
    # come from _build_message, worded for the appliance by name.
    _NOTIFY_CONFIG = {
        "cycleStarted":        ("notifyCycleStarted",        "titleCycleStarted"),
        "doorReady":           ("notifyDoorReady",           "titleDoorReady"),
        "socketReminder":      ("notifySocketReminder",      "titleSocketReminder"),
        "unloadReminder":      ("notifyUnloadReminder",      "titleUnloadReminder"),
        "cycleOverrun":        ("notifyCycleOverrun",        "titleCycleOverrun"),
        # 1.16.0. almostDone is switched on by its minutes, not a checkbox.
        "almostDone":          ("almostDoneMinutes",         None),
        "programmeRecognised": ("notifyProgrammeRecognised", None),
        "cycleInterrupted":    ("notifyInterrupted",         None),
    }

    @classmethod
    def _wants_notice(cls, dev, event_id):
        cfg = cls._NOTIFY_CONFIG.get(event_id)
        if not cfg:
            return False
        if event_id == "almostDone":
            return _i(dev.pluginProps.get("almostDoneMinutes") or 0, 0) > 0
        return _as_bool(dev.pluginProps.get(cfg[0]), False)

    def _word(self, dev, event_id, held=False):
        """(title, body) for a notice, with the plain wording as a fallback."""
        try:
            default_title, body = _build_message(dev, event_id, held=held)
        except Exception:
            self.logger.exception(
                f"[{dev.name}] could not word the {event_id} message; "
                f"sending it without figures")
            default_title, body = _plain_message(dev, event_id)
        # Per-device override wins; empty/missing/whitespace falls back.
        title_key = self._NOTIFY_CONFIG[event_id][1]
        title = ((dev.pluginProps.get(title_key) or "").strip() if title_key else "") or default_title
        return title, body

    def _notify(self, dev, event_id, fire=True, figures=None):
        """Fire the matching Indigo event AND, if enabled, send a Pushover.

        figures: states to word the message from in place of the device's own
        (written in this same tick). Inside quiet hours a door-ready, socket or
        empty-it notice is held and sent when they end; a started, nearly done
        or recognised notice is not sent; a fault always goes at once.
        """
        if fire:
            self._fire_event(dev, event_id)
        if not self._wants_notice(dev, event_id):
            return
        view = _StatesView(dev, figures) if figures else dev
        now  = int(time.time())
        if _in_quiet(dev, now):
            if event_id in QUIET_HELD_EVENTS:
                self._hold_notice(dev, view, event_id, now)
                return
            if event_id in QUIET_DROPPED_EVENTS:
                log(f"{dev.name}: {event_id} message not sent, as it falls in this "
                    f"appliance's quiet hours")
                return
        title, body = self._word(view, event_id)
        self._send_pushover(dev, title, body)
        self._send_email(dev, title, body)

    # --------------------------------------------------------
    # Quiet hours (1.16.0)
    # --------------------------------------------------------

    def _held_items(self, dev):
        """The notices held for quiet hours, oldest first.

        Read from memory once this plugin has written them, as real Indigo may
        not refresh dev.states within the same tick; from the device state
        otherwise (after a restart). The one-notice form an earlier build of
        1.16.0 wrote is read too. Raises ValueError on a damaged record.
        """
        raw = self.held_mem.get(dev.id)
        if raw is None:
            raw = dev.states.get("heldNotice") or ""
        if not raw:
            return []
        data = json.loads(raw)
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            items = data["items"]
        elif isinstance(data, dict) and "event" in data:
            items = [data]
        else:
            raise ValueError("not a held notice")
        return [dict(i) for i in items if isinstance(i, dict) and i.get("event") in QUIET_HELD_EVENTS]

    def _set_held(self, dev, items):
        text = json.dumps({"items": items}) if items else ""
        self.held_mem[dev.id] = text
        ui = (_join_and([i["event"] for i in items]) + " held for quiet hours") if items else "none"
        _write_state(dev, "heldNotice", value=text, uiValue=ui)

    def _hold_notice(self, dev, view, event_id, now):
        """Keep a notice until quiet hours end, in a device state so a restart
        does not lose it. The finished (door-ready) notice is kept beside the
        latest reminder, so its energy and cost are not lost to a later one."""
        entry = {"event": event_id, "heldAt": now,
                 "states": {k: view.states.get(k) for k in HELD_STATE_KEYS}}
        try:
            json.dumps(entry)
        except (TypeError, ValueError):
            entry["states"] = {k: str(view.states.get(k)) for k in HELD_STATE_KEYS}
        try:
            items = self._held_items(dev)
        except Exception:
            items = []
        if event_id == "doorReady":
            replaced = [i for i in items if i["event"] == "doorReady"]
            items = [i for i in items if i["event"] != "doorReady"]
            items.insert(0, entry)
        else:
            replaced = [i for i in items if i["event"] != "doorReady"]
            items = [i for i in items if i["event"] == "doorReady"] + [entry]
        self._set_held(dev, items)
        log(f"{dev.name}: {event_id} message held until this appliance's quiet hours end"
            + (", in place of the one held before" if replaced else ""))

    def _withdraw_held(self, dev, why, events=None):
        """Drop held notices that are no longer true or wanted: all of them, or
        only those whose event is in events."""
        try:
            items = self._held_items(dev)
        except Exception:
            items = None
        if items is None:
            if (self.held_mem.get(dev.id) or dev.states.get("heldNotice")) and events is None:
                self._set_held(dev, [])
            return
        keep = [] if events is None else [i for i in items if i["event"] not in events]
        if len(keep) == len(items):
            return
        self._set_held(dev, keep)
        gone = _join_and([i["event"] for i in items if i not in keep])
        log(f"{dev.name}: the {gone} message held for quiet hours is withdrawn, as {why}")

    def _socket_now_off(self, dev):
        """True when the appliance's socket is already off: the appliance reads
        off, its meter says it is offline, or its plug's own switch is off."""
        if dev.states.get("cycleState") == "off":
            return True
        src_id = _i(dev.pluginProps.get("sourceDeviceId"), 0)
        try:
            src = indigo.devices[src_id] if src_id and src_id in indigo.devices else None
        except Exception:
            src = None
        if src is None:
            return False
        if _is_switched_off(src):
            return True
        key = (dev.pluginProps.get("sourceOnlineStateKey", "deviceOnline") or "").strip()
        return bool(key and key in src.states and _online_reading(src.states.get(key)) is False)

    def _release_held(self, dev, now):
        """Send the held notices once quiet hours are over (or switched off):
        the finished notice first, then the latest reminder."""
        try:
            items = self._held_items(dev)
        except Exception:
            self._set_held(dev, [])
            self.logger.warning(f"[{dev.name}] the message held for quiet hours could not be "
                                f"read, so it is dropped.")
            return
        if not items or _in_quiet(dev, now):
            return
        self._set_held(dev, [])
        items.sort(key=lambda i: 0 if i["event"] == "doorReady" else 1)
        for held in items:
            event_id = held["event"]
            held_at  = _i(held.get("heldAt"), 0)
            if now - held_at > HELD_MAX_SECONDS:
                log(f"{dev.name}: the {event_id} message held for quiet hours is more than a "
                    f"day old, so it is dropped rather than sent now")
                continue
            if event_id == "socketReminder" and self._socket_now_off(dev):
                log(f"{dev.name}: the socket-off reminder held for quiet hours is not sent, "
                    f"as the socket is already off")
                continue
            title, body = self._word(_StatesView(dev, dict(held.get("states") or {})),
                                     event_id, held=True)
            self._send_pushover(dev, title, body)
            self._send_email(dev, title, body)
            log(f"{dev.name}: quiet hours are over, so the held {event_id} message was sent")

    # --------------------------------------------------------
    # Fridge and freezer health (1.15.0)
    # --------------------------------------------------------

    def _cool_path(self):
        return _os.path.join(indigo.server.getInstallFolderPath(), "Preferences",
                             "Plugins", PLUGIN_ID, "cooling.json")

    def _cool_file(self):
        """Read the history file once. A damaged file or entry is dropped with a
        warning: the appliance starts learning again rather than failing."""
        if self.cool_file_read:
            return
        self.cool_file_read = True
        path = self._cool_path()
        if not _os.path.exists(path):
            return
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            devices = data.get("devices") if isinstance(data, dict) else None
            if not isinstance(devices, dict):
                raise ValueError("no devices table")
        except Exception:
            bad = path + ".bad"
            try:
                _os.replace(path, bad)
            except Exception:
                bad = None
            self.logger.warning("The fridge and freezer history file could not be read, so "
                                "each one starts learning again."
                                + (f" The damaged file was kept as {bad}." if bad else ""))
            return
        for key, entry in devices.items():
            try:
                self.cool_hist[int(key)] = cooling.History.from_dict(entry)
            except Exception:
                self.logger.warning(f"The fridge or freezer history for device {key} was "
                                    f"damaged and has been dropped.")

    def _cool_hist_for(self, dev_id):
        self._cool_file()
        with self.cool_lock:
            hist = self.cool_hist.get(dev_id)
            if hist is None:
                hist = cooling.History()
                self.cool_hist[dev_id] = hist
        return hist

    def _cool_save(self, force=False):
        """Write the history, at most every five minutes unless forced."""
        if not self.cool_hist and not force:
            return
        now = time.time()
        if not force and now - self.cool_saved < COOLING_SAVE_SECONDS:
            return
        self.cool_saved = now
        if not self.cool_file_read:
            return      # nothing was ever read or recorded, so nothing to write
        path = self._cool_path()
        try:
            # One lock over the whole save: two threads (the tick and a device
            # stopping) must never write the same .tmp file at once.
            with self.cool_lock:
                for hist in self.cool_hist.values():
                    hist.prune(now)
                devices = {str(k): v.to_dict() for k, v in self.cool_hist.items()}
                _os.makedirs(_os.path.dirname(path), exist_ok=True)
                tmp = path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump({"version": 1, "devices": devices}, fh)
                _os.replace(tmp, path)
        except Exception:
            self.logger.exception("could not save the fridge and freezer history")

    def _cool_start(self, dev):
        self.logger.info(f"Watching fridge or freezer: {dev.name}")
        try:
            dev.stateListOrDisplayStateIdChanged()
            dev = indigo.devices[dev.id]
        except Exception:
            self.logger.debug("could not refresh the state list", exc_info=True)
        if dev.states.get("health") not in cooling.HEALTH_VALUES:
            _write_state(dev, "health", value="learning")
            _write_state(dev, "status", value="Learning")
        # A red error left from before the restart is cleared; the first tick
        # sets it again if the meter still cannot be read.
        if getattr(dev, "errorState", None):
            try:
                dev.setErrorStateOnServer(None)
            except Exception:
                self.logger.debug("could not clear the device error state", exc_info=True)
        hist = self._cool_hist_for(dev.id)
        src_id = _i(dev.pluginProps.get("sourceDeviceId"), 0)
        forgot = False
        if src_id:
            with self.cool_lock:
                if hist.source is None:
                    hist.source = src_id        # history saved before this was kept: adopt it
                elif hist.source != src_id:
                    hist = cooling.History()
                    hist.source = src_id
                    self.cool_hist[dev.id] = hist
                    forgot = True
            if forgot:
                self.logger.info(f"[{dev.name}] now watches a different plug, so what was "
                                 f"learned about the old one has been forgotten and it "
                                 f"starts learning again.")
        self.cool_since[dev.id] = time.time()
        self.cool_devices[dev.id] = True
        if (dev.id, "cooling") not in self.noted:
            self.noted.add((dev.id, "cooling"))
            self.logger.info(
                f"[{dev.name}] fridge and freezer watching was built and checked against six "
                f"weeks of readings from one fridge-freezer on a Zigbee plug. Other fridges, "
                f"freezers and meters are not yet proven, so please report how it gets on.")

    @staticmethod
    def _cool_power_key(src, props):
        """The meter's state that reports watts: the one named, or the first of
        the usual names the meter has. None when there is none."""
        named = (props.get("sourceStateKey") or "").strip()
        if named:
            return named if named in src.states else None
        for key in COOLING_POWER_KEYS:
            if key in src.states:
                return key
        return None

    def _cool_read(self, dev):
        """(watts, plug_on, fault) for this tick. fault is None or
        (key, log message, short text) for _set_source_fault."""
        props = dev.pluginProps
        src_id = _i(props.get("sourceDeviceId"), 0)
        if src_id == 0 or src_id not in indigo.devices:
            return None, None, ("missing-device",
                                f"[{dev.name}] the power meter it watches is not chosen or no "
                                f"longer exists (device id {src_id}). Open its settings and pick one.",
                                "no source device")
        src = indigo.devices[src_id]
        self.cool_stale_from.pop(dev.id, None)
        if not getattr(src, "enabled", True):
            return None, None, ("disabled",
                                f"[{dev.name}] meter '{src.name}' is switched off in Indigo "
                                f"(disabled), so it is not being read.",
                                "meter disabled")
        key = self._cool_power_key(src, props)
        if key is None:
            keys = sorted(str(k) for k in src.states.keys() if not str(k).endswith(".ui"))
            named = (props.get("sourceStateKey") or "").strip()
            what = f"no state called '{named}'" if named else "no power reading it recognises"
            return None, None, (f"missing-state:{named}",
                                f"[{dev.name}] meter '{src.name}' has {what}. Available states: "
                                f"{', '.join(keys[:12]) or '(none)'}",
                                "no power state")
        # Same reading as an appliance: a blank or absent key is "no opinion",
        # and a word that says neither online nor offline is taken as online
        # (said once) rather than read as offline.
        online_key = (props.get("sourceOnlineStateKey", "deviceOnline") or "").strip()
        src_online = True
        if online_key and online_key in src.states:
            raw_online = src.states.get(online_key)
            src_online = _online_reading(raw_online)
            if src_online is None:
                src_online = True
                note = (dev.id, f"online-word:{raw_online}")
                if note not in self.noted:
                    self.noted.add(note)
                    self.logger.warning(
                        f"[{dev.name}] meter '{src.name}' state '{online_key}' reads "
                        f"{raw_online!r}, which says neither online nor offline, so the meter "
                        f"is taken as online. Clear Meter online state key in this "
                        f"monitor's settings if that state means something else.")
        if not src_online:
            return None, None, ("offline",
                                f"[{dev.name}] meter '{src.name}' says it is offline.",
                                "meter offline")
        # Only a switch's on/off says the power is cut. A sensor's onOffState
        # can mean "drawing power", which is off whenever the fridge rests.
        # Read before the silence test: a plug switched off on purpose goes
        # quiet, and that is "plug switched off", not a meter fault.
        plug_on = None
        relay_types = tuple(t for t in (getattr(indigo, "RelayDevice", None),
                                        getattr(indigo, "DimmerDevice", None)) if t)
        if relay_types and isinstance(src, relay_types) and "onOffState" in src.states:
            plug_on = _as_bool(src.states.get("onOffState"), True)
        if plug_on is False:
            watts = _f(src.states.get(key), None)
            return (watts if watts is not None and math.isfinite(watts) else None), False, None
        stale_s = _i(props.get("sourceStaleMinutes", COOLING_DEFAULT_STALE), COOLING_DEFAULT_STALE) * 60
        if stale_s > 0:
            now = time.time()
            silence = _source_silence_seconds(src, now=datetime.fromtimestamp(now))
            if silence is not None and silence >= stale_s:
                self.cool_stale_from[dev.id] = now - silence
                return None, None, ("stale-source",
                                    f"[{dev.name}] meter '{src.name}' has not reported for "
                                    f"{silence / 60:.0f} min (limit {stale_s // 60} min), so the "
                                    f"time is not counted.",
                                    "meter silent")
        watts = _f(src.states.get(key), None)
        if watts is None or not math.isfinite(watts):
            return None, None, (f"bad-value:{key}",
                                f"[{dev.name}] meter '{src.name}' state '{key}' is not a number "
                                f"({src.states.get(key)!r}).",
                                "unreadable power")
        return watts, plug_on, None

    def _cool_tick(self, dev):
        props = dev.pluginProps
        now = time.time()
        if dev.id not in self.cool_devices:
            return
        hist = self._cool_hist_for(dev.id)
        watts, plug_on, fault = self._cool_read(dev)
        if fault is not None:
            self._set_source_fault(dev, *fault)
        else:
            self._clear_source_fault(dev)
        run_w = _f(props.get("runThresholdWatts"), 20.0)
        if not math.isfinite(run_w) or run_w <= 0 or run_w > COOLING_MAX_RUN_WATTS:
            run_w = 20.0
        with self.cool_lock:
            if fault is not None and fault[0] == "stale-source" and dev.id in self.cool_stale_from:
                # The meter's last value was read as live until the silence
                # limit passed: take that time back, it was not watched.
                hist.rewind_to(self.cool_stale_from[dev.id])
            if fault is None and plug_on is not False:
                # While the plug is off the fridge is not being watched cooling:
                # the time is left out, and watching starts afresh when it is on.
                event = hist.observe(now, watts, run_w)
                if event and self.debug:
                    self.logger.debug(f"[{dev.name}] compressor {event[0]}")
            went_back, hist.clock_back = hist.clock_back, 0.0
            base = cooling.baseline(hist, now)
            health, facts = cooling.verdict(
                hist, now, base,
                plug_on=plug_on, meter_ok=fault is None, prev=hist.last_health,
                long_run_minutes=_i(props.get("longRunMinutes") or 0, 0),
                quiet_minutes=_i(props.get("quietMinutes") or 0, 0),
                harder_percent=_i(props.get("harderPercent") or 40, 40),
                watch_from=self.cool_since.get(dev.id),
                power_loss=fault is not None and fault[0] in ("offline", "stale-source"))
            hist.note_health(now, health, base)
        if went_back:
            log(f"{dev.name}: the clock went back by {went_back / 60:.0f} min, so what was "
                f"recorded after the new time was dropped and watching carries on.",
                level="WARNING")
        before = dev.states.get("health")
        name = _friendly_name(dev)
        self._cool_write_states(dev, hist, now, watts, health, facts, name)
        if health != before:
            text = cooling.describe(name, health, facts)
            words = cooling.short_status(health, facts)
            if health in cooling.PROBLEMS:
                log(f"{dev.name}: {words.lower()}. {text}", level="WARNING")
            else:
                log(f"{dev.name}: {words}. {text}")
        self._cool_notify(dev, health, facts, name)

    def _cool_write_states(self, dev, hist, now, watts, health, facts, name):
        day = facts.get("day") or {}
        base = facts.get("base") or {}
        put = self._set_if_changed
        put(dev, "health", health)
        put(dev, "status", cooling.short_status(health, facts))
        put(dev, "healthText", cooling.describe(name, health, facts))
        if health == "plugOff":
            put(dev, "runState", "off")
        elif watts is None:
            put(dev, "runState", "unknown")
        else:
            put(dev, "runState", "running" if hist.open is not None else "resting")
        if watts is not None:
            put(dev, "currentWatts", round(watts, 1), f"{watts:.1f} W")
        put(dev, "runStartedAt", 0 if health == "plugOff" else int(hist.open or 0))
        last = next((r for r in reversed(hist.runs)), None)
        put(dev, "lastRunEndedAt", int(last[1]) if last else 0)
        if last and not last[2]:
            put(dev, "lastRunMinutes", round((last[1] - last[0]) / 60.0, 1))
        known = day.get("watched", 0) >= cooling.MIN_WINDOW_WATCHED and day.get("fraction") is not None
        if known:
            put(dev, "onPercentLast24h", round(day["fraction"] * 100, 1),
                cooling.say_percent(day["fraction"]))
            put(dev, "runsLast24h", int(day.get("runs") or 0))
        else:
            put(dev, "onPercentLast24h", -1, "not known yet")
            put(dev, "runsLast24h", -1, "not known yet")
        put(dev, "daysLearned", int(base.get("days") or 0))
        if cooling.learned(base):
            put(dev, "typicalOnPercent", round(base["fraction"] * 100, 1),
                cooling.say_percent(base["fraction"]))
            put(dev, "typicalRunsPerDay", round(base.get("runsPerDay") or 0, 1))
            put(dev, "typicalRunMinutes", round((base.get("runSeconds") or 0) / 60.0, 1))
            put(dev, "typicalRestMinutes", round((base.get("restSeconds") or 0) / 60.0, 1))
        else:
            for key in ("typicalOnPercent", "typicalRunsPerDay", "typicalRunMinutes",
                        "typicalRestMinutes"):
                put(dev, key, 0, "not known yet")
        if facts.get("runsJudged", True):
            put(dev, "longRunLimitMinutes", int(round(facts.get("longLimit", 0) / 60.0)))
        else:
            put(dev, "longRunLimitMinutes", 0, "not judged")
        put(dev, "quietLimitMinutes", int(round(facts.get("quietLimit", 0) / 60.0)))

    def _cool_notify(self, dev, health, facts, name):
        """Tell about a problem once when it starts or changes, and once when it
        is over. What was last acted on is kept in the notifiedProblem state, so
        a restart, a passing meter fault or a repeat of the same verdict never
        runs the triggers or sends the message again. A meter that cannot be
        read counts only when the box for it is ticked or it has been silent
        longer than the fridge rests.

        A message nobody took is kept apart from that (1.16.2), in the
        undeliveredNotice state, and tried again until it is taken. Until then
        a fault that began while Pushover was down was never told at all, and
        its all-clear was the first message anyone had.
        """
        if not self._cool_notify_change(dev, health, facts, name):
            self._cool_send_owed(dev, health, facts, name)

    def _cool_notify_change(self, dev, health, facts, name):
        """Act on a change of health. False when there was none to act on."""
        props = dev.pluginProps
        meter_too = _as_bool(props.get("notifyMeterFault"), False)
        if health == "meterFault" and not (meter_too or facts.get("silentLong")):
            return False
        last = dev.states.get("notifiedProblem") or ""
        if last not in cooling.TOLD_KEYS:
            last = ""
        told = cooling.told_key(health, facts)
        started = health in cooling.PROBLEMS and told != last
        ended = health not in cooling.PROBLEMS and bool(last)
        if not (started or ended):
            return False
        if started and last == "meterSilent" and told == "meterFault":
            return False      # a long silence was told; a shorter one is not news
        _write_state(dev, "notifiedProblem", value=told if started else "")
        self._fire_event(dev, "coolingProblem" if started else "coolingRecovered")

        now = int(time.time())
        owed = self._owed_items(dev)
        keep = [i for i in owed if i["kind"] == "history"]
        missed = next((i for i in owed if i["kind"] == "problem"), None)
        tell_problems = _as_bool(props.get("notifyProblems", True), True)
        if (started and missed is not None and tell_problems
                and not (missed["key"] == "meterFault" and told == "meterSilent")):
            # One problem has turned into another. The first was never told, so
            # it is kept as over; a meter fault gone on for long is the same one.
            keep.append(dict(missed, kind="history", ended=now, tries=0, next=0))
        if ended and missed is not None and tell_problems:
            # Nobody heard that it was wrong, so an all-clear alone would puzzle.
            # Somebody who had the email is emailed the end of it, if they want that.
            item = dict(missed, kind="history", ended=now, tries=0, next=0,
                        emailed=missed["emailed"] and not _as_bool(
                            props.get("notifyRecovered", True), True))
        else:
            send = tell_problems if started else _as_bool(props.get("notifyRecovered", True), True)
            words = None
            if send:
                try:
                    words = cooling.message(name, health, last, facts)
                except Exception:
                    self.logger.exception(f"[{dev.name}] could not word the message")
            if not words:
                self._set_owed(dev, keep)
                return True
            item = {"kind": "problem" if started else "recovery", "key": told,
                    "title": words[0], "body": words[1], "since": now,
                    "ended": 0 if started else now, "tries": 0, "next": 0,
                    "emailed": False, "push_owed": False}
        # Kept before it is tried, so that a stop in mid-send does not lose it.
        self._set_owed(dev, keep + [item])
        if self._cool_deliver(dev, item, *self._owed_words(item, name, first=True)):
            self._set_owed(dev, keep)
            return True
        self._owed_failed(item, int(time.time()))
        self._set_owed(dev, keep + [item])
        self.logger.warning(f"[{dev.name}] that message did not get through, so it is kept and "
                            f"tried again until it is taken.")
        return True

    def _owed_items(self, dev):
        """The messages nobody has taken yet, oldest first. Read from memory once
        written, as dev.states may not refresh within the same tick."""
        raw = self.owed_mem.get(dev.id)
        if raw is None:
            raw = dev.states.get("undeliveredNotice") or ""
        if not raw:
            return []
        try:
            return [{"kind": i["kind"], "key": str(i["key"]), "title": str(i["title"]),
                     "body": str(i["body"]), "since": int(i["since"]), "ended": int(i["ended"]),
                     "tries": int(i["tries"]), "next": int(i["next"]),
                     "emailed": i.get("emailed") is True,
                     "push_owed": i.get("push_owed") is True}
                    for i in json.loads(raw)["items"]
                    if i["kind"] in ("problem", "history", "recovery")]
        except Exception:
            self.logger.warning(f"[{dev.name}] the record of messages waiting to be sent was "
                                f"damaged and has been dropped.")
            self._set_owed(dev, [], force=True)
            return []

    def _set_owed(self, dev, items, force=False):
        text = json.dumps({"items": items[-COOLING_OWED_KEEP:]}) if items else ""
        have = self.owed_mem.get(dev.id)
        if have is None:
            have = dev.states.get("undeliveredNotice") or ""
        self.owed_mem[dev.id] = text
        if force or text != have:
            _write_state(dev, "undeliveredNotice", value=text,
                         uiValue=_say_count(len(items), "message") + " waiting" if items else "none")

    @staticmethod
    def _owed_failed(item, now):
        """Note a failed try: again in a minute at first, then every 15."""
        item["tries"] += 1
        item["next"] = now + (COOLING_RETRY_SECONDS if item["tries"] < COOLING_RETRY_FAST
                              else COOLING_RETRY_SLOW)

    @staticmethod
    def _owed_words(item, name, first=False):
        """(title, body) for a kept message, saying when it was about."""
        since = _say_when(item["since"]) or "an earlier time"
        if item["kind"] == "history":
            ended = _say_when(item["ended"]) or "a later time"
            return (f"The {name} had a problem earlier",
                    f"The {name} had a problem from {since} until {ended}, and the message "
                    f"about it did not get through at the time. It said: "
                    f"\"{item['title']}\". Check that what is inside is still cold.")
        if first:
            return item["title"], item["body"]
        if item["kind"] == "problem":
            return item["title"], (f"{item['body']} This was first noticed at {since}, but "
                                   f"the message did not get through then.")
        return item["title"], f"{item['body']} That was at {since}, but the message did not get through then."

    def _cool_deliver(self, dev, item, title, body, quiet=False):
        """True once a channel has taken the message, or when none is switched on.
        Never raises: a fault here is a failed try. Email+ takes a message before
        it has sent anything, so with the internet down it says yes while
        Pushover fails: then Pushover alone is tried again (item["emailed"])."""
        if not self._has_channel(dev):
            return True
        pushed = 0
        push_failed = True
        level = logging.DEBUG if quiet else logging.ERROR
        try:
            pushed = self._send_pushover(dev, title, body, quiet=quiet)
            push_failed = self._push_failed
        except Exception:
            self.logger.log(level, f"[{dev.name}] could not send a message", exc_info=True)
        if not item["emailed"]:
            try:
                item["emailed"] = self._send_email(dev, title, body, quiet=quiet) > 0
            except Exception:
                self.logger.log(level, f"[{dev.name}] could not send an email", exc_info=True)
        # Once Pushover has failed, only Pushover will do, unless it is switched
        # off here: one whose plugin is restarting has not delivered anything.
        item["push_owed"] = ((item["push_owed"] or push_failed)
                             and _as_bool(dev.pluginProps.get("pushoverEnabled", True), True))
        return pushed > 0 or (item["emailed"] and not item["push_owed"])

    @staticmethod
    def _has_channel(dev):
        props = dev.pluginProps
        return (_as_bool(props.get("pushoverEnabled", True), True)
                or (_as_bool(props.get("emailEnabled", True), True)
                    and bool((props.get("emailRecipients") or "").replace(",", "").strip())))

    def _cool_send_owed(self, dev, health, facts, name):
        """Try again the messages nobody took. It only sends: no trigger runs."""
        items = self._owed_items(dev)
        if not items:
            return
        if not self._has_channel(dev):
            self._set_owed(dev, [])         # every channel has been switched off since
            return
        now = int(time.time())
        left = []
        failed = False                      # one failure is enough: a send can be slow
        for item in items:
            wanted = ("notifyRecovered" if item["kind"] == "recovery" else "notifyProblems")
            if not _as_bool(dev.pluginProps.get(wanted, True), True):
                continue
            # A clock put back must not leave a message waiting for hours.
            if failed or 0 < item["next"] - now <= COOLING_RETRY_SLOW:
                left.append(item)
                continue
            if item["kind"] == "problem" and cooling.told_key(health, facts) == item["key"]:
                try:
                    words = cooling.message(name, health, "", facts)
                except Exception:
                    words = None
                if words:
                    item["title"], item["body"] = words      # how long it has been, brought up to date
            if self._cool_deliver(dev, item, *self._owed_words(item, name), quiet=True):
                log(f"{dev.name}: the message that could not be sent before has now been sent")
                continue
            failed = True
            if item["ended"] and now - item["ended"] > COOLING_OWED_MAX_AGE:
                self.logger.warning(f"[{dev.name}] a message could not be sent for two days and "
                                    f"has been given up: {item['title']}")
                continue
            self._owed_failed(item, int(time.time()))
            left.append(item)
        self._set_owed(dev, left)

    def _cool_validate(self, valuesDict, devId):
        errors = indigo.Dict()
        src_id = _i(valuesDict.get("sourceDeviceId"), 0)
        if src_id == 0 or src_id not in indigo.devices:
            errors["sourceDeviceId"] = "Pick the plug or meter the fridge or freezer is plugged into."
        elif devId and src_id == _i(devId, 0):
            errors["sourceDeviceId"] = "It cannot watch itself: pick the plug or meter."
        else:
            src = indigo.devices[src_id]
            if self._cool_power_key(src, valuesDict) is None:
                keys = ", ".join(sorted(str(k) for k in src.states.keys()
                                        if not str(k).endswith(".ui"))[:12]) or "(none)"
                named = (valuesDict.get("sourceStateKey") or "").strip()
                errors["sourceStateKey"] = (
                    f"'{src.name}' has no state called '{named}'. Available: {keys}" if named else
                    f"'{src.name}' has no power reading under a usual name. Type the state that "
                    f"reports watts. Available: {keys}")
        run_w = _f(valuesDict.get("runThresholdWatts"), -1)
        if not math.isfinite(run_w) or run_w <= 0 or run_w > COOLING_MAX_RUN_WATTS:
            errors["runThresholdWatts"] = (f"Must be a number of watts above 0 and no more than "
                                           f"{COOLING_MAX_RUN_WATTS:.0f}.")
        for key in ("longRunMinutes", "quietMinutes", "sourceStaleMinutes"):
            if _i(valuesDict.get(key) or 0, -1) < 0:
                errors[key] = "Must be 0 or a whole number of minutes."
        harder = _i(valuesDict.get("harderPercent") or 40, -1)
        if harder < 10 or harder > 300:
            errors["harderPercent"] = "Must be a whole number from 10 to 300."
        bad_addrs = [
            addr.strip()
            for addr in (valuesDict.get("emailRecipients") or "").split(",")
            if addr.strip() and ("@" not in addr or addr.strip().startswith("@")
                                 or addr.strip().endswith("@"))
        ]
        if bad_addrs:
            errors["emailRecipients"] = (
                f"Not a valid email address: {', '.join(bad_addrs)}. Separate several "
                f"addresses with commas.")
        if errors:
            return (False, valuesDict, errors)
        return (True, valuesDict)

    # --------------------------------------------------------
    # Main loop
    # --------------------------------------------------------

    def runConcurrentThread(self):
        try:
            while True:
                for dev_id in list(self.devices.keys()):
                    try:
                        dev = indigo.devices[dev_id]
                        self._tick_device(dev)
                        self._tick_ok(dev_id)
                    except Exception:
                        self._tick_failed(dev_id, f"tick failed for device {dev_id}")
                for dev_id in list(self.cool_devices.keys()):
                    try:
                        self._cool_tick(indigo.devices[dev_id])
                        self._tick_ok(("cool", dev_id))
                    except Exception:
                        self._tick_failed(("cool", dev_id),
                                          f"tick failed for fridge or freezer {dev_id}")
                try:
                    self._cool_save()
                except Exception:
                    self.logger.exception("could not save the fridge and freezer history")
                self.sleep(TICK_SECONDS)
        except self.StopThread:
            pass

    def _tick_failed(self, key, what):
        """Log a failed tick. Called from inside the except block.

        The full traceback goes out the first time, when the error changes, and
        then at most hourly; a fault that stands would otherwise write a whole
        traceback every 20 seconds.
        """
        text = (traceback.format_exc().strip().splitlines() or ["unknown error"])[-1]
        now  = time.time()
        seen = self.tick_errors.get(key)
        if seen is None or seen["text"] != text or now - seen["logged"] >= TICK_ERROR_REPEAT_SECONDS:
            self.logger.exception(what)
            self.tick_errors[key] = {"text": text, "logged": now}
        elif self.debug:
            self.logger.debug(f"{what} again: {text}")

    def _tick_ok(self, key):
        if self.tick_errors.pop(key, None) is not None:
            self.logger.info(f"{'fridge or freezer' if isinstance(key, tuple) else 'device'} "
                             f"{key[1] if isinstance(key, tuple) else key} is ticking properly again")

    # --------------------------------------------------------
    # Programme learning (1.14.0)
    # --------------------------------------------------------

    def _programme_path(self):
        return _os.path.join(indigo.server.getInstallFolderPath(), "Preferences",
                             "Plugins", PLUGIN_ID, "programmes.json")

    def _prog(self, dev_id):
        """This appliance's {"store", "inflight"}, reading the file on first use."""
        with self.prog_lock:
            if not self.prog_file_read:
                self.prog_file_read = True
                try:
                    data, problem = programmes.load_file(self._programme_path())
                except Exception:
                    data, problem = {}, "could not be read"
                    self.logger.exception("programmes file")
                if problem:
                    self.logger.warning(f"Learned programmes: {problem}")
                for key, entry in data.items():
                    try:
                        store, dropped = programmes.clean_store(entry["store"])
                        if dropped:
                            self.prog_keep_bad = True
                            self.logger.warning(
                                f"Learned programmes for device {key}: {dropped} damaged "
                                f"programme(s) were dropped; the rest were kept. The file "
                                f"as it was is kept as programmes.json.bad.")
                        self.prog_data[int(key)] = {
                            "store": store,
                            "inflight": programmes.clean_inflight(entry.get("inflight"))}
                    except Exception:
                        self.prog_keep_bad = True
                        self.logger.warning(f"Learned programmes for device {key} were damaged "
                                            f"and have been dropped. The file as it was is "
                                            f"kept as programmes.json.bad.")
            entry = self.prog_data.get(dev_id)
            if entry is None:
                entry = {"store": programmes.new_store(), "inflight": None}
                self.prog_data[dev_id] = entry
            return entry

    def _save_programmes(self):
        with self.prog_lock:
            try:
                path = self._programme_path()
                if self.prog_keep_bad:
                    # Something was dropped on reading: keep the file as it was
                    # once, before it is written over, so nothing is lost for good.
                    self.prog_keep_bad = False
                    if _os.path.exists(path):
                        shutil.copyfile(path, path + ".bad")
                programmes.save_file(path, {str(k): v for k, v in self.prog_data.items()})
            except Exception:
                self.logger.exception("could not save the learned programmes")

    def _learning_guard(self, dev, what, fn, *args):
        """Run a learning step so a fault in it never stops cycle detection.

        The first fault of each kind for an appliance is logged with its trace;
        repeats are silent, so a standing fault does not fill the log every tick.
        """
        try:
            return fn(*args)
        except Exception:
            key = (dev.id, "fault-" + what)
            if key not in self.noted:
                self.noted.add(key)
                self.logger.exception(
                    f"[{dev.name}] programme learning failed ({what}); cycle detection "
                    f"carries on without it. Further faults of this kind are not logged.")
            return None

    def _note_unproven(self, dev, feature, text):
        """One INFO line the first time an unproven feature runs on an appliance."""
        if (dev.id, feature) in self.noted:
            return
        self.noted.add((dev.id, feature))
        self.logger.info(f"[{dev.name}] {text} It is built from the documents and has "
                         f"not yet been proven on a real appliance, so please report "
                         f"how it gets on.")

    @staticmethod
    def _set_if_changed(dev, key, value, uiValue=None):
        if dev.states.get(key) != value:
            _write_state(dev, key, value, uiValue)

    def _write_programme_totals(self, dev):
        store = self._prog(dev.id)["store"]
        self._set_if_changed(dev, "learnedProgrammes", len(store["programmes"]))
        self._set_if_changed(dev, "programmeSummary", programmes.summary(store) or "none yet")

    def _blank_programme_states(self, dev):
        """Show no programme and no time remaining."""
        self.prog_last_name.pop(dev.id, None)
        self._set_if_changed(dev, "programmeName", "")
        self._set_if_changed(dev, "programmeConfidence", 0)
        self._set_if_changed(dev, "minutesRemaining", -1, "n/a")
        self._set_if_changed(dev, "expectedFinishAt", 0)
        self._set_if_changed(dev, "progressPercent", 0)

    def _start_programme_and_door(self, dev):
        """Seed the 1.14.0 states, and pick up where a restart left off."""
        if _i(dev.states.get("programmeStateVersion"), 0) < 1:
            self._blank_programme_states(dev)
            _write_state(dev, "minutesRemaining", -1, "n/a")
            _write_state(dev, "learnedProgrammes", 0)
            _write_state(dev, "programmeSummary", "none yet")
            _write_state(dev, "programmeStateVersion", 1)
        if _learning_on(dev):
            entry = self._prog(dev.id)
            self._write_programme_totals(dev)
            self._note_unproven(dev, "learn",
                "Programme learning is on: the appliance learns each programme it runs and "
                "shows the time left once a programme has been seen twice.")
            started  = _i(dev.states.get("cycleStartedAt"), 0)
            inflight = entry.get("inflight")
            if (dev.states.get("cycleState") in ("running", "finishing") and started
                    and isinstance(inflight, dict) and inflight.get("started") == started
                    and isinstance(inflight.get("bins"), dict)):
                named = bool(dev.states.get("programmeName"))
                left = _i(dev.states.get("minutesRemaining"), -1)
                self.trace[dev.id] = {"started": started, "bins": inflight["bins"],
                                      "saved": int(time.time()), "recognised": named,
                                      "nearly": named and 0 <= left <= _nearly_minutes(dev)}
                self.logger.info(f"[{dev.name}] picked up the cycle's power trace after the restart.")
        if _door_config(dev) is not None:
            self._note_unproven(dev, "door",
                "The door sensor is set: the appliance notes when the door is opened after a "
                "cycle and can remind you to empty it.")

    def _trace_start(self, dev, now, watts):
        """Begin the power trace of a cycle that has just started."""
        self.trace.pop(dev.id, None)
        if not _learning_on(dev):
            return
        bins = {}
        programmes.add_sample(bins, 0, watts)
        self.trace[dev.id] = {"started": now, "bins": bins, "saved": now,
                              "recognised": False, "nearly": False}
        # The saved in-flight record shares the live bins, so any save (every
        # five minutes, or when the plugin stops) keeps the trace so far.
        with self.prog_lock:
            self._prog(dev.id)["inflight"] = {"started": now, "bins": bins}

    def _trace_sample(self, dev, now, watts):
        """Add this reading to the running cycle's trace and keep the match up to date."""
        tr = self.trace.get(dev.id)
        if tr is None:
            return
        with self.prog_lock:
            programmes.add_sample(tr["bins"], now - tr["started"], watts)
            if now - tr["saved"] >= 300:
                tr["saved"] = now
                entry = self._prog(dev.id)
                entry["inflight"] = {"started": tr["started"], "bins": tr["bins"]}
                self._save_programmes()
        self._update_programme(dev, now)

    def _update_programme(self, dev, now):
        tr = self.trace.get(dev.id)
        if tr is None:
            return
        with self.prog_lock:
            store = self._prog(dev.id)["store"]
            found = programmes.match_running(tr["bins"], now - tr["started"], store)
        if found is None:
            if self.prog_last_name.get(dev.id) is not None or dev.states.get("programmeName"):
                self._blank_programme_states(dev)
            return
        prog = found["programme"]
        left = found["remaining_minutes"]
        ui   = "due about now" if left <= 0 else f"about {left} min"
        # From the cycle's start, so it holds steady from tick to tick (and
        # stays put once the cycle runs past the programme's usual length).
        finish = int(tr["started"] + round(float(prog["minutes"]) * 60))
        self._set_if_changed(dev, "programmeName", prog["name"])
        self._set_if_changed(dev, "programmeConfidence", found["confidence"])
        self._set_if_changed(dev, "minutesRemaining", left, ui)
        self._set_if_changed(dev, "expectedFinishAt", finish, _say_time(finish))
        self._set_if_changed(dev, "progressPercent", found["progress"])
        if self.prog_last_name.get(dev.id) != prog["name"]:
            self.prog_last_name[dev.id] = prog["name"]
            self.logger.info(
                f"[{dev.name}] this looks like {prog['name']} ({found['confidence']}% sure): "
                f"{ui} to go, finishing at about {_say_time(finish)}.")
        figures = {"programmeName": prog["name"], "minutesRemaining": left,
                   "expectedFinishAt": finish}
        recognised_now = not tr.get("recognised")
        nearly_now     = not tr.get("nearly") and left <= _nearly_minutes(dev)
        if recognised_now:
            tr["recognised"] = True
            self._fire_event(dev, "programmeRecognised")
        if nearly_now:
            tr["nearly"] = True
            self._fire_event(dev, "nearlyFinished")
        # Both in one tick (a programme first recognised near its end): one
        # message, the almost-done one, which names the programme and the time.
        if recognised_now and not (nearly_now and self._wants_notice(dev, "almostDone")):
            self._notify(dev, "programmeRecognised", fire=False, figures=figures)
        if nearly_now:
            self._notify(dev, "almostDone", fire=False, figures=figures)

    def _learn_cycle(self, dev, started_at, minutes, duration_known, kwh):
        """Add the cycle that has just finished to the learned programmes.

        Returns the name of the programme it matched when that programme was
        already known, otherwise "".
        """
        tr = self.trace.get(dev.id)
        if tr is None or not duration_known or tr["started"] != started_at:
            self.logger.info(f"[{dev.name}] this cycle's power trace was not kept from the "
                             f"start, so it was not learned from.")
            return ""
        if not programmes.learnable(minutes):
            # Short bursts (a pump-out, a door lock) cannot be compared, and
            # each would otherwise become a programme of its own.
            self.logger.info(f"[{dev.name}] this cycle lasted {_plural(int(minutes), 'minute')}, "
                             f"too short to learn from (it needs "
                             f"{programmes.MIN_LEARN_MINUTES}).")
            return ""
        profile = programmes.finished_profile(tr["bins"], minutes)
        if profile is None:
            self.logger.info(f"[{dev.name}] this cycle's power trace has too many gaps, so it "
                             f"was not learned from.")
            return ""
        with self.prog_lock:
            entry = self._prog(dev.id)
            ids_before = {p["id"] for p in entry["store"]["programmes"]}
            prog, created, before = programmes.learn(entry["store"], profile, minutes, kwh,
                                                     now=time.time())
            entry["inflight"] = None
            if prog is None:
                self.logger.warning(
                    f"[{dev.name}] {programmes.MAX_PROGRAMMES} programmes are already learned "
                    f"and this cycle matches none of them, so it was not added. Forget one "
                    f"that is no use with the Forget Programme action.")
                return ""
            gone = ids_before - {p["id"] for p in entry["store"]["programmes"]}
            self._save_programmes()
        self._write_programme_totals(dev)
        if gone:
            self.logger.info(
                f"[{dev.name}] {programmes.MAX_PROGRAMMES} programmes were already learned, "
                f"so the oldest one seen only once and never named made way for this one.")
        if created:
            self.logger.info(
                f"[{dev.name}] learned a new programme, {prog['name']} ({minutes} min). "
                f"It will be recognised once the appliance has run it twice.")
            return ""
        self.logger.info(
            f"[{dev.name}] that cycle matched {prog['name']}, which has now run {prog['count']} times.")
        return prog["name"]

    # --------------------------------------------------------
    # Door sensor (1.14.0)
    # --------------------------------------------------------

    def _read_door(self, dev, cfg):
        """"open", "closed" or None. A sensor that cannot be read is warned about hourly."""
        dr = self.door_rt.setdefault(dev.id, {"prev": None, "opened_finishing": False, "fault": 0})
        why = None
        if cfg["id"] not in indigo.devices:
            why = f"the door sensor (device id {cfg['id']}) no longer exists"
        else:
            sensor = indigo.devices[cfg["id"]]
            if cfg["key"] not in sensor.states:
                why = f"door sensor '{sensor.name}' has no state called '{cfg['key']}'"
            else:
                reading = _door_reading(sensor.states.get(cfg["key"]), cfg["open_when"])
                if reading is not None:
                    return reading
                why = (f"door sensor '{sensor.name}' reads "
                       f"{sensor.states.get(cfg['key'])!r}, which is not open or closed")
        now = time.time()
        if now - dr["fault"] >= FAULT_REPEAT_SECONDS:
            dr["fault"] = now
            self.logger.warning(f"[{dev.name}] {why}, so the door cannot be followed.")
        return None

    def _poll_door(self, dev, state, now):
        """Follow the door sensor.

        Returns (emptied on this tick, the reading: "open", "closed" or None).
        A door first seen open (after a restart) is not taken as emptied, as
        the plugin never saw it shut; _unload_step sends no reminder while it
        reads open, though.
        """
        cfg = _door_config(dev)
        if cfg is None:
            return False, None
        dr      = self.door_rt.setdefault(dev.id, {"prev": None, "opened_finishing": False, "fault": 0})
        reading = self._read_door(dev, cfg)
        prev    = dr["prev"]
        if reading is not None:
            dr["prev"] = reading
        self._set_if_changed(dev, "doorState", reading or "unknown")
        if prev == "closed" and reading == "open":
            if state == "doorWait":
                if not _as_bool(dev.states.get("loadEmptied"), False):
                    self._mark_emptied(dev, now)
                    return True, reading
            elif state == "finishing":
                # Opened while the plugin was still waiting out the end-of-cycle
                # debounce: counts as emptied if the cycle then really ends.
                dr["opened_finishing"] = True
        return False, reading

    def _mark_emptied(self, dev, now, how="door opened after the cycle"):
        _write_state(dev, "loadEmptied", True)
        _write_state(dev, "loadEmptiedAt", now)
        log(f"{dev.name}: {how}, so it has been emptied")
        self._withdraw_held(dev, "it has been emptied", events=("doorReady", "unloadReminder"))
        self._notify(dev, "loadEmptied")

    def _mark_emptied_by_hand(self, dev):
        """Mark as Emptied: what opening the door does, for any appliance.

        In doorWait it ends the reminders to empty it (and the wait kept for
        them); while the cycle is finishing it counts once the cycle really
        ends, as an opened door does. Returns a sentence saying what it did.
        """
        state = dev.states.get("cycleState", "idle")
        now   = int(time.time())
        if state == "doorWait":
            if _as_bool(dev.states.get("loadEmptied"), False):
                self._withdraw_held(dev, "it has been marked as emptied",
                                    events=("doorReady", "unloadReminder"))
                return f"{dev.name}: already marked as emptied, so nothing changed"
            self._mark_emptied(dev, now, how="marked as emptied by hand")
            return f"{dev.name}: marked as emptied, so no more reminders to empty it"
        if state == "finishing":
            self.door_rt.setdefault(dev.id, {"prev": None, "opened_finishing": False,
                                             "fault": 0})["opened_finishing"] = True
            return (f"{dev.name}: marked as emptied; it counts once the cycle has "
                    f"really ended")
        self._withdraw_held(dev, "it has been marked as emptied",
                            events=("doorReady", "unloadReminder"))
        return (f"{dev.name}: Mark as Emptied did nothing, as no finished cycle is "
                f"waiting to be emptied (it is '{state}')")

    def _unload_step(self, dev, elapsed, door_delay, emptied, reading="closed"):
        """Send the reminder to empty the appliance when one is due.

        Returns True while more reminders are still to come, which keeps the
        appliance in doorWait past its socket reminder. Only a door that reads
        closed is reminded about: one that cannot be read (None) is not known
        to be full, and is warned about already, and one standing open (first
        seen open after a restart, when the opening was missed) is not shut on
        a full load.
        """
        minutes = _i(dev.pluginProps.get("unloadReminderMinutes") or 0, 0)
        if minutes <= 0 or emptied or reading != "closed":
            return False
        limit = _i(dev.pluginProps.get("unloadReminderMax") or 3, 3)
        count = _i(dev.states.get("unloadReminderCount"), 0)
        if count >= limit:
            return False
        if elapsed >= door_delay + (count + 1) * minutes * 60:
            count += 1
            _write_state(dev, "unloadReminderCount", count)
            self._notify(dev, "unloadReminder")
            log(f"{dev.name}: reminder {count} of {limit} to empty the appliance")
        return count < limit

    # --------------------------------------------------------
    # State machine
    # --------------------------------------------------------

    def _set_source_fault(self, dev, key, message, ui_message):
        """Record a source fault, logging it once rather than every tick.

        The same missing device used to log an ERROR every 20 seconds for every
        appliance, forever. Log it on entry, repeat at most hourly so it is not
        lost from a long log, and mark the device red so the fault is visible
        in the Indigo device list without reading the log at all.
        """
        now   = time.time()
        fault = self.source_faults.get(dev.id)
        if fault is None or fault["key"] != key:
            self.logger.error(message)
            self.source_faults[dev.id] = {"key": key, "logged": now}
            try:
                dev.setErrorStateOnServer(ui_message)
            except Exception:
                self.logger.debug("could not set the device error state", exc_info=True)
        elif (now - fault["logged"]) >= FAULT_REPEAT_SECONDS:
            self.logger.error(message)
            fault["logged"] = now

    def _clear_source_fault(self, dev):
        """Clear a latched source fault once the meter reads properly again.

        Also clears one of this plugin's own fault texts left on the device with
        nothing latched: a fix in the settings dialog restarts the device, the
        restart drops the latch, and the red error used to stay for ever.
        """
        latched = self.source_faults.pop(dev.id, None) is not None
        if not latched and str(getattr(dev, "errorState", "") or "") not in SOURCE_FAULT_TEXTS:
            return
        self.logger.info(f"[{dev.name}] power meter readable again")
        try:
            dev.setErrorStateOnServer(None)
        except Exception:
            self.logger.debug("could not clear the device error state", exc_info=True)

    def _tick_device(self, dev):
        """One tick of the appliance's cycle state machine.

        Held under cycle_lock, and the device fetched again inside it, so a
        Reset, Finish or programme action cannot land between the tick reading
        the state and writing it back.
        """
        with self.cycle_lock:
            try:
                fresh = indigo.devices[dev.id]
            except Exception:
                fresh = dev
            try:
                self._release_held(fresh, int(time.time()))
            except Exception:
                self.logger.exception(f"[{fresh.name}] could not send the message held "
                                      f"for quiet hours")
            self._tick_device_locked(fresh)

    def _tick_device_locked(self, dev):
        props        = dev.pluginProps
        src_id       = _i(props.get("sourceDeviceId"), 0)
        # Stripped like the other two names: the dialog strips when it checks.
        state_key    = (props.get("sourceStateKey") or "").strip() or "powerWatts"
        energy_key   = (props.get("sourceEnergyStateKey", "energyKwhToday") or "").strip()
        run_w        = _f(props.get("runThresholdWatts"), 5.0)
        idle_w       = _f(props.get("idleThresholdWatts"), 2.0)
        debounce_s   = _i(props.get("debounceMinutes"), 3) * 60
        door_delay   = _i(props.get("doorDelayMinutes"), 2) * 60
        socket_delay = _i(props.get("socketReminderMinutes"), 30) * 60
        max_cycle_s  = _i(props.get("maxCycleMinutes"), 0) * 60
        stale_s      = _i(props.get("sourceStaleMinutes"), 0) * 60
        rejoin_s     = max(0, _i(props.get("rejoinMinutes") or 0, 0)) * 60
        interrupt_s  = max(0, _i(props.get("interruptMinutes") or 0, 0)) * 60
        # With rejoin on, the finished messages wait until the cycle can no
        # longer be joined back, so one cycle gets one finished message.
        door_delay   = max(door_delay, rejoin_s)
        now          = int(time.time())
        state        = dev.states.get("cycleState", "idle")

        def fault(key, message, ui_message):
            self._set_source_fault(dev, key, message, ui_message)
            # A meter fault must not silence the overrun watchdog: a cycle
            # stuck open behind a fault is just as stuck. The plugin is still
            # watching, so the tick time is kept too, or a restart would take
            # the fault as an outage and drop the cycle's length.
            if state in ("running", "finishing"):
                self._cycle_progress(dev, now)
                self._check_cycle_overrun(dev, now, max_cycle_s)

        if src_id == 0 or src_id not in indigo.devices:
            fault("missing-device",
                  f"[{dev.name}] the power meter it watches is not configured or no longer "
                  f"exists (device id {src_id}). Open this appliance's settings and pick one.",
                  "no source device")
            return

        src = indigo.devices[src_id]
        if not getattr(src, "enabled", True):
            # A disabled device keeps its last states, which would be read as
            # live for ever.
            fault("disabled",
                  f"[{dev.name}] meter '{src.name}' is disabled in Indigo, so its readings "
                  f"are frozen. Enable it, or pick another meter in this appliance's settings.",
                  "meter disabled")
            return
        if state_key not in src.states:
            # Without this the read below silently returns 0.0 W, so a mistyped
            # state name leaves the appliance idle forever with nothing logged.
            keys = sorted(str(k) for k in src.states.keys() if not str(k).endswith(".ui"))
            fault(f"missing-state:{state_key}",
                  f"[{dev.name}] meter '{src.name}' has no state called '{state_key}', so no "
                  f"power reading can be taken. Available states: "
                  f"{', '.join(keys[:12]) or '(none)'}",
                  "no power state")
            return

        # Does the meter claim to be reachable? Worked out here, before the
        # silence check below, because the two answer different questions and
        # the order between them matters — see the comment there.
        #
        # The state name is configurable (v1.9.0). A key that is absent from
        # the meter, or blanked in the settings, means "no opinion" and the
        # appliance is treated as online, which keeps every existing device
        # working unchanged. A word that says neither online nor offline is
        # also taken as online, and said once, rather than read as offline.
        online_key = (props.get("sourceOnlineStateKey", "deviceOnline") or "").strip()
        if not online_key or online_key not in src.states:
            src_online = True
        else:
            raw_online = src.states.get(online_key)
            src_online = _online_reading(raw_online)
            if src_online is None:
                src_online = True
                note = (dev.id, f"online-word:{raw_online}")
                if note not in self.noted:
                    self.noted.add(note)
                    self.logger.warning(
                        f"[{dev.name}] meter '{src.name}' state '{online_key}' reads "
                        f"{raw_online!r}, which says neither online nor offline, so the meter "
                        f"is taken as online. Clear Meter online state key in this "
                        f"appliance's settings if that state means something else.")

        # A meter can stop reporting without ever SAYING it is offline, and the
        # appliance then sits there looking idle for ever.
        #
        # Only checked while the meter claims to be ONLINE. A meter that honestly
        # reports itself offline is handled by the offline path below, which
        # moves the appliance to "off"; raising "meter silent" first would block
        # that (found 28-07-2026, testing against real hardware).
        #
        # Off by default, because a meter that only writes a CHANGED value
        # legitimately looks silent whenever the appliance is idle.
        if src_online and stale_s > 0:
            silence = _source_silence_seconds(src)
            if silence is not None and silence >= stale_s:
                fault("stale-source",
                      f"[{dev.name}] meter '{src.name}' says it is online but has not reported "
                      f"for {silence / 60:.0f} min (limit {stale_s // 60} min), so its readings "
                      f"cannot be trusted. The appliance is left as it is until it reports again.",
                      "meter silent")
                return

        # A power state that is there but blank, not a number or not finite is
        # not a reading of 0 W. Taken as 0 W it ended real cycles early, and a
        # NaN held a cycle in running for ever. While the meter says it is
        # offline an unreadable value is expected and is not a fault.
        watts = _f(src.states.get(state_key), None)
        if watts is None and src_online:
            fault(f"bad-value:{state_key}",
                  f"[{dev.name}] meter '{src.name}' state '{state_key}' reads "
                  f"{src.states.get(state_key)!r}, which is not a number of watts. The cycle "
                  f"is left as it is until it reads properly.",
                  "unreadable power")
            return

        self._clear_source_fault(dev)
        self._roll_month(dev, now)

        if watts is not None:
            _write_state(dev, "currentWatts", value=watts, uiValue=f"{watts:.1f} W")
        door_emptied_now, door_reading = self._poll_door(dev, state, now)
        rt = self.runtime.setdefault(dev.id, {"peak": 0.0, "kwh_start": None, "above": 0})

        if self.debug:
            self.logger.debug(f"[{dev.name}] state={state} watts={watts}")

        # --------------------------------------------------------
        # Source online / offline handling (v1.2.5)
        #
        # A meter that says it is offline in idle, finishing or doorWait is
        # taken as the appliance switched off at the wall: the appliance goes
        # to "off", which cancels the pending socket reminder. Offline is
        # ignored in "running" so a mid-cycle network blip never drops the
        # cycle. In finishing and doorWait a few offline readings in a row are
        # needed first, so a blip during a pause cannot split one wash in two.
        # --------------------------------------------------------
        if not src_online:
            if state in ("running", "finishing"):
                self._cycle_progress(dev, now)     # still watching: keep the tick time
            rt["offline"] = rt.get("offline", 0) + 1
            if not rt.get("offline_since"):
                rt["offline_since"] = now
            # Cut short (1.16.0, off unless set): a cycle whose meter went
            # offline while it was running, and stays offline this long, lost
            # its power part-way through. Until then a cycle that has moved on
            # to finishing on the meter's last reading is held where it is, so
            # it is not recorded as finished meanwhile.
            if state == "running" and rt["offline"] == 1:
                rt["offline_in_run"] = True
            if interrupt_s > 0 and state in ("running", "finishing") and rt.get("offline_in_run"):
                if (rt["offline"] >= OFFLINE_CONFIRM_TICKS
                        and now - rt["offline_since"] >= interrupt_s):
                    rt.pop("offline_in_run", None)
                    self._enter_interrupted(dev, rt["offline_since"], src, energy_key, "offline")
                    self._enter_off(dev)
                    return
                if state == "finishing":
                    return
            if state in _OFFLINE_OK_STATES:
                if state in ("finishing", "doorWait") and rt["offline"] < OFFLINE_CONFIRM_TICKS:
                    if self.debug:
                        self.logger.debug(f"[{dev.name}] meter offline "
                                          f"{rt['offline']}/{OFFLINE_CONFIRM_TICKS}")
                    return
                # A cycle waiting out the end-of-cycle debounce is a real,
                # finished cycle — write its duration, peak and energy before
                # the appliance goes to "off", instead of losing it.
                if state == "finishing":
                    low_since = _i(dev.states.get("lowSince"), 0)
                    if low_since <= 0 or low_since > now:
                        low_since = now
                    self.logger.info(
                        f"[{dev.name}] the meter went offline while the cycle was "
                        f"finishing — recording the cycle now, then marking the "
                        f"appliance off. No door-ready alert will be sent."
                    )
                    self._enter_door_wait(dev, finished_at=low_since,
                                          src=src, energy_key=energy_key)
                elif state == "doorWait" and not _as_bool(
                        dev.states.get("doorNotified"), False):
                    self.logger.info(
                        f"[{dev.name}] the meter went offline before the door-ready "
                        f"alert was due, so the cycle ended without one."
                    )
                self._enter_off(dev)
                return
            if state == "running":
                offline_for = now - rt["offline_since"]
                if offline_for >= OFFLINE_RUNNING_WARN_SECONDS and not rt.get("offline_warned"):
                    rt["offline_warned"] = True
                    self.logger.warning(
                        f"[{dev.name}] meter '{src.name}' has said it is offline for "
                        f"{_say_minutes(offline_for // 60)} while a cycle was running. The "
                        f"cycle is kept open until the meter reports again. If the appliance "
                        f"was switched off, use Finish Cycle Now or Reset Appliance to Idle.")
            # running: ignore offline and keep ticking on whatever the meter
            # still shows; with no reading at all, only the watchdog runs.
            if watts is None:
                if state == "running":
                    self._check_cycle_overrun(dev, now, max_cycle_s)
                return
        else:
            rt["offline"] = 0
            rt.pop("offline_since", None)
            rt.pop("offline_warned", None)
            rt.pop("offline_in_run", None)
            # Source is online — if we were sitting in "off", revert to
            # idle and continue into the FSM so an already-drawing
            # appliance is promoted to running on the same tick.
            if state == "off":
                log(f"{dev.name}: source back online — resetting to idle")
                self._reset_to_idle(dev)
                state = "idle"
            # Cut short (1.16.0, off unless set): the plug's own switch turned
            # off while the cycle was drawing power. The cycle is held where it
            # is meanwhile, so the end-of-cycle wait cannot finish it normally.
            if interrupt_s > 0 and state in ("running", "finishing") and _is_switched_off(src):
                if state == "running" and not rt.get("cut_at"):
                    rt["cut_at"], rt["cut_ticks"] = now, 0
                if rt.get("cut_at"):
                    rt["cut_ticks"] = rt.get("cut_ticks", 0) + 1
                    if (rt["cut_ticks"] >= OFFLINE_CONFIRM_TICKS
                            and now - rt["cut_at"] >= interrupt_s):
                        cut_at = rt.pop("cut_at")
                        rt.pop("cut_ticks", None)
                        self._enter_interrupted(dev, cut_at, src, energy_key, "switched")
                        self._reset_to_idle(dev)
                    return
            else:
                rt.pop("cut_at", None)
                rt.pop("cut_ticks", None)

        if state in ("running", "finishing"):
            self._cycle_progress(dev, now)
            self._follow_energy(dev, src, energy_key)

        if state == "idle":
            # Require consecutive above-threshold ticks before declaring a
            # cycle, so one stray reading cannot invent a whole cycle and its
            # three notifications (v1.7.0).
            if watts >= run_w:
                rt["above"] = rt.get("above", 0) + 1
                if rt["above"] >= START_CONFIRM_TICKS:
                    self._enter_running(dev, now, src, energy_key, watts)
                elif self.debug:
                    self.logger.debug(
                        f"[{dev.name}] above threshold {rt['above']}/{START_CONFIRM_TICKS}"
                    )
            else:
                rt["above"] = 0

        elif state == "running":
            self._track_peak(dev, watts)
            self._learning_guard(dev, "trace", self._trace_sample, dev, now, watts)
            self._check_cycle_overrun(dev, now, max_cycle_s)
            if watts < idle_w:
                _write_state(dev, "lowSince", value=now)
                _write_state(dev, "cycleState", value="finishing")
                if self.debug:
                    self.logger.debug(f"[{dev.name}] entered finishing at {now}")

        elif state == "finishing":
            self._track_peak(dev, watts)
            self._learning_guard(dev, "trace", self._trace_sample, dev, now, watts)
            # Also checked here: a meter oscillating around the idle threshold
            # flips running/finishing for ever without either state ageing out,
            # and that is just as stuck as one pinned above the run threshold.
            self._check_cycle_overrun(dev, now, max_cycle_s)
            if watts >= run_w:
                _write_state(dev, "lowSince", value=0)
                _write_state(dev, "cycleState", value="running")
                # Power came back, so a door opened meanwhile was a pause, not the end.
                self.door_rt.setdefault(dev.id, {"prev": None, "opened_finishing": False,
                                                 "fault": 0})["opened_finishing"] = False
                if self.debug:
                    self.logger.debug(f"[{dev.name}] returned to running")
            else:
                low_since = _i(dev.states.get("lowSince"), 0)
                if low_since <= 0 or low_since > now:
                    # No record of when power dropped (a damaged state), or a
                    # time in the future (the clock stepped back): count from
                    # now, or the cycle would never end.
                    self.logger.warning(
                        f"[{dev.name}] the time power dropped reads {low_since}, which "
                        + ("is in the future, so check the system clock"
                           if low_since > now else "is not a time")
                        + "; the end-of-cycle wait starts again from now.")
                    _write_state(dev, "lowSince", value=now)
                    low_since = now
                if (now - low_since) >= debounce_s:
                    self._enter_door_wait(dev, finished_at=low_since,
                                          src=src, energy_key=energy_key)

        elif state == "doorWait":
            if watts >= run_w:
                # A new cycle needs the same readings in a row as one from idle,
                # so one stray reading cannot start a phantom cycle and cancel
                # this cycle's alerts. Until then the timers below carry on.
                rt["above"] = rt.get("above", 0) + 1
                if rt["above"] >= START_CONFIRM_TICKS:
                    self._enter_running(dev, now, src, energy_key, watts,
                                        rejoin=self._rejoin_record(dev, now, rejoin_s))
                    return
            else:
                rt["above"] = 0
            finished_at     = _i(dev.states.get("cycleFinishedAt"), 0)
            raw_elapsed     = now - finished_at if finished_at else 0
            if raw_elapsed < 0:
                # A clock step-back would otherwise hold the appliance in
                # doorWait until real time caught up again.
                self.logger.warning(
                    f"[{dev.name}] the cycle appears to have finished "
                    f"{abs(raw_elapsed)} s in the future — check the system clock."
                )
            elapsed         = max(0, raw_elapsed)
            door_notified   = _as_bool(dev.states.get("doorNotified"), False)
            socket_notified = _as_bool(dev.states.get("socketNotified"), False)

            # Alerts that fell due while the plugin was not running (a long
            # stop) would arrive together about a cycle long over. The door
            # alert unsent when the socket reminder is already due, or a socket
            # reminder an hour overdue, can only mean that: send neither. The
            # debounce is added because a cycle reaches doorWait that long
            # after it finished, which is normal.
            late_door   = (not door_notified and door_delay < socket_delay
                           and elapsed >= socket_delay + debounce_s)
            late_socket = (not socket_notified
                           and elapsed >= socket_delay + debounce_s + LATE_ALERT_SECONDS)
            if late_door or late_socket:
                said = _say_when(finished_at) if finished_at > 0 else None
                log(f"{dev.name}: the cycle finished"
                    + (f" at {said}" if said else "")
                    + ", but the plugin was not running when its alerts were due, so "
                      "they are not sent now. Back to idle.")
                self._reset_to_idle(dev)
                return

            # Door sensor (1.14.0): keep reminding to empty it while it is
            # still full. hold stays True while more reminders are to come.
            # With no sensor (1.16.0) the reminders run until Mark as Emptied.
            hold = False
            if _tracks_emptying(dev):
                emptied = door_emptied_now or _as_bool(dev.states.get("loadEmptied"), False)
                if _door_config(dev) is None:
                    door_reading = "closed"
                hold = self._unload_step(dev, elapsed, door_delay, emptied, door_reading)

            # The notified flag is set BEFORE notifying on purpose: if a channel
            # blows up we must not re-notify every 20 seconds forever. _notify
            # guards each channel internally, so a failure is logged, not lost.
            if not door_notified and elapsed >= door_delay:
                _write_state(dev, "doorNotified", value=True)
                self._notify(dev, "doorReady")
                log(f"{dev.name}: door ready ({elapsed // 60} min after cycle end)")

            if not socket_notified and elapsed >= socket_delay:
                _write_state(dev, "socketNotified", value=True)
                if _is_switched_off(src):
                    # The plug's own switch is already off: nothing to remind.
                    log(f"{dev.name}: no socket-off reminder sent, as its plug is "
                        f"already switched off")
                else:
                    self._notify(dev, "socketReminder")
                    log(f"{dev.name}: socket-off reminder ({elapsed // 60} min after cycle end)")
                # Job done - back to idle, ready for the next cycle, unless
                # reminders to empty the appliance are still to come.
                if not hold:
                    self._reset_to_idle(dev)
            elif socket_notified and not hold:
                # Held past the socket reminder for unload reminders, now
                # finished, or the door sensor was taken away meanwhile.
                self._reset_to_idle(dev)

    def _cycle_progress(self, dev, now):
        """Keep how long the cycle has run, and when the plugin last ticked.

        cycleElapsedMinutes is the cycle's age for control pages. lastTickAt,
        kept at most every LAST_TICK_SAVE_SECONDS, lets a restart see that the
        plugin missed part of the cycle (deviceStartComm).
        """
        started = _i(dev.states.get("cycleStartedAt"), 0)
        minutes = max(0, (now - started) // 60) if started > 0 else 0
        self._set_if_changed(dev, "cycleElapsedMinutes", minutes)
        if now - _i(dev.states.get("lastTickAt"), 0) >= LAST_TICK_SAVE_SECONDS:
            _write_state(dev, "lastTickAt", value=now)

    def _follow_energy(self, dev, src, energy_key):
        """Watch the kWh counter through the cycle for a reset.

        A daily counter reset at midnight part-way through a cycle can climb
        back above the start reading by the end, and end minus start then
        gives a small figure that looks real. Any fall is remembered (in
        memory and on the device), and the cycle's energy is then not recorded.
        """
        rt = self.runtime.setdefault(dev.id, {"peak": 0.0, "kwh_start": None, "above": 0})
        if rt.get("kwh_start") is None or not energy_key or energy_key not in src.states:
            return
        reading = _f(src.states.get(energy_key), None)
        if reading is None or reading < 0:
            return
        last = rt.get("kwh_last")
        if last is None:
            last = rt["kwh_start"]
        if reading < last - KWH_FALL_TOLERANCE and not rt.get("kwh_reset"):
            rt["kwh_reset"] = True
            _write_state(dev, "cycleKwhReset", value=True)
            if self.debug:
                self.logger.debug(f"[{dev.name}] energy counter fell {last:.3f} -> {reading:.3f}")
        rt["kwh_last"] = reading

    def _roll_month(self, dev, now):
        """Start the month's totals afresh when a new local month begins.

        Only ever forwards: a cycle that finished last month and is recorded
        after the new month began must not put the totals back a month.
        Returns the month the totals are now for.
        """
        month = datetime.fromtimestamp(now).strftime("%Y-%m")
        kept  = str(dev.states.get("totalsMonth") or "")
        if kept == month or (kept and kept > month):
            return kept
        _write_state(dev, "totalsMonth", value=month)
        _write_state(dev, "monthCycleCount", value=0)
        _write_state(dev, "monthEnergyKwh", value=0.0, uiValue="0 kWh")
        _write_state(dev, "monthCostGbp", value=0.0, uiValue="£0.00")
        return month

    # --------------------------------------------------------
    # Transitions
    # --------------------------------------------------------

    def _check_cycle_overrun(self, dev, now, max_cycle_s):
        """Warn once when a cycle has run longer than the appliance allows.

        A meter stuck above the run threshold leaves the appliance reading
        "running" for ever, so the cycle never ends and no door-ready alert is
        ever sent — silently, because nothing is obviously wrong.

        It deliberately does NOT end the cycle. A cycle that never really
        finished has no honest duration, peak or energy to record, and inventing
        one would put a fabricated figure into the history and the cost. It
        warns, fires cycleOverrun, and leaves the decision to a human — the
        Reset Appliance to Idle action is the way out.
        """
        if max_cycle_s <= 0:
            return
        if _as_bool(dev.states.get("overrunNotified"), False):
            return
        started = _i(dev.states.get("cycleStartedAt"), 0)
        if not started:
            return                       # unknown start — nothing to measure
        # A joined cycle (1.16.0) is measured from its last start, so the time
        # it stood finished between the parts is not taken as running.
        joined = _load_json_state(dev, "rejoinedFrom")
        if joined and _i(joined.get("joinedAt"), 0) > started:
            started = _i(joined.get("joinedAt"), 0)
        elapsed = now - started
        if elapsed < max_cycle_s:
            return
        _write_state(dev, "overrunNotified", value=True)
        self.logger.warning(
            f"[{dev.name}] the cycle has been running {elapsed // 60} min, longer than "
            f"the {max_cycle_s // 60} min limit. The meter is probably stuck above the "
            f"run threshold, so the cycle will not end on its own and no door-ready "
            f"alert will follow. Use the Finish Cycle Now or Reset Appliance to Idle "
            f"action to clear it."
        )
        # Fires the cycleOverrun event as before, and sends a Pushover and email
        # only when the appliance has Notify on overrun ticked (off by default).
        self._notify(dev, "cycleOverrun")

    def _track_peak(self, dev, watts):
        """Update the in-cycle peak-watts tracker.

        Mirrored to a device state so the peak survives a plugin restart.
        Only written when it actually increases, so this costs at most a
        handful of writes per cycle rather than one every tick.
        """
        rt = self.runtime.setdefault(dev.id, {"peak": 0.0, "kwh_start": None, "above": 0})
        if watts > rt["peak"]:
            rt["peak"] = watts
            _write_state(dev, "cyclePeakWatts", value=watts, uiValue=f"{watts:.0f} W")

    def _enter_running(self, dev, now, src=None, energy_key="", watts=0.0, rejoin=None):
        """Start a cycle. rejoin is the finished cycle's record when this start
        is joined back to it (1.16.0): the cycle keeps its start time, and no
        started message, event or new power trace follows."""
        prev = dev.states.get("cycleState", "idle")
        # Snapshot the source energy counter so we can compute kWh used at
        # the end of the cycle. None means "no counter available".
        kwh_start = None
        if src is not None and energy_key:
            if energy_key not in src.states:
                # A mistyped key would otherwise fail silently forever, with
                # every cycle reporting no energy and no explanation.
                log(f"{dev.name}: source '{src.name}' has no state '{energy_key}' — "
                    f"cycle energy and cost cannot be measured. Check the "
                    f"Energy state key in this appliance's settings.", level="WARNING")
            else:
                kwh_start = _f(src.states.get(energy_key), -1.0)
                if kwh_start < 0:
                    kwh_start = None
        # Seed the peak with the reading that triggered the cycle, so a short
        # cycle cannot record a 0 W peak.
        self.runtime[dev.id] = {"peak": _f(watts, 0.0), "kwh_start": kwh_start, "above": 0}
        _write_state(dev, "cyclePeakWatts", value=_f(watts, 0.0),
                     uiValue=f"{_f(watts, 0.0):.0f} W")
        _write_state(dev,
            "cycleKwhStart",
            value=(kwh_start if kwh_start is not None else -1.0),
            uiValue=(f"{kwh_start:.3f} kWh" if kwh_start is not None else "n/a"),
        )
        # Which meter and counter the baseline came from, so a baseline from
        # another meter is never subtracted from this one (deviceStartComm).
        self._set_if_changed(dev, "cycleKwhSource",
                             f"{src.id}:{energy_key}" if kwh_start is not None else "")
        self._set_if_changed(dev, "cycleKwhReset", False)
        self._set_if_changed(dev, "cycleElapsedMinutes", 0)
        _write_state(dev, "lastTickAt", value=now)

        house = _read_house_totals(dev)
        _write_state(dev, "cycleHouseKwhStart",
                     value=(round(house[0], 4) if house else -1.0),
                     uiValue=(f"{house[0]:.3f} kWh" if house else "n/a"))
        _write_state(dev, "cycleHouseCostStart",
                     value=(round(house[1], 5) if house else -1.0),
                     uiValue=(f"\u00a3{house[1]:.2f}" if house else "n/a"))

        _write_state(dev, "cycleState",      value="running")
        if rejoin is not None:
            joined = dict(rejoin)
            joined["joinedAt"] = now
            _write_state(dev, "cycleStartedAt", value=_i(rejoin.get("start"), 0))
            _write_state(dev, "rejoinedFrom", value=json.dumps(joined))
        else:
            _write_state(dev, "cycleStartedAt", value=now)
            self._set_if_changed(dev, "rejoinedFrom", "")
        self._withdraw_held(dev, "the appliance has started again")
        _write_state(dev, "lowSince",        value=0)
        _write_state(dev, "doorNotified",    value=False)
        _write_state(dev, "socketNotified",  value=False)
        # Re-arm the overrun warning: this is a new cycle, and it gets its own
        # chance to run long. Without this a device warned once would never
        # warn again.
        _write_state(dev, "overrunNotified", value=False)
        if rejoin is None:
            self._learning_guard(dev, "trace start", self._trace_start, dev, now, watts)
        # Every new load starts un-emptied, whatever the settings: a Mark as
        # Emptied on an appliance with no door sensor or reminders must not
        # stay set and refuse every later join.
        self._new_load(dev)
        self.door_rt.setdefault(dev.id, {"prev": None, "opened_finishing": False,
                                         "fault": 0})["opened_finishing"] = False
        if rejoin is not None:
            said = _say_time(_i(rejoin.get("finishedAt"), 0))
            log(f"{dev.name}: started again within {_say_minutes(_i(dev.pluginProps.get('rejoinMinutes'), 0))} "
                f"of finishing" + (f" at {said}" if said else "")
                + ", so this is joined to the same cycle")
            return
        log(f"{dev.name}: cycle started")
        if prev != "running":
            self._notify(dev, "cycleStarted")

    def _plausible_cycle_kwh(self, dev, kwh_used, peak_w, minutes, kwh_start, kwh_now,
                             duration_known=True):
        """Reject a physically impossible cycle-energy delta.

        A cycle cannot consume more than its peak draw sustained for its whole
        duration, and both are known by the time this is called. Without the
        check, a source meter that briefly reports a lifetime total in a
        "today" counter writes nonsense straight into the stored state, the
        cost, and the notification the user reads.

        Returns the accepted kWh, or None when the delta is not believable.
        """
        # The duration-based ceiling is only meaningful when the duration is
        # actually known. An UNKNOWN duration reads as 0 minutes, which is not
        # the same as a short cycle — trusting it there would collapse the
        # ceiling and reject perfectly real readings. Fall back to the absolute
        # cap instead.
        ceiling = MAX_CYCLE_KWH
        if peak_w > 0 and duration_known:
            physical = (peak_w / 1000.0) * (max(minutes, 1) / 60.0) * KWH_PLAUSIBILITY_SLACK
            # Keep a small floor so a brief cycle with a modest sampled peak
            # cannot reject a perfectly real reading.
            ceiling = min(ceiling, max(physical, 0.05))
        if kwh_used > ceiling:
            log(f"{dev.name}: implausible cycle energy {kwh_used:.3f} kWh rejected — "
                f"a peak of {peak_w:.0f} W over {minutes} min allows at most "
                f"{ceiling:.3f} kWh. Source counter read {kwh_start:.3f} -> {kwh_now:.3f}. "
                f"Energy and cost not recorded for this cycle.", level="WARNING")
            return None
        return kwh_used

    def _enter_door_wait(self, dev, finished_at, src=None, energy_key="",
                         interrupted=False, why=""):
        """Record the cycle that has just ended and move to doorWait.

        interrupted (1.16.0): the cycle was cut short (its power went); it is
        recorded as far as it is known, not learned from, and the caller moves
        the appliance on. A cycle joined back after a restart (rejoinedFrom) is
        recorded as one: its parts' energy and cost added up, counted once.
        Returns the figures written (for wording a message in the same tick),
        or None when the cycle was discarded as below the minimums.
        """
        carry          = _load_json_state(dev, "rejoinedFrom")
        started_at     = _i(dev.states.get("cycleStartedAt"), 0)
        duration_known = started_at > 0
        minutes        = (finished_at - started_at) // 60 if duration_known else 0
        if minutes < 0:
            # A clock step-back between cycle start and end would otherwise
            # report a negative duration and poison the plausibility ceiling.
            # Treat the duration as unknown rather than as zero.
            minutes, duration_known = 0, False
        # What is shown and logged is the nearest minute. The minimum-cycle
        # test, the price and the learning keep the whole minutes passed.
        shown_minutes = (finished_at - started_at + 30) // 60 if duration_known else 0
        # The energy check is on this part alone when the cycle was joined.
        seg_minutes, seg_known = minutes, duration_known
        if carry is not None:
            joined_at = _i(carry.get("joinedAt"), 0)
            seg_known = 0 < joined_at <= finished_at
            seg_minutes = (finished_at - joined_at) // 60 if seg_known else 0

        # Finalise cycle metrics: peak watts and energy used.
        rt        = self.runtime.get(dev.id, {"peak": 0.0, "kwh_start": None})
        peak_w    = float(rt.get("peak", 0.0))
        kwh_start = rt.get("kwh_start")
        # A fall in the counter seen at any point in the cycle (_follow_energy),
        # kept on the device through a restart.
        reset_seen = bool(rt.get("kwh_reset")) or _as_bool(dev.states.get("cycleKwhReset"), False)

        # Discard a cycle that fails the configured minimums before anything is
        # recorded or announced. Both default to 0 (off), so upgrading installs
        # keep their existing behaviour until the user opts in.
        min_minutes = _i(dev.pluginProps.get("minCycleMinutes"), 0)
        min_peak    = _f(dev.pluginProps.get("minCyclePeakWatts"), 0.0)
        if carry is None and ((min_minutes and minutes < min_minutes)
                              or (min_peak and peak_w < min_peak)):
            log(f"{dev.name}: ignoring a {minutes} min cycle peaking at {peak_w:.0f} W — "
                f"below the minimum set for this appliance "
                f"(min {min_minutes} min, min {min_peak:.0f} W)")
            self._clear_cycle_metrics(dev)
            self._reset_to_idle(dev)
            return None

        kwh_used  = 0.0
        kwh_known = False
        if kwh_start is not None and src is not None and energy_key:
            kwh_now = _f(src.states.get(energy_key), -1.0)
            last    = rt.get("kwh_last")
            if kwh_now >= 0 and last is not None and kwh_now < last - KWH_FALL_TOLERANCE:
                reset_seen = True
            if kwh_now >= 0:
                delta = kwh_now - kwh_start
                # Counter rollover (e.g. energyKwhToday resetting at midnight)
                # gives a negative delta. The cycle's real energy cannot be
                # recovered, so report it as unmeasured rather than as a
                # confident 0.000 kWh — and say so out loud, because a silent
                # zero looks exactly like a cycle that used nothing. A reset
                # the counter has since climbed back past the start from is
                # caught by reset_seen: end minus start would look real.
                if delta < 0 or reset_seen:
                    self.logger.warning(
                        f"[{dev.name}] the meter's energy counter reset part-way through "
                        f"this cycle ({kwh_start:.3f} -> {kwh_now:.3f} kWh), most likely "
                        f"at midnight. The energy used cannot be worked out, so it is "
                        f"not recorded and no cost is shown for this cycle."
                    )
                    kwh_used, kwh_known = 0.0, False
                else:
                    checked = self._plausible_cycle_kwh(
                        dev, delta, peak_w, seg_minutes, kwh_start, kwh_now,
                        duration_known=seg_known)
                    if checked is None:
                        kwh_used, kwh_known = 0.0, False
                    else:
                        kwh_used, kwh_known = checked, True


        # Cost-per-cycle (v1.3.0): kWh used × the import rate (pence/kWh) read
        # from a user-named Indigo variable at cycle end. This is "what the
        # cycle would cost at today's import rate" — homes with solar/battery
        # may have actually drawn some of it free, which is the honest caveat.
        # Costing is skipped outright when the energy figure was not believable
        # (v1.7.0) — a bad kWh must never be turned into a money figure.
        rate_p = 0.0
        rate_var = (dev.pluginProps.get("rateVariableName") or "").strip()
        if rate_var and kwh_known and kwh_used > 0:
            try:
                rate_p = float(indigo.variables[rate_var].value)
            except Exception as exc:
                log(f"{dev.name}: rate variable {rate_var!r} unreadable "
                    f"({exc}) — cycle cost skipped", level="WARNING")
                rate_p = 0.0
            if rate_p and not (MIN_RATE_P <= rate_p <= MAX_RATE_P):
                log(f"{dev.name}: import rate {rate_p} from {rate_var!r} is outside the "
                    f"sane band {MIN_RATE_P}-{MAX_RATE_P} p/kWh — cycle cost skipped. "
                    f"Check the variable holds pence per kWh, not pounds.", level="WARNING")
                rate_p = 0.0
        elif kwh_known and kwh_used > 0 and not rate_var:
            # Otherwise a permanently blank cost column looks like a fault.
            self.logger.info(
                f"[{dev.name}] no rate variable set for this appliance, so the cycle "
                f"cost is not worked out. Set one in the appliance's settings to see it."
            )
        # House energy cost (1.13.0): where the device names the two totals an
        # energy manager publishes, price the cycle at what the house's energy
        # cost while it ran (battery energy at what charging it cost, solar
        # free), and fall back to the import rate above when that cannot be
        # trusted. Measured on 28-11-2026: a wash run on battery energy bought
        # at 15.5p was priced at the 25.6p grid rate.
        basis = "rate" if rate_p > 0 else ""
        if kwh_known and kwh_used > 0 and (dev.pluginProps.get("houseKwhVariableName") or "").strip():
            k0 = _f(dev.states.get("cycleHouseKwhStart"), -1.0)
            c0 = _f(dev.states.get("cycleHouseCostStart"), -1.0)
            start = (k0, c0) if k0 >= 0 and c0 >= 0 else None
            house_rate, house_why = _house_cycle_rate(start, _read_house_totals(dev),
                                                      kwh_used, seg_minutes if seg_known else 0)
            if house_rate is not None:
                rate_p, basis = house_rate, "house"
            else:
                self.logger.info(
                    f"[{dev.name}] cycle priced at the import rate instead of the "
                    f"house's energy cost: {house_why}.")
        cost_gbp = kwh_used * rate_p / 100.0 if rate_p > 0 else 0.0
        # A joined cycle was counted when its first part ended: this part adds
        # its energy and cost to the month, but not another cycle.
        self._add_to_totals(dev, finished_at, kwh_used if kwh_known else None,
                            cost_gbp if (kwh_known and rate_p > 0) else None,
                            count=carry is None)
        if carry is not None:
            # One cycle: the parts added up. A part whose energy (or cost) is not
            # known makes the whole not known, rather than a figure too small.
            part_cost = cost_gbp if (kwh_known and (basis or kwh_used == 0)) else None
            c_kwh, c_cost = carry.get("kwh"), carry.get("cost")
            kwh_known = kwh_known and isinstance(c_kwh, (int, float))
            kwh_used  = (float(c_kwh) + kwh_used) if kwh_known else 0.0
            total_cost = (float(c_cost) + part_cost
                          if (kwh_known and part_cost is not None
                              and isinstance(c_cost, (int, float))) else None)
            cost_gbp  = total_cost if total_cost is not None else 0.0
            basis     = basis or str(carry.get("basis") or "")
            if total_cost is None:
                basis = ""
            rate_p    = (cost_gbp * 100.0 / kwh_used) if (kwh_used > 0 and cost_gbp > 0) else (
                rate_p if total_cost is not None else 0.0)
            peak_w    = max(peak_w, _f(carry.get("peak"), 0.0))
        _write_state(dev, "cycleState",         value="doorWait")
        _write_state(dev, "cycleFinishedAt",    value=finished_at)
        _write_state(dev, "lastCycleMinutes",   value=shown_minutes)
        _write_state(dev, "lastCyclePeakWatts", value=peak_w,
                     uiValue=f"{peak_w:.0f} W")
        _write_state(dev, "lastCycleEnergyKwh", value=round(kwh_used, 3),
                     uiValue=(f"{kwh_used:.3f} kWh" if kwh_known else "n/a"))
        _write_state(dev, "cycleInterrupted",   value=bool(interrupted))
        _write_state(dev, "lastCycleResult",    value="interrupted" if interrupted else "finished")
        _write_state(dev, "interruptReason",    value=why if interrupted else "")
        _write_state(dev, "lastCycleRateBasis", value=basis,
                     uiValue={"house": "house energy cost", "rate": "import rate"}.get(basis, "—"))
        _write_state(dev, "lastCycleCostGbp", value=round(cost_gbp, 3),
                     uiValue=(f"£{cost_gbp:.2f}" if (cost_gbp > 0 or basis == "house") else "—"))
        _write_state(dev, "lastCycleRateP", value=round(rate_p, 2),
                     uiValue=(f"{rate_p:.2f} p/kWh" if rate_p > 0 else "—"))

        _write_state(dev, "lowSince",           value=0)
        _write_state(dev, "doorNotified",       value=False)
        _write_state(dev, "socketNotified",     value=False)
        # Programme learning (1.14.0): add this cycle to what the appliance knows.
        # Not a cycle cut short (half a programme), nor a joined one (its first
        # part was learned when it ended).
        said = ""
        if carry is not None:
            said = str(carry.get("programme") or "")
            _write_state(dev, "lastCycleProgramme", value=said)
            self.logger.info(f"[{dev.name}] this cycle was joined from parts, so it is "
                             f"not learned from again.")
        elif interrupted:
            if dev.states.get("lastCycleProgramme"):
                _write_state(dev, "lastCycleProgramme", value="")
        elif _learning_on(dev):
            try:
                said = self._learn_cycle(dev, started_at, minutes, duration_known,
                                         kwh_used if kwh_known else None)
            except Exception:
                self.logger.exception(f"[{dev.name}] could not learn from this cycle")
                said = ""
            _write_state(dev, "lastCycleProgramme", value=said)
        elif dev.states.get("lastCycleProgramme"):
            _write_state(dev, "lastCycleProgramme", value="")   # learning was switched off
        # Door sensor (1.14.0): a new finished load starts un-emptied.
        opened_early = False
        dr = self.door_rt.get(dev.id)
        if dr is not None:
            opened_early = bool(dr.get("opened_finishing")) and not interrupted
            dr["opened_finishing"] = False
        self._new_load(dev)
        # Rejoin (1.16.0): keep what this cycle came to, in case it starts
        # again within the window and is joined back.
        if _i(dev.pluginProps.get("rejoinMinutes") or 0, 0) > 0 and not interrupted:
            record = {"start": started_at, "finishedAt": finished_at, "peak": peak_w,
                      "kwh": round(kwh_used, 4) if kwh_known else None,
                      "cost": (round(cost_gbp, 5) if (kwh_known and (basis or kwh_used == 0))
                               else None),
                      "basis": basis, "programme": said,
                      "parts": _i((carry or {}).get("parts"), 1) + (1 if carry else 0)}
            _write_state(dev, "rejoinCarry", value=json.dumps(record))
        elif dev.states.get("rejoinCarry"):
            _write_state(dev, "rejoinCarry", value="")
        # Reset runtime so the next cycle starts clean.
        self._clear_cycle_metrics(dev)
        if opened_early:
            self._mark_emptied(dev, int(time.time()))

        if kwh_known:
            if basis == "house":
                cost_txt = f", ~£{cost_gbp:.2f} @ {rate_p:.1f}p house energy cost"
            else:
                cost_txt = f", ~£{cost_gbp:.2f} @ {rate_p:.1f}p" if cost_gbp > 0 else ""
            log(f"{dev.name}: cycle ended (duration {shown_minutes} min, "
                f"peak {peak_w:.0f} W, used {kwh_used:.3f} kWh{cost_txt})")
        else:
            log(f"{dev.name}: cycle ended (duration {shown_minutes} min, "
                f"peak {peak_w:.0f} W, energy not measured)")
        if interrupted:
            log(f"{dev.name}: that cycle was cut short, so it is recorded as interrupted")
        return {"cycleFinishedAt": finished_at, "lastCycleMinutes": shown_minutes,
                "lastCycleEnergyKwh": round(kwh_used, 3) if kwh_known else 0.0}

    def _new_load(self, dev):
        """A new load starts un-emptied, whatever the settings (1.16.0).

        Written for an appliance that tracks emptying, or when a Mark as
        Emptied left it set; otherwise left alone, so an appliance that never
        used these states does not gain them.
        """
        if (_tracks_emptying(dev) or _as_bool(dev.states.get("loadEmptied"), False)
                or _i(dev.states.get("unloadReminderCount"), 0)):
            _write_state(dev, "loadEmptied", value=False)
            _write_state(dev, "unloadReminderCount", value=0)

    def _rejoin_record(self, dev, now, rejoin_s):
        """The finished cycle's record when a start now should be joined back to
        it (1.16.0), or None for a new cycle.

        Joined only within the window after the power dropped, and not once the
        load has been marked or seen emptied: that start is a new load.
        """
        if rejoin_s <= 0:
            return None
        finished_at = _i(dev.states.get("cycleFinishedAt"), 0)
        if finished_at <= 0 or not (0 <= now - finished_at <= rejoin_s):
            return None
        if _as_bool(dev.states.get("loadEmptied"), False):
            return None
        record = _load_json_state(dev, "rejoinCarry")
        if record is None or _i(record.get("finishedAt"), 0) != finished_at:
            return None
        return record

    def _enter_interrupted(self, dev, cut_at, src, energy_key, why):
        """Record a cycle cut short part-way (1.16.0). No finished, door or
        socket message follows; the optional cut-short message goes at once,
        quiet hours or not, as a fault."""
        log(f"{dev.name}: the cycle was cut short, as "
            + ("its plug was switched off" if why == "switched" else "its meter went offline")
            + " part-way through")
        started = _i(dev.states.get("cycleStartedAt"), 0)
        figures = self._enter_door_wait(dev, finished_at=cut_at, src=src, energy_key=energy_key,
                                        interrupted=True, why=why)
        if figures is None:
            return
        figures.update({"cycleStartedAt": started, "interruptReason": why})
        self._notify(dev, "cycleInterrupted", figures=figures)

    def _clear_cycle_metrics(self, dev):
        """Reset the in-flight cycle metrics, in memory and on the device.

        Both live in device states as well as self.runtime so they survive a
        restart, so both have to be cleared together.
        """
        self.runtime[dev.id] = {"peak": 0.0, "kwh_start": None, "above": 0}
        had_trace = self.trace.pop(dev.id, None) is not None
        if had_trace or dev.id in self.prog_last_name or dev.states.get("programmeName"):
            self._blank_programme_states(dev)
        _write_state(dev, "cyclePeakWatts", value=0.0, uiValue="0 W")
        _write_state(dev, "cycleKwhStart",  value=-1.0, uiValue="n/a")
        _write_state(dev, "cycleHouseKwhStart",  value=-1.0, uiValue="n/a")
        _write_state(dev, "cycleHouseCostStart", value=-1.0, uiValue="n/a")
        self._set_if_changed(dev, "rejoinedFrom", "")
        self._set_if_changed(dev, "cycleKwhSource", "")
        self._set_if_changed(dev, "cycleKwhReset", False)
        self._set_if_changed(dev, "cycleElapsedMinutes", 0)

    def _add_to_totals(self, dev, finished_at, kwh, cost_gbp, count=True):
        """Count a recorded cycle, and add its energy and cost to the month.

        kwh and cost_gbp are None when they were not measured, so an unmeasured
        cycle is counted without inventing a figure for it.
        """
        when  = int(finished_at) if finished_at else int(time.time())
        month = self._roll_month(dev, when)
        # A cycle from a month already closed counts in the total, but not in
        # the new month's figures.
        this_month = datetime.fromtimestamp(when).strftime("%Y-%m") == month
        if count:
            _write_state(dev, "cycleCount", value=_i(dev.states.get("cycleCount"), 0) + 1)
            if this_month:
                _write_state(dev, "monthCycleCount",
                             value=_i(dev.states.get("monthCycleCount"), 0) + 1)
        if not this_month:
            return
        if kwh is not None and kwh > 0:
            total = round(_f(dev.states.get("monthEnergyKwh"), 0.0) + kwh, 3)
            _write_state(dev, "monthEnergyKwh", value=total, uiValue=f"{total:.2f} kWh")
        if cost_gbp is not None and cost_gbp > 0:
            total = round(_f(dev.states.get("monthCostGbp"), 0.0) + cost_gbp, 3)
            _write_state(dev, "monthCostGbp", value=total, uiValue=f"\u00a3{total:.2f}")

    def _reset_to_idle(self, dev):
        self._set_if_changed(dev, "cycleElapsedMinutes", 0)
        _write_state(dev, "cycleState",     value="idle")
        _write_state(dev, "lowSince",       value=0)
        # Clear both alert latches too, so the next cycle starts from a known
        # position however it was reached (socket reminder sent, cycle
        # discarded as too short, or the meter simply coming back online).
        _write_state(dev, "doorNotified",   value=False)
        _write_state(dev, "socketNotified", value=False)
        _write_state(dev, "overrunNotified", value=False)

    def _enter_off(self, dev):
        """Source device offline → appliance physically powered off
        (wall switch / unplugged). Clears any pending socket-reminder
        timing — when source comes back online we revert to idle.
        """
        self._set_if_changed(dev, "cycleElapsedMinutes", 0)
        _write_state(dev, "cycleState",     value="off")
        _write_state(dev, "lowSince",       value=0)
        _write_state(dev, "doorNotified",   value=False)
        _write_state(dev, "socketNotified", value=False)
        _write_state(dev, "overrunNotified", value=False)
        self._withdraw_held(dev, "the socket has been switched off", events=("socketReminder",))
        log(f"{dev.name}: source device offline — appliance powered off (no socket reminder)")

    # --------------------------------------------------------
    # Action handlers
    # --------------------------------------------------------

    def _action_device(self, action, allowed=(APPLIANCE_TYPE,)):
        """The device an action was aimed at, or None.

        An action group saved against a device that has since been deleted
        still fires, so this must not assume the id resolves. A script can
        also aim an action at any device id, so the device must be one of this
        plugin's, of a type the action is for.
        """
        dev_id = getattr(action, "deviceId", 0)
        try:
            dev = indigo.devices[dev_id]
        except Exception:
            self.logger.error(
                f"action was aimed at device id {dev_id}, which no longer exists")
            return None
        owner = getattr(dev, "pluginId", self.pluginId)
        kind  = getattr(dev, "deviceTypeId", "") or APPLIANCE_TYPE
        if owner != self.pluginId or kind not in allowed:
            self.logger.error(
                f"action was aimed at '{dev.name}', which is not a device this action is "
                f"for, so nothing was done")
            return None
        return dev

    def actionResetToIdle(self, action):
        """Put a stuck appliance back to idle, recording nothing.

        Nothing is written to the cycle history on purpose: a cycle that never
        really ended has no honest duration, peak or energy, and a fabricated
        figure in the history would be worse than a gap.
        """
        with self.cycle_lock:
            dev = self._action_device(action)
            if dev is None:
                return
            was     = dev.states.get("cycleState", "idle")
            started = _i(dev.states.get("cycleStartedAt"), 0)
            ran_for = (int(time.time()) - started) // 60 if started else 0
            self._reset_to_idle(dev)
            self._clear_cycle_metrics(dev)
            _write_state(dev, "cycleStartedAt", value=0)
            _write_state(dev, "lastCycleMinutes", value=0)
            self._set_if_changed(dev, "rejoinCarry", "")
            self._withdraw_held(dev, "the appliance was reset by hand")
            log(f"{dev.name}: reset to idle by hand (was '{was}'"
                + (f", running {ran_for} min" if was in ("running", "finishing") and started else "")
                + "). Nothing recorded for the abandoned cycle.")

    def actionFinishCycleNow(self, action):
        """End the cycle in progress now and record it, as if power had dropped.

        For a cycle the plugin cannot end by itself (a meter stuck above the run
        threshold, or one that went offline mid-cycle). The cycle ends now, or
        when power dropped if it was already finishing, and the usual door-ready
        and socket alerts follow.
        """
        with self.cycle_lock:
            dev = self._action_device(action)
            if dev is None:
                return
            state = dev.states.get("cycleState", "idle")
            if state not in ("running", "finishing"):
                log(f"{dev.name}: Finish Cycle Now did nothing, as no cycle is running "
                    f"(it is '{state}')")
                return
            now         = int(time.time())
            finished_at = now
            low_since   = _i(dev.states.get("lowSince"), 0)
            if state == "finishing" and 0 < low_since <= now:
                finished_at = low_since
            src_id     = _i(dev.pluginProps.get("sourceDeviceId"), 0)
            src        = indigo.devices[src_id] if src_id in indigo.devices else None
            energy_key = (dev.pluginProps.get("sourceEnergyStateKey", "energyKwhToday") or "").strip()
            log(f"{dev.name}: cycle finished by hand")
            self._enter_door_wait(dev, finished_at=finished_at, src=src, energy_key=energy_key)

    def actionMarkEmptied(self, action):
        """Mark as Emptied (1.16.0): what opening the door does, for an
        appliance with no door sensor or one whose opening was missed."""
        with self.cycle_lock:
            dev = self._action_device(action)
            if dev is None:
                return
            log(self._mark_emptied_by_hand(indigo.devices[dev.id] if dev.id in indigo.devices else dev))

    def menuMarkEmptied(self, valuesDict=None, typeId=None):
        """The Mark Appliance as Emptied menu item: the same, chosen in its dialog."""
        errors = indigo.Dict()
        dev_id = _i((valuesDict or {}).get("appliance"), 0)
        dev = indigo.devices[dev_id] if dev_id in indigo.devices else None
        if (dev is None or getattr(dev, "pluginId", self.pluginId) != self.pluginId
                or (getattr(dev, "deviceTypeId", "") or APPLIANCE_TYPE) != APPLIANCE_TYPE):
            errors["appliance"] = "Choose the appliance to mark as emptied."
            return (False, valuesDict, errors)
        with self.cycle_lock:
            log(self._mark_emptied_by_hand(dev))
        return True

    def _appliance_sentence(self, dev, now):
        """Where one appliance stands, as a sentence or two."""
        name  = _friendly_name(dev)
        state = dev.states.get("cycleState", "idle")
        if state == "running":
            started = _i(dev.states.get("cycleStartedAt"), 0)
            text    = f"The {name} is running"
            said    = _say_when(started, now) if started > 0 else None
            if said:
                text += f", since {said}"
            finish = _i(dev.states.get("expectedFinishAt"), 0)
            if dev.states.get("programmeName") and finish > 0 and _say_time(finish):
                text += f", and should finish at about {_say_time(finish)}"
            text += "."
        elif state == "finishing":
            text = f"The {name} has nearly stopped, and is waiting to be sure the cycle is over."
        elif state == "doorWait":
            finished = _i(dev.states.get("cycleFinishedAt"), 0)
            said = _say_when(finished, now) if finished > 0 else None
            text = f"The {name} finished" + (f" at {said}" if said else "")
            if _tracks_emptying(dev):
                text += (" and has been emptied" if _as_bool(dev.states.get("loadEmptied"), False)
                         else " and has not been emptied yet")
            text += "."
        elif state == "off":
            text = f"The {name} is switched off at the wall."
        else:
            text = f"The {name} is idle."
            if dev.states.get("lastCycleResult") == "interrupted":
                text += " Its last cycle was cut short."
        held = self.held_mem.get(dev.id)
        if held if held is not None else dev.states.get("heldNotice"):
            text += " A message is waiting for its quiet hours to end."
        fault = str(getattr(dev, "errorState", "") or "")
        if fault:
            text += f" Its meter has a fault, '{fault}'."
        return text

    def _summary(self, now=None):
        """(one-line count, [a sentence per appliance and fridge])."""
        now = int(time.time()) if now is None else now
        lines, running, waiting, cooling_problems = [], 0, 0, 0
        for dev_id in list(self.devices):
            try:
                dev = indigo.devices[dev_id]
            except Exception:
                continue
            state = dev.states.get("cycleState")
            if state in ("running", "finishing"):
                running += 1
            elif (state == "doorWait" and _tracks_emptying(dev)
                  and not _as_bool(dev.states.get("loadEmptied"), False)):
                waiting += 1
            lines.append(self._appliance_sentence(dev, now))
        for dev_id in list(self.cool_devices):
            try:
                dev = indigo.devices[dev_id]
            except Exception:
                continue
            text = str(dev.states.get("healthText") or "").strip()
            if not text:
                text = f"The {_friendly_name(dev)} is being watched."
            status = str(dev.states.get("status") or "")
            if status and status != "OK" and not status.startswith("Learning"):
                cooling_problems += 1
            lines.append(text if text.endswith(".") else text + ".")
        parts = [f"{_say_count(running, 'appliance')} running"]
        if waiting:
            parts.append(f"{_say_count(waiting, 'load')} waiting to be emptied")
        if self.cool_devices:
            parts.append(f"{_say_count(len(self.cool_devices), 'fridge or freezer', 'fridges or freezers')} "
                         f"watched")
            if cooling_problems:
                parts.append(_say_count(cooling_problems, "fridge or freezer problem"))
        return _join_and(parts), lines

    def menuShowAllAppliances(self, valuesDict=None, typeId=None):
        """Show All Appliances: where every appliance and fridge stands, in words."""
        if not self.devices and not self.cool_devices:
            log("No Appliance Monitor devices configured.")
            return
        headline, lines = self._summary()
        log(f"All appliances: {headline}.")
        for line in lines:
            log(line)

    def actionSendTestNotification(self, action):
        """Prove the notification channels work without waiting for a cycle.

        Uses the appliance's own recipients and settings, so it tests what is
        actually configured rather than something adjacent to it. The
        appliance's state is untouched.
        """
        dev = self._action_device(action, allowed=(APPLIANCE_TYPE, COOLING_TYPE))
        if dev is None:
            return
        title = "Appliance Monitor test"
        body  = (f"This is a test message from Appliance Monitor for the "
                 f"{_friendly_name(dev)}. If you can read it, its notifications "
                 f"are working.")
        handed_p = self._send_pushover(dev, title, body)
        handed_e = self._send_email(dev, title, body)
        email_off = not _as_bool(dev.pluginProps.get("emailEnabled", True), True)
        # Handed over, not delivered: a rejected user key or a later SMTP
        # failure does not come back here.
        log(f"{dev.name}: test notification handed to Pushover for "
            f"{_plural(handed_p, 'recipient')} and to Email+ for "
            f"{handed_e} address{'' if handed_e == 1 else 'es'}"
            + (" (email is switched off for this appliance)" if email_off else "")
            + ". Check the phone and inbox, and the Pushover and Email+ lines in the log, "
              "to see that they arrived.")

    def doorSensorMenuList(self, filter="", valuesDict=None, typeId="", targetId=0):
        """The door sensor menu: none first, then every device except this appliance."""
        entries = [("0", "- none -")]
        try:
            own = _i(targetId, 0)
            for d in indigo.devices.iter():
                if d.id != own:
                    entries.append((str(d.id), d.name))
        except Exception:
            self.logger.exception("could not list devices for the door sensor menu")
        return entries

    def programmeMenuList(self, filter="", valuesDict=None, typeId="", targetId=0):
        """The appliance's learned programmes, for the two programme actions."""
        entries = []
        try:
            store = self._prog(_i(targetId, 0))["store"]
            entries = [(str(p["id"]), f"{p['name']} ({p['count']} cycles)")
                       for p in store["programmes"]]
        except Exception:
            self.logger.exception("could not list the learned programmes")
        if typeId == "forgetProgramme" and entries:
            entries.append(("all", "All programmes"))
        # A non-empty id: the Indigo client drops a dynamic list's "" item, and
        # with it the reason the menu is empty.
        return entries or [("none", "No programmes learned yet")]

    def validateActionConfigUi(self, valuesDict, typeId, deviceId):
        errors = indigo.Dict()
        chosen = (valuesDict.get("programme") or "").strip()
        if typeId in ("nameProgramme", "forgetProgramme"):
            if chosen == "none":
                errors["programme"] = "No programmes have been learned yet."
            elif not chosen:
                errors["programme"] = ("Choose a programme." if typeId == "nameProgramme"
                                       else "Choose a programme, or all of them.")
        if typeId == "nameProgramme":
            new_name = (valuesDict.get("newName") or "").strip()
            if not new_name:
                errors["newName"] = "Type the name to give it."
            elif len(new_name) > 40:
                errors["newName"] = "Keep the name to 40 characters or fewer."
            elif _programme_name_problem(new_name):
                errors["newName"] = _programme_name_problem(new_name)
        if errors:
            return (False, valuesDict, errors)
        return (True, valuesDict)

    def actionNameProgramme(self, action):
        """Give a learned programme a name you will recognise."""
        with self.cycle_lock:
            self._name_programme(action)

    def _name_programme(self, action):
        dev = self._action_device(action)
        if dev is None:
            return
        wanted   = str(action.props.get("programme", "")).strip()
        new_name = str(action.props.get("newName", "")).strip()
        with self.prog_lock:
            store = self._prog(dev.id)["store"]
            prog  = next((p for p in store["programmes"] if str(p["id"]) == wanted), None)
            if prog is None:
                self.logger.error(f"[{dev.name}] no learned programme matches '{wanted}', so nothing was renamed.")
                return
            if not new_name or len(new_name) > 40:
                self.logger.error(f"[{dev.name}] the programme name must be 1 to 40 characters.")
                return
            problem = _programme_name_problem(new_name)
            if problem:
                self.logger.error(f"[{dev.name}] '{new_name}' cannot be used: {problem}")
                return
            if any(p is not prog and p["name"].lower() == new_name.lower() for p in store["programmes"]):
                self.logger.error(f"[{dev.name}] another programme is already called '{new_name}'.")
                return
            old = prog["name"]
            prog["name"] = new_name
            self._save_programmes()
        self._write_programme_totals(dev)
        log(f"{dev.name}: {old} is now called {new_name}")

    def actionForgetProgramme(self, action):
        """Forget one learned programme, or all of them."""
        with self.cycle_lock:
            self._forget_programme(action)

    def _forget_programme(self, action):
        dev = self._action_device(action)
        if dev is None:
            return
        wanted = str(action.props.get("programme", "")).strip()
        with self.prog_lock:
            entry = self._prog(dev.id)
            store = entry["store"]
            if wanted == "all":
                gone = len(store["programmes"])
                store["programmes"] = []
            else:
                before = len(store["programmes"])
                store["programmes"] = [p for p in store["programmes"] if str(p["id"]) != wanted]
                gone = before - len(store["programmes"])
            if not gone:
                self.logger.error(f"[{dev.name}] no learned programme matches '{wanted}', so nothing was forgotten.")
                return
            self._save_programmes()
        self._write_programme_totals(dev)
        log(f"{dev.name}: forgot {gone} learned programme(s)")

    # --------------------------------------------------------
    # Menu handlers
    # --------------------------------------------------------

    def menuDumpState(self, valuesDict=None, typeId=None):
        for dev_id in self.cool_devices:
            try:
                dev = indigo.devices[dev_id]
            except Exception:
                continue
            log(f"{dev.name}: {dev.states.get('status')}. {dev.states.get('healthText')}")
        if not self.devices:
            if not self.cool_devices:
                log("No Appliance Monitor devices configured.")
            return
        for dev_id in list(self.devices):
            try:
                dev = indigo.devices[dev_id]
            except Exception:
                log(f"Appliance device {dev_id} could not be read, so it is left out.")
                continue
            props   = dev.pluginProps
            src_id  = _i(props.get("sourceDeviceId"), 0)
            src     = indigo.devices[src_id] if src_id in indigo.devices else None
            pkey    = (props.get("sourceStateKey") or "").strip() or "powerWatts"
            okey    = (props.get("sourceOnlineStateKey", "deviceOnline") or "").strip()
            fault   = self.source_faults.get(dev_id)
            meter   = (f"meter='{src.name}' {pkey}={src.states.get(pkey)!r} "
                       + (f"{okey}={src.states.get(okey)!r} " if okey and okey in src.states else "")
                       if src is not None else f"meter=missing(id {src_id}) ")
            log(
                f"{dev.name}: state={dev.states.get('cycleState')} "
                f"watts={dev.states.get('currentWatts')} "
                f"startedAt={dev.states.get('cycleStartedAt')} "
                f"finishedAt={dev.states.get('cycleFinishedAt')} "
                f"lowSince={dev.states.get('lowSince')} "
                f"lastCycle={dev.states.get('lastCycleMinutes')}min "
                f"peak={dev.states.get('lastCyclePeakWatts')}W "
                f"kwh={dev.states.get('lastCycleEnergyKwh')} "
                f"cost={dev.states.get('lastCycleCostGbp')} "
                f"rate={dev.states.get('lastCycleRateP')}p "
                f"basis={dev.states.get('lastCycleRateBasis')!r} "
                f"kwhStart={dev.states.get('cycleKwhStart')} "
                f"kwhReset={dev.states.get('cycleKwhReset')} "
                f"houseKwhStart={dev.states.get('cycleHouseKwhStart')} "
                f"houseCostStart={dev.states.get('cycleHouseCostStart')} "
                f"doorNotified={dev.states.get('doorNotified')} "
                f"socketNotified={dev.states.get('socketNotified')} "
                f"run={props.get('runThresholdWatts')}W idle={props.get('idleThresholdWatts')}W "
                f"debounce={props.get('debounceMinutes')}min "
                + meter
                + f"energyKey={props.get('sourceEnergyStateKey')!r} "
                f"fault={fault['key'] if fault else 'none'}"
            )

    def showPluginInfo(self, valuesDict=None, typeId=None):
        extras = [
            ("Tick interval:", f"{TICK_SECONDS} s"),
            ("Tracked devices:", str(len(self.devices))),
            ("Fridges and freezers:", str(len(self.cool_devices))),
            ("Appliances now:", self._summary()[0] or "nothing watched"),
            ("Timestamps in Log:", "ON" if self.timestamp_enabled else "OFF"),
        ]
        if log_startup_banner:
            log_startup_banner(self.pluginId, self.pluginDisplayName, self.pluginVersion, extras=extras)
        else:
            indigo.server.log(f"{self.pluginDisplayName} v{self.pluginVersion}")
            for label, value in extras:
                indigo.server.log(f"  {label} {value}")

    def menuToggleTimestamps(self):
        self.timestamp_enabled = not self.timestamp_enabled
        self.pluginPrefs["timestampEnabled"] = self.timestamp_enabled
        # pluginPrefs only reach disk on a clean shutdown, so write them now —
        # otherwise the setting is quietly lost if the server is killed.
        try:
            self.savePluginPrefs()
        except Exception:
            self.logger.debug("could not save plugin prefs", exc_info=True)
        if self._ts_filter:
            self._ts_filter.enabled = self.timestamp_enabled
        state = "ON" if self.timestamp_enabled else "OFF"
        indigo.server.log(f"[{self.pluginDisplayName}] Timestamps in Log -> {state}")
