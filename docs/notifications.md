---
title: Notifications
nav_order: 5
---

# Notifications

The plugin sends its own alerts by Pushover and by email, so you do not need to build any triggers for the usual "the wash is done" message. Each appliance has its own alert settings.

## Which alerts go out

There are these alerts, each with its own tick box or setting in the appliance's settings:

| Tick box | When it goes out | Ticked to start with |
|---|---|---|
| **Notify on cycle start** | When a cycle starts. Mostly useful while you are setting the thresholds. | No |
| **Notify on door ready** | When the door-ready delay has passed after the power stopped. | Yes |
| **Notify on socket reminder** | When the socket-reminder delay has passed after the power stopped, if no new cycle has started. Not sent when the meter is a plug whose own switch is already off. | Yes |
| **Notify on overrun** | When a cycle runs longer than **Warn if a cycle runs longer than (min)**. | No |
| **Notify on cut short** | When a cycle loses its power part-way and is recorded as cut short, such as *The washing machine stopped at 2:18am, 9 minutes into its cycle, because its meter stopped answering ... It used about 0.3 kWh before then. Check it before you open the door.* Needs **Count a cycle cut short** above 0. Built from the documents, not yet proven on a real appliance. | No |
| **Notify on empty-it reminder** | Each reminder to empty it, with or without a door sensor. | Yes, once an interval is set |
| **Tell me when its programme is recognised** | Once a cycle, naming the programme and when it should finish. Needs **Learn programmes**. | No |
| **Tell me when about this many minutes are left** | Once a cycle, with the expected finish time. Needs **Learn programmes**. | 0, off |

The same tick boxes decide what goes by Pushover and what goes by email, so an alert you have not ticked goes by neither.

A cycle that runs far too long runs the **Cycle Overrun** trigger, as the [Actions and triggers](actions-and-triggers.md) page explains, and sends an alert of its own only when **Notify on overrun** is ticked.

Untick **Send by Pushover** for an appliance that alerts by email only; the plugin then stays quiet about Pushover rather than warning on every alert.

**Quiet hours** hold the finished, socket and empty-it messages until the hours end, then send the finished message and the latest reminder, saying when the cycle finished (a socket reminder only if the socket is still on); the started, recognised and nearly done messages are not sent in those hours, and cut-short and overrun messages go at once. The [Settings](settings.md) page has the details.

An alert that fell due while the plugin was stopped is not sent late. A reminder about a cycle that finished on an earlier day says so, such as *finished at 4pm yesterday*.

## What they say

Each alert has a title and a message, and both name the appliance. The name comes from **Name used in messages** in the appliance's settings. Type it as you would say it after "the", such as *washing machine*. If you leave it blank, the plugin works it out from the device's name in Indigo: it drops words such as "Appliance Monitor" from the end and writes the rest in small letters, so a device called *Washing Machine Appliance Monitoring* becomes *the washing machine*. A word in capitals or with a number in it, such as a make or model, is left as you wrote it, so *LG Washer* becomes *the LG washer*.

| Alert | Title to start with | Message |
|---|---|---|
| Cycle start | Washing machine started | *The washing machine has started a cycle.* |
| Door ready | Washing machine finished | *The washing machine has finished after 58 minutes and used about 0.8 kWh, which is about 30p at the current rate. The door should be unlocked now.* |
| Socket reminder | Switch off the washing machine socket | *The washing machine finished at 11:31am and has not started another cycle. Please switch its wall socket off.* |

The door-ready message ends with *The door should be unlocked now.* only when the appliance's **Door-ready delay** is above 0. Set the delay to 0 for an appliance with no door lock, such as a tumble dryer, and the message says only that the cycle has finished. It gives the energy used only when it could be measured, and the cost only when the appliance has a rate variable that held a sensible rate when the cycle ended. The cost is the energy used at that rate, so a house running on its own solar or battery may have paid less. Set the two **House energy** settings and the cost is instead what the house's energy cost while the cycle ran, with the price per kWh in brackets.

You can give each appliance its own titles, such as "Wash done" or "Dryer done", with the three title settings. Leave a title blank to use the one shown above.

## Pushover

Pushover alerts go out through the Pushover plugin, which must be installed and enabled in Indigo. If it is not, the Event Log says the message was not sent.

- **Who gets it.** To start with, the alert goes to the person set up in the Pushover plugin. Put a Pushover user key in **Pushover user token** to send it to someone else instead.
- **Telling more than one person.** Put more Pushover user keys in **Also notify (extra Pushover users)**, separated by commas, and each gets a copy as well as the person above. A Pushover delivery group key works here too. Each person needs their own Pushover account for their own user key. A key that is in both boxes gets one copy, not two.
- **How it arrives.** **Pushover priority** and **Pushover sound** set how the phone shows the alert. The sound starts as `vibrate`, a silent buzz. `pushover` gives Pushover's usual tone, and any other sound name from Pushover's own list works too.

## Email

Put one or more email addresses in **Email recipients**, separated by commas, and every alert you have ticked is emailed to them as well as sent by Pushover. The Pushover title becomes the email's subject and the Pushover message its body, so both say the same thing. This suits someone in the house who does not use Pushover.

Email goes out through the Email+ plugin, which must be set up with a mail server in Indigo.

**Send email alerts** is ticked to start with. Untick it to stop the emails without clearing the addresses, so they are kept on file for when you want them again.

Indigo will not save the settings if an address in the list is clearly not an email address, and it tells you which one.

## Testing your alerts

The **Send Test Notification** action sends a message titled *Appliance Monitor test* to everyone this appliance would alert, by Pushover and by email if it is switched on, without waiting for a real cycle. The Event Log then says how many recipients each channel was handed, and whether email is switched off for the appliance. That counts what the plugin handed to Pushover and Email+, not what arrived, so check your phone and inbox too. It does not change the appliance's state. The [Actions and triggers](actions-and-triggers.md) page shows how to run it.
