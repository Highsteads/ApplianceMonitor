---
title: How it works
nav_order: 4
---

# How it works

You do not need to know all of this to use the plugin, but it helps when you set the thresholds for a new appliance.

## Reading the meter every 20 seconds

Every 20 seconds the plugin reads each appliance's meter, updates **Current Watts**, and decides whether anything has changed. It compares the reading with two figures you set for each appliance:

- the **run threshold** — at or above this, the appliance is running,
- the **idle threshold** — below this, the appliance may have stopped.

The idle threshold must be lower than the run threshold. The gap between them stops a reading that hovers around one figure from switching the appliance back and forth.

## A cycle starting

When the appliance is **idle**, the plugin waits for **two readings in a row** at or above the run threshold before it counts a cycle as started, so one stray reading cannot invent a whole cycle. The appliance then shows **running**, the plugin notes the time and the meter's energy count, and it sends the cycle-started alert if you asked for one.

While the cycle runs, the plugin keeps the highest reading it sees.

## Learning programmes

With **Learn programmes and show time left** ticked, the plugin averages the power into one-minute readings as a cycle runs. When the cycle ends it compares that pattern, in blocks of five minutes so a heater that comes on a few minutes early does not matter, with each programme it already knows. A close match of about the same length joins that programme. Anything else starts a new one.

Once a programme has run twice, a later cycle is compared with it as it goes. After about ten minutes the plugin names the programme if it is clearly that one. If two programmes still look alike, it says nothing yet, because every programme starts by filling the drum. The minutes left are the programme's usual length less the time so far.

This is built from the documents. It was checked on two real washing machine cycles from the Indigo history, but it has not yet followed a live cycle.

## A cycle ending

Most appliances rest part-way through a cycle — a washing machine between rinse and spin, say — so a drop in power does not always mean the cycle has ended.

When a reading falls below the idle threshold, the appliance shows **finishing** and the plugin notes the time. If the power rises back to the run threshold, the cycle carries on and the appliance shows **running** again. If it stays below the run threshold for the **end-of-cycle debounce** time, three minutes to start with, the plugin decides the cycle has ended.

It then records the cycle:

- **how long it ran,** from the start to the moment the power first dropped, not to the end of the debounce time,
- **its highest power draw,**
- **the energy it used,** by taking the meter's energy count at the start away from the count now,
- **what it cost,** if you have given it your electricity price.

The Event Log gets one line with all of this, and the appliance shows **doorWait**.

## After the cycle

Many washing machines keep the door locked for a minute or two after they stop, so the door-ready alert waits for the **door-ready delay**, measured from the moment the power stopped. If that delay is shorter than the debounce time, the alert goes out with the next reading after the cycle is recorded. With a delay above 0 the message ends by saying the door should be unlocked now. With a delay of 0 it leaves the door out.

Later, when the **socket-reminder delay** has passed, again measured from the moment the power stopped, the plugin sends the reminder to switch the wall socket off, if you asked for it, and goes back to **idle**, ready for the next cycle.

The door-ready and socket-reminder triggers run at these times whether or not you have ticked the matching alerts, and the plugin goes back to **idle** either way.

With **Join a restart within this many minutes** set, a cycle that starts again within that time, before the load has been emptied, is the same cycle carrying on, such as a dryer's anti-crease turn. It is joined back: one cycle, counted once, with its minutes from the first start to the last stop and its energy and cost added up. The finished and empty-it messages wait until the window has passed, so only one goes out. A restart after the door sensor saw the load emptied, or after **Mark as Emptied**, is a new cycle; with neither, any restart in the window is joined. **Warn if a cycle runs longer than** counts from the last start, so the time it stood finished is not taken as running. Built from the documents, not yet proven on a real appliance.

If the power rises to the run threshold again before then, a new cycle has started. The plugin goes straight back to **running**, and the door-ready alert and socket reminder for the old cycle are not sent.

## When the meter goes offline

Many plugs and meters say whether they can be reached. Shelly Direct's plugs have a reading called `deviceOnline` for this, and the plugin looks for it to start with. If your meter has no reading by that name, the plugin treats it as always online.

If the meter says it is offline while the appliance is **idle**, **finishing** or **doorWait**, the plugin takes it that the appliance has been switched off at the wall. The appliance shows **off**, and any socket reminder still to come is cancelled, because the socket is already off. In **finishing** and **doorWait** the meter has to say so three times in a row, about a minute, so a Wi-Fi hiccup during a pause in a wash does not split it into two cycles. If the cycle was **finishing**, it is recorded first, but no door-ready alert follows. When the meter comes back, the appliance goes back to **idle**.

The meter's online reading can be true or false, or a word such as *online*, *offline*, *available* or *unavailable*. A word that says neither is taken as online, and the Event Log says so once.

With **Count a cycle cut short after its power is lost for** set, a meter that goes offline while a cycle is running, or a plug whose own switch is turned off part-way through, and stays that way that long, means the cycle was cut short. It is recorded with what is known of its length and energy, **cycleInterrupted** is true and **lastCycleResult** reads *interrupted*, the **Cycle Cut Short** trigger runs and, if ticked, a message says so. No door-ready message follows. Built from the documents, not yet proven on a real appliance.

Without that setting, while the appliance is **running**, the plugin takes no notice of the meter being offline, so a Wi-Fi hiccup in the middle of a wash does not lose the cycle. If the meter stays offline for two hours while a cycle runs, the Event Log warns once; use **Finish Cycle Now** or **Reset Appliance to Idle** if the appliance was switched off.

## After the plugin has been stopped

If the plugin, or the server, was stopped for more than 15 minutes part-way through a running cycle, the plugin cannot know when the cycle really ended, so it records the cycle without its length. If a door-ready alert or socket reminder fell due while it was stopped, it sends neither when it starts again, because they would arrive about a cycle long over: the Event Log says so and the appliance goes back to **idle**.

## A power reading that cannot be read

A meter whose power reading is blank, not a number, or disabled in Indigo is a fault, shown in red on the appliance, and the cycle is left as it is until the meter reads properly again. It is never taken as 0 W, which would end a real cycle early. While the meter says it is offline, a blank reading is expected and is not a fault. A warning for a cycle that runs too long still goes out during a fault.

## Energy used

The energy used is the meter's count at the end of the cycle less its count at the start. The plugin watches the count throughout the cycle, so if it falls at any point (a daily count reset at midnight, say), the cycle's energy is not recorded and no cost is shown, even if the count has climbed back above where it started by the end. The same goes when the meter or its energy reading is changed part-way through a cycle.

## Not believing everything the meter says

A meter can report nonsense now and then, so the plugin checks what it is given:

- **A cycle cannot use more energy than its highest power draw kept up for the whole cycle.** The plugin allows half as much again for the meter's rounding, never less than 0.05 kWh and never more than 20 kWh. Anything over that is rejected with a warning naming both meter readings, and the cycle is recorded without its energy or cost rather than with a wrong figure.
- **If the meter's energy count resets part-way through a cycle,** as a daily count does at midnight, the energy cannot be worked out, so the plugin says so and records the cycle without it.
- **Your electricity price must be between 0.5 and 200 pence per kWh.** Anything outside that is almost certainly in pounds or a mistake, so the cost is skipped with a warning.
- **A meter that has been deleted, or has lost the reading the plugin uses,** is reported in red, as the [Your appliances](devices.md) page shows, rather than read as zero watts.
- **A meter that goes quiet** without saying it is offline can be reported too, if you switch that check on. The [Settings](settings.md) page explains when it is safe to.

## Restarting part-way through a cycle

The plugin keeps the cycle under way — its start time, highest reading and starting energy count — on the device itself, so if Indigo or the plugin restarts in the middle of a wash, it carries on where it left off. The Event Log says it is resuming a cycle already in progress.

## What goes in the log

The Indigo Event Log gets one line when each cycle starts, when it ends, when the door is ready and when the socket reminder is due, plus any warning about the meter. Ticking **Verbose debug logging** in **Plugins → Appliance Monitor → Configure** adds a line for every reading, which helps when setting the thresholds but fills the log quickly.

Pushover keys and email addresses are partly hidden in the log, so you can paste log lines into a forum post safely.
