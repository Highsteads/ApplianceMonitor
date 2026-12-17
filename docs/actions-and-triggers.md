---
title: Actions and triggers
nav_order: 6
---

# Actions and triggers

## Triggers

The plugin has nine events you can build Indigo triggers on, for anything beyond its own alerts — switching a light on, speaking an announcement, or sending a message through another plugin.

| Event | When it runs |
|---|---|
| **Appliance Monitor: Cycle Started** | When the appliance goes from idle to running. |
| **Appliance Monitor: Door Ready** | When the door-ready delay has passed after the power stopped. |
| **Appliance Monitor: Socket-Off Reminder** | When the socket-reminder delay has passed after the power stopped, if no new cycle has started. |
| **Appliance Monitor: Cycle Overrun** | Once, when a cycle has run longer than the appliance's **Warn if a cycle runs longer than** setting. |
| **Appliance Monitor: Emptied (door opened after cycle)** | Once, when the door sensor shows the door opened after a finished cycle, or when **Mark as Emptied** is used. |
| **Appliance Monitor: Empty-It Reminder** | Each time a reminder to empty the appliance is due, up to the most set, until the door is opened or **Mark as Emptied** is used. Needs a reminder interval; the door sensor is optional. |
| **Appliance Monitor: Programme Recognised** | Once a cycle, when the running cycle is first recognised as a learned programme. Needs programme learning. |
| **Appliance Monitor: Nearly Finished** | Once a cycle, when a recognised programme has about 10 minutes or less to go, or the minutes in **Tell me when about this many minutes are left** where that is set. Needs programme learning. |
| **Appliance Monitor: Cycle Cut Short** | When a running cycle loses its power part-way, for longer than **Count a cycle cut short after its power is lost for**. Needs that setting above 0. Built from the documents, not yet proven on a real appliance. |

The Programme Recognised and Nearly Finished triggers and the Finish Cycle Now action are built from the code and tested with stand-in devices, not yet proven on a real appliance.

A fridge or freezer has two more, **Fridge or Freezer: Problem** and **Fridge or Freezer: Back to Normal**, described on the [Fridges and freezers](fridges-and-freezers.md) page.

These run whether or not you have ticked the matching Pushover and email alerts.

To use one, create a new trigger, set its type to **Appliance Monitor**, choose the event, and pick the appliance in **Appliance**. Then add whatever you want to happen.

Each trigger listens to one appliance. Indigo will not save the trigger until you have picked one, and a trigger with no appliance, left over from an earlier version, does nothing and says so once in the Event Log.

## Cycle Overrun

A cycle that never ends usually means the meter is stuck above the run threshold. The appliance then shows **running** for ever and no door-ready alert ever comes, with nothing else to tell you. **Cycle Overrun** is there to catch that.

It is switched off until you set **Warn if a cycle runs longer than** in the appliance's settings. Set it well beyond the appliance's longest real cycle. When a cycle passes it, the Event Log has a warning saying how long the cycle has run and the trigger runs, once for that cycle.

The plugin does not end the cycle for you, because a cycle that never really ended has no true length or energy to record. Once you have looked, use **Reset Appliance to Idle** to clear it.

## Actions

The actions work on one appliance. Add them to an action group, a schedule or a trigger like any other action, choose the action from the Appliance Monitor actions, and pick the appliance.

### Reset Appliance to Idle

Puts the appliance back to **idle** and forgets the cycle under way, without recording it and without sending anything. Use it to clear a cycle stuck at **running**. If the appliance is showing a meter fault in red, the red stays until the meter reads properly again. The Event Log says what state the appliance was in and, if a cycle was under way, how long it had been running.

### Finish Cycle Now

Ends the cycle under way now and records it, as if the power had dropped: its length, peak and energy are kept, and the door-ready alert and socket reminder follow as usual. If the appliance was already **finishing**, the cycle ends when the power dropped. Use it for a cycle the plugin cannot end by itself, such as one whose meter is stuck above the run threshold, or went offline part-way through. It does nothing when no cycle is running.

### Mark as Emptied

Does what opening the door does after a finished cycle: the load counts as emptied, the reminders to empty it stop, the **Emptied** trigger runs, and a message held for quiet hours is withdrawn. Used while the cycle is still finishing, it counts once the cycle ends. On an idle appliance it does nothing and says so in the Event Log. It is for an appliance with no door sensor, or one whose opening was missed: put it on a control page button, a HomeKit switch or a Shortcut. The plugin menu has the same thing as **Mark Appliance as Emptied...**. Built from the documents, not yet proven on a real appliance.

### Name Programme

Gives a programme the appliance has learned a name you will recognise, such as *Cottons 40*. Choose the programme from the list, which shows what it has learned so far, and type the name. Two programmes cannot share a name. Needs **Learn programmes and show time left** ticked.

### Forget Programme

Removes one learned programme, or all of them, so the appliance learns afresh. Cycle history is not touched.

### Send Test Notification

Sends a test message by Pushover, and by email if the appliance has email switched on, using the appliance's own recipients and settings. The Event Log says how many recipients it handed the message to on each channel. Handed over is not the same as arrived: a wrong Pushover key or an email server that refuses the message is not reported back, so check your phone and inbox, and the Pushover and Email+ lines in the log. It works on a fridge or freezer too. The appliance's state is not touched. The [Notifications](notifications.md) page has more on the alerts.
