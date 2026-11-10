#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    test_config_xml_examples.py
# Description: The examples shown to users name nothing from one house: the
#              rate-variable example is a neutral name, not a variable that
#              only ever existed on the author's own server.
# Author:      CliveS & Claude Fable 5.2
# Date:        10-11-2026
# Version:     1.0

import pathlib

REPO   = pathlib.Path(__file__).resolve().parent.parent
BUNDLE = REPO / "ApplianceMonitor.indigoPlugin" / "Contents" / "Server Plugin"
SHOWN  = ([BUNDLE / "Devices.xml", BUNDLE / "plugin.py", REPO / "README.md"]
          + sorted((REPO / "docs").glob("*.md")))


def test_no_file_a_user_reads_names_the_authors_own_rate_variable():
    assert len(SHOWN) > 5
    for path in SHOWN:
        text = path.read_text(encoding="utf-8")
        assert "tracker_rate" not in text, f"{path.name} still names tracker_rate_today"


def test_the_rate_variable_label_gives_a_neutral_example():
    text = (BUNDLE / "Devices.xml").read_text(encoding="utf-8")
    assert '(e.g. "electricity_rate_p")' in text
