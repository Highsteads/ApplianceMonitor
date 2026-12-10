# -*- coding: utf-8 -*-
# Filename:    washer_traces.py
# Description: Per-minute power traces for the programme-learning tests.
# Author:      CliveS & Claude Sonnet 5.5
# Date:        10-12-2026
# Version:     1.0
#
# CYCLE_A and CYCLE_B come from the SQL Logger history of the washing machine's
# Shelly plug (device 1220479210, field powerwatts) for two 63-minute washes on
# 07-12-2026, starting 11:24 and 13:54. They are hand-averaged to one value per
# minute, so they are close to the recording and not an exact copy. Both show the
# same shape: a few quiet minutes, a heater at about 1.8 kW for 30 to 35
# minutes, then 25 minutes of drum turning, rinsing and spinning at 0 to 400 W.
# That is the real-data check that two runs of one programme look alike.
#
# QUICK is NOT a recording. It is invented, to give a clearly different, much
# shorter programme to contrast with the real ones.

CYCLE_A = ([60, 25] + [1850] * 35
           + [35, 167, 6, 394, 20, 121, 31, 54, 42, 42, 25, 86, 80, 19, 3, 18, 192, 226, 41, 40, 17, 47]
           + [235, 817, 20, 2])

CYCLE_B = ([4, 12, 5] + [1850] * 29
           + [3.8, 177, 167, 3.8, 188, 178, 191, 146, 197, 167]
           + [285, 266, 31, 147, 42, 42, 22, 203, 98, 18, 19, 3, 264, 19, 31, 41, 40, 18, 40, 40, 17])

QUICK = ([60, 25] + [1850] * 8
         + [40, 300, 40, 300, 40, 300, 40, 300, 40, 200, 30, 20, 10, 5, 5])
