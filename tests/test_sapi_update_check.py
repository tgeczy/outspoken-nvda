# -*- coding: utf-8 -*-
"""Which installer "Check for SAPI updates" offers, from GitHub's own answer.

outspoken-speech#15.  The check called ConvertFrom-Json, a PowerShell 3.0
cmdlet, in a script kept in PowerShell 2.0's dialect for stock Windows 7: it
could never succeed there.  The JSON is now read by .NET's
JavaScriptSerializer, which PowerShell 2.0 can reach, and that changed the
shape of everything read from it -- dictionaries and arrays, not objects with
properties -- so the choice it makes is held here by its outcome.

There is no PowerShell 2.0 on this machine to run it under (see
test_ps2_dialect.py, which bans the 3.0 cmdlets by name).  The real functions
run under whatever PowerShell is here, taken out of settings.ps1 by its
syntax tree.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="PowerShell")
ROOT = Path(__file__).resolve().parents[1]

PROBE = r"""
param([string]$Json)
$ErrorActionPreference = 'Stop'
$source = [IO.File]::ReadAllText('__SETTINGS__')
$tokens = $null; $errors = $null
$ast = [Management.Automation.Language.Parser]::ParseInput($source,[ref]$tokens,[ref]$errors)
if ($errors.Count) { throw $errors[0] }
$wanted = @('Get-JsonValue','ConvertFrom-ReleaseJson','Find-NewestInstaller','Compare-Versions')
foreach ($fn in $ast.FindAll({ $args[0] -is [Management.Automation.Language.FunctionDefinitionAst] },$false)) {
    if ($wanted -contains $fn.Name) { . ([scriptblock]::Create($fn.Extent.Text)) }
}
$found = Find-NewestInstaller ([IO.File]::ReadAllText($Json))
if ($found) { 'version=' + $found[0]; 'url=' + $found[1] } else { 'none' }
"""


def _asset(name):
    return {"name": name, "size": 1,
            "browser_download_url": "https://example.invalid/dl/" + name}


def _release(tag, assets, draft=False, prerelease=False, body=""):
    return {"tag_name": tag, "draft": draft, "prerelease": prerelease,
            "body": body, "assets": [_asset(a) for a in assets]}


def _find(tmp_path, releases, raw=None):
    probe = tmp_path / "probe.ps1"
    probe.write_text(PROBE.replace("__SETTINGS__", str(ROOT / "sapi" / "settings.ps1")),
                     encoding="utf-8-sig")
    answer = tmp_path / "releases.json"
    answer.write_text(json.dumps(releases) if raw is None else raw, encoding="utf-8")
    done = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                           "-File", str(probe), "-Json", str(answer)],
                          capture_output=True, text=True, timeout=120)
    return done.returncode, [line.strip() for line in done.stdout.splitlines() if line.strip()], done.stderr


def test_the_newest_installer_wins_wherever_it_hangs(tmp_path):
    """An Android-only release is GitHub's newest and has no installer; the
    installer two releases back is the update, not the first one listed."""
    code, out, err = _find(tmp_path, [
        _release("android-2.0.4", ["outspoken-android-2.0.4.apk"]),
        _release("v2.0.1", ["outspoken-2.0.1.nvda-addon", "outspoken-sapi-2.0.1-setup.exe"]),
        _release("v2.0.3", ["outspoken-2.0.3.nvda-addon", "outspoken-sapi-2.0.3-setup.exe",
                            "outspoken-linux-2.0.3.tar.gz"]),
        _release("v2.0.2", ["outspoken-sapi-2.0.2-setup.exe"]),
    ])
    assert code == 0, err
    assert out == ["version=2.0.3",
                   "url=https://example.invalid/dl/outspoken-sapi-2.0.3-setup.exe"]


def test_versions_compare_as_numbers(tmp_path):
    code, out, err = _find(tmp_path, [
        _release("v2.0.9", ["outspoken-sapi-2.0.9-setup.exe"]),
        _release("v2.0.10", ["outspoken-sapi-2.0.10-setup.exe"]),
    ])
    assert code == 0, err
    assert out[0] == "version=2.0.10"


def test_a_draft_or_a_prerelease_is_never_offered(tmp_path):
    """A draft under test must never advertise itself to everybody."""
    code, out, err = _find(tmp_path, [
        _release("v9.9.9", ["outspoken-sapi-9.9.9-setup.exe"], draft=True),
        _release("v9.9.8", ["outspoken-sapi-9.9.8-setup.exe"], prerelease=True),
        _release("v2.0.3", ["outspoken-sapi-2.0.3-setup.exe"]),
    ])
    assert code == 0, err
    assert out[0] == "version=2.0.3"


def test_release_notes_that_name_an_installer_are_not_an_installer(tmp_path):
    """Why it is parsed and not pattern-matched as text: the notes of a
    release may name a file, and so may another project's asset."""
    code, out, err = _find(tmp_path, [
        _release("v2.0.4", ["outspoken-2.0.4.nvda-addon", "other-sapi-7.0.0-setup.exe"],
                 body='the installer is "name": "outspoken-sapi-8.8.8-setup.exe", get it'),
        _release("v2.0.3", ["outspoken-sapi-2.0.3-r2-setup.exe"]),
    ])
    assert code == 0, err
    assert out == ["version=2.0.3",
                   "url=https://example.invalid/dl/outspoken-sapi-2.0.3-r2-setup.exe"]


def test_one_release_and_no_release_are_both_read(tmp_path):
    """An array of one must not arrive as the one, nor an empty one as
    nothing that can be walked."""
    code, out, err = _find(tmp_path, [_release("v2.0.3", ["outspoken-sapi-2.0.3-setup.exe"])])
    assert code == 0, err
    assert out[0] == "version=2.0.3"
    code, out, err = _find(tmp_path, [])
    assert code == 0, err
    assert out == ["none"]
    code, out, err = _find(tmp_path, [_release("v2.0.4", [])])
    assert code == 0, err
    assert out == ["none"]


def test_an_answer_that_is_not_json_is_an_error_and_not_no_update(tmp_path):
    """The button then says it could not check, with the reason."""
    code, out, err = _find(tmp_path, None, raw="<html>rate limited</html>")
    assert code != 0
    assert "none" not in out


def test_nothing_in_the_check_needs_powershell_3():
    """The names the old check used, and the property syntax that only works
    on ConvertFrom-Json's objects -- a dictionary answers `$release.draft`
    under some versions and not others, so every read goes through
    Get-JsonValue."""
    source = (ROOT / "sapi" / "settings.ps1").read_text(encoding="utf-8-sig")
    start = source.index("function Find-NewestInstaller")
    body = source[start:source.index("\n}", start)]
    assert "ConvertFrom-Json" not in body
    for prop in (".draft", ".prerelease", ".assets", ".name", ".browser_download_url"):
        assert prop not in body, prop
