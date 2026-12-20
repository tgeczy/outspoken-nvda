# -*- coding: utf-8 -*-
"""Every access key in the SAPI settings window belongs to one control.

outspoken-speech#12 (ssi263-speech#40 and panthera-speech#34, the same class).
"&Unregister" and "Check for SAPI &updates" shared U, and WinForms gives a
shared key to the first match after the focused control: from the engine
list, where focus starts, Alt+U was Unregister.  Accepting its permission
prompt removes every voice and marks them declined, so they are never offered
again -- from a key that says "check for updates".
"""
import collections
import os
import re

_SAPI = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sapi")


def test_no_two_controls_share_an_access_key():
    source = open(os.path.join(_SAPI, "settings.ps1"), encoding="utf-8-sig").read()
    labels = re.findall(r"\.Text\s*=\s*'([^']*&[^'&][^']*)'", source)
    assert len(labels) >= 10, "the labels with access keys were not found at all"
    keys = collections.defaultdict(list)
    for label in labels:
        keys[label[label.index("&") + 1].lower()].append(label)
    shared = {key: names for key, names in keys.items() if len(names) > 1}
    assert not shared, "these labels share an access key: %r" % shared
