# Appliance Monitor for Indigo

**Know when the washing is done, and when the fridge is in trouble, from the power they draw.**

**Version:** 1.16.2 | **Author:** CliveS & Claude | **Needs:** Indigo 2022.1 or later, and a plug or meter that reports watts

**[Read the full guide](https://highsteads.github.io/ApplianceMonitor/)** — setting up, what everything means, and what to do when something goes wrong.

---

## What it does

This plugin lets [Indigo](https://www.indigodomo.com) tell you when a washing machine, tumble dryer, dishwasher or any other appliance with a cycle has started and finished. It watches the power the appliance draws through a plug or meter that Indigo already reads, so the appliance needs nothing fitted. It only watches, and never switches anything on or off.

- **Tells you when the cycle has finished and the door is ready to open,** after a delay you set to match the appliance's door lock (set it to 0 for an appliance with no door lock, and the message leaves the door out), and can tell you when a cycle starts as well.
- **Reminds you to switch off the wall socket** a while after the cycle ends, if no new cycle has started.
- **Sends the alerts by Pushover or email, or both,** to one person or several, with titles you choose for each appliance.
- **Learns the programmes your appliance runs and shows how long is left** (switch it on per appliance). Once a programme has run twice, a later cycle of it is recognised partway through, and the appliance shows its name, the minutes remaining and the expected finish time. *Built from the documents, not yet proven on a real appliance.*
- **Follows a door sensor, if you have one fitted,** to see when the door is opened after a finished cycle (the load is out), and can repeat a reminder to empty it until then. *Built from the documents, not yet proven on a real appliance.*
- **Watches a fridge or freezer** (a separate device type), learns how often and how long its compressor usually runs, and tells you when it runs far longer than usual (a door left open), stops running, works much harder than usual over a day (a worn seal or dusty coils), or its plug is switched off. *Checked against six weeks of one fridge-freezer's readings; other fridges and plugs not yet proven.*
- **Records each cycle** — how long it ran, its highest power draw, the energy it used and, if you give it your electricity price, what it cost — and keeps a count of cycles, with this month's energy and cost.
- **Runs your own triggers** when a cycle starts, when the door is ready, when the socket reminder is due, and when a cycle runs far longer than it should, and, with programme learning on, when a programme is recognised and when it is nearly finished. A **Finish Cycle Now** action ends and records a cycle stuck in running. *The two programme triggers and the action are not yet proven on a real appliance.*
- **Does not mistake a pause for the end.** The power has to stay low for a few minutes before a cycle counts as finished, so a rest between rinse and spin is not taken as the end of the wash.
- **Checks what the meter tells it.** A meter that has been deleted, or has lost its watts reading, is shown in red rather than read as an appliance doing nothing, and an energy figure the cycle could not have used is rejected rather than recorded.

## What it works with

Any Indigo device that reports an appliance's power in watts. I use Shelly plugs running under my [Shelly Direct](https://github.com/Highsteads/ShellyDirect) plugin, and the settings start with the names that plugin uses, so with a Shelly Direct plug you only need to pick the plug. For phone alerts you need the Pushover plugin in Indigo, and for email the Email+ plugin.

## Installing

1. Go to the [Releases page](https://github.com/Highsteads/ApplianceMonitor/releases/latest) and download `ApplianceMonitor.indigoPlugin.zip`
2. Unzip the downloaded file — you will get `ApplianceMonitor.indigoPlugin`
3. Double-click `ApplianceMonitor.indigoPlugin` — Indigo will install it automatically

## Setting it up

1. Create a **New Device**, set the type to **Appliance Monitor**, and pick the plug or meter the appliance is plugged into in **Power meter device**.
2. If the meter is not a Shelly Direct plug, change **Power state name** and **Energy state name** to the names your meter uses. Indigo will not save a name the meter does not have, and lists the ones it does have.
3. Tick the Pushover and email alerts you want, and click **Save**. The starting thresholds and delays suit a washing machine.
4. Run the appliance. The device shows **running** within about 40 seconds, and the Event Log records the cycle when it ends.

The [full guide](https://highsteads.github.io/ApplianceMonitor/) goes through each step, explains every setting, and shows how to tune the thresholds for other appliances.

## What's new

**v1.16.2** — A message about a fridge or freezer that could not be sent is now kept and tried again, instead of being lost. If the trouble is over by the time it gets through, it says there was a problem earlier and gives the times.

**v1.16.1** — The length of a finished cycle is given to the nearest minute, so 57 minutes and 58 seconds reads as 58 and not 57. Cycles already recorded stay as they are.

**v1.16.0** — Fixes from a deep review (65 faults found and put right) and a few new things. The two that matter most: a single blip of power could make the fridge alarm say *running again* and then *has not run* all over again, and an unreadable power reading could be taken as 0 W and end a wash early. Both are fixed. New: a **Finish Cycle Now** action, **Programme Recognised** and **Nearly Finished** triggers, the minutes a cycle has run, cycle and month counts with energy and cost, an optional alert when a cycle overruns, and **Send by Pushover** and **Meter online state key** on the fridge monitor. Also six things other monitors have, each off until you set it: quiet hours that hold the finished message until morning, a **Mark as Emptied** action and menu item (empty-it reminders now work without a door sensor), an almost-done message with the finish time, joining a dryer's anti-crease turns into one cycle, recording a cycle cut short by a power loss, and a **Show All Appliances** summary. Some behaviour changes on purpose: switching off takes about a minute while finishing or waiting for the door, a door or socket reminder that falls due during a long stop is dropped rather than sent late, and a cycle under ten minutes is not learned as a programme. The new triggers, the six new features and the fridge check for a compressor that hardly ever stops are not yet proven on a real appliance.

**v1.15.0** — Fridge and freezer health. A new device type, **Fridge or Freezer Monitor**, watches the plug a fridge or freezer is plugged into. After learning what is usual over five whole days, it tells you when the compressor runs far longer than usual (a door left open), has not run for hours (it may have stopped cooling), has worked much harder than usual over the last day (a worn door seal, dusty coils or a warm room), or its plug is switched off, with one message when a problem starts and one when it is over. Two new triggers, Fridge or Freezer: Problem and Back to Normal. Checked against six weeks of readings from one fridge-freezer on a Zigbee plug, with no false alarm; other fridges, freezers and plugs are not yet proven. Washing machines and other appliances are unchanged.

**v1.14.0** — Two new options, both off until you set them, so an existing appliance behaves as before. **Learn programmes** remembers the power pattern of each cycle, groups cycles that look alike, and shows the programme and the minutes left once it has seen that programme twice; the finished alert names it. A **door sensor** setting shows whether the door is open, notes when it is opened after a cycle (the load is out), and can remind you every so often to empty the appliance, up to a number you set. Two new triggers, Emptied and Empty-It Reminder, and two new actions, Name Programme and Forget Programme. Neither is yet proven on a real appliance: the recognition was checked against two real washing machine cycles recorded in the Indigo history, and the door sensor from the documents only.

**v1.13.0** — A cycle can now be priced at what the house's energy cost while it ran, so a wash run on battery energy bought in a cheap window is priced at that, and solar is free. It needs an energy manager that publishes running totals of the house's energy and its cost, such as SigenEnergyManager 5.149.0. Without them nothing changes.

**v1.12.1** — The finished message mentions the door only for an appliance with a door-ready delay above 0, and now says *The door should be unlocked now.*, which is true when the alert arrives. With a delay of 0 it says only that the cycle has finished.

**v1.12.0** — The alerts now read as plain sentences, such as *The washing machine has finished after 62 minutes and used about 1 kWh. The door is unlocking now.* A new setting says what the alerts call each appliance, and a title you leave blank now names it.

**v1.11.0** — A meter fault shown in red on an appliance now stays there until the meter reads properly again. Resetting the appliance to idle used to clear it while the fault was still there.

**v1.10.0** — A new appliance on a meter other than a Shelly plug now saves without first clearing **Meter online state key**, as the help beside it always said it would.

Every version is listed in the [version history](https://highsteads.github.io/ApplianceMonitor/changelog.html).

## Authors & licence

Vibed into existence by **CliveS**, who knew what he wanted, argued until he got it, and tested it on a real house. Typed at inhuman speed by **Claude** (Anthropic), who mostly did as it was told.

© 2026 CliveS · [MIT licence](LICENSE) — copy it, fork it, bend it, break it, fix it, ship it. If it breaks, you get to keep both pieces.
