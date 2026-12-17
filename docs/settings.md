---
title: Settings
nav_order: 7
---

# Settings

## The plugin's settings

Open these with **Plugins → Appliance Monitor → Configure**. Almost everything is set per appliance, so there is only one setting here.

| Setting | What it does |
|---|---|
| **Verbose debug logging** | Adds a line to the Event Log for every reading of every appliance, showing its state and the watts. Useful while you set the thresholds for a new appliance, but it adds about three lines a minute for each one. Unticked to start with. |

The plugin needs no passwords or keys of its own. Pushover and email are set up in their own plugins.

## Each appliance's settings

Open these by double-clicking an Appliance Monitor device in Indigo. A change takes effect with the next reading, with no restart needed.

### The meter

| Setting | What it does | To start with |
|---|---|---|
| **Power meter device** | The plug or meter that measures the appliance's power. It cannot be the appliance itself. | — |
| **Power state name** | The name of the meter's reading that gives the power in watts. Indigo will not save a name the meter does not have, and lists the ones it does have. | `powerWatts` |
| **Energy state name (optional)** | The name of the meter's running energy count in kWh. Leave it blank if the meter has none, and cycles are recorded without their energy. A daily count that resets at midnight works, but a cycle running past midnight is then recorded without its energy. | `energyKwhToday` |
| **Rate variable (optional)** | The name of an Indigo variable holding your electricity price in **pence per kWh**, such as `24.5`. When it is set, each finished cycle is given a cost, using the price at the end of the cycle. The variable must exist, and the price must be between 0.5 and 200 pence. Leave it blank for no costs. | blank |
| **House energy total variable (optional)** | For a house with a battery or solar. The name of a variable an energy manager keeps as a running total of the energy the house has used, in kWh. SigenEnergyManager calls it `house_energy_kwh_total`. Set it with the next one: the dialog will not save one without the other, or a name with no Indigo variable behind it. | blank |
| **House energy cost variable (optional)** | The running total of what that energy cost, in pounds. SigenEnergyManager calls it `house_energy_cost_gbp_total`. With both set, each cycle is priced at what the house's energy cost while it ran: battery energy at what charging the battery cost, solar at nothing. If either cannot be read, or the two do not make sense, the rate variable is used instead and the Event Log says why. | blank |

The starting names are the ones my Shelly Direct plugin uses. For another meter, look at its device in Indigo to see what its readings are called.

### Learning programmes

| Setting | What it does | To start with |
|---|---|---|
| **Learn programmes and show time left** | Remembers each cycle's power pattern, groups cycles that look alike into programmes, and once a programme has run twice, names it while a later cycle runs and shows the minutes left. See [How it works](how-it-works.md). Not yet proven on a real appliance. | Unticked |
| **Tell me when about this many minutes are left** | Sends one message a cycle when a recognised programme has about this many minutes to go, saying when it should finish, such as *The washing machine should finish in about 15 minutes, at about 11:40am, if its Cottons 40 programme runs as usual.* The **Nearly Finished** trigger moves to the same time. Needs **Learn programmes**. 0 sends nothing and leaves the trigger at 10 minutes. Built from the documents, not yet proven on a real appliance. | 0 |
| **Tell me when its programme is recognised** | Sends one message a cycle naming the programme and when it should finish. Needs **Learn programmes**. Built from the documents, not yet proven on a real appliance. | Unticked |

### Deciding when a cycle starts and ends

| Setting | What it does | To start with |
|---|---|---|
| **Run threshold (W)** | At or above this many watts, the appliance is running. It must be more than 0. | 5.0 |
| **Idle threshold (W)** | Below this many watts, the appliance may have stopped. It must be lower than the run threshold. | 2.0 |
| **End-of-cycle debounce (min)** | How long the power must stay low before the cycle counts as ended, so a rest in the middle of a cycle is not taken as the end. 0 ends the cycle on the first low reading, which only suits an appliance that never rests part-way through. | 3 |
| **Ignore cycles shorter than (min)** | A finished cycle shorter than this is thrown away — nothing is recorded and no door-ready or socket-reminder alert or trigger follows — and the Event Log says so. It stops a short burst of standby power being reported as a wash. 0 switches it off. | 0 |
| **Ignore cycles peaking below (W)** | A finished cycle whose highest reading never reached this is thrown away in the same way. Set it well above standby but below the appliance's real running draw. 0 switches it off. | 0 |
| **Count a cycle cut short after its power is lost for (min)** | When the meter goes offline, or a plug's own switch turns off, part-way through a running cycle and stays that way this long, the cycle is recorded as cut short rather than finished: **cycleInterrupted** becomes true, **lastCycleResult** reads *interrupted*, its energy is kept as far as it is known, and no finished or door message follows. 0 keeps the cycle open as before, so a Wi-Fi blip never ends a wash. Built from the documents, not yet proven on a real appliance. | 0 |
| **Join a restart within this many minutes into the same cycle** | For a tumble dryer's anti-crease turns, or a dishwasher that rests a long time. A cycle that starts again this soon after it finished is joined back: one cycle, one finished message, its minutes, energy and cost added up, counted once. The finished and empty-it messages wait until the window has passed. A load the door sensor saw emptied, or one marked with **Mark as Emptied**, is never joined; with neither, any restart in the window is joined. It must be shorter than the socket-reminder delay. 0 never joins. Built from the documents, not yet proven on a real appliance. | 0 |
| **Warn if a cycle runs longer than (min)** | Runs the **Cycle Overrun** trigger and puts a warning in the Event Log, once, if a cycle is still going after this long, and sends an alert if **Notify on overrun** is ticked. It does not end the cycle: **Finish Cycle Now** does. It must be longer than the debounce time. 0 switches it off. | 0 |

### Checking the meter is working

| Setting | What it does | To start with |
|---|---|---|
| **Meter online state key** | The name of the meter's reading that says whether it can be reached. When it says the meter is offline, the appliance shows **off** and any socket reminder still to come is cancelled, as the [How it works](how-it-works.md) page explains. If your meter has no such reading, you can leave the name as it is. The plugin ignores a name the meter does not have, and says so once in the log when you save. Clear the box if you would rather switch the check off without that note. | `deviceOnline` |
| **Treat the meter as faulty after silence of (min)** | Shows **meter silent** in red if the meter says it is online but has not been in touch for this long. It goes by the last time the meter reported successfully, or the last time one of its readings changed if Indigo has no record of that. Only use it with a meter that reports at regular times. One that only reports when a reading changes goes quiet whenever the appliance is off, and would then look faulty. 0 switches it off. | 0 |

### The door sensor

Not yet proven on a real appliance.

| Setting | What it does | To start with |
|---|---|---|
| **Door sensor (optional)** | A contact sensor on the appliance's door. Leave it as none to ignore the door. It cannot be the appliance itself. | none |
| **Door sensor state name** | The name of the sensor's reading that says whether the door is open. Indigo will not save a name the sensor does not have. | `onOffState` |
| **Door is open when that state is** | Which value means open: true or on, or false or off. A reading that says *open* or *closed* in words is read as it says, whatever this is set to. | True or on |
| **Remind me to empty it every (min)** | After the cycle ends and the door-ready delay has passed, sends a reminder this often until the door is opened or you use **Mark as Emptied**. It works without a door sensor too: then only **Mark as Emptied** stops the reminders before the most below have gone, and each one says so. 0 means no reminders. | 0 |
| **Most reminders to send** | The most reminders for one cycle. The appliance stays in **doorWait** until the last has gone. | 3 |
| **Notify on empty-it reminder** | Send the reminder by Pushover, and by email where that is switched on. The Empty-It Reminder trigger runs either way. | Ticked |
| **Empty-it reminder title** | The title of the reminder. Blank gives "Empty the washing machine", with your name. | blank |

### Alert timings

| Setting | What it does | To start with |
|---|---|---|
| **Door-ready delay (min)** | How long after the power stops the door-ready alert and trigger go out. Set it to the time your appliance keeps its door locked, or to 0 if it has no door lock: the alert then goes out as soon as the cycle is recorded and does not mention the door. It runs from the moment the power stopped, not from the end of the debounce time. | 2 |
| **Socket-reminder delay (min)** | How long after the power stops the socket reminder and trigger go out, if no new cycle has started. It must be longer than the door-ready delay. | 30 |

### Quiet hours

| Setting | What it does | To start with |
|---|---|---|
| **Quiet hours start** and **Quiet hours end** | A clock time each, such as 22:00 and 7:00. A finished, socket or empty-it message that falls in these hours is held, and sent when they end, saying when the cycle finished, such as *The washing machine finished at 2:10am after 62 minutes*. When they end the finished message goes first, then the latest reminder. A socket reminder is dropped if the socket has been switched off meanwhile. Started, recognised and nearly done messages in these hours are not sent at all. A cut-short or overrun message is never held, and the triggers run as usual. The hours can cross midnight. A held message survives a restart, is dropped after a day, and is withdrawn if the appliance starts again; opening the door or **Mark as Emptied** withdraws the finished and empty-it messages but keeps a socket reminder. Fill in both or neither; blank means no quiet hours. | blank |
| **Quiet hours time zone** | The time zone the hours are read in, by name, such as Europe/London. Blank means this Mac's own time zone, as the plugin's other times. | blank |

### Pushover

| Setting | What it does | To start with |
|---|---|---|
| **Send by Pushover** | Untick for an appliance that alerts by email only. The ticks below then choose what is emailed. | Ticked |
| **Notify on cycle start** | Send an alert when a cycle starts. | Unticked |
| **Notify on door ready** | Send an alert when the door is ready. | Ticked |
| **Notify on socket reminder** | Send the reminder to switch the socket off. No reminder goes when the meter is a plug whose own switch is already off. | Ticked |
| **Notify on cut short** | Send a message when a cycle is cut short. Needs **Count a cycle cut short** above 0. Built from the documents, not yet proven on a real appliance. | Unticked |
| **Notify on overrun** | Send an alert when a cycle runs longer than **Warn if a cycle runs longer than (min)**. | Unticked |
| **Name used in messages** | What the alerts call the appliance, as you would say it after "the", such as washing machine. Blank works it out from the device's name. | blank |
| **Cycle-started title** | The title of the cycle-start alert. Blank gives the name and "started", such as "Washing machine started". | blank |
| **Door-ready title** | The title of the door-ready alert. Blank gives the name and "finished", such as "Washing machine finished". | blank |
| **Socket-reminder title** | The title of the socket reminder. Blank gives "Switch off the washing machine socket", with your name. | blank |
| **Overrun title** | The title of the overrun alert. Blank gives the name and "still running". | blank |
| **Pushover priority** | Pushover's own priority for the alert: No notification, Silent, Normal, High or Emergency. | Normal |
| **Pushover sound** | The sound the phone makes: `vibrate` for a silent buzz, `pushover` for Pushover's usual tone, or any other Pushover sound name. | `vibrate` |
| **Pushover user token (optional)** | A Pushover user key to send the alerts to instead of the person set up in the Pushover plugin. Leave it blank to use that person. | blank |
| **Also notify (extra Pushover users)** | More Pushover user keys, or a delivery group key, separated by commas. Each gets a copy as well. | blank |

The **Notify on** tick boxes also decide which alerts are emailed.

### Email

| Setting | What it does | To start with |
|---|---|---|
| **Send email alerts** | Untick to stop the emails while keeping the addresses below. | Ticked |
| **Email recipients (optional)** | Email addresses, separated by commas, sent the same alerts as Pushover. They go out through the Email+ plugin. Leave it blank for no emails. | blank |

## Settings Indigo refuses

When you click **Save**, the plugin checks the settings and Indigo will not close the window until anything wrong is put right. It refuses:

- no meter chosen, or the appliance chosen as its own meter,
- a power or energy state name the meter does not have, listing the names it does have,
- a rate variable that does not exist,
- an email address that is clearly not one,
- a run threshold of 0 or less, or an idle threshold that is not lower than it,
- a socket-reminder delay that is not longer than the door-ready delay,
- a cycle-length warning that is not longer than the debounce time,
- a door sensor that does not exist, or the appliance as its own door sensor, or a state name the sensor does not have,
- a most-reminders figure below 1 when reminders are set,
- only one quiet-hours time, a time that is not a 24-hour clock time such as 22:00, the same time for both, or a time zone name it does not know,
- an almost-done time or the programme-recognised message without **Learn programmes**,
- a join-a-restart window that is not shorter than the socket-reminder delay,
- a negative number in any of the minutes or watts boxes.
