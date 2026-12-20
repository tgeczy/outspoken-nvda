# -*- coding: utf-8 -*-
"""The log stays quiet when everything works.

From 2026-08-17 to 1.2.2 every start wrote the whole engine report -- every
folder searched, every file looked for -- at INFO, the level a stable NVDA
shows by default.  Two weeks and eight releases of it, until Panthera drew
the complaint that it looked like debugging left on and both add-ons were
fixed in the same hour.  A working engine gets one line at INFO, no more;
the report belongs to DEBUG.  This is the guard that makes "never again"
mechanical rather than remembered.
"""
import os
import sys
import types

import pytest

ADDON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(
    __file__))), "addon")


def _stub_nvda():
    """Enough of NVDA for the plugin to import.  Nothing here is exercised.

    Only what is MISSING is installed.  The first version replaced whatever
    was there, and inside the full suite that clobbered the conftest's
    richer fakes for every test that ran afterwards -- the SAPI serve tests
    lost their configPath to this file's None and failed in a way that
    passed standalone, which is the worst kind of failure to chase."""
    if "globalPluginHandler" not in sys.modules:
        gph = types.ModuleType("globalPluginHandler")
        gph.GlobalPlugin = type("GlobalPlugin", (object,), {
            "__init__": lambda self: None, "terminate": lambda self: None})
        sys.modules["globalPluginHandler"] = gph
    if "globalVars" not in sys.modules:
        gv = types.ModuleType("globalVars")
        gv.appArgs = types.SimpleNamespace(secure=False, configPath=None)
        sys.modules["globalVars"] = gv
    if "gui" not in sys.modules:
        g = types.ModuleType("gui")
        g.messageBox = lambda *a, **k: None
        g.mainFrame = None
        sys.modules["gui"] = g
    if "wx" not in sys.modules:
        wx = types.ModuleType("wx")
        for n in ("OK", "CANCEL", "YES", "NO", "YES_NO", "ID_ANY", "EVT_MENU",
                  "ICON_INFORMATION", "ICON_WARNING"):
            setattr(wx, n, len(n))
        wx.CallAfter = wx.CallLater = lambda *a, **k: None
        sys.modules["wx"] = wx
    if "logHandler" not in sys.modules:
        lh = types.ModuleType("logHandler")
        lh.log = types.SimpleNamespace()
        sys.modules["logHandler"] = lh


class _RecordingLog(object):
    def __init__(self):
        self.calls = []

    def __getattr__(self, level):
        def record(message, *a, **k):
            self.calls.append((level, message))
        return record


@pytest.fixture(scope="module")
def plugin():
    _stub_nvda()
    sys.path.insert(0, os.path.join(ADDON, "synthDrivers", "_outspoken"))
    sys.path.insert(0, os.path.join(ADDON, "globalPlugins"))
    import outspokenRom
    return outspokenRom


def test_a_ready_engine_logs_one_short_line_at_info(plugin, monkeypatch):
    rec = _RecordingLog()
    monkeypatch.setattr(plugin, "log", rec)
    monkeypatch.setattr(plugin.rom, "explain", lambda: (True, [
        "searched:", "  C:\somewhere exists", "  DRVR_1030.bin found",
        "runnable engines: MacinTalk 1, MacinTalk Pro"]))
    plugin.GlobalPlugin._check(None)
    infos = [m for level, m in rec.calls if level == "info"]
    assert len(infos) == 1, infos
    assert "\n" not in infos[0], "a multi-line report at INFO is the bug"
    assert "ready" in infos[0]
    # The report is not lost, only demoted.
    assert any(level == "debug" and "\n" in m for level, m in rec.calls)


def test_the_full_report_is_only_ever_at_info_when_not_ready(plugin):
    """Source-level, because the not-ready path goes on to draw dialogs.

    Every `log.info(` in the plugin that carries a joined multi-line report
    must be the NOT-ready one or the on-demand Tools-menu one.
    """
    with open(plugin.__file__, encoding="utf-8") as f:
        src = f.read()
    at = 0
    offenders = []
    while True:
        at = src.find("log.info(", at)
        if at < 0:
            break
        call = src[at:src.find(")", at) + 1]
        if "\n  %s" in call and "NOT ready" not in call \
                and "Tools menu" not in call:
            offenders.append(call)
        at += 1
    assert not offenders, offenders


def test_the_missing_engine_dialog_is_scheduled_from_the_timer_thread(
        plugin, monkeypatch, tmp_path):
    """outspoken-speech#8 (panthera-speech#33, the same line).  `_check` runs
    on a `threading.Timer` and called `wx.CallLater` from it.  wx refuses to
    start a timer anywhere but the main thread, the exception was logged as
    "ROM check failed", and the dialog that tells a new user where the engine
    goes had never been shown by any release.  Run as NVDA runs it, on a
    thread, against a wx that refuses what the real one refuses."""
    import threading
    main = threading.current_thread()
    after, later = [], []

    def CallAfter(fn, *a, **k):
        after.append((fn, a, k))

    def CallLater(ms, fn, *a, **k):
        assert threading.current_thread() is main, \
            "wx.CallLater was called off the main thread"
        later.append((ms, fn))
    rec = _RecordingLog()
    monkeypatch.setattr(plugin, "log", rec)
    monkeypatch.setattr(plugin.wx, "CallAfter", CallAfter, raising=False)
    monkeypatch.setattr(plugin.wx, "CallLater", CallLater, raising=False)
    monkeypatch.setattr(plugin.rom, "explain", lambda: (False, ["nothing here"]))
    monkeypatch.setattr(plugin.rom, "config_dir", lambda: str(tmp_path / "outspoken"))
    registered = []
    monkeypatch.setattr(plugin, "_register_missing", registered.append)
    self = plugin.GlobalPlugin.__new__(plugin.GlobalPlugin)
    thread = threading.Thread(target=self._check)
    thread.start()
    thread.join(10)
    for fn, a, k in after:              # the main loop gets round to them
        fn(*a, **k)
    assert not [m for level, m in rec.calls if level == "error"], rec.calls
    assert len(registered) == 1
    assert later == [(plugin._RENDEZVOUS_MS, self._askCombined)]
