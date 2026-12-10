"""Checks the heart (companion/likes.py) against a stand-in for Spotify's Web API, and how the
record carries it (live.py: art + 1024 x state, only for addons that said CAPS 1).
Run with the companion's Python:  companion\\.venv\\Scripts\\python.exe tools\\test_likes.py
"""
import json
import os
import shutil
import struct
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "companion"))

import likes  # noqa: E402
import live as live_mod  # noqa: E402
import tga  # noqa: E402
from likes import NO, NO_SONG, UNKNOWN, YES  # noqa: E402
from spotify import Player  # noqa: E402
from web import SpotifyError  # noqa: E402


class FakeWeb:
    def __init__(self):
        self.signed = True
        self.playing = []      # what now_playing answers, in turn (the last one repeats)
        self.liked = set()
        self.calls = []
        self.fail_set = False

    def signed_in(self):
        return self.signed

    def now_playing(self):
        self.calls.append("now")
        uri, name = self.playing[0] if len(self.playing) == 1 else self.playing.pop(0)
        return (uri, None, None, f"{name}\tSomeone" if name else None)

    def is_liked(self, uri):
        self.calls.append("contains")
        return uri in self.liked

    def set_liked(self, uri, liked):
        self.calls.append("save" if liked else "remove")
        if self.fail_set:
            raise SpotifyError(403, "http", "Forbidden")
        (self.liked.add if liked else self.liked.discard)(uri)


class FakeLive:
    def __init__(self):
        self.like = UNKNOWN
        self.published = []

    def set_like(self, like, publish=True):
        self.like = like
        if publish:
            self.published.append(like)


class Timers:
    """Stand-in for threading.Timer: run by hand."""
    def __init__(self):
        self.due = []

    def __call__(self, seconds, fn, args):
        timers = self

        class T:
            daemon = False

            def start(self):
                timers.due.append((fn, args))
        return T()

    def run(self):
        due, self.due = self.due, []
        for fn, args in due:
            fn(*args)
        return len(due)


def settle(lk, timers=None, rounds=10):
    """Let the worker finish, running retry timers as they come."""
    for _ in range(rounds):
        deadline = time.time() + 2
        while not lk.jobs.empty() and time.time() < deadline:
            time.sleep(0.01)
        time.sleep(0.05)
        if not (timers and timers.run()):
            return


failures = 0


def check(label, cond, detail=""):
    global failures
    print(("OK   " if cond else "FAIL ") + label + ("" if cond else f"  ({detail})"))
    failures += not cond


def setup(spotify=True):
    web, lv, timers = FakeWeb(), FakeLive(), Timers()
    lk = likes.Likes(web, lv, lambda m: None, lambda: spotify, delay=timers)
    return web, lv, timers, lk


# a song change: the Web API still names the last song twice, then catches up
web, lv, timers, lk = setup()
web.playing = [("spotify:track:old", "Old Song"), ("spotify:track:old", "Old Song"), ("spotify:track:new", "New Song")]
web.liked = {"spotify:track:new"}
lv.like = YES
lk.song_changed("New Song")
check("a song change clears the heart at once, without a record of its own", lv.like == UNKNOWN and lv.published == [])
settle(lk, timers)
check("...then asks until Spotify names the same song, and shows it's liked", lv.like == YES and lk.uri == "spotify:track:new",
      f"{lv.like} {lk.uri} {web.calls}")
check("...with one 'contains' call", web.calls.count("contains") == 1, web.calls)

# titles never agree: after a few tries Spotify's answer is taken
web, lv, timers, lk = setup()
web.playing = [("spotify:track:x", "Song (Remastered)")]
lk.song_changed("Song")
settle(lk, timers)
check("titles that never agree: Spotify's song is used after the tries", lk.uri == "spotify:track:x" and lv.like == NO,
      f"{lk.uri} {lv.like} {web.calls}")
check("...asking no more than TRIES times", web.calls.count("now") == likes.TRIES, web.calls)

# a song change while a check waits: the old one is dropped
web, lv, timers, lk = setup()
web.playing = [("spotify:track:a", "A")]
lk.song_changed("A")
lk.song_changed("B")
web.playing = [("spotify:track:b", "B")]
web.liked = {"spotify:track:a"}
settle(lk, timers)
check("a check for an earlier song is dropped", lk.uri == "spotify:track:b" and lv.like == NO, f"{lk.uri} {lv.like}")

# clicking: swap from what's shown
web, lv, timers, lk = setup()
web.playing = [("spotify:track:s", "S")]
web.liked = {"spotify:track:s"}
lk.song_changed("S")
settle(lk, timers)
web.calls.clear()
lk.want(None)
settle(lk)
check("swap on a liked song removes it", lv.like == NO and "spotify:track:s" not in web.liked and web.calls == ["remove"], web.calls)
lk.want(True)
settle(lk)
check("LK 1 saves it", lv.like == YES and "spotify:track:s" in web.liked)

# clicking before the check has answered: asks Spotify first
web, lv, timers, lk = setup()
web.playing = [("spotify:track:q", "Q")]
web.liked = {"spotify:track:q"}
lk.song_changed("Q")     # (its check waits on a timer that isn't run)
lk.want(None)
settle(lk)
check("swap before the check: asks whether it's liked, then swaps", lv.like == NO and web.calls == ["now", "contains", "remove"],
      web.calls)

# Spotify refuses: the real state goes back
web, lv, timers, lk = setup()
web.playing = [("spotify:track:f", "F")]
lk.song_changed("F")
settle(lk, timers)
web.fail_set = True
lv.like = YES            # (as the game would show it after the click)
lk.want(True)
settle(lk, timers)
check("a refused save puts the real state back", lv.like == NO, lv.like)

# can't: not Spotify, not connected, a local file
web, lv, timers, lk = setup(spotify=False)
web.playing = [("spotify:track:n", "N")]
lk.song_changed("N")
settle(lk, timers)
check("not Spotify: no calls, nothing shown", web.calls == [] and lv.like == UNKNOWN, web.calls)
web, lv, timers, lk = setup()
web.signed = False
lk.song_changed("N")
lk.want(True)
settle(lk, timers)
check("Spotify not connected: no calls", web.calls == [] and lv.like == UNKNOWN, web.calls)
web, lv, timers, lk = setup()
web.playing = [("spotify:local:Artist:Album:Track:200", "Track")]
lk.song_changed("Track")
settle(lk, timers)
check("a local file can't be liked: nothing shown, no 'contains'", lv.like == UNKNOWN and "contains" not in web.calls, web.calls)

# playing again after a while looks afresh
web, lv, timers, lk = setup()
web.playing = [("spotify:track:r", "R")]
lk.song_changed("R")
settle(lk, timers)
web.liked = {"spotify:track:r"}
lk.resumed()
settle(lk, timers)
check("played again soon after: no new check", lv.like == NO)
lk.checked -= likes.STALE + 1
lk.resumed()
settle(lk, timers)
check("played again after a minute: checked afresh (liked in Spotify meanwhile)", lv.like == YES)

# paused a while: Spotify's web side names no song. The game is told (it says to press play)...
web, lv, timers, lk = setup()
web.playing = [(None, None)]
web.liked = {"spotify:track:p"}
lk.song_changed("P")
settle(lk, timers)
check("Spotify names no song: the game hears NO_SONG after the tries", lv.like == NO_SONG and "contains" not in web.calls,
      f"{lv.like} {web.calls}")
web.calls.clear()
lk.want(None)
settle(lk, timers)
check("...a click meanwhile changes nothing", lv.like == NO_SONG and web.calls == ["now"], web.calls)
# ...and playing looks again at once, however recent the last look
web.playing = [("spotify:track:p", "P")]
lk.checked = time.time()
lk.resumed()
settle(lk, timers)
check("...then playing finds the song", lv.like == YES and lk.uri == "spotify:track:p", f"{lv.like} {lk.uri}")


# -- the record: art + 1024 x heart, only for addons that said CAPS 1 --
def read_number(path):
    with open(path, "rb") as f:
        head = f.read(18)
    w, h = struct.unpack("<HH", head[12:16])
    return tga.number_value(w, h)


tmp = tempfile.mkdtemp()
try:
    lv = live_mod.Live(tmp, "", lambda m: None)
    lv.ensure_pools()
    lv.hello(77, 0, 1, 1, 1, 100)
    lv.player = Player(available=True, key="k", title="T", artist="A", duration=100, playing=True, sample=time.time())
    lv.publish()
    art = read_number(lv.path(f"r{lv.record}_0"))
    lv.set_like(YES)
    check("without CAPS, the heart isn't sent (an older addon would take it for a picture)",
          art == lv.art and read_number(lv.path(f"r{lv.record}_0")) == lv.art)
    before = lv.record
    lv.set_caps(1)
    v = [read_number(lv.path(f"r{lv.record}_{f}")) for f in range(7)]
    check("CAPS 1 with a heart known: a record goes out at once, art + 2048", lv.record > before and v[0] == lv.art + 2048, v)
    check("...and its checksum covers it", (sum(v[:6]) + 77) % 4096 == v[6])
    before = lv.record
    lv.set_like(NO)
    check("a new heart publishes", lv.record > before and read_number(lv.path(f"r{lv.record}_0")) == lv.art + 1024)
    before = lv.record
    lv.set_like(NO)
    check("the same heart again: nothing sent", lv.record == before)
    lv.player = Player(available=True)
    lv.publish()
    check("nothing playing: art 0, no heart", read_number(lv.path(f"r{lv.record}_0")) == 0)

    # the app's start number, in the view field (how the game sees an update has finished)
    check("with CAPS: the view carries this start's number (x 1024)", read_number(lv.path(f"r{lv.record}_5")) == lv.view + 1024 * lv.boot)
    state = os.path.join(tmp, "session.json")
    starts = []
    for i in range(4):
        app = live_mod.Live(tmp, "", lambda m: None, state_path=state)
        app.ensure_pools()
        if i == 0:
            app.hello(78, 0, 1, 1, 1, 100)
        else:
            app.restore_session()
        app.player = Player(available=True, key="k", title="T", artist="A", duration=100, playing=True, sample=time.time())
        if i == 0:
            app.publish()
            check("CAPS 1 publishes at once, even with no heart known", app.record > 0 and read_number(app.path(f"r{app.record}_5")) // 1024 == 0)
            before = app.record
            app.set_caps(1)
            check("...a record with the start number", app.record > before and read_number(app.path(f"r{app.record}_5")) // 1024 == app.boot)
        else:
            app.publish()
        starts.append(app.boot)
    check("each start of the app has a new number, 1-3 in turn", starts == [1, 2, 3, 1], starts)
    before = app.record
    app.update_failed()
    check("an update that failed: a record at once, with start 0", app.record > before and read_number(app.path(f"r{app.record}_5")) // 1024 == 0)
    app.publish()
    check("...and so for a while", read_number(app.path(f"r{app.record}_5")) // 1024 == 0)
    app.update_started()
    app.publish()
    check("...until the game asks again", read_number(app.path(f"r{app.record}_5")) // 1024 == app.boot)
    app.update_failed()
    app.failed_until = time.time() - 1
    app.publish()
    check("...or a minute has passed", read_number(app.path(f"r{app.record}_5")) // 1024 == app.boot)
    with open(state, encoding="utf-8") as f:
        d = json.load(f)
    d.pop("boot")
    with open(state, "w", encoding="utf-8") as f:
        json.dump(d, f)
    app = live_mod.Live(tmp, "", lambda m: None, state_path=state)
    app.restore_session()
    check("after an app from before 0.3.1 (it numbered nothing: 0): 1", app.boot == 1, app.boot)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("ALL PASSED" if not failures else f"{failures} FAILED")
sys.exit(1 if failures else 0)
