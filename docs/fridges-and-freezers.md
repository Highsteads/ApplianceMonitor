---
title: Fridges and freezers
nav_order: 3.5
---

# Fridges and freezers

A fridge or freezer has no cycle to finish, but its compressor switches on and off all day, and the way it does that says a lot about its health. A **Fridge or Freezer Monitor** device watches the power of the plug the appliance is plugged into and tells you when something is wrong:

- **It has been running far longer than usual without a break.** A door left open, or not shut properly, keeps the compressor running.
- **It has not switched on for hours.** It may have stopped cooling.
- **Over the last day it has worked much harder than usual.** A worn door seal, dust on the coils at the back, or a warm room all make it run more, often weeks before the food warms up.
- **Its plug has been switched off.**

It only watches. It never switches the plug.

## Setting one up

1. In Indigo, choose **New Device**, set the type to **Appliance Monitor**, and the model to **Fridge or Freezer Monitor**.
2. In **Plug or meter**, pick the plug the fridge or freezer is plugged into. Leave **Power state name** blank: the plugin uses the first of `powerWatts`, `power` or `curEnergyLevel` that the plug has. Type a name only if your plug calls its watts something else.
3. Leave the rest as it is to start with, tick the messages you want, and save.

## Learning what is usual

Every fridge is different, so for the first few days it learns. It needs **five whole days** that it watched for most of the day, and until then the device shows **Learning (2 of 5 days)** and so on, says which day it expects to finish, and says so when yesterday was not counted. While learning it can still tell you about a very long run (two hours) or no run at all (three hours), but not about working harder than usual.

After that it keeps learning: "usual" is the middle value of the last fourteen whole days, so a slow change with the seasons moves with it, and one odd day does not. A whole day with no run at all is never counted as usual, and nor is a day spent working harder than usual: those days are skipped, so a fault that lasts weeks is never learned as the new normal.

If you move the monitor to a different plug, what it learned about the old one is forgotten and it starts learning again.

The history is kept for 35 days in the Indigo Preferences folder, in `Plugins/com.clives.indigoplugin.appliancemonitor/cooling.json`.

## What it shows

| Shown as | What it means |
|---|---|
| **Status** | In a few words: **OK**, **Learning (n of 5 days)**, **Running for too long**, **Not running**, **Working harder than usual**, **Plug switched off** or **Cannot read the meter**. |
| **Health in Words** | The same, as a sentence with the figures, for example *Over the last day the fridge-freezer ran 31% of the time, in 27 runs, against its usual 30% in about 27 runs.* |
| **Health** | The same as a single word for triggers and scripts: `learning`, `ok`, `runningLong`, `notRunning`, `workingHarder`, `plugOff` or `meterFault`. |
| **Compressor** | `running`, `resting`, `off` while the plug is switched off, or `unknown` while the meter cannot be read. |
| **Power** | The plug's reading, in watts. |
| **Run Started At** | When the run in progress began (epoch seconds), or 0 while resting. |
| **Last Run Ended At**, **Last Run Minutes** | When the last run ended, and how long it was. |
| **Running Last Day (%)**, **Runs Last Day** | Over the last 24 hours. Both read -1 until it has watched for 20 of those hours. |
| **Usual Running (%)**, **Usual Runs a Day**, **Usual Run Minutes**, **Usual Rest Minutes** | What it has learned. |
| **Days Learned** | How many whole days the usual figures come from (up to 14). |
| **Long Run Limit**, **Not Running Limit** | The limits in use now, in minutes. |

## How it decides

- **Running for too long:** a run longer than four times its usual run or twice its usual longest run, whichever is longer, and never less than an hour. A fridge whose runs are usually 16 minutes, and at most about 40, is warned of at about 80 minutes. The first run after watching starts again (after a restart, or the plug back on) may be a warm fridge cooling down, so it is allowed three hours.
- **Not running:** no run for four times its usual rest between runs, and never less than two hours.
- **Working harder than usual:** over the last day it ran 40% more of the time than usual, and at least 8 points more. A fridge usually on 30% of the time is warned of at 42%. To stop it coming and going on the line, it is not over until it drops back below 37.5%.
- **A compressor that hardly ever stops:** some fridges and freezers have an inverter compressor, which slows down instead of switching off. If it usually runs 90% of the day or more, or it was running when watching began and has never been seen to stop, the length of a run is not judged, and **Health in Words** says so. Setting **Warn of a run longer than** yourself always turns the check back on.
- **Plug switched off:** the plug says it is off. The time it is off is not counted, so switching it back on is never taken for a fridge that has not run for hours.

A problem stays until a reading shows it is over: a run lasting at least a minute ends **Not running** (one reading over the line, such as a compressor that tries to start and fails, does not), and the run ending ends **Running for too long**. A restart of Indigo or the plugin is not taken as the problem going away.

You can set your own limits for the first two, and change the 40%, in the device's settings.

Time it could not watch is never counted. If the plug says nothing for an hour (the **Meter silent after** setting), or Indigo or the plugin was stopped, that time is left out, so a plug that has stopped reporting is never taken for a fridge that has stopped. A run that was already going when watching began, or was still going when it stopped, counts towards the time running but not towards the usual run length.

## Messages

Messages go by Pushover, and by email if you give addresses, with the same settings as the other appliances (see [Notifications](notifications.md)). There is one message when a problem starts and one when it is over, never a stream of repeats. If neither Pushover nor email will take a message, it is kept and tried again, each minute for ten tries and then every quarter of an hour, and if the trouble is over by then the message says there was a problem earlier and gives the times. Untick **Send by Pushover** in the device's settings to have it email only. **Meter online state key** names the plug's reading that says whether it can be reached (`deviceOnline`, the name Shelly Direct uses, unless you change it). Words such as online, available or connected count as online, and a word that says neither is taken as online and noted once in the log. Clear the box to switch the check off. For example:

> **The fridge-freezer has been running for 1 hour and 15 minutes**
> The fridge-freezer has been running without a break for 1 hour and 15 minutes. It usually runs for about 16 minutes at a time. Check the door is shut properly and nothing is blocking the vent.

> **The fridge-freezer is working harder than usual**
> Over the last day the fridge-freezer ran 45% of the time, in 32 runs, against its usual 30% in about 27 runs. That can mean a door seal letting warm air in, dust on the coils at the back, or a warm room.

> **The fridge-freezer's long run has ended**
> Over the last day the fridge-freezer ran 33% of the time, in 28 runs, against its usual 30% in about 27 runs.

A meter that cannot be read for a short while sends nothing unless you tick **Tell me when its meter cannot be read**, because a plug dropping off the network is usually reported by whatever watches your network already. If it says nothing for far longer than the fridge usually rests, that is told anyway, as **The fridge-freezer may have lost power**, because a tripped circuit looks just like that. That silence is counted only while the plugin is running, so time Indigo or the plugin was stopped never counts towards it. A meter switched off in Indigo (disabled) counts as one that cannot be read.

Use **Name in messages** to choose what it is called after "the", for example *fridge-freezer* or *garage freezer*.

## Triggers

Two events let you run your own actions:

| Event | When it runs |
|---|---|
| **Fridge or Freezer: Problem** | When a problem starts, or one problem turns into another. |
| **Fridge or Freezer: Back to Normal** | When a problem is over. |

The **Send Test Notification** action works on a fridge or freezer too.

## How well it is proven

Built and checked against six weeks of readings from one fridge-freezer on a Third Reality Zigbee plug, replayed in the tests with the learned limits, where it raised no false alarm (its longest run in that time was 48 minutes, against a limit of about 80), and now watching that fridge-freezer live. Other fridges, freezers and plugs are not yet proven. Built from the documents, not yet proven: an inverter compressor that never stops (checked only against made-up readings), and a freezer in a cold garage, whose long rests may want a **Warn of no run for** setting of its own. If you try it on yours, please report how it gets on.
