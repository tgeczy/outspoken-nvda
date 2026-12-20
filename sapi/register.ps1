param([switch]$Register,[switch]$RegisterServer,[switch]$Unregister,[string]$DataRoot,
      [switch]$Move,[string]$MoveFrom,[string]$MoveTo,[string]$MirrorSettings)
# Voice tokens for the outSPOKEN SAPI engine: one per voice the host
# enumerates from the data root, in both registry views.
#
# Written in PowerShell 2.0's dialect on purpose: stock Windows 7 has no
# newer engine, and this script runs from the installer, where "update
# PowerShell first" is not an answer.  Hence no $PSScriptRoot (3.0+), no
# OpenBaseKey (needs the .NET 4 runtime 2.0 may not host), and the 32-bit
# view reached the old way: on a 64-bit OS the Wow6432Node path IS the
# 32-bit view, written directly.
#
# Three elevated jobs: -Register (the COM classes, then every voice the
# data provides, from a root this script resolves), -RegisterServer (the
# COM classes only -- what an installer upgrade runs, because which voices
# are registered, from where, is a choice the person already made and even
# an empty choice is one to keep), and -Unregister.  -Move carries the data
# to the machine-wide folder and re-registers from there.
$ErrorActionPreference = 'Stop'
$stage = Split-Path -Parent $MyInvocation.MyCommand.Path
$clsid = '{a1f4055c-b6c2-4c27-ab6a-af54c409a309}'
$prefKey = 'HKCU:\Software\outSPOKEN SAPI'
$machinePrefPaths = @('HKLM:\SOFTWARE\outSPOKEN SAPI', 'HKLM:\SOFTWARE\Wow6432Node\outSPOKEN SAPI')
# The settings files: every elevated trip grants the machine folder and
# carries this person's settings into the machine file, so the sign-in
# screen speaks with them.  See settings_common.ps1.
. (Join-Path $stage 'settings_common.ps1')

# Where the voices are registered from, when the caller did not say.  The
# Panthera resolution order: an explicit choice; the remembered one, in
# HKCU -- which, elevated, may be the administrator's hive and not the
# person's, so the settings window passes -DataRoot itself; the folder set
# for the machine, both views, which is what a previous registration wrote
# and what an installer run under another account can still see; NVDA's
# own config (an NVDA-first user's ROMs are already there); then the
# standalone default.
function Resolve-InstallDataRoot([string]$explicit) {
    if ($explicit) { return $explicit }
    try {
        $remembered = (Get-ItemProperty -Path $prefKey -Name DataPath -ErrorAction Stop).DataPath
        if ($remembered) { return $remembered }
    } catch {}
    foreach ($prefPath in $machinePrefPaths) {
        try {
            $machine = (Get-ItemProperty -Path $prefPath -Name DataPath -ErrorAction Stop).DataPath
            if ($machine) { return $machine }
        } catch {}
    }
    $nvda = Join-Path $env:APPDATA 'nvda'
    if ((Test-Path (Join-Path $nvda 'macintalk\outspoken')) -or
        (Test-Path (Join-Path $nvda 'outspoken-roms'))) { return $nvda }
    return (Join-Path $env:APPDATA 'outspoken-data')
}

# Remembered machine-wide, in **both registry views**, because HKLM\Software
# is redirected under WOW64 and a value in one view alone is invisible to
# half the programs on the machine.  Machine-wide rather than HKCU on
# purpose: this script runs elevated, and on a machine where the person at
# the keyboard is not the administrator who answered the prompt, an HKCU
# write here lands in the *administrator's* hive -- remembered for the wrong
# person, invisible to the right one.  The settings window writes the
# per-user preference itself, unelevated, where HKCU means what it says.
function Set-MachineDataPath([string]$root) {
    foreach ($prefPath in $machinePrefPaths) {
        if (($prefPath -like '*Wow6432Node*') -and
            -not (Test-Path 'HKLM:\SOFTWARE\Wow6432Node')) { continue }
        New-Item -Path $prefPath -Force | Out-Null
        Set-ItemProperty -Path $prefPath -Name DataPath -Value $root
    }
}

#: Both registry views, as plain paths.  A 64-bit OS shows the 32-bit view
#: at Wow6432Node; a 32-bit OS has one view and the second path is absent.
$tokenRoots = @('HKLM:\SOFTWARE\Microsoft\Speech\Voices\Tokens')
if (Test-Path 'HKLM:\SOFTWARE\Wow6432Node\Microsoft\Speech') {
    $tokenRoots += 'HKLM:\SOFTWARE\Wow6432Node\Microsoft\Speech\Voices\Tokens'
}

function Remove-Tokens {
    foreach ($root in $tokenRoots) {
        if (-not (Test-Path $root)) { continue }
        foreach ($key in @(Get-ChildItem $root -ErrorAction SilentlyContinue)) {
            if ($key.PSChildName -like 'Outspoken_*') {
                Remove-Item -Path $key.PSPath -Recurse -Force
            }
        }
    }
}

# One token per voice the host lists from `$root`, in both views, replacing
# whatever tokens were there.  The host is the one authority on which
# voices the data provides; registering with no data present is a clean
# no-op.  The 64-bit host where there is one, else the 32-bit one (a 32-bit
# Windows).
function Add-Tokens([string]$root) {
    $host_exe = Join-Path $stage 'osp_host.exe'
    if (-not (Test-Path $host_exe)) { $host_exe = Join-Path $stage 'osp_host_x86.exe' }
    $listing = & $host_exe --list (Get-NativeFolderArgument $root) 2>$null
    Remove-Tokens
    foreach ($tokenRoot in $tokenRoots) {
        foreach ($line in @($listing)) {
            if ($line -notmatch "`t") { continue }
            $parts = $line -split "`t",2
            $id = $parts[0]; $name = $parts[1]
            $keyPath = Join-Path $tokenRoot ('Outspoken_' + ($id -replace '[^A-Za-z0-9]','_'))
            New-Item -Path $keyPath -Force | Out-Null
            Set-ItemProperty -Path $keyPath -Name '(default)' -Value "$name (outSPOKEN)"
            Set-ItemProperty -Path $keyPath -Name 'CLSID' -Value $clsid
            Set-ItemProperty -Path $keyPath -Name 'VoiceId' -Value $id
            Set-ItemProperty -Path $keyPath -Name 'DataPath' -Value $root
            $attrPath = Join-Path $keyPath 'Attributes'
            New-Item -Path $attrPath -Force | Out-Null
            Set-ItemProperty -Path $attrPath -Name 'Name' -Value $name
            Set-ItemProperty -Path $attrPath -Name 'Vendor' -Value 'outSPOKEN'
            # Spanish voices say so: SAPI clients filter and group by this,
            # and a Carlos advertised as US English is a voice Spanish
            # speakers' tooling never offers them.  80A is Mexican Spanish,
            # which is what the cami engine is -- sold on Mexican floppies,
            # named for it.  Everything else stays US English as before.
            $language = '409'
            if ($id -like 'cami:*') { $language = '80A' }
            Set-ItemProperty -Path $attrPath -Name 'Language' -Value $language
            Set-ItemProperty -Path $attrPath -Name 'Gender' -Value 'Neutral'
        }
    }
}

# **A folder that was named and is not one is refused, before anything is
# touched** (outspoken-speech#13).  Registering replaces every token with the
# voices the host lists from the folder, so a folder that is not there --
# `E:" -MirrorSettings Inflection=30`, which is what a drive root used to
# arrive as -- removed every voice, registered none, and exited 0.  Only a
# folder somebody named: an installer run names none, and the one this
# script then resolves need not exist yet.
function Test-DataRootArgument([string]$root) {
    (-not $root) -or (Test-Path -LiteralPath $root -PathType Container)
}

#: On a 64-bit OS the 32-bit regsvr32 lives in SysWOW64 and the 64-bit one
#: in System32; a 32-bit OS has one System32 and it is the 32-bit world.
$wow = Test-Path "$env:SystemRoot\SysWOW64"
$reg32 = "$env:SystemRoot\System32\regsvr32.exe"
if ($wow) { $reg32 = "$env:SystemRoot\SysWOW64\regsvr32.exe" }

if ($Move) {
    # Move the outSPOKEN tree -- and only the outSPOKEN tree -- somewhere
    # every account can read.  Child by child, so a run that stopped halfway
    # (a locked ROM, a full disk) is finished by running it again rather
    # than refused.  The caller decided *what* moves; this half only carries
    # it, locks it, and re-registers.
    if ((-not $MoveFrom) -or (-not $MoveTo)) { exit 2 }
    if (-not (Test-Path -LiteralPath $MoveFrom)) { exit 3 }
    Grant-SettingsFolder
    Set-MachineSettings $MirrorSettings
    # Belt and suspenders on the caller's own rule: never a folder that also
    # holds Panthera's generations -- that data belongs to another add-on.
    foreach ($name in @('tiger','leopard','snowleopard','lion')) {
        if (Test-Path -LiteralPath (Join-Path $MoveFrom $name)) { exit 6 }
    }
    try {
        New-Item -ItemType Directory -Force -Path $MoveTo | Out-Null
        foreach ($child in @(Get-ChildItem -Path $MoveFrom -Force)) {
            $target = Join-Path $MoveTo $child.Name
            if (Test-Path -LiteralPath $target) { continue }
            Move-Item -Path $child.FullName -Destination $target -ErrorAction Stop
        }
    } catch { exit 4 }
    # **Readable by everybody, writable by nobody but an administrator.**
    # What ProgramData grants by inheritance is Users:(CI)(WD,AD,...) --
    # every account may create files anywhere beneath it, and this tree is
    # executed, not read: the engine ROMs run under the emulator inside
    # NVDA, which is SYSTEM on the sign-in screen.  Locked at the shared
    # `macintalk` root with the same ACL Panthera's mover sets, so whichever
    # add-on moves first locks the folder for both.  SIDs, not names,
    # because BUILTIN\Users is localised.
    #
    # **On the root alone, then everything under it inherits.**  The grants
    # used to go down the tree with /T, and on a FILE that left an empty ACL:
    # /inheritance:r took the inherited entries away, and a grant carrying
    # (OI)(CI) takes nothing on a file.  Every ROM moved -- and, the root
    # being shared, every Panthera voice bank already there -- was then
    # unreadable by everybody, SYSTEM included.  (Found in ssi263-speech's
    # port of Panthera's mover, which spoke from the moved folder through
    # SAPI; Panthera fixed the same, 106f926.)  /reset on each child is the
    # repair below the root: it inherits the root's three entries alone.
    $sharedRoot = Split-Path -Parent $MoveTo
    & "$env:SystemRoot\System32\icacls.exe" $sharedRoot /inheritance:r `
        /grant:r '*S-1-5-18:(OI)(CI)F' `
        /grant:r '*S-1-5-32-544:(OI)(CI)F' `
        /grant:r '*S-1-5-32-545:(OI)(CI)RX' /C /Q | Out-Null
    foreach ($child in @(Get-ChildItem -LiteralPath $sharedRoot -Force)) {
        & "$env:SystemRoot\System32\icacls.exe" $child.FullName /reset /T /C /Q | Out-Null
    }
    # Past this line the data has moved: a failure now is "moved but the
    # registry did not follow", which needs different words said to the
    # person than "nothing changed", so it has its own exit code.
    $newRoot = Split-Path -Parent $sharedRoot
    & powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File $MyInvocation.MyCommand.Path -Register -DataRoot (Get-NativeFolderArgument $newRoot)
    if ($LASTEXITCODE) { exit 5 }
    $leftovers = @(Get-ChildItem -Path $MoveFrom -Force -ErrorAction SilentlyContinue)
    if (-not $leftovers.Length) {
        Remove-Item -Path $MoveFrom -Force -ErrorAction SilentlyContinue
    }
    exit 0
}

if ($Register -or $RegisterServer) {
    # First, before regsvr32 and before any token: see Test-DataRootArgument.
    # Inside the dispatch and not beside it, so there is still exactly one
    # statement that decides what a registration does.
    if ($Register -and -not (Test-DataRootArgument $DataRoot)) {
        [Console]::Error.WriteLine('outSPOKEN SAPI: the data folder [{0}] is not a folder; nothing was changed.' -f $DataRoot)
        exit 3
    }
    & $reg32 /s (Join-Path $stage 'x86\outspoken_sapi.dll')
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    if ($wow) {
        & "$env:SystemRoot\System32\regsvr32.exe" /s (Join-Path $stage 'x64\outspoken_sapi.dll')
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
    }
    Grant-SettingsFolder
    Set-MachineSettings $MirrorSettings
    # An installer upgrade refreshes the COM classes and stops here: which
    # voices are registered, and from which folder, is a choice the person
    # already made -- a deliberate unregister, a folder they browsed to --
    # and rebuilding the tokens from whatever the elevated account can see
    # is how Panthera's 3.2.0 lost people's choices until its r2.  Even an
    # empty choice is one to keep.
    if ($Register) {
        $DataRoot = Resolve-InstallDataRoot $DataRoot
        Set-MachineDataPath $DataRoot
        Add-Tokens $DataRoot
    }
    exit 0
}
if ($Unregister) {
    Remove-Tokens
    & $reg32 /s /u (Join-Path $stage 'x86\outspoken_sapi.dll')
    if ($wow) {
        & "$env:SystemRoot\System32\regsvr32.exe" /s /u (Join-Path $stage 'x64\outspoken_sapi.dll')
    }
    exit 0
}
Write-Host 'Use -Register, -RegisterServer or -Unregister (optionally -DataRoot <folder>).'
