"""The settings screen rebuilt while it checks a zip to import, on the attached
phone (outspoken-speech#18, and the adb route running once).

An import shows "Checking zip" while a worker reads what the zip holds.  A
configuration change in that time -- the screen turned, a keyboard, dark mode,
font size -- rebuilds the screen.  The worker then dismissed the destroyed
screen's dialog, whose window was gone (IllegalArgumentException: the app's
process down, and the TTS service with it), and threw the plan away, so the
import a person had asked for never came.  And the rebuilt screen read its
intent's import again.

The case: a zip with no engine data in it, so nothing is ever imported, whose
directory is large enough that reading it takes a second or more -- from a
file the check reads only the directory, so an ordinary zip is checked in
milliseconds, before any rebuild.  It is pushed to the app's own external
files folder, the check is started through the adb route (`am start ... --es
import <path>`), and dark mode is switched 0.1 s in.  Then the app's process
must be the one it was, the log must show no crash, and the rebuilt screen
must report the check's outcome exactly once.  Dark mode is put back as it
was.

    python test_import_recreate.py [--tries 3] [--entries 600000] [--confirm]

`--confirm` adds the second half: a plan waiting for its answer survives a
rebuild too.  A tiny zip that *could* be imported -- one voice folder named
ZzOutspokenProbe holding one byte -- is started the same way; a release build
asks "Import engine data?" and waits.  Dark mode is switched while it waits,
and the rebuilt screen must ask again, with the outcome still found only
once.  Nobody answers: the app is stopped, so nothing is imported -- and the
zip is made so that an OK pressed by accident imports nothing either (see
probe_zip).  It runs only against a release build
that has just passed the first half -- a debug build imports from adb without
asking, and so does any build from before the fix.

ANDROID_SERIAL picks the device.  The screen must be unlocked.  Works with a
debug or a release build; against a build from before the fix it fails (that
build never logs the outcome at all, and may crash).  Adapted from
panthera-speech's test for the same class, which came from ssi263-speech's.
"""
import argparse
import os
import struct
import subprocess
import sys
import tempfile
import time
import zlib

PKG = "com.outspoken.tts"
ACT = PKG + "/.SettingsActivity"
ADB = os.environ.get("ADB") or "adb"
DEVICE_DIR = "/sdcard/Android/data/%s/files" % PKG


def adb(*args, check=True):
    env = dict(os.environ, MSYS_NO_PATHCONV="1")
    r = subprocess.run([ADB] + list(args), capture_output=True, text=True, errors="replace", env=env)
    if check and r.returncode:
        raise RuntimeError("adb %s: %s" % (" ".join(args), r.stderr.strip()))
    return r.stdout


def pid():
    return adb("shell", "pidof", PKG, check=False).strip()


def slow_zip(path, entries):
    """A zip of `entries` empty files under photos/, and nothing else: no
    engine data, so the check refuses it and nothing is imported.  Written by
    hand rather than with zipfile, which takes minutes over this many
    entries; the directory needs the zip64 end record past 65535 of them."""
    crc = zlib.crc32(b"")
    local, central = bytearray(), bytearray()
    for n in range(entries):
        name = b"photos/%07d.jpg" % n
        offset = len(local)
        local += struct.pack("<IHHHHHIIIHH", 0x04034b50, 20, 0, 0, 0, 0x21, crc, 0, 0, len(name), 0) + name
        central += struct.pack("<IHHHHHHIIIHHHHHII", 0x02014b50, 20, 20, 0, 0, 0, 0x21, crc, 0, 0,
                               len(name), 0, 0, 0, 0, 0, offset) + name
    cd_offset, cd_size = len(local), len(central)
    zip64 = struct.pack("<IQHHIIQQQQ", 0x06064b50, 44, 45, 45, 0, 0, entries, entries, cd_size, cd_offset)
    locator = struct.pack("<IIQI", 0x07064b50, 0, cd_offset + cd_size, 1)
    eocd = struct.pack("<IHHHHIIH", 0x06054b50, 0, 0, 0xffff, 0xffff, cd_size, cd_offset, 0)
    with open(path, "wb") as f:
        f.write(local); f.write(central); f.write(zip64); f.write(locator); f.write(eocd)


def probe_zip(path):
    """A zip the check accepts and the import cannot use, so that even an OK
    pressed by accident changes nothing.  Its directory names one voice
    folder, which is what the check reads from a file; the entry's own
    header, which is what the import reads front to back, names it
    somewhere else -- so the import finds nothing for its plan and fails as
    incomplete, with nothing replaced."""
    listed = b"outspoken/voices/ZzOutspokenProbe/probe.bin"
    stored = b"zutspoken/voices/ZzOutspokenProbe/probe.bin"
    data = b"\0"
    crc = zlib.crc32(data)
    local = struct.pack("<IHHHHHIIIHH", 0x04034b50, 20, 0, 0, 0, 0x21, crc, len(data), len(data),
                        len(stored), 0) + stored + data
    central = struct.pack("<IHHHHHHIIIHHHHHII", 0x02014b50, 20, 20, 0, 0, 0, 0x21, crc, len(data),
                          len(data), len(listed), 0, 0, 0, 0, 0, 0) + listed
    eocd = struct.pack("<IHHHHIIH", 0x06054b50, 0, 0, 1, 1, len(central), len(local), 0)
    with open(path, "wb") as f:
        f.write(local); f.write(central); f.write(eocd)


def debuggable():
    flags = [ln for ln in adb("shell", "dumpsys", "package", PKG).splitlines() if "pkgFlags" in ln or " flags=" in ln]
    return any("DEBUGGABLE" in ln for ln in flags)


def windows():
    """How many windows the settings screen has: one, or two with a dialog up.
    Read from the window manager, so it says the same of any build."""
    out = adb("shell", "dumpsys", "window", "windows", check=False)
    return sum(1 for ln in out.splitlines() if "Window{" in ln and ACT.replace("/.", "/" + PKG + ".") in ln and "mSurface" not in ln)


def confirm_survives(tmp, night):
    """-> True when the question was asked again after the rebuild, with the
    outcome found once.  The app is stopped before anybody can answer."""
    local = os.path.join(tmp, "probe.zip")
    probe_zip(local)
    remote = DEVICE_DIR + "/probe.zip"
    adb("push", local, remote)
    try:
        adb("shell", "am", "force-stop", PKG)
        adb("logcat", "-c")
        adb("shell", "am", "start", "-W", "-n", ACT, "--es", "import", remote)
        before = pid()
        time.sleep(2.0)
        first = adb("logcat", "-d", "-v", "brief")
        up = windows()
        print("     before the rebuild the screen has %d window(s)" % up)
        asked_first = sum(1 for ln in first.splitlines() if "OutspokenImport" in ln and "asking about" in ln)
        if asked_first != 1:
            print("FAIL the question was asked %d time(s) before the rebuild; stopping the app" % asked_first)
            return False
        adb("shell", "cmd", "uimode", "night", "no" if night == "yes" else "yes")
        time.sleep(4.0)
        after = pid()
        log = adb("logcat", "-d", "-v", "brief")
        crashed = "not attached to window manager" in log or "FATAL EXCEPTION" in log
        asked = sum(1 for ln in log.splitlines() if "OutspokenImport" in ln and "asking about" in ln)
        still = windows()
        print("     after the rebuild the screen has %d window(s)" % still)
        told = sum(1 for ln in log.splitlines() if "OutspokenImport" in ln and "plan for" in ln)
        # Two windows is the screen and a dialog on it: the question is
        # there to be answered, before the rebuild and after it.
        ok = (bool(before) and after == before and not crashed and asked == 2 and told == 1
              and up == 2 and still == 2)
        print("%-4s the question: process %s -> %s, %s, asked %d time(s), the outcome found %d time(s)" % (
            "ok" if ok else "FAIL", before or "-", after or "(gone)",
            "a crash in the log" if crashed else "no crash in the log", asked, told))
        return ok
    finally:
        adb("shell", "am", "force-stop", PKG, check=False)      # nobody answers: nothing is imported
        adb("shell", "cmd", "uimode", "night", night, check=False)
        adb("shell", "rm", "-f", remote, check=False)
        os.remove(local)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tries", type=int, default=3)
    ap.add_argument("--entries", type=int, default=600000)
    ap.add_argument("--wait", type=float, default=12.0)
    ap.add_argument("--confirm", action="store_true")
    a = ap.parse_args()
    tmp = tempfile.mkdtemp(prefix="outspoken_recreate_")
    local = os.path.join(tmp, "no-engine.zip")
    slow_zip(local, a.entries)
    adb("shell", "mkdir", "-p", DEVICE_DIR)
    remote = DEVICE_DIR + "/no-engine.zip"
    adb("push", local, remote)
    night = adb("shell", "cmd", "uimode", "night").strip().split(":")[-1].strip()      # "no" or "yes"
    bad = 0
    try:
        for k in range(a.tries):
            adb("shell", "am", "force-stop", PKG)
            adb("logcat", "-c")
            adb("shell", "am", "start", "-W", "-n", ACT, "--es", "import", remote)
            before = pid()
            time.sleep(0.1)
            adb("shell", "cmd", "uimode", "night", "no" if night == "yes" else "yes")    # the screen rebuilt
            time.sleep(a.wait)
            after = pid()
            log = adb("logcat", "-d", "-v", "brief")
            crashed = "not attached to window manager" in log or "FATAL EXCEPTION" in log
            told = sum(1 for ln in log.splitlines() if "OutspokenImport" in ln and "plan for" in ln)
            ok = bool(before) and after == before and not crashed and told == 1
            print("%-4s try %d: process %s -> %s, %s, the outcome reported %d time(s)" % (
                "ok" if ok else "FAIL", k + 1, before or "-", after or "(gone)",
                "a crash in the log" if crashed else "no crash in the log", told))
            bad += not ok
            if not ok:
                for ln in log.splitlines():
                    if "AndroidRuntime" in ln or "OutspokenImport" in ln:
                        print("     " + ln[:190])
            adb("shell", "cmd", "uimode", "night", night)
            time.sleep(1.0)
        if a.confirm:
            if bad:
                print("skip the question: the first half failed, so this build may import without asking")
            elif debuggable():
                print("skip the question: a debug build imports from adb without asking")
            else:
                bad += not confirm_survives(tmp, night)
    finally:
        adb("shell", "cmd", "uimode", "night", night, check=False)
        adb("shell", "am", "force-stop", PKG, check=False)
        adb("shell", "rm", "-f", remote, check=False)
        os.remove(local)
        os.rmdir(tmp)
    print("import recreate: %s" % ("%d FAILED" % bad if bad else "all ok"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
