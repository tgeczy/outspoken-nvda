# -*- coding: utf-8 -*-
"""A data folder at a drive root, or one whose path ends in a backslash.

outspoken-speech#13 (panthera-speech#35, the same class).  Paths were pasted
into command lines as `"{0}"`, and on a Windows command line a backslash in
front of a quote escapes the quote: `"E:\\"` -- the drive root a folder
picker returns -- swallowed its own closing quote and everything after it.

- The elevated registration received `DataRoot = E:" -MirrorSettings ...`
  and no settings, found no voices there, removed every token, registered
  none, and the window said the voices were registered.
- The SAPI engine started its host with `--serve "E:\\" --inflection 30
  --numbers digits`, which the host read as one garbled folder and no
  settings at all.
- PowerShell's own `&` does the same to a path with a space and a trailing
  backslash, which is how the host was asked for its voice list.

Each test hands the real code a set of awkward folders and reads back what
actually arrived at the other end of the command line.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows command lines")
ROOT = Path(__file__).resolve().parents[1]
SAPI = ROOT / "sapi"

#: The folders that matter: a drive root, a path with spaces and a trailing
#: backslash, two trailing backslashes, a plain one, and one with spaces.
ROOTS = ["E:\\", "C:\\Data Folder\\", "C:\\Data Folder\\\\", "C:\\plain", "C:\\Data Folder"]

#: Dot-source the named functions out of a script by its syntax tree.
TAKE = r"""
function Import-Functions([string]$path, [string[]]$names) {
    $tokens = $null; $errors = $null
    $ast = [Management.Automation.Language.Parser]::ParseInput([IO.File]::ReadAllText($path),[ref]$tokens,[ref]$errors)
    if ($errors.Count) { throw $errors[0] }
    $found = @()
    foreach ($fn in $ast.FindAll({ $args[0] -is [Management.Automation.Language.FunctionDefinitionAst] },$false)) {
        if ($names -contains $fn.Name) { $found += $fn.Name; $fn.Extent.Text }
    }
    foreach ($name in $names) { if ($found -notcontains $name) { throw "no function $name in $path" } }
}
"""


def _powershell(tmp_path, body, *args):
    probe = tmp_path / "probe.ps1"
    # `param` has to be the script's first statement, so the helper goes
    # after the body's first line.
    params, rest = body.strip().split("\n", 1)
    assert params.startswith("param(")
    probe.write_text(params + "\n" + TAKE + rest, encoding="utf-8-sig")
    done = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                           "-File", str(probe)] + list(args),
                          capture_output=True, text=True, timeout=180)
    assert done.returncode == 0, done.stdout + done.stderr
    return [line for line in done.stdout.splitlines() if line.strip()]


# -- the elevated trip ------------------------------------------------------

STUB = r"""
param([switch]$Register,[switch]$Unregister,[string]$DataRoot,[switch]$Move,
      [string]$MoveFrom,[string]$MoveTo,[string]$MirrorSettings,[string]$Out)
$lines = @("Register=$([bool]$Register)", "Move=$([bool]$Move)", "DataRoot=[$DataRoot]",
           "MoveFrom=[$MoveFrom]", "MoveTo=[$MoveTo]", "MirrorSettings=[$MirrorSettings]",
           "Extra=[$($args -join '|')]")
[IO.File]::WriteAllLines($Out, $lines)
"""

ELEVATED = r"""
param([string]$Settings, [string]$Stub, [string]$Out, [string]$Kind, [string]$Root, [string]$Mirror)
$ErrorActionPreference = 'Stop'
foreach ($text in (Import-Functions $Settings @('ConvertTo-Argument','Format-ElevatedArguments',
                                                'Format-RegistrationArguments','Format-MoveArguments'))) {
    . ([scriptblock]::Create($text))
}
if ($Kind -eq 'move') { $rest = Format-MoveArguments $Root 'C:\ProgramData\macintalk\outspoken' $Mirror }
else { $rest = Format-RegistrationArguments 'Register' $Root $Mirror }
# What Invoke-Elevated does with it, without the elevation; the stub's own
# -Out rides at the end, quoted the same way.
$line = (Format-ElevatedArguments $Stub $rest) + ' -Out ' + (ConvertTo-Argument $Out)
$process = Start-Process powershell.exe -Wait -PassThru -WindowStyle Hidden -ArgumentList $line
if ($process.ExitCode) { throw "the stub exited $($process.ExitCode)" }
Get-Content -LiteralPath $Out
"""


def _elevated(tmp_path, kind, root, mirror):
    # A script folder with a space in it, like "C:\Program Files\outSPOKEN SAPI".
    folder = tmp_path / "outSPOKEN SAPI"
    folder.mkdir(exist_ok=True)
    stub = folder / "stub.ps1"
    stub.write_text(STUB, encoding="utf-8-sig")
    out = folder / "seen.txt"
    lines = _powershell(tmp_path, ELEVATED, "-Settings", str(SAPI / "settings.ps1"),
                        "-Stub", str(stub), "-Out", str(out), "-Kind", kind,
                        "-Root", root, "-Mirror", mirror)
    return dict(line.split("=", 1) for line in lines)


@pytest.mark.parametrize("root", ROOTS)
@pytest.mark.parametrize("mirror", ["Inflection=30;NumberStyle=digits", ""])
def test_registration_receives_the_folder_and_the_settings(tmp_path, root, mirror):
    seen = _elevated(tmp_path, "register", root, mirror)
    assert seen["DataRoot"] == "[%s]" % root
    assert seen["MirrorSettings"] == "[%s]" % mirror
    assert seen["Register"] == "True"
    assert seen["Extra"] == "[]"


@pytest.mark.parametrize("root", ROOTS)
def test_the_move_receives_both_folders_and_the_settings(tmp_path, root):
    seen = _elevated(tmp_path, "move", root, "Inflection=30")
    assert seen["MoveFrom"] == "[%s]" % root
    assert seen["MoveTo"] == "[C:\\ProgramData\\macintalk\\outspoken]"
    assert seen["MirrorSettings"] == "[Inflection=30]"
    assert seen["Move"] == "True"
    assert seen["Extra"] == "[]"


def test_no_path_is_pasted_between_quotes_any_more():
    """The template that did it: `"{0}"` with a path formatted in."""
    import re
    for name in ("settings.ps1", "register.ps1", "settings_common.ps1"):
        source = (SAPI / name).read_text(encoding="utf-8-sig")
        code = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith("#"))
        hits = re.findall(r"""['"][^'"\n]*"\{\d\}"[^\n]*-f\b[^\n]*""", code)
        assert not hits, "%s still quotes a value by hand: %r" % (name, hits)


# -- register.ps1 refuses a folder that is not one --------------------------

def test_registering_from_a_folder_that_is_not_there_changes_nothing(tmp_path):
    """What the garbled argument used to do: every token removed, none
    registered, exit 0.  The real script, which leaves at the guard -- before
    regsvr32, before the registry -- so this is safe to run anywhere."""
    done = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
         str(SAPI / "register.ps1"), "-Register", "-DataRoot", 'E:" -MirrorSettings Inflection=30 '],
        capture_output=True, text=True, timeout=120)
    assert done.returncode == 3, done.stdout + done.stderr
    done = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
         str(SAPI / "register.ps1"), "-Register", "-DataRoot", str(tmp_path / "no such folder")],
        capture_output=True, text=True, timeout=120)
    assert done.returncode == 3, done.stdout + done.stderr


GUARD = r"""
param([string]$Register, [string]$Folder, [string]$File)
$ErrorActionPreference = 'Stop'
foreach ($text in (Import-Functions $Register @('Test-DataRootArgument'))) { . ([scriptblock]::Create($text)) }
'folder=' + (Test-DataRootArgument $Folder)
'trailing=' + (Test-DataRootArgument ($Folder + '\'))
'root=' + (Test-DataRootArgument ($env:SystemDrive + '\'))
'unset=' + (Test-DataRootArgument '')
'file=' + (Test-DataRootArgument $File)
'missing=' + (Test-DataRootArgument (Join-Path $Folder 'nothing here'))
"""


def test_the_guard_passes_a_real_folder_and_no_folder_at_all(tmp_path):
    """An installer run names no folder -- the script resolves one, which
    need not exist yet -- and that must still go ahead."""
    folder = tmp_path / "Data Folder"
    folder.mkdir()
    a_file = tmp_path / "a file.txt"
    a_file.write_text("x")
    out = _powershell(tmp_path, GUARD, "-Register", str(SAPI / "register.ps1"),
                      "-Folder", str(folder), "-File", str(a_file))
    assert out == ["folder=True", "trailing=True", "root=True", "unset=True",
                   "file=False", "missing=False"]


# -- asking the host for its voices -----------------------------------------

NATIVE = r"""
param([string]$Common, [string]$Python, [string]$Root)
$ErrorActionPreference = 'Stop'
foreach ($text in (Import-Functions $Common @('Get-NativeFolderArgument'))) { . ([scriptblock]::Create($text)) }
& $Python -c "import sys; print('|'.join(sys.argv[1:]))" --list (Get-NativeFolderArgument $Root) after
"""


@pytest.mark.parametrize("root,want", [
    ("E:\\", "E:\\"),
    ("C:\\Data Folder\\", "C:\\Data Folder"),
    ("C:\\Data Folder\\\\", "C:\\Data Folder"),
    ("C:\\Data Folder", "C:\\Data Folder"),
    ("C:\\plain", "C:\\plain"),
    ("\\\\server\\my share\\", "\\\\server\\my share"),
])
def test_the_host_is_handed_the_folder_whole(tmp_path, root, want):
    """`& host --list $root`: PowerShell quotes an argument with a space and
    leaves a backslash in front of the closing quote, so the folder arrived
    joined to whatever followed it."""
    out = _powershell(tmp_path, NATIVE, "-Common", str(SAPI / "settings_common.ps1"),
                      "-Python", sys.executable, "-Root", root)
    assert out == ["--list|%s|after" % want]


def test_every_voice_listing_goes_through_it():
    for name in ("settings.ps1", "register.ps1"):
        source = (SAPI / name).read_text(encoding="utf-8-sig")
        calls = [line.strip() for line in source.splitlines()
                 if "--list" in line and not line.lstrip().startswith("#")]
        assert calls, name
        for call in calls:
            assert "Get-NativeFolderArgument" in call, "%s: %s" % (name, call)


# -- the SAPI engine's own command line -------------------------------------

def _msvc():
    """cl.exe and its include and library folders, as sapi/build.ps1 finds
    them.  -> (cl, [include], [lib]) or None"""
    tools = Path(r"C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Tools\MSVC")
    kits = Path(r"C:\Program Files (x86)\Windows Kits\10")
    if not tools.is_dir() or not (kits / "Include").is_dir():
        return None
    msvc = sorted(p for p in tools.iterdir() if p.is_dir())[-1]
    sdk = sorted(p for p in (kits / "Include").iterdir() if p.is_dir())[-1]
    cl = msvc / "bin" / "Hostx64" / "x64" / "cl.exe"
    if not cl.is_file():
        return None
    include = [msvc / "include", sdk / "um", sdk / "shared", sdk / "ucrt"]
    lib = [msvc / "lib" / "x64", kits / "Lib" / sdk.name / "um" / "x64",
           kits / "Lib" / sdk.name / "ucrt" / "x64"]
    return cl, include, lib


def test_the_engine_starts_its_host_with_every_argument_intact(tmp_path):
    """sapi/cmdline_test.cpp: the command line the DLL builds, parsed back
    by Windows and by a real child process's C runtime -- which is what the
    host is.  build.ps1 runs the same program on every build."""
    found = _msvc()
    if found is None:
        pytest.skip("MSVC Build Tools not installed")
    cl, include, lib = found
    exe = tmp_path / "cmdline_test.exe"
    command = [str(cl), "/nologo", "/EHsc", "/O2", "/MT", "/DUNICODE", "/D_UNICODE",
               "/I" + str(SAPI)] + ["/I" + str(p) for p in include] + [
               str(SAPI / "cmdline_test.cpp"), "/Fe" + str(exe), "/Fo" + str(tmp_path) + os.sep,
               "/link"] + ["/LIBPATH:" + str(p) for p in lib] + ["shell32.lib"]
    built = subprocess.run(command, capture_output=True, text=True, timeout=300)
    assert built.returncode == 0, built.stdout + built.stderr
    # A folder with a space in it, as the installed one has.
    home = tmp_path / "outSPOKEN SAPI"
    home.mkdir()
    shutil.copy(str(exe), str(home / "cmdline_test.exe"))
    done = subprocess.run([str(home / "cmdline_test.exe")], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "0 failed" in done.stdout, done.stdout
