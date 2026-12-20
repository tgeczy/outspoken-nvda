# -*- coding: utf-8 -*-
"""What the SAPI installer puts down, and on which kind of Windows.

Two faults of the same kind, both a file list that disagreed with the code
that uses it.

outspoken-speech#14: the installer allows 32-bit Windows -- it installs the
32-bit host for it -- and then installed a 64-bit settings launcher and a
64-bit Python for everybody.  On 32-bit Windows the Start-menu entry and the
"Open settings" tick at the end of Setup failed with "not a valid Win32
application", and the extractor could not start.  The same on ARM64
Windows 10, which Setup also installs in 32-bit mode.

It is not fixed by one 32-bit launcher for everybody: a 32-bit launcher on
64-bit Windows starts the 32-bit PowerShell, whose System32 and HKLM\\SOFTWARE
are the 32-bit ones, and registration from there never reaches the 64-bit
half.  So there are two of each, and Setup installs the matching pair --
Panthera's answer to the same fault (panthera-speech#37).

outspoken-speech#7: `build.ps1` staged `extract_rom.py` and the settings
window looked for it, but the installer had no line for it, so "Extract from
image" told every installed user the extractor was not part of the
installation.

The table of what each staged binary must be lives in build.ps1, which
reads the PE header of every one on every build and fails on a wrong one.
These tests hold the installer to that table, and read the headers of a
real stage when OUTSPOKEN_SAPI_STAGE names one.
"""
import os
import re
import struct
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SAPI = ROOT / "sapi"

I386, AMD64 = 0x14C, 0x8664


def _lines():
    text = (SAPI / "installer.iss").read_text(encoding="utf-8-sig")
    section = text.split("[Files]", 1)[1].split("\n[", 1)[0]
    return [line for line in section.splitlines() if line.startswith("Source:")]


def test_a_file_that_differs_by_width_is_replaced_whatever_its_version():
    """An upgrade on 32-bit Windows.  2.0.3 put the 64-bit Python in
    {app}\\python there, and Setup does not replace a file with one of the
    same version number unless told to: the 64-bit and 32-bit builds of
    Python 3.8.10 carry the same one, so python.exe and python38.dll stayed
    64-bit beside a 32-bit vcruntime, and the extractor still could not
    start.  (Found by review, with a probe installer over the real
    python.org zips.)  Every entry that depends on the install mode says
    `ignoreversion`."""
    conditional = [line for line in _lines() if "Check:" in line]
    assert len(conditional) >= 6
    for line in conditional:
        flags = re.search(r"Flags:\s*([^;]+)", line)
        assert flags and "ignoreversion" in flags.group(1).split(), line


def _files():
    """installer.iss's [Files], as (source relative to the stage, DestDir,
    check) -- check is "64", "32" or "" for everybody."""
    text = (SAPI / "installer.iss").read_text(encoding="utf-8-sig")
    section = text.split("[Files]", 1)[1].split("\n[", 1)[0]
    out = []
    for line in section.splitlines():
        if not line.startswith("Source:"):
            continue
        source = re.search(r'Source:\s*"\{#StageDir\}\\([^"]+)"', line).group(1)
        dest = re.search(r'DestDir:\s*"([^"]+)"', line).group(1)
        check = re.search(r"Check:\s*([^;]+)", line)
        check = check.group(1).strip() if check else ""
        assert check in ("", "Is64BitInstallMode", "not Is64BitInstallMode"), line
        out.append((source, dest, {"": "", "Is64BitInstallMode": "64",
                                   "not Is64BitInstallMode": "32"}[check]))
    assert len(out) >= 10, "the [Files] section was not read"
    return out


def _expected():
    """build.ps1's table: staged binary -> the machine its PE header names."""
    text = (SAPI / "build.ps1").read_text(encoding="utf-8-sig")
    table = text.split("$expect = @{", 1)[1].split("}", 1)[0]
    found = {name: int(machine, 16)
             for name, machine in re.findall(r'"([^"]+)"\s*=\s*(0x[0-9a-fA-F]+)', table)}
    assert found, "build.ps1 has no table of expected machines"
    return found


def _installed(mode):
    """-> {path under {app}: source} as Setup lays it down in `mode`."""
    out = {}
    for source, dest, check in _files():
        if check and check != mode:
            continue
        folder = dest.replace("{app}", "").strip("\\")
        leaf = source.rsplit("\\", 1)[-1]
        out[(folder + "\\" + leaf).strip("\\").lower()] = source
    return out


def _machine_of(source, expected):
    """The machine of a [Files] source: a binary by name, or a Python folder
    by its python.exe."""
    if source.endswith("\\*"):
        return expected.get(source[:-2] + "\\python.exe")
    return expected.get(source)


def test_every_installed_program_has_an_expected_machine():
    """Nothing installed escapes build.ps1's PE check."""
    expected = _expected()
    for source, _dest, _check in _files():
        if source.lower().endswith((".exe", ".dll")):
            assert source in expected, "%s is installed but build.ps1 does not check it" % source
        if source.lower().startswith("python"):
            assert _machine_of(source, expected), source


def test_32_bit_windows_is_given_nothing_it_cannot_run():
    """#14.  Whatever is installed in 32-bit mode -- for everybody, or for
    32-bit mode alone -- is a 32-bit program."""
    expected = _expected()
    wrong = []
    for source, _dest, check in _files():
        machine = _machine_of(source, expected)
        if machine is None:
            continue                            # a script, not a program
        if check in ("", "32") and machine != I386:
            wrong.append("%s (0x%x) is installed on 32-bit Windows" % (source, machine))
        if check == "64" and machine != AMD64:
            wrong.append("%s (0x%x) is installed only on 64-bit Windows" % (source, machine))
    assert not wrong, wrong


@pytest.mark.parametrize("mode", ["32", "64"])
def test_setup_installs_everything_it_then_starts(mode):
    """The Start-menu entry and the "Open settings" tick both name a program
    under {app}; so do the scripts, for what they expect beside them."""
    installed = _installed(mode)
    text = (SAPI / "installer.iss").read_text(encoding="utf-8-sig")
    started = set(m.lower() for m in re.findall(r'Filename:\s*"\{app\}\\([^"]+)"', text))
    started |= set(m.lower() for m in re.findall(r'""\{app\}\\([^"]+)""', text))
    assert "outspoken_settings.exe" in started and "register.ps1" in started
    for name in sorted(started):
        assert name in installed, "%s is started but not installed in %s-bit mode" % (name, mode)


@pytest.mark.parametrize("mode", ["32", "64"])
def test_the_scripts_find_what_they_expect_beside_them(mode):
    """#7: every file settings.ps1 and register.ps1 look for under their own
    folder is installed.  The 64-bit host and DLL are looked for and done
    without on 32-bit Windows, by design; nothing else is optional."""
    installed = _installed(mode)
    optional = {"osp_host.exe", "x64\\outspoken_sapi.dll"} if mode == "32" else set()
    for script in ("settings.ps1", "register.ps1", "settings_common.ps1"):
        source = (SAPI / script).read_text(encoding="utf-8-sig")
        for name in re.findall(r"Join-Path \$stage '([^']+)'", source):
            if name.lower() in optional:
                continue
            wanted = name.lower()
            folder = wanted.rsplit("\\", 1)[0] + "\\*"      # a folder installed whole
            assert wanted in installed or folder in installed, \
                "%s expects %s, which is not installed in %s-bit mode" % (script, name, mode)


def test_the_extractor_is_installed_with_the_python_that_runs_it():
    for mode in ("32", "64"):
        installed = _installed(mode)
        assert "extract_rom.py" in installed
        assert installed["python\\*"].startswith("python"), installed["python\\*"]
    assert _installed("32")["python\\*"] != _installed("64")["python\\*"]


def _pe_machine(path):
    data = path.read_bytes()[:4096]
    offset = struct.unpack_from("<i", data, 0x3C)[0]
    assert data[offset:offset + 4] == b"PE\0\0", path
    return struct.unpack_from("<H", data, offset + 4)[0]


def test_a_real_stage_matches_the_table():
    """The headers themselves, of a stage build.ps1 has just made."""
    stage = os.environ.get("OUTSPOKEN_SAPI_STAGE")
    if not stage:
        pytest.skip("OUTSPOKEN_SAPI_STAGE does not name a staged build")
    for name, machine in _expected().items():
        assert _pe_machine(Path(stage) / name) == machine, name
    for source, _dest, _check in _files():
        if not source.endswith("\\*"):
            assert (Path(stage) / source).is_file(), "%s is not in the stage" % source
