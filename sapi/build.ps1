param([string]$OutputRoot = "C:\outspoken")
# Stage the outSPOKEN SAPI engine: both DLL bitnesses, the native host that
# serves speech (both widths, from build/ -- run `sh build.sh` first), the
# extractor with the driver package it imports (our own code, MIT -- the
# ROMs are never here), and the embeddable Python that runs the extractor.
# Template: panthera-speech's sapi/build.ps1.
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$msvc = Get-ChildItem "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Tools\MSVC" -Directory | Sort-Object Name | Select-Object -Last 1
$sdk = Get-ChildItem "C:\Program Files (x86)\Windows Kits\10\Include" -Directory | Sort-Object Name | Select-Object -Last 1
if (!$msvc -or !$sdk) { throw "MSVC Build Tools and the Windows SDK are required" }
$stage = Join-Path $OutputRoot "sapi"
New-Item -ItemType Directory -Force $stage,(Join-Path $stage "x86"),(Join-Path $stage "x64") | Out-Null
foreach ($arch in "x86","x64") {
  $cl = Join-Path $msvc.FullName "bin\Hostx64\$arch\cl.exe"
  $out = Join-Path $stage $arch
  # settings.cpp beside the COM adapter: the two settings files and their
  # registry fallback, Panthera's reader carried over.  shell32 for the
  # known-folder lookup.
  & $cl /nologo /EHsc /O2 /MT /LD /DUNICODE /D_UNICODE "/I$PSScriptRoot" "/I$($msvc.FullName)\include" "/I$($sdk.FullName)\um" "/I$($sdk.FullName)\shared" "/I$($sdk.FullName)\ucrt" (Join-Path $PSScriptRoot "outspoken_sapi.cpp") (Join-Path $PSScriptRoot "settings.cpp") "/Fe$out\outspoken_sapi.dll" "/Fo$out\" /link "/DEF:$PSScriptRoot\outspoken_sapi.def" "/LIBPATH:$($msvc.FullName)\lib\$arch" "/LIBPATH:$($sdk.Parent.Parent.FullName)\Lib\$($sdk.Name)\um\$arch" "/LIBPATH:$($sdk.Parent.Parent.FullName)\Lib\$($sdk.Name)\ucrt\$arch" sapi.lib ole32.lib advapi32.lib shell32.lib
  if ($LASTEXITCODE) { throw "$arch SAPI DLL build failed ($LASTEXITCODE)" }
}
# The settings reader ships in the DLL, so its test links the same file:
# the format, the order of the sources, the typed fall-through, a rewrite
# reaching the next lookup -- against scratch files and a redirected
# registry, so nobody's settings are touched.
$testCl = Join-Path $msvc.FullName "bin\Hostx64\x64\cl.exe"
$settingsDir = Join-Path $stage "settings_test"
New-Item -ItemType Directory -Force $settingsDir | Out-Null
& $testCl /nologo /EHsc /O2 /MT /DUNICODE /D_UNICODE "/I$PSScriptRoot" "/I$($msvc.FullName)\include" "/I$($sdk.FullName)\um" "/I$($sdk.FullName)\shared" "/I$($sdk.FullName)\ucrt" (Join-Path $PSScriptRoot "settings_test.cpp") (Join-Path $PSScriptRoot "settings.cpp") "/Fe$settingsDir\settings_test.exe" "/Fo$settingsDir\" /link "/LIBPATH:$($msvc.FullName)\lib\x64" "/LIBPATH:$($sdk.Parent.Parent.FullName)\Lib\$($sdk.Name)\um\x64" "/LIBPATH:$($sdk.Parent.Parent.FullName)\Lib\$($sdk.Name)\ucrt\x64" ole32.lib advapi32.lib shell32.lib
if ($LASTEXITCODE) { throw "settings test build failed ($LASTEXITCODE)" }
& "$settingsDir\settings_test.exe"
if ($LASTEXITCODE) { throw "the SAPI settings reader misbehaves" }
# The command line the DLL starts its host with, read back by Windows and by
# a real child process: a data folder at a drive root, or ending in a
# backslash, must arrive as itself with the settings after it (cmdline.h).
$cmdlineDir = Join-Path $stage "cmdline_test"
New-Item -ItemType Directory -Force $cmdlineDir | Out-Null
& $testCl /nologo /EHsc /O2 /MT /DUNICODE /D_UNICODE "/I$PSScriptRoot" "/I$($msvc.FullName)\include" "/I$($sdk.FullName)\um" "/I$($sdk.FullName)\shared" "/I$($sdk.FullName)\ucrt" (Join-Path $PSScriptRoot "cmdline_test.cpp") "/Fe$cmdlineDir\cmdline_test.exe" "/Fo$cmdlineDir\" /link "/LIBPATH:$($msvc.FullName)\lib\x64" "/LIBPATH:$($sdk.Parent.Parent.FullName)\Lib\$($sdk.Name)\um\x64" "/LIBPATH:$($sdk.Parent.Parent.FullName)\Lib\$($sdk.Name)\ucrt\x64" shell32.lib
if ($LASTEXITCODE) { throw "command line test build failed ($LASTEXITCODE)" }
& "$cmdlineDir\cmdline_test.exe"
if ($LASTEXITCODE) { throw "the SAPI engine garbles its host's command line" }
# The console-free way into the settings dialog: a GUI-subsystem launcher,
# so no console ever flashes and steals focus.  settings.cmd stays for
# anyone at a command line.
#
# **In both widths, and the installer puts down the one that matches the
# Windows it lands on** (outspoken-speech#14).  It was x64 alone, installed
# for everybody, so on 32-bit Windows -- which the installer allows, and
# installs the 32-bit host for -- the Start-menu entry and "Open settings"
# failed with "not a valid Win32 application".  One x86 launcher for
# everybody is not the answer either: on 64-bit Windows it would start the
# 32-bit PowerShell, whose System32 is SysWOW64 and whose HKLM\SOFTWARE is
# Wow6432Node, and a registration from there never reaches the 64-bit half.
foreach ($arch in "x64","x86") {
  $launcherCl = Join-Path $msvc.FullName "bin\Hostx64\$arch\cl.exe"
  $launcherOut = if ($arch -eq "x64") { $stage } else { Join-Path $stage "x86" }
  & $launcherCl /nologo /O2 /MT /W3 "/I$($msvc.FullName)\include" "/I$($sdk.FullName)\ucrt" "/I$($sdk.FullName)\um" "/I$($sdk.FullName)\shared" (Join-Path $PSScriptRoot "settings_launcher.c") "/Fe$launcherOut\outspoken_settings.exe" "/Fo$launcherOut\" /link /SUBSYSTEM:WINDOWS "/LIBPATH:$($msvc.FullName)\lib\$arch" "/LIBPATH:$($sdk.Parent.Parent.FullName)\Lib\$($sdk.Name)\ucrt\$arch" "/LIBPATH:$($sdk.Parent.Parent.FullName)\Lib\$($sdk.Name)\um\$arch" user32.lib kernel32.lib
  if ($LASTEXITCODE) { throw "$arch settings launcher build failed ($LASTEXITCODE)" }
}
Set-Content -Encoding ASCII (Join-Path $stage "settings.cmd") '@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -STA -File "%~dp0settings.ps1"'

# The native host, which the SAPI DLL launches with --serve.  This is the
# whole point: the same engine code NVDA loads as a DLL, not a port -- see
# tests/test_sapi_serve.py and tests/test_serve_hosts.py.  Both widths, so
# a 32-bit Windows gets a host too; the DLL takes whichever is installed.
foreach ($exe in "osp_host.exe","osp_host_x86.exe") {
  $built = Join-Path $repo "build\$exe"
  if (!(Test-Path $built)) { throw "$built is missing: run `sh build.sh` first" }
  Copy-Item $built $stage
}
# What SAPI asks of an engine, asked of this one through the DLL's own code
# with a fake application on the other side: partial writes, the program's
# volume, rate/volume/pitch markup, <spell>, <silence>, skip and where
# bookmarks go -- see speak_test.cpp.  Both widths, one voice of each engine
# family; a voice that is not installed is skipped, so the gate is real on a
# machine with engine data and quiet on one without.
foreach ($testArch in "x86","x64") {
  # Not a folder named x86 or x64: the DLL looks for its host one level up
  # from one of those, where the installer puts it.
  $speakDir = Join-Path $env:TEMP "outspoken-speak-test\speak-$testArch"
  $testArchCl = Join-Path $msvc.FullName "bin\Hostx64\$testArch\cl.exe"
  New-Item -ItemType Directory -Force $speakDir | Out-Null
  foreach ($exe in "osp_host.exe","osp_host_x86.exe") { Copy-Item (Join-Path $stage $exe) $speakDir -Force }
  & $testArchCl /nologo /EHsc /O2 /MT /DUNICODE /D_UNICODE "/I$PSScriptRoot" "/I$($msvc.FullName)\include" "/I$($sdk.FullName)\um" "/I$($sdk.FullName)\shared" "/I$($sdk.FullName)\ucrt" (Join-Path $PSScriptRoot "speak_test.cpp") (Join-Path $PSScriptRoot "settings.cpp") "/Fe$speakDir\speak_test.exe" "/Fo$speakDir\" /link "/LIBPATH:$($msvc.FullName)\lib\$testArch" "/LIBPATH:$($sdk.Parent.Parent.FullName)\Lib\$($sdk.Name)\um\$testArch" "/LIBPATH:$($sdk.Parent.Parent.FullName)\Lib\$($sdk.Name)\ucrt\$testArch" sapi.lib ole32.lib advapi32.lib shell32.lib
  if ($LASTEXITCODE) { throw "speak test build failed ($LASTEXITCODE)" }
  & "$speakDir\speak_test.exe" (Join-Path $env:APPDATA "nvda") "male" "mtk2:Ben" "mtk3:Fred" "gala:Bruce" "cami:Carlos"
  if ($LASTEXITCODE) { throw "the SAPI engine misbehaves ($testArch)" }
}
# The serve protocol's specification, kept beside the host that implements it.
Copy-Item (Join-Path $PSScriptRoot "osp_serve.py") $stage
Copy-Item (Join-Path $PSScriptRoot "register.ps1") $stage
Copy-Item (Join-Path $PSScriptRoot "settings.ps1") $stage
Copy-Item (Join-Path $PSScriptRoot "settings_common.ps1") $stage
# The command-line extractor, staged at the root where its fallback import
# path finds the driver tree at synthDrivers\_outspoken -- the settings
# window's Extract button runs it with the bundled Python, so a standalone
# SAPI user can go from disc image (or .smi.bin floppy set) to speaking
# without NVDA, a Python install, or an execution-policy change.
Copy-Item (Join-Path $repo "tools\extract_rom.py") $stage
$drv = Join-Path $stage "synthDrivers"
# Fresh every time: a stage that is only ever added to keeps whatever an
# earlier build left in it, and a three-week-old engine DLL sitting beside
# the driver is exactly the trap this project has already fallen into once.
if (Test-Path $drv) { Remove-Item -Recurse -Force $drv }
New-Item -ItemType Directory -Force $drv,(Join-Path $drv "_outspoken") | Out-Null
Copy-Item (Join-Path $repo "addon\synthDrivers\outspoken.py") $drv
Copy-Item (Join-Path $repo "addon\synthDrivers\_outspoken\*.py") (Join-Path $drv "_outspoken")
# No DLL here: the extractor is pure Python, and speech comes from the host
# program above, so nothing in this tree runs 68000 code.
Copy-Item -Recurse -Force (Join-Path $repo "addon\synthDrivers\_outspoken\_machfs") (Join-Path $drv "_outspoken\_machfs")
Get-ChildItem -Recurse (Join-Path $drv "_outspoken") -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
# Embeddable Python, the portable lesson from day one.  The ._pth must name
# the parent folder or "import outspoken" from the serve script fails --
# the embeddable build locks sys.path to that file's entries.
#
# **3.8.10, deliberately, not current**: it is the last Windows build of
# CPython that runs on Windows 7, and this community runs Windows 7.  The
# driver code is 3.7-compatible by construction (minimumNVDAVersion 2023.1
# shipped Python 3.7), an offline pipe bridge has no security surface that
# an interpreter version changes, and one identical bundle everywhere beats
# a newer interpreter that quietly excludes the machines these voices were
# revived for.
#
# amd64 for 64-bit Windows and win32 for 32-bit Windows, which cannot run
# the other (outspoken-speech#14); the installer puts one of them in
# {app}\python, so the settings window finds python\python.exe either way.
foreach ($pyArch in "amd64","win32") {
  $py = Join-Path $stage $(if ($pyArch -eq "amd64") { "python" } else { "python-x86" })
  if (!(Test-Path (Join-Path $py "python38.dll"))) {
    if (Test-Path $py) { Remove-Item -Recurse -Force $py }
    $pyzip = Join-Path $env:TEMP "python-3.8.10-embed-$pyArch.zip"
    if (!(Test-Path $pyzip)) {
      Invoke-WebRequest -Uri "https://www.python.org/ftp/python/3.8.10/python-3.8.10-embed-$pyArch.zip" -OutFile $pyzip
    }
    Expand-Archive $pyzip -DestinationPath $py -Force
  }
  Set-Content -Encoding ASCII (Join-Path $py "python38._pth") @'
python38.zip
.
..
..\synthDrivers
..\synthDrivers\_outspoken
#import site
'@
}
# **Every program an install takes is the machine its Windows can run.**  A
# launcher or a Python of the wrong width installs fine and then cannot
# start, which is how #14 shipped: nothing on a 64-bit build machine ever
# notices.  Read the PE header of each one.  tests/test_sapi_installer_files.py
# holds installer.iss to this same table.
function Get-PeMachine([string]$path) {
  $bytes = [IO.File]::ReadAllBytes($path)
  $pe = [BitConverter]::ToInt32($bytes, 0x3c)
  [BitConverter]::ToUInt16($bytes, $pe + 4)
}
$expect = @{
  "x86\outspoken_settings.exe" = 0x14c; "outspoken_settings.exe" = 0x8664
  "x86\outspoken_sapi.dll" = 0x14c;     "x64\outspoken_sapi.dll" = 0x8664
  "osp_host_x86.exe" = 0x14c;           "osp_host.exe" = 0x8664
  "python-x86\python.exe" = 0x14c;      "python\python.exe" = 0x8664
}
foreach ($file in $expect.Keys) {
  $machine = Get-PeMachine (Join-Path $stage $file)
  if ($machine -ne $expect[$file]) {
    throw ("{0} is machine 0x{1:x}, not 0x{2:x}" -f $file, $machine, $expect[$file])
  }
}
Write-Host "outSPOKEN SAPI development build: $stage"
