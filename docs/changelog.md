---
title: Version history
nav_order: 10
---

# Version history

The newest version is at the top.

## 1.16.2 — 28 December 2026

**A message about a fridge or freezer is no longer lost when it cannot be sent.** If neither Pushover nor email would take the message that a freezer had stopped, the plugin noted the problem and never tried again, so the first thing you heard could be that it was running again. Now the message is kept, through a restart too, and tried again each minute for ten tries and then every quarter of an hour. If the trouble is over before it gets through, you get one message saying there was a problem earlier, with the times, and that one is given up after two days. The triggers run once for each change, as before.

It can only try again when Pushover or email refuses the message. One that they accept and then fail to deliver looks to the plugin like one that arrived.

## 1.16.1 — 22 December 2026

The length of a finished cycle is given to the nearest minute, so 57 minutes and 58 seconds reads as 58 and not 57. Cycles already recorded stay as they are.

## 1.16.0 — 17 December 2026

**Fixes from a deep review.** A review of the whole plugin found 65 faults, all now put right. The two that matter most:

- A single blip of power, such as a compressor that tries to start and fails, could make a fridge-freezer that had stopped say it was *running again*, and then a while later that it *has not run* all over again. A run must now last a minute before **Not running** ends.
- A blank or unreadable power reading was taken as 0 W, so a wash could be taken as finished while it was still running. It is now shown in red as **unreadable power** until the meter reads properly.

Others: a red meter fault clears after a restart once the meter reads again; a kWh counter that goes backwards during a cycle leaves that cycle's energy unrecorded rather than wrong; days on which a fridge worked harder than usual are kept out of what it learns as normal, so a lasting fault is never taken as the new normal; time the plugin was not running is never counted as the meter being silent; and a fridge's meter that is switched off in Indigo is shown as a fault.

**New.**

- A **Finish Cycle Now** action ends and records a cycle that is stuck in running, for example behind a meter that never drops.
- Two new triggers, **Appliance Monitor: Programme Recognised** and **Appliance Monitor: Nearly Finished** (about ten minutes before the end), for appliances that learn programmes. The expected finish is shown as a clock time and holds steady.
- New states: the minutes the cycle has run so far, the cycles recorded, and the cycles, energy and cost this month.
- **Notify on overrun** sends an alert when a cycle runs past **Warn if a cycle runs longer than**. It is off until you tick it.
- **Send by Pushover** on each appliance and fridge monitor: untick it to alert by email only.
- **Meter online state key** on the fridge monitor, as appliances have. Words such as *online* or *available* count as online.

**What other monitors have, added.** After a look at the other appliance monitors for Indigo, Home Assistant and ioBroker, six small features they have. Each is off until you set it, so an appliance you already have behaves as before.

- **Quiet hours**: a start and end time on each appliance. A finished, socket or empty-it message in those hours is held and sent when they end, saying when the cycle finished (*finished at 2:10am*): the finished message first, then the latest reminder, and a socket reminder only if the socket is still on. The hours are read in the Mac's own time zone unless you name another. Started, recognised and nearly done messages are not sent in them, and cut-short and overrun messages are never held. A held message survives a restart.
- **Mark as Emptied**, an action and a menu item, does what opening the door does, so the reminders to empty it stop. The reminders now work without a door sensor.
- **Tell me when about this many minutes are left**, with the expected finish time, for appliances that learn programmes; the **Nearly Finished** trigger moves to the same time. **Tell me when its programme is recognised** sends the programme and when it should finish.
- **Join a restart within this many minutes into the same cycle**, for a dryer's anti-crease turns: one cycle, one finished message, its energy and cost added up.
- **Count a cycle cut short after its power is lost for**: a cycle whose meter goes offline, or whose plug is switched off, part-way through is recorded as cut short, not finished, with new states **Last Cycle Result** and **Last Cycle Cut Short**, a **Cycle Cut Short** trigger and an optional message.
- **Show All Appliances** in the plugin menu says in sentences what is running, which loads wait to be emptied and how each fridge or freezer is; **Show Plugin Info** carries the same one-line summary.

**Behaviour that changes on purpose.**

- Switching an appliance off at the wall while it is finishing or waiting for the door now shows **off** after about a minute (three readings in a row), so a Wi-Fi blip does not split a wash in two.
- A door-ready or socket reminder that fell due while Indigo or the plugin was stopped for a long time is dropped rather than sent late, and the cycle's length is marked as not known.
- A cycle under ten minutes is not learned as a programme.
- A fridge or freezer whose compressor hardly ever stops is not judged on how long it runs, and its device says so in words.

**Not yet proven.** The new triggers, the Finish Cycle Now action, the check for a compressor that hardly stops, and all six features above were built from the code and the documents and tested with stand-in devices; none has yet run on a real appliance. If you try them, please report how they get on.

## 1.15.0 — 16 December 2026

**Fridges and freezers.** A new device type, **Fridge or Freezer Monitor**, watches the plug a fridge or freezer is plugged into and counts its compressor's runs. Once it has learned what is usual from five whole days, it tells you when:

- the compressor has been running far longer than usual without a break (a door left open),
- it has not switched on for hours (it may have stopped cooling),
- over the last day it has worked much harder than usual (a worn door seal, dusty coils or a warm room),
- its plug is switched off.

There is one message when a problem starts and one when it is over. Two new triggers, **Fridge or Freezer: Problem** and **Fridge or Freezer: Back to Normal**, and **Send Test Notification** now works on it too. Time it could not watch, because the plug went quiet or Indigo was stopped, is never counted. The [Fridges and freezers](fridges-and-freezers.md) page explains it all.

**Not yet proven beyond one fridge-freezer.** It was checked against six weeks of readings from one fridge-freezer on a Third Reality Zigbee plug, where it raised no false alarm. Other fridges, freezers and plugs are not yet proven; if you try it, please report how it gets on.

Washing machines and other appliances are unchanged.

## 1.14.0 — 10 December 2026

Two new options, both off until you set them. An existing appliance behaves exactly as before.

**Learn programmes.** Tick **Learn programmes and show time left** on an appliance and it keeps the power pattern of each cycle, minute by minute.

- A finished cycle that looks like one it knows (the same shape, and about the same length) joins that programme. Otherwise it starts a new one, called *Programme 1*, *Programme 2* and so on. Use the **Name Programme** action to call one *Cottons 40*, and **Forget Programme** to remove one or all.
- Once a programme has run twice, a later cycle of it is recognised part-way through, after about ten minutes, and only when it is clearly that programme and not another. The appliance then shows **Programme**, **Minutes Remaining**, **Expected Finish (epoch)**, **Progress (%)** and **Programme Confidence (%)**, and the Event Log says what it has recognised. Before it is sure, the minutes remaining read -1.
- The finished alert names the programme once it is known, for example *The washing machine has finished its Cottons 40 programme after 63 minutes*.
- Up to ten programmes are kept for each appliance. They are stored in the Indigo Preferences folder, in `Plugins/com.clives.indigoplugin.appliancemonitor/programmes.json`. A cycle whose power trace was not kept from the start, for example after a restart with no saved trace, is not learned from, and the log says so.
- New states **Last Cycle Programme**, **Learned Programmes** and **Programme Summary**.

**Door sensor.** Choose a contact sensor on the appliance's door.

- **Door** shows open, closed or unknown. When the door is opened after a finished cycle, **Load Emptied** becomes true and the **Appliance Monitor: Emptied** trigger runs.
- Set **Remind me to empty it every (min)** and a reminder goes out by Pushover and email, and the **Appliance Monitor: Empty-It Reminder** trigger runs, at that interval after the door-ready time, up to **Most reminders to send**, until the door is opened. The appliance stays in **doorWait** until the last reminder has been sent.

**Not yet proven.** Programme recognition was checked against two real washing machine cycles from the Indigo history, run on 7 December 2026. It has not yet followed a live cycle. The door sensor was built from the documents and tested with a stand-in sensor only. If you try either, please report how it gets on.

## 1.13.0 — 28 November 2026

A cycle can now be priced at what the house's energy cost while it ran, not only at the grid price when it ended.

- Two new optional settings, **House energy total variable** and **House energy cost variable**, name the running totals an energy manager keeps of the energy the house has used and what it cost. SigenEnergyManager 5.149.0 publishes them as *house_energy_kwh_total* and *house_energy_cost_gbp_total*.
- With both set, a cycle's price is what the house's energy cost between its start and end: battery energy at what charging the battery cost, solar at nothing, the grid at its price. The finished message says so, for example *which cost about 17p at what the house's energy cost during the cycle (15p a kWh)*, and a cycle run wholly on solar says it cost nothing.
- If the totals cannot be read or do not make sense, the cycle is priced at the **Rate variable** as before, and the Event Log says why.
- A new state, **Last Cycle Priced By**, says which price was used.

## 1.12.1 — 10 November 2026

The finished message no longer talks about a door lock the appliance does not have.

- The message mentions the door only when the appliance's **Door-ready delay** is above 0. Set the delay to 0 for a tumble dryer or anything else with no door lock, and the message says only that the cycle has finished, with its length, energy and cost as before.
- Where it does mention the door it now says *The door should be unlocked now.* The alert goes out once the delay has passed, so *The door is unlocking now.* was no longer true by the time you read it.
- The example beside **Rate variable (optional)** is now a neutral name, *electricity_rate_p*.
- A whole-number setting that holds *inf* is now refused when you save, like any other value that is not a number. It used to stop the settings window from saving with an error in the Event Log.

## 1.12.0 — 10 November 2026

The alerts now read as plain sentences. Where the door-ready message used to say *Washing Machine Appliance Monitoring: cycle complete after 62 min — door unlocking now. Used 0.99 kWh.*, it now says *The washing machine has finished after 62 minutes and used about 1 kWh. The door is unlocking now.*

- A new setting, **Name used in messages**, says what the alerts call the appliance. Leave it blank and the plugin works the name out from the device's name in Indigo, dropping words such as "Appliance Monitor" from the end.
- Minutes, units of electricity, money and clock times are written as you would say them. A figure that could not be measured is left out, and the cost appears only when the plugin had a rate to work it out from.
- The socket reminder now says when the cycle finished, so two reminders on one day no longer read the same.
- A title you leave blank now names the appliance, such as *Washing machine finished*. A title you have typed is used as before.
- The test message uses the same name.
- A name the plugin works out keeps a brand or model as you wrote it, so a device called "LG Washer" is *the LG washer*.
- If a stored figure is ever nonsense, the plugin leaves that figure out and still sends the message.

## 1.11.0 — 27 September 2026

When the plugin cannot read an appliance's meter it shows the fault in red on the appliance, but that red could vanish while the fault was still there. Using **Reset Appliance to Idle** cleared it, and nothing put it back, so the device list and Device Health Monitor both went on looking as though all was well. The red now stays until the meter reads properly again, and nothing else clears it.

## 1.10.0 — 27 September 2026

The help beside **Meter online state key** said you could leave the name alone if your meter has no such reading, but Indigo then refused to save the appliance. The name comes filled in with the one Shelly Direct uses, so anyone with a different meter had to find and clear that box before a new appliance would save. The plugin now accepts the name, ignores it, and says so once in the log when you save.

## 1.9.3 — 7 September 2026

The appliance's settings window was drawn wider than it could show, so the help beside several settings was cut off part-way through. Fifteen of those help notes now sit on their own lines below their settings, where they wrap and can be read in full. No setting or behaviour changed.

## 1.9.2 — 2 August 2026

The plugin carries the address of its project page, which Indigo asks every plugin for. It gives the **About Appliance Monitor** item in the Plugins menu somewhere to go. Nothing about how the plugin works changed.

## 1.9.1 — 28 July 2026

A fix to the silent-meter check added in 1.9.0. A meter that said it was offline was also silent, so the check reported it as a fault and the appliance never moved to **off**, leaving any socket reminder still due. The silence check now only applies while the meter says it is online. The check is off to start with, so this only affected anyone who had switched it on.

## 1.9.0 — 27 July 2026

Four new checks, all off to start with, so an existing appliance behaves as before until you switch one on.

- **Warn if a cycle runs longer than** runs the new **Cycle Overrun** trigger once, for a cycle stuck at **running** because the meter is stuck above the run threshold. It warns but does not end the cycle.
- **Treat the meter as faulty after silence of** reports a meter that has stopped reporting without saying it is offline.
- **Meter online state key** lets you name the reading that says whether the meter can be reached. Before, only the name Shelly Direct uses was looked for, so the offline check never ran with other meters.
- Two new actions: **Reset Appliance to Idle** clears a stuck cycle without recording it, and **Send Test Notification** checks your Pushover and email alerts without waiting for a cycle, and says how many people each reached.

## 1.8.2 — 21 July 2026

The shared helper file that all my plugins carry was brought up to date. Its fixes had already arrived here in 1.8.1, so nothing about how the plugin behaves changed.

## 1.8.1 — 21 July 2026

- Turning log timestamps off and on again no longer gives every line two timestamps.
- An email address that is clearly wrong is refused when you save the settings, rather than failing with every alert.
- The door-ready delay runs from the moment the power stopped, not from the end of the debounce time, and the settings window says so.

## 1.8.0 — 21 July 2026

- If the meter went offline while a cycle was finishing, the cycle was lost. It is now recorded first, then the appliance moves to **off**.
- A deleted meter logged the same error every 20 seconds. It is now logged once and at most hourly after that, and the appliance shows red in the device list until the meter is back.
- A mistyped power state name behaved like a meter reading 0 watts, so the appliance never ran and nothing was logged. Both state names are checked when you save, and a name that later disappears is reported.
- A cycle running past midnight on a daily energy count used to record 0 kWh. It now warns and records the energy as not measured, so no cost is made up from it.
- A trigger saved without an appliance chosen ran for every appliance. It can no longer be saved, and an existing one warns once and does nothing.
- One broken trigger no longer stops the Pushover alert, the email and the rest of that appliance's checks.
- Pushover keys and email addresses are partly hidden in the log, since logs get pasted into forum posts.
- The timestamp setting is saved the moment you change it.

## 1.7.1 — 21 July 2026

- An appliance created before 1.7.0 could not have its settings saved, because the two new minimums were missing. Missing now counts as off.
- A cycle whose start time was not known could have real energy rejected as too high. It no longer is.

## 1.7.0 — 21 July 2026

- **Impossible energy figures are rejected.** A meter once reported its lifetime total as the day's figure, and a three-minute cycle peaking at just over 5 watts was recorded as using 3,446 kWh. A cycle cannot use more than its highest draw kept up for its whole length, so anything more is now rejected with a warning, and no cost is worked out from it. The electricity price must also look like pence per kWh. An impossible figure left from an earlier version is cleared on the first start after upgrading.
- **A restart part-way through a cycle no longer loses it.** The cycle's highest draw and starting energy count are kept on the device.
- **A brief burst of power no longer counts as a cycle.** The power must be above the run threshold for two readings in a row, and two new optional minimums, **Ignore cycles shorter than** and **Ignore cycles peaking below**, throw away anything too short or too weak.
- **Warnings show as warnings.** Before, every warning the plugin raised appeared in the log as an ordinary line.
- A mistyped energy state name gives a warning, and the socket-reminder delay must be longer than the door-ready delay.

## 1.6.0 — 15 June 2026

New **Send email alerts** tick box, to stop an appliance's emails without clearing its addresses.

## 1.5.0 — 15 June 2026

New **Also notify (extra Pushover users)** setting, to send each alert to more than one person.

## 1.4.0 — 15 June 2026

New **Email recipients** setting. Each alert that goes by Pushover can be emailed as well, through the Email+ plugin.

## 1.3.0 — 11 June 2026

Cost per cycle. Name an Indigo variable holding your electricity price in **Rate variable**, and each finished cycle is given a cost, shown in the log, in the door-ready alert and in two new states on the device.

## 1.2.5 — 30 May 2026

When the meter says it is offline, meaning the appliance has been switched off at the wall, the appliance shows the new state **off** and any socket reminder still due is cancelled. It goes back to **idle** when the meter returns.

## 1.2.4 — 30 May 2026

Each appliance can have its own alert titles. The titles to start with no longer mention washing, so a tumble dryer no longer sends "Wash done".

## 1.2.3 — 30 May 2026

**End-of-cycle debounce** can be set to 0, for an appliance that never rests part-way through its cycle.

## 1.2.2 — 25 May 2026

Changing an appliance's thresholds or alert settings no longer restarts it. Only a change of meter or reading name does.

## 1.2.1 — 23 May 2026

Every log line starts with the time to the thousandth of a second, with a menu item to turn that off.

## 1.2.0 — 23 May 2026

Each finished cycle records its highest power draw and the energy it used, from the meter's energy count. A new **Energy state name** setting names that count.

## 1.1.0 — 21 May 2026

The first published version: it watches an appliance's power, works out when a cycle starts and ends, sends Pushover alerts, and runs the Cycle Started, Door Ready and Socket-Off Reminder triggers.
