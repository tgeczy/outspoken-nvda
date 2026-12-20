# -*- coding: utf-8 -*-
"""Where an index is reported: on which side of its audio, and when.

An index is how NVDA hangs a callback on a point in the speech: the say-all
cursor, its own spelling-error sound, an add-on's earcon.  Until 2.0 this
driver reported every index it had collected before it rendered the run,
which put an earcon over the start of the words it was meant to follow.
Now an index goes on the audio queue on the side of the run's audio that
its place in the sequence says, and the feeder reports it when playback
reaches it -- the way NVDA's own eSpeak driver reports its markers.  No
outSPOKEN engine breathes, so unlike Panthera there is no checkbox and no
other mode.

The first half drives the render loop on a bare driver with a stand-in
engine that renders silence sized to the text, ten milliseconds a
character, so a test can tell which audio an index landed beside.  The
second half drives the feeder against the fake player, which keeps NVDA's
`onDone` timing.
"""
import queue
import threading
import time

import pytest

import nvwave
import synthDriverHandler
import outspoken
from outspoken import SynthDriver, _silence16


#: One second of audio per hundred characters.
MS_PER_CHAR = 10


class _Engine(object):
    """What `_flush` asks of an engine, answered with silence."""

    def __init__(self):
        self.pending = b""
        self.cancelled = False
        self.calls = []

    def numbers(self, mode):
        self.calls.append(("numbers", mode))

    def settings(self, rate, pitch, inflection):
        self.calls.append(("settings", rate, pitch, inflection))

    def apply(self, radj, padj):
        self.calls.append(("apply", radj, padj))

    def volume(self, percent, vadj):
        self.calls.append(("volume", percent, vadj))

    def translate(self, text):
        return text.encode("mac_roman", "replace")

    def speak_start(self, prepared):
        self.cancelled = False
        frames = int(22254 * MS_PER_CHAR * len(prepared) / 1000)
        self.pending = bytes([0x80]) * frames
        return bool(frames)

    def pull(self):
        piece, self.pending = self.pending, b""
        return b"" if self.cancelled else piece

    def cancel(self):
        self.cancelled = True

    def widen(self, pcm8):
        return bytes(len(pcm8) * 2)


def _bare(player=None):
    """A driver with only the parts the render loop and the feeder touch."""
    d = SynthDriver.__new__(SynthDriver)
    d._queue = outspoken.WorkQueue(d._cancelCount)
    d._audioQueue = queue.Queue()
    d._stopped = False
    d._cancels = 0
    d._audioOut = False
    d._numberWords = True
    d._rate = d._pitch = d._inflection = 50
    d._volume = 100
    d._nSpoken = d._nEmpty = 0
    d._lastReport = 0.0
    d._player = player if player is not None else nvwave.WavePlayer()
    d._markLock = threading.Lock()
    d._marks = []
    d._markGen = 0
    d._fedBytes = d._playedBytes = 0
    d._playerTakesOnDone = d._probeOnDone()
    d._engineRef = _Engine()
    d._sync = lambda: d._engineRef
    return d


def _drain(q):
    out = []
    while True:
        try:
            out.append(q.get_nowait())
        except queue.Empty:
            return out


def _shape(items):
    """The audio queue as (kind, value): audio reduced to its length in
    bytes, and the generation tag dropped, so an assertion can say "the
    first part's audio" and mean it."""
    out = []
    for item in items:
        if item[0] == "audio":
            out.append(("audio", len(item[1])))
        else:
            out.append((item[0], item[1]))
    return out


def _run(d, items, timeout=3.0):
    """Render one sequence on the worker's loop and return the audio queue
    as `_shape` sees it, ending with the completion item."""
    d._queue.put((list(items), time.perf_counter()))
    worker = threading.Thread(target=d._render)
    worker.start()
    got = []
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        try:
            got.append(d._audioQueue.get(timeout=0.05))
        except queue.Empty:
            continue
        if got[-1][0] == "done":
            break
    d._queue.put(None)
    worker.join(timeout=2.0)
    assert not worker.is_alive(), "the render loop did not stop"
    return _shape(got)


def _ms(n_chars):
    return len(_silence16(MS_PER_CHAR * n_chars))


#: The shape the Earcons and Speech Rules add-on sends, and the shape NVDA's
#: own spelling-error sound takes when a break follows it: a callback after
#: some words, then a pause for the sound, then the rest.
EARCON = [("text", "first part "), ("index", 7), ("break", 250),
          ("text", "second part")]


# -- the render loop: which side of the audio an index lands on ------------

def test_an_index_before_a_break_follows_the_words_before_it():
    out = _run(_bare(), EARCON)
    assert out == [("audio", _ms(11)), ("index", 7),
                   ("audio", len(_silence16(250))), ("audio", _ms(11)),
                   ("done", None)], out


def test_an_index_with_text_on_both_sides_stays_at_the_head():
    """Its position in the audio is not known without the engine's help --
    the `[[sync]]` callback the host does not yet install -- so it is
    reported where it always was.  The day the host can say where it got
    to, this is the test to change."""
    out = _run(_bare(), [("text", "a "), ("index", 7), ("text", "b")])
    assert out == [("index", 7), ("audio", _ms(3)), ("done", None)], out


def test_a_head_index_precedes_the_run_and_an_end_index_follows_it():
    """NVDA's say-all puts an index at the start of a line and its manager
    one at the end of every utterance; the first keeps say-all a line
    ahead, the second is what asks for the next utterance, and each is
    reported where it belongs."""
    out = _run(_bare(), [("index", 1), ("text", "The rain in Spain."),
                         ("index", 2)])
    assert out == [("index", 1), ("audio", _ms(18)), ("index", 2),
                   ("done", None)], out


def test_indexes_with_no_words_are_reported_and_the_utterance_completes():
    out = _run(_bare(), [("index", 3), ("text", "  "), ("index", 4)])
    assert out == [("index", 3), ("index", 4), ("done", None)], out


def test_spelling_makes_each_character_its_own_utterance():
    out = _run(_bare(), [("spell", True), ("text", "h"), ("text", "i"),
                         ("spell", False), ("text", "there")])
    assert out == [("audio", _ms(1)), ("audio", _ms(1)), ("audio", _ms(5)),
                   ("done", None)], out


def test_a_cancel_mid_render_abandons_the_rest_and_loses_no_index():
    """The cancel lands *during* the render of the first part -- the real
    case -- so that audio is tagged stale, the rest of the sequence is not
    rendered, and the index that trailed the first part still goes out."""
    d = _bare()
    eng = d._engineRef
    pull = eng.pull

    def cancelledMidRender():
        d._cancels += 1                 # cancel() arrived while rendering
        return pull()
    eng.pull = cancelledMidRender
    d._queue.put((list(EARCON), time.perf_counter()))
    worker = threading.Thread(target=d._render)
    worker.start()
    time.sleep(0.3)
    d._queue.put(None)
    worker.join(timeout=2.0)
    raw = _drain(d._audioQueue)
    assert [v for k, v, *_ in raw if k == "index"] == [7]
    live = [(k, len(v)) for k, v, *t in raw if k == "audio" and t[0] == d._cancels]
    assert not live, "audio from the cancelled run would play: %r" % (live,)
    assert not any(k == "audio" and len(v) == len(_silence16(250))
                   for k, v, *_ in raw), "the break after the cancel was queued"


def test_a_cancel_while_the_text_is_prepared_abandons_it_too():
    """outspoken-speech#9: the cancel lands while the worker is preparing the
    run -- settings, apply, volume, translate are ctypes calls that let NVDA's
    main thread in, so that is where a keystroke's cancel() tends to land.
    `_flush` used to read the cancel count afresh after them, render the
    whole run under the *new* count, and the feeder then played the line the
    user had just cancelled."""
    d = _bare()
    eng = d._engineRef
    translate = eng.translate

    def cancelledWhilePrepared(text):
        d._cancels += 1                 # cancel() arrived during preparation
        return translate(text)
    eng.translate = cancelledWhilePrepared
    d._queue.put((list(EARCON), time.perf_counter()))
    worker = threading.Thread(target=d._render)
    worker.start()
    time.sleep(0.3)
    d._queue.put(None)
    worker.join(timeout=2.0)
    raw = _drain(d._audioQueue)
    live = [(k, len(v)) for k, v, *t in raw if k == "audio" and t[0] == d._cancels]
    assert not live, "the cancelled line would play: %r" % (live,)
    assert [v for k, v, *_ in raw if k == "index"] == [7], "its index must still be reported"


# -- the feeder: when a mark is reported --------------------------------------

class _Reports(object):
    """Timestamps of every index reported, in order."""

    def __init__(self, monkeypatch):
        self.seen = []
        original = outspoken.synthIndexReached.notify

        def notify(**k):
            self.seen.append((time.perf_counter(), k.get("index")))
            original(**k)
        monkeypatch.setattr(outspoken.synthIndexReached, "notify", notify)


def _feed(d, items):
    for item in items:
        d._audioQueue.put(item)
    d._audioQueue.put(None)
    t0 = time.perf_counter()
    d._feed()
    return t0


#: Four tenths of a second of audio: long enough that being fed and being
#: heard are visibly different moments.
AUDIO = _silence16(400)


def test_a_mark_is_reported_when_its_audio_has_played(monkeypatch):
    r = _Reports(monkeypatch)
    d = _bare()
    t0 = _feed(d, [("audio", AUDIO, 0), ("index", 5), ("done", None)])
    assert [i for _t, i in r.seen] == [5]
    at = r.seen[0][0] - t0
    # The fake device starts a stream 120 ms after its first feed and the
    # audio lasts 400 ms, so the mark is due at 520 ms at the earliest.
    assert at >= 0.50, "reported %.0f ms in, before the audio ended" % (at * 1000)


def test_a_mark_with_nothing_playing_is_reported_at_once(monkeypatch):
    r = _Reports(monkeypatch)
    d = _bare()
    t0 = _feed(d, [("index", 9), ("done", None)])
    assert [i for _t, i in r.seen] == [9]
    assert r.seen[0][0] - t0 < 0.05


class _PlayerWithoutCallbacks(nvwave.WavePlayer):
    """NVDA's player as it was before it could say when a chunk had played."""

    def feed(self, data):
        nvwave.WavePlayer.feed(self, data)


def test_a_mark_never_waits_on_a_player_that_cannot_call_back(monkeypatch):
    """The manifest admits NVDA older than the callback.  There a mark is
    reported the moment it is dequeued -- what every index did before --
    and never lost."""
    r = _Reports(monkeypatch)
    d = _bare(player=_PlayerWithoutCallbacks())
    assert not d._playerTakesOnDone
    t0 = _feed(d, [("audio", AUDIO, 0), ("index", 5), ("done", None)])
    assert [i for _t, i in r.seen] == [5]
    assert r.seen[0][0] - t0 < 0.45


def test_every_mark_is_reported_before_the_utterance_is_declared_done(monkeypatch):
    r = _Reports(monkeypatch)
    done = []
    original = outspoken.synthDoneSpeaking.notify

    def notify(**k):
        done.append((time.perf_counter(), [i for _t, i in r.seen]))
        original(**k)
    monkeypatch.setattr(outspoken.synthDoneSpeaking, "notify", notify)
    d = _bare()
    _feed(d, [("audio", AUDIO, 0), ("index", 1), ("audio", AUDIO, 0),
              ("index", 2), ("done", None)])
    assert done and done[0][1] == [1, 2], \
        "done was declared with %r reported" % (done[0][1],)


def test_marks_are_reported_in_order_and_each_after_its_own_audio(monkeypatch):
    r = _Reports(monkeypatch)
    d = _bare()
    t0 = _feed(d, [("audio", AUDIO, 0), ("index", 1), ("audio", AUDIO, 0),
                   ("index", 2), ("done", None)])
    assert [i for _t, i in r.seen] == [1, 2]
    first, second = (t - t0 for t, _i in r.seen)
    assert first >= 0.50 and second >= 0.90, (first, second)
    assert second - first >= 0.30, "the second mark did not wait for its audio"


def test_stale_audio_is_dropped_by_the_feeder(monkeypatch):
    """A piece rendered under a cancel count that has since moved on was
    put after cancel() drained the queue; it must not sound."""
    d = _bare()
    d._cancels = 3
    _feed(d, [("audio", AUDIO, 2), ("audio", AUDIO, 3), ("done", None)])
    assert d._player.fed == 1 and d._player.bytes == len(AUDIO)


def test_a_cancel_drops_held_marks_and_retires_their_callbacks(monkeypatch):
    """After cancel() the device holds nothing of ours, so a callback from
    the audio it threw away must not count against what comes next."""
    r = _Reports(monkeypatch)
    d = _bare()
    d._feedPiece(AUDIO)
    d._markReached(4)
    assert d._marks and not r.seen
    old = d._markGen
    d._resetMarks()                     # what cancel() does
    assert not d._marks and d._fedBytes == 0 and d._playedBytes == 0
    d._played(old, len(AUDIO))          # the retired callback arriving late
    assert d._playedBytes == 0, "a stale callback moved the played count"
    assert not r.seen, "a cancelled mark was reported"


def test_the_drain_reports_whatever_a_silent_device_left_behind(monkeypatch):
    """A player that never calls back still loses no index."""
    r = _Reports(monkeypatch)
    d = _bare()
    d._fedBytes = len(AUDIO)
    d._markReached(6)
    assert d._marks == [(len(AUDIO), 6)]
    d._marksDrained()
    assert [i for _t, i in r.seen] == [6]
    assert d._fedBytes == 0 and d._playedBytes == 0 and not d._marks


# -- a cancel in the instant after the worker takes an item ----------------

def test_an_item_taken_just_before_a_cancel_is_not_spoken_after_it():
    """The worker took a sequence from the queue and only then read the
    cancel count (panthera-speech#51, the same class).  cancel() counts first
    and empties the queue afterwards, so in between the worker could take a
    line queued BEFORE the cancel and stamp it with the new count: the line
    before was spoken after the interruption, in front of what the user had
    asked for.  A queue whose get() has the key press land as soon as it has
    returned an item."""
    d = _bare()
    d._engine = None
    spoken = []
    start = d._engineRef.speak_start
    d._engineRef.speak_start = lambda prepared: (spoken.append(prepared), start(prepared))[1]
    take = d._queue.get
    state = {"armed": True}

    def get(*a, **k):
        item = take(*a, **k)
        if state["armed"] and item is not None:
            state["armed"] = False
            d.cancel()                  # the key press lands here
            d._queue.put(([("text", "the new line")], time.perf_counter()))
            d._queue.put(None)
        return item
    d._queue.get = get
    d._queue.put(([("text", "the line before"), ("index", 1)], time.perf_counter()))
    d._render()
    assert spoken == [b"the new line"]


# ---------------------------------------------------------------------------
# outspoken-speech#21: an utterance that fails still owes NVDA its indexes.
#
# NVDA's speech manager pushes the next utterance when the LAST index of the
# current one comes back, and nothing else will do: a sequence that failed --
# the host refusing the text, the engine not opening -- used to report its
# completion and none of its indexes, and speech then waited for a key press.
# Each index is owed exactly once, in order, before the completion.
# ---------------------------------------------------------------------------

def _boom(*a, **k):
    raise RuntimeError("osp_engine_translate failed: -3")


def _indexes(shape):
    return [v for k, v in shape if k == "index"]


def test_a_failed_first_render_still_reports_its_end_index():
    """The issue's own case: `translate` raises on the only run."""
    d = _bare()
    d._engineRef.translate = _boom
    out = _run(d, [("text", "hi"), ("index", 9)])
    assert out == [("index", 9), ("done", None)], out


def test_a_failure_after_some_speech_reports_every_index_once():
    """The first part is spoken and its indexes reported; the second part's
    render fails.  The three indexes arrive once each, in order -- none
    twice, which a blanket "report them all again" would do."""
    d = _bare()
    start = d._engineRef.speak_start
    calls = []

    def secondFails(prepared):
        calls.append(prepared)
        if len(calls) == 2:
            raise RuntimeError("osp_engine_speak_start failed: -1")
        return start(prepared)
    d._engineRef.speak_start = secondFails
    out = _run(d, [("index", 1), ("text", "first part"), ("index", 2),
                   ("break", 250), ("text", "second"), ("index", 3)])
    assert _indexes(out) == [1, 2, 3], out
    assert out[-1] == ("done", None), out
    assert out[:3] == [("index", 1), ("audio", _ms(10)), ("index", 2)], out


def test_a_failure_while_pulling_reports_the_tail_index():
    """`_flush` had already taken the run's indexes off the list when the
    pull raised, so the one that follows the words was lost with it."""
    d = _bare()

    def pull():
        raise RuntimeError("the host went away")
    d._engineRef.pull = pull
    out = _run(d, [("index", 1), ("text", "words"), ("index", 2)])
    assert out == [("index", 1), ("index", 2), ("done", None)], out


def test_an_engine_that_will_not_open_still_reports_every_index():
    """No ROM, or a host that refused to start: `_sync` answers None for
    every utterance until the voice changes, and each one still completes."""
    d = _bare()
    d._sync = lambda: None
    out = _run(d, [("index", 1), ("text", "a"), ("index", 2), ("break", 100),
                   ("text", "b"), ("index", 3)])
    assert out == [("index", 1), ("index", 2), ("index", 3),
                   ("done", None)], out


def test_a_failure_choosing_the_voice_does_not_end_the_worker():
    """`_sync` ran outside the `try`, so an exception in it ended the render
    thread: every later utterance queued into nothing until the synthesizer
    was reloaded.  The failed one reports its index; the next one speaks."""
    d = _bare()
    eng = d._engineRef
    state = {"n": 0}

    def sync():
        state["n"] += 1
        if state["n"] == 1:
            raise RuntimeError("osp_engine_select failed")
        return eng
    d._sync = sync
    d._queue.put(([("text", "lost"), ("index", 4)], time.perf_counter()))
    d._queue.put(([("text", "heard"), ("index", 5)], time.perf_counter()))
    worker = threading.Thread(target=d._render)
    worker.start()
    time.sleep(0.4)
    alive = worker.is_alive()
    d._queue.put(None)
    worker.join(timeout=2.0)
    out = _shape(_drain(d._audioQueue))
    assert alive, "the render loop died of one utterance"
    assert out == [("index", 4), ("audio", _ms(5)), ("index", 5),
                   ("done", None)], out


def test_a_fault_that_repeats_is_not_logged_once_per_line(monkeypatch):
    """A failed utterance completes at once, so say-all moves on at once: a
    fault that repeats -- a host that refuses every text -- would write a
    traceback per line as fast as NVDA can send them.  The first is logged
    whole; the rest are counted and said every few seconds.  (Found by
    review of the fix for #21.)"""
    d = _bare()
    d._engineRef.translate = _boom
    logged = []
    monkeypatch.setattr(outspoken.log, "error",
                        lambda *a, **k: logged.append(a[0]), raising=False)
    for n in range(40):
        d._queue.put(([("text", "line"), ("index", n)], time.perf_counter()))
    worker = threading.Thread(target=d._render)
    worker.start()
    time.sleep(0.5)
    d._queue.put(None)
    worker.join(timeout=2.0)
    out = _shape(_drain(d._audioQueue))
    assert _indexes(out) == list(range(40)), "every line still completes"
    assert logged == ["outSPOKEN: speech failed"], logged


def test_a_different_fault_is_logged_at_once_and_the_count_stays_with_its_own(monkeypatch):
    """The limiter is for the same fault repeating.  A different one inside
    the same few seconds is news, and keeps its traceback; and what was
    counted of the first is said of the first, then -- not carried along and
    pinned on whatever fails next.  (Found by the review of the limiter.)"""
    d = _bare()
    errors, warnings = [], []
    monkeypatch.setattr(outspoken.log, "error",
                        lambda *a, **k: errors.append((a[0], k.get("exc_info"))), raising=False)
    monkeypatch.setattr(outspoken.log, "warning",
                        lambda *a, **k: warnings.append(a[0]), raising=False)

    def fail(error):
        try:
            raise error
        except Exception:
            d._speechFailed()
    for _ in range(4):
        fail(RuntimeError("the host refused the text"))
    fail(ValueError("something else entirely"))
    assert [text for text, _ in errors] == ["outSPOKEN: speech failed",
                                            "outSPOKEN: speech failed"], errors
    assert all(info for _, info in errors), "a failure was logged without its traceback"
    assert warnings == ["outSPOKEN: the last speech failure (RuntimeError: the host "
                        "refused the text) happened 3 more times"], warnings
    # The count went with its fault: the next report carries none of it.
    fail(ValueError("something else entirely"))
    d._lastFaultLogged -= 10.0
    fail(ValueError("something else entirely"))
    assert errors[-1][0] == "outSPOKEN: speech failed, 1 more times since the last report"


def test_a_cancelled_sequence_reports_no_index_it_never_reached():
    """What the failure path must not turn into: after a cancel, the indexes
    of the part that was never reached are not NVDA's to hear about -- it
    has moved on, and a stale index is at best a debug line.  Only the one
    already collected goes out, as before."""
    d = _bare()
    eng = d._engineRef
    pull = eng.pull

    def cancelledMidRender():
        d._cancels += 1
        return pull()
    eng.pull = cancelledMidRender
    d._queue.put(([("text", "first part "), ("index", 7), ("break", 250),
                   ("text", "second part"), ("index", 8)],
                  time.perf_counter()))
    worker = threading.Thread(target=d._render)
    worker.start()
    time.sleep(0.3)
    d._queue.put(None)
    worker.join(timeout=2.0)
    assert _indexes(_shape(_drain(d._audioQueue))) == [7]


def test_terminate_takes_the_driver_off_the_configuration_save():
    """NVDA registers every driver's saveSettings for the configuration save
    and takes it away in Driver.terminate(), which this driver never called:
    a synthesizer NVDA had switched away from stayed registered.  The
    registration goes; nothing is saved from here, because when a profile
    switches synthesizers the new profile is already the active one."""
    d = _bare()
    d._engine = None
    d._worker = threading.Thread(target=lambda: None)
    d._worker.start()
    calls = []
    d._unregisterConfigSaveAction = lambda: calls.append("unregister")
    d.saveSettings = lambda: calls.append("save")
    d.terminate()
    assert calls == ["unregister"]
