# -*- coding: utf-8 -*-
"""A setting saved while another program has the settings file open.

Every save is read, change, write, and a read that failed was taken for an
empty file: the save then wrote back the one setting it was changing and
nothing else, and every other setting was gone.  It did not need unlucky
timing.  The plain read refuses a file some other program has open for
writing, however freely that program shares it -- an editor, a sync or backup
tool -- and the replace that follows does not mind such a program at all.
Panthera's settings tool had the same reader and the same loss
(panthera-speech#58); this is the same fix.

The real functions run here, taken out of settings_common.ps1 by its syntax
tree, against a file in a temporary folder.
"""
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows file sharing")
ROOT = Path(__file__).resolve().parents[1]

PROBE = r"""
param([string]$File, [string]$Share)
$ErrorActionPreference = 'Stop'
$source = Get-Content -Raw -Encoding UTF8 '__COMMON__'
$tokens = $null; $errors = $null
$ast = [Management.Automation.Language.Parser]::ParseInput($source,[ref]$tokens,[ref]$errors)
if ($errors.Count) { throw $errors[0] }
foreach ($fn in $ast.FindAll({ $args[0] -is [Management.Automation.Language.FunctionDefinitionAst] },$false)) {
    if ($fn.Name -in 'Read-SettingsLines','Read-SettingsFile','Write-SettingsFile','Set-TableValue','Set-SettingsFileValue') {
        . ([scriptblock]::Create($fn.Extent.Text))
    }
}
Set-Content -LiteralPath $File -Encoding UTF8 -Value @('Engine = "mtk3"','Inflection = 70','Numbers = 1')
$other = [IO.File]::Open($File,[IO.FileMode]::Open,[IO.FileAccess]::ReadWrite,([IO.FileShare]$Share))
try { $saved = Set-SettingsFileValue $File Inflection 20 } finally { $other.Dispose() }
'saved=' + [bool]$saved
Get-Content -LiteralPath $File | Where-Object { $_ -notmatch '^#' }
"""


def _run(tmp_path, share):
    probe = tmp_path / "probe.ps1"
    probe.write_text(PROBE.replace("__COMMON__", str(ROOT / "sapi" / "settings_common.ps1")), encoding="utf-8-sig")
    target = tmp_path / "settings.toml"
    done = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(probe),
                           "-File", str(target), "-Share", share], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    return [line.strip() for line in done.stdout.splitlines() if line.strip()]


def test_a_save_while_another_program_has_the_file_open_keeps_every_other_setting(tmp_path):
    out = _run(tmp_path, "ReadWrite,Delete")
    assert out[0] == "saved=True"
    assert sorted(out[1:]) == ['Engine = "mtk3"', "Inflection = 20", "Numbers = 1"]


def test_a_file_that_cannot_be_read_at_all_is_left_as_it_was(tmp_path):
    out = _run(tmp_path, "None")
    assert out[0] == "saved=False"
    assert sorted(out[1:]) == ['Engine = "mtk3"', "Inflection = 70", "Numbers = 1"]
