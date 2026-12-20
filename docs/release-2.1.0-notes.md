# outSPOKEN 2.1.0

**A reliability release, and numbers read better.** In November we read
through all of outSPOKEN's own code looking for faults nobody had reported
yet, and this release fixes the ones that could cost you speech, a setting or
your engine data. Every fix came with a test that failed before it. The
voices themselves are untouched: the same text gives the same audio as 2.0.3,
apart from how numbers are read, which changed on purpose and is described
first.

## Numbers

This is the one place you will hear a difference, in every voice and on every
platform, when "Read numbers as words" is on (it is by default).

- **A number written with leading zeros keeps them** (#10). A one-time code
  such as 047291 was read "forty seven thousand two hundred ninety one", five
  digits for a six-digit code; 007 was "seven", and a ZIP code such as 02134
  lost its zero. A number written that way is a code, not an amount, and is now
  read digit by digit: "zero four seven two nine one". This applies to dates
  and times too: in 09:05 you hear "zero nine" and "zero five". Zero on its own, 0.5 and
  every ordinary number are as they were.
- **A number at the end of a sentence is read as a number.** "It costs
  1,234." was read "one, two hundred thirty four", and "It is 3.5." was not
  read as a number at all. Any number with a comma or a decimal point in it,
  followed by a full stop.
- **Very long numbers are read digit by digit** instead of "large number".
  Past eighteen digits a number is a tracking number or an identifier far more
  often than an amount, and "large number" hid every digit of it. Up to
  eighteen digits nothing changes.

Spanish voices follow the same rules.

## NVDA

- **Speech could stop until a key was pressed** when an engine refused a
  piece of text or would not open (#21). NVDA waits to be told that each
  piece has finished, and a piece that failed never said so. It does now, and
  one failure can no longer end the speech thread either.
- A line you had just moved away from could still be spoken, when the key
  press landed at just the wrong moment (#9, and a second, narrower case of
  the same).
- **If you have no engine installed yet**, NVDA now tells you so a few
  seconds after it starts and offers to open the speech data manager. That
  message had been written long ago and, because of a fault, had never once
  been shown (#8).
- Invisible zero-width characters are no longer read aloud as a question
  mark (#24).
- Switching to another synthesizer cleans up fully behind itself.

## SAPI

- **32-bit Windows can open the settings window and extract engines** (#14).
  The installer put a 64-bit settings program and a 64-bit Python on every
  Windows, so on 32-bit Windows the Start-menu entry failed with "not a valid
  Win32 application". It now installs the pair that matches your Windows.
- **"Extract from image" works in an installed copy** (#7). The extractor was
  never included in the installer, so the button could only say it was
  missing.
- **A data folder at the top of a drive, such as E:\\, works** (#13).
  Registering from one removed every voice and said it had worked, and the
  voices ignored your Inflection and number settings.
- **Check for SAPI updates works on Windows 7 as it comes** (#15). It needed
  a newer PowerShell than Windows 7 has, so it failed every time there.
- Saving a setting while another program had the settings file open could
  erase every other setting. It no longer can.
- Alt+U ran Unregister when you meant Check for updates. Check for updates is
  Alt+K now (#12).
- **Move to all users** could leave the moved engines unreadable, and so
  silent, along with any Panthera voices in the same folder. They stay
  readable now.
- The program's own volume setting is obeyed; rate, volume and pitch markup,
  spelling, silence, skipping by sentence and bookmarks follow SAPI's rules
  more closely; and on Windows 7 part of an utterance's audio could be
  dropped, and no longer is.

## Android

- **Turning the screen while a zip was being checked could close the app**,
  and the screen reader's voice with it (#18). The check now carries on, and
  the "Import engine data?" question is asked again on the rebuilt screen
  instead of being lost.
- **A zip containing a file name from an older Windows or DOS tool imports**
  (#20). One stray readme with an accent in its name was enough to refuse the
  whole zip, sometimes after OK had been pressed.
- **Importing over an engine that was speaking** left the old engine running
  until the app was restarted. The engine is now stopped for the moment its
  folders are replaced, and nothing starts until the new ones are in place.
  The same when data copied to the phone as a folder is moved in, and when
  engine data is removed.
- A zip that has lost one of its folders no longer replaces the others before
  it finds out.
- The adb import route (for developers) runs once, and asks first in a
  release build.

## Linux

The host carries the number changes above and is otherwise 2.0.3's.

## How it was checked

Every fix has a test that fails without it. The changes were read by a second
reviewer before release, and the faults that review found are fixed here too.
On Windows the whole SAPI build passes its checks in 32 and 64 bits,
including a run with the data folder at the top of a drive. On a phone, the
screen was rebuilt during a zip check on 2.0.2 (the app closed, every time)
and on this release (it carries on, and asks again).

Not checked: Windows 7 and 32-bit Windows themselves, which were not
available; and a real import over an engine that is speaking, which would
replace the test phone's own engine data.

## Still to come

The review is not finished. Its remaining findings are listed under the
"host audit" label in the issue tracker. The ones most likely to be noticed
are on Android: with TalkBack running, the Speak button on the Setup page can
be cut off by TalkBack's own speech (#19).

Nothing of Apple's or Berkeley's is included. Keep using your extracted data.

## Updating

Press **Check for updates** in the speech data manager (NVDA's Tools menu) or in
the SAPI settings window, and this release installs itself; on Android, Check for
updates on the app's Setup page. The NVDA add-on, the SAPI installer, the APK and
the Linux tarballs are all attached below.
