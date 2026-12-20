# -*- coding: utf-8 -*-
"""Tell the user the engine folder is empty, and keep telling them.

The engine is not ours to ship, so a fresh install cannot speak until the user
supplies it. That needs saying somewhere, and a settings panel would be a lot
of scaffolding around one folder -- so it is a dialog with a button that opens
the folder.

**It asks again on every start-up until either the engine is there or the user
says no.** It used to ask exactly once ever, and recorded that it had asked
*before* the dialog was even shown: anyone who dismissed it without reading --
which is most people, for a dialog that arrives six seconds after start-up --
never saw it again and was left with a synthesizer that silently refused to
appear in the list. Repeating a question is a much smaller harm than that, and
"No" is honoured permanently.

The check runs off the main thread after a short delay: NVDA is still starting
up when global plugins load, and a modal dialog thrown at that moment is a good
way to make a screen reader look broken.
"""
import os
import threading

import globalPluginHandler
import globalVars
import gui
import wx
from logHandler import log

import sys
_ADDON = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ENGINE_DIR = os.path.join(_ADDON, "synthDrivers", "_outspoken")
if _ENGINE_DIR not in sys.path:
    sys.path.insert(0, _ENGINE_DIR)

import rom                                                    # noqa: E402

#: **One dialog covering every Macintosh speech add-on, not one each and not
#: one that only mentions whichever add-on got there first.**
#:
#: Tested by renaming the shared `macintalk` folder and restarting: three
#: add-ons meant *three* modal dialogs stacked at start-up, each naming its own
#: engine. For a screen-reader user that is three dialogs to hear and dismiss
#: before NVDA is usable.
#:
#: The first fix suppressed the others, which is worse than it sounds: you were
#: told Tiger had no engine and nothing at all about the two that also had
#: none. So they rendezvous instead. Each add-on that finds itself without an
#: engine adds a line to a shared list, and the first to arrive schedules one
#: dialog a moment later that reads the whole list out.
#:
#: **This only works because they share the `macintalk` folder now.** One
#: dialog, one "open the folder" button, and all the subfolders are in it.
#:
#: The three add-ons cannot import each other -- separate add-ons, separate
#: repositories -- so the meeting place is an attribute on `globalVars` and
#: this block of code is duplicated in each. Keep the key and the entry shape
#: identical across all three or they will hold two separate meetings.
_REGISTRY = "_macintalkMissingEngines"
_REGISTRY_LOCK = "_macintalkMissingEnginesLock"

#: How long to wait for the others to arrive. They all fire off a 6.0 s timer
#: so they are milliseconds apart; this is slack, not a real delay.
_RENDEZVOUS_MS = 1500


def _register_missing(entry):
    """Add this add-on to the shared list. -> True if it should show the dialog.

    Locked, because `append` then `len(...) == 1` is two operations and two
    threads can interleave between them so that *neither* sees itself as
    first -- and then nobody shows the dialog at all. `setdefault` for the
    lock itself is the one atomic step this needs.
    """
    lock = globalVars.__dict__.setdefault(_REGISTRY_LOCK, threading.Lock())
    with lock:
        registry = globalVars.__dict__.setdefault(_REGISTRY, [])
        registry.append(entry)
        return len(registry) == 1


def _missing_engines():
    return list(globalVars.__dict__.get(_REGISTRY, []))

#: Which add-on this is, in the shared registry.
_ADDON_ID = "outspoken"

#: Who draws the combined dialog when more than one add-on is missing an
#: engine.
#:
#: **It used to be whoever registered first, and that is a race.**  Every
#: add-on fires the same 6.0 s timer, so the order is milliseconds of luck and
#: changes with the order NVDA walks the add-ons folder -- which is
#: alphabetical, so installing one under a different name could reverse it.
#: The dialogs are not equivalent: Panthera's offers the speech data tool that
#: installs the engine for you, and outSPOKEN's can only open the folder.  The
#: better dialog should not lose a coin toss.
#:
#: Higher wins, ties go to whoever registered first, and an entry from an
#: add-on too old to carry a rank counts as zero.
_RANK = 10


def _leads_the_dialog():
    """-> True if this add-on should be the one to show the combined dialog.

    Decided here rather than at registration, because registration is the race
    and this runs after the rendezvous, when everyone who is going to register
    already has.

    **Exactly one add-on must answer True**, which is why this picks a winner
    out of the whole list rather than each add-on deciding about itself.  A
    rule of the shape "stand down if somebody better is here" ends with nobody
    showing anything the moment the better one has also stood down.
    """
    entries = _missing_engines()
    if not entries:
        return False
    #: An add-on from before ranks existed decides at registration time and
    #: will show its dialog if it got there first, whatever is concluded here.
    #: Arguing with it would put two dialogs on the screen.
    if "rank" not in entries[0]:
        return entries[0].get("addon") == _ADDON_ID
    best = max(e.get("rank", 0) for e in entries)
    leaders = [e for e in entries if e.get("rank", 0) == best]
    return leaders[0].get("addon") == _ADDON_ID


def _folder_to_open(missing):
    """The one folder that holds all of them, when there is one.

    Since 0.10.0 every engine lives under `macintalk`, so one "open the folder"
    button can serve three add-ons -- which is the thing that makes a single
    dialog worth having rather than a compromise.
    """
    parents = {os.path.dirname(m["folder"]) for m in missing}
    if len(missing) > 1 and len(parents) == 1:
        return parents.pop()
    return missing[0]["folder"]


def _combined_message(missing):
    """One question about however many add-ons turned up. -> str

    Singular when it is one, which is the common case and should not read like
    a form letter about a list of one.
    """
    one = len(missing) == 1
    if one:
        head = ("%s has no engine yet.\n\nIt goes in:\n    %s\n"
                % (missing[0]["label"], missing[0]["folder"]))
        body = ("\nIt ships no part of Apple's or Berkeley's software. You "
                "supply that from %s. There is a README in the folder naming "
                "the extractor to run and what it needs.\n\n"
                "The synthesizer is listed in NVDA either way, and says what "
                "is missing if you select it, and you can ask this "
                "question again whenever you like from NVDA's Tools "
                "menu.\n\n" % missing[0]["source"])
        refuse = "No  -  do not ask again\n"
    else:
        head = ("%d Macintosh speech add-ons have no engine yet:\n\n"
                % len(missing))
        for m in missing:
            head += "    %s\n        %s\n" % (m["label"], m["folder"])
        body = ("\nNone of them ships any part of Apple's or Berkeley's "
                "software. You supply that from your own Macintosh discs and "
                "disk images. Each folder has a README naming the extractor to "
                "run and what it needs.\n\n"
                # **This sentence used to promise something for other people's
                # add-ons, and one of them changed underneath it.**  Panthera
                # 0.96 lists Tiger, Leopard and Lion only when each has an
                # engine, and offers a single placeholder in their place when
                # none of them does -- so "all of these are listed either way"
                # became false the moment that shipped, in a dialog this
                # add-on draws and does not own the contents of.
                #
                # The same mistake as the one `_MESSAGE` below carries a
                # warning about, from the other direction: that one outlived
                # the behaviour it described, and this one described behaviour
                # that was never ours to describe.
                "Whether one of these appears in NVDA's synthesizer list "
                "before it has an engine is each add-on's own choice. You can "
                "ask this question again whenever you like from NVDA's "
                "Tools menu.\n\n")
        refuse = "No  -  do not ask again about any of them\n"
    return (head + body +
            "Yes  -  open the folder\n" + refuse +
            "Cancel  -  remind me next time NVDA starts")


#: The dialog speaks for every add-on that registered, so it is titled
#: after none of them. It read "Tiger-speech" while listing outSPOKEN and
#: Leopard -- confusing in the ordinary way, and worse on a screen reader,
#: where the title is the first thing announced.
_DIALOG_TITLE = "Macintosh speech"


#: Written only when the user explicitly says "stop asking".
#:
#: This used to be written *before* the dialog appeared, so it showed exactly
#: once in the add-on's life. Anyone who dismissed it without reading -- which
#: is most people, most of the time, for a dialog that arrives six seconds
#: after start-up -- never saw it again and was left with a synthesizer that
#: silently refused to appear. Asking again each start-up is the kinder
#: failure, so long as there is a way to say no and be believed.
_MARKER = "do-not-ask"

#: **This said the synthesizer would not appear in NVDA's list until an engine
#: was supplied, and that stopped being true when `check` started returning
#: True unconditionally** -- the whole point of that change being that a
#: synthesizer nobody can find is a synthesizer nobody can be told about. The
#: message outlived the behaviour it described by several releases.
_MESSAGE = (
    "MacinTalk has no engine to run yet.\n\n"
    "This add-on ships no part of MacinTalk. You supply it from your own copy. "
    "The synthesizer is listed in NVDA either way, and says what is missing if "
    "you select it before then.\n\n"
    "The extractor is a single Python file you download and run:\n"
    "https://github.com/tgeczy/outspoken-speech/blob/main/tools/extract_rom.py\n"
    "It needs Python 3.8 or newer installed (tested on 3.13), and the machfs "
    "package for disk images -- py -3 -m pip install machfs\n\n"
    "If you have the Tiger or Leopard speech add-ons too, they share the same "
    "macintalk folder and each has its own entry in NVDA's Tools menu. Only "
    "one of them asks at start-up.\n\n"
    "Yes  -  open the folder the engine goes in\n"
    "No  -  do not ask again\n"
    "Cancel  -  remind me next time NVDA starts"
)


class GlobalPlugin(globalPluginHandler.GlobalPlugin):

    #: Shown in NVDA's Tools menu. Translators: an item in NVDA's Tools menu.
    #: **A second Tools menu item, deliberately, beside Panthera's.**
    #:
    #: These are classic Mac OS engines from a different repository with a
    #: different lineage, and one dialog trying to be both would serve
    #: neither.  What the two share is their *shape*: open either and you see
    #: the engines themselves, one row each, saying what is installed.
    MENU_LABEL = _("&MacinTalk engine (outSPOKEN)...")
    MENU_HELP = _("Check whether outSPOKEN can find its engine, and open the "
                  "folder it goes in.")

    def __init__(self):
        super().__init__()
        self._menuItem = None
        #: **Secure screens get the menu item and not the timer.**  The early
        #: `return` here was the same line that hid Panthera's Tools item on
        #: the sign-in screen while its synthesizers spoke there perfectly --
        #: and this add-on's engines have always spoken there, because they
        #: are DLLs loaded in-process and the `.exe` filter never applied.
        #: Somebody selecting the menu item is asking a question right now,
        #: wherever they are; the start-up timer and its dialog stay
        #: desktop-only, because an unprompted dialog on the sign-in screen
        #: is a dialog nobody can be logged in to have asked for.
        secure = bool(globalVars.appArgs.secure)
        self._addMenuItem()
        if secure:
            log.debug("outSPOKEN: secure mode, menu item only")
            return
        log.debug("outSPOKEN: ROM check armed")
        threading.Timer(6.0, self._check).start()

    def _addMenuItem(self):
        """A way to ask on purpose, which is what makes "do not ask" safe.

        Without this, saying no once meant deleting a file called
        `do-not-ask` by hand to ever see it again -- and there was no route at
        all to "is my engine actually installed?" short of selecting the
        synthesizer and listening for silence.
        """
        try:
            sysTrayIcon = gui.mainFrame.sysTrayIcon
            self._menuItem = sysTrayIcon.toolsMenu.Append(
                wx.ID_ANY, self.MENU_LABEL, self.MENU_HELP)
            sysTrayIcon.Bind(wx.EVT_MENU, self._onMenu, self._menuItem)
            log.debug("outSPOKEN: added the Tools menu item")
        except Exception:
            # Never fatal: the add-on still speaks without a menu entry, and
            # global plugins load while the GUI is still assembling itself.
            log.error("outSPOKEN: could not add the Tools menu item",
                      exc_info=True)

    def terminate(self):
        """Take the menu item away again, or reloading duplicates it."""
        try:
            if self._menuItem is not None:
                gui.mainFrame.sysTrayIcon.toolsMenu.Remove(self._menuItem.Id)
                self._menuItem.Destroy()
                self._menuItem = None
        except Exception:
            log.error("outSPOKEN: could not remove the Tools menu item",
                      exc_info=True)
        super().terminate()

    def _onMenu(self, evt):
        """Open the speech data manager, or fall back to explaining.

        **It used to explain and nothing more**, because there was nothing to
        offer: extraction needed Python, a terminal and a pip install, so the
        most this could do was name a folder and a script.  The manager exists
        now, so the menu item leads to the thing that fixes the problem rather
        than to a description of it -- which is the lesson Panthera's own
        start-up dialog learned first.

        The old path stays as the fallback.  If the manager cannot be imported
        or drawn, somebody who just asked a question should still get an
        answer, not silence.

        **On a secure screen the fallback is the whole answer.**  The manager
        carries an Open-folder button (`os.startfile` -- Explorer, as SYSTEM,
        on the sign-in desktop) and a file picker, which is a file browser
        with the same account behind it.  The explanation below is read-only
        text in a message box, which is exactly as much capability as that
        screen should offer.
        """
        if not globalVars.appArgs.secure:
            try:
                import ospmanager
                ospmanager.SpeechDataDialog.show(gui.mainFrame)
                log.info("outSPOKEN: opened the speech data manager")
                return
            except Exception:
                log.error("outSPOKEN: could not open the speech data manager; "
                          "falling back to the explanation", exc_info=True)
        ok, lines = rom.explain()
        log.info("outSPOKEN: engine %s (from the Tools menu)\n  %s"
                 % ("ready" if ok else "NOT ready", "\n  ".join(lines)))
        folder = rom.config_dir()
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            pass
        # Invisible state that presents exactly like a broken dialog:
        # somebody clicks "do not ask again" during a test and wonders
        # months later why start-up says nothing.
        if os.path.exists(os.path.join(folder, _MARKER)):
            lines = list(lines) + [
                "start-up reminders are OFF -- delete %s in the folder "
                "above to turn them back on" % _MARKER]
        if ok:
            gui.messageBox(
                "outSPOKEN has its engine.\n\n%s" % "\n".join(lines),
                _DIALOG_TITLE, wx.OK | wx.ICON_INFORMATION)
            return
        self._ask(folder)

    def _check(self):
        """Decide whether to ask, and leave a record either way.

        The condition is `rom.engines_present()`, which is the same question
        the synthesizer's own `check()` answers. It used to be a narrower test
        -- only `rom.REQUIRED`, which omits RULZ_1129.bin -- so a user with two
        of MacinTalk 1's three files satisfied the dialog and not the
        synthesizer, and got neither. Two halves disagreeing about the same
        question is how you end up with silence from both.

        Every step logs, because "no dialog" and "no synthesizer" look
        identical from outside: like nothing happening at all.
        """
        try:
            ok, lines = rom.explain()
            #: One line at INFO when it works; the whole report only when it
            #: does not.  A dozen lines of searched folders on every start, at
            #: the level a stable NVDA shows by default, reads like debugging
            #: left on -- the same complaint Panthera drew within a day of
            #: 2.0.1.  The report stays at debug for a working engine and at
            #: INFO for a missing one, which is the only time it is needed.
            if ok:
                found = [ln.strip() for ln in lines
                         if ln.strip().startswith("runnable engines:")]
                log.info("outSPOKEN: engine ready%s"
                         % ((" -- " + found[0]) if found else ""))
                log.debug("outSPOKEN: engine report\n  %s" % "\n  ".join(lines))
                return
            log.info("outSPOKEN: engine NOT ready\n  %s" % "\n  ".join(lines))
            folder = rom.config_dir()
            if os.path.exists(os.path.join(folder, _MARKER)):
                log.info("outSPOKEN: not asking, %s exists in %s"
                         % (_MARKER, folder))
                return
            os.makedirs(folder, exist_ok=True)
            _register_missing({
                "label": "outSPOKEN -- MacinTalk 1, 2, 3 and Pro, 1984 to 1994",
                "folder": folder,
                "source": "a Macintosh disk image you own",
                "addon": _ADDON_ID,
                "rank": _RANK,
            })
            #: Scheduled by everyone, drawn by one.  Which one is settled in
            #: `_leads_the_dialog` after the rendezvous.  This add-on rates
            #: itself below Panthera on purpose: its dialog can only open a
            #: folder, and Panthera's installs the engine for you.
            #:
            #: **Through `wx.CallAfter`** (outspoken-speech#8).  This runs on a
            #: `threading.Timer` thread, and wx refuses to start a timer
            #: anywhere but the main thread: the bare `CallLater` raised, the
            #: `except` below logged "ROM check failed", and this dialog had
            #: never once been shown by any release.  `CallAfter` is the one
            #: wx call that is safe from another thread, and it runs
            #: `CallLater` where a timer may be started -- as NVDA's own
            #: `core.callLater` does.
            wx.CallAfter(wx.CallLater, _RENDEZVOUS_MS, self._askCombined)
        except Exception:
            log.error("outSPOKEN: ROM check failed", exc_info=True)

    def _askCombined(self):
        """One dialog for every add-on that registered, however many that is.

        Every add-on schedules this and exactly one of them draws, so this
        code has to be identical in each -- it is duplicated, not shared,
        because they are separate add-ons in separate repositories and cannot
        import one another.
        """
        try:
            missing = _missing_engines()
            if not missing:
                return
            if not _leads_the_dialog():
                log.info("outSPOKEN: another add-on is showing the dialog")
                return
            log.info("outSPOKEN: combined dialog for %d add-on(s): %s"
                     % (len(missing),
                        ", ".join(m["folder"] for m in missing)))
            wx.CallAfter(self._ask, missing)
        except Exception:
            log.error("outSPOKEN: combined dialog failed", exc_info=True)

    def _ask(self, missing):
        """Ask once, about all of them, and honour the answer for all of them.

        `missing` is the shared registry: one entry per add-on that has no
        engine. Passing a list rather than a folder is what turns "Tiger has
        no engine, and nothing about the other two" into one honest question.

        The style is `wx.YES_NO | wx.CANCEL`. It was `YES_NO_CANCEL`, which
        wxWidgets has in C++ and wxPython does not, so this raised
        AttributeError every single time and the dialog had never once appeared
        in any release of either add-on. It presented as nothing happening --
        which is also what a missing add-on, a suppressed reminder and a
        too-early timer all look like, so it was blamed on each of those in
        turn. A user's log gave it up in one line.
        """
        try:
            answer = gui.messageBox(_combined_message(missing), _DIALOG_TITLE,
                                    wx.YES_NO | wx.CANCEL | wx.ICON_INFORMATION)
            if answer == wx.YES:
                os.startfile(_folder_to_open(missing))
            elif answer == wx.NO:
                # "Do not ask again" was answered about all of them, so it is
                # recorded for all of them. Asking three times about a question
                # already declined is the thing being fixed.
                for m in missing:
                    try:
                        with open(os.path.join(m["folder"], _MARKER), "w") as f:
                            f.write("Delete this file to be asked about the "
                                    "engine again.\n")
                    except OSError:
                        log.error("outSPOKEN: could not write %s in %s"
                                  % (_MARKER, m["folder"]), exc_info=True)
            # wx.CANCEL, and closing the dialog, both leave no marker, so the
            # question comes back next start-up. That is the default on
            # purpose: the alternative is a synthesizer the user cannot find
            # and has no way to be told about.
        except Exception:
            log.error("outSPOKEN: could not open the ROM folder", exc_info=True)
