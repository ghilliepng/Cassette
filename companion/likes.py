"""Liking the song that's playing (Spotify's Liked Songs): the heart on the player.

Windows' media controls say a song's title, not which Spotify track it is, so after each song
change Spotify's Web API is asked what's playing (it can lag a moment behind the change: it's
asked again a few times until the titles agree) and whether that track is liked. The answer
goes to the game with the next record (Live.like): UNKNOWN (don't know yet, or can't: not
Spotify, Spotify not connected, a local file), NO, YES, or NO_SONG: Spotify's web side names
no song (it often doesn't while paused): the game says to press play, and playing looks again.

Two Web API calls per song change, none while nothing changes. A song liked or unliked in
Spotify itself shows when the song next changes, or when it's played again after a minute.
"""
import queue
import threading
import time

from web import SpotifyError

UNKNOWN, NO, YES, NO_SONG = 0, 1, 2, 3
FIRST_LOOK = 0.6     # seconds after a song change before asking (Spotify's web side lags a little)
RETRY = 0.8          # seconds between asks while the Web API still names the previous song
TRIES = 5
STALE = 60           # seconds: playing again after this long checks the song afresh


def _likeable(uri):
    return bool(uri) and uri.split(":")[1:2] in (["track"], ["episode"])


class Likes:
    def __init__(self, web, live, log, is_spotify, delay=threading.Timer):
        self.web, self.live, self.log, self.is_spotify = web, live, log, is_spotify
        self.delay = delay           # (tests run the timers by hand)
        self.lock = threading.Lock()
        self.gen = 0                 # bumped by every song change: checks for older songs are dropped
        self.title = ""              # the song Windows says is playing
        self.uri = None              # the Spotify track that is, once known
        self.checked = 0.0           # time.time() of the last answer
        self.jobs = queue.Queue()
        threading.Thread(target=self._run, daemon=True, name="likes").start()

    def usable(self):
        return self.is_spotify() and self.web.signed_in()

    # -- news from the music app and the game --
    def song_changed(self, title):
        """Another song (or none). Call before the record for it goes out, so it carries UNKNOWN
        rather than the last song's heart."""
        with self.lock:
            self.gen += 1
            self.title, self.uri = title or "", None
            gen = self.gen
        self.live.set_like(UNKNOWN, publish=False)
        if title and self.usable():
            self._later(FIRST_LOOK, ("check", gen, 0))

    def resumed(self):
        """Played again: if the heart is old news, look again (it may have been liked in Spotify),
        and if Spotify named no song (paused), it may now."""
        with self.lock:
            unknown = self.uri is None
        if self.title and self.usable() and (unknown or time.time() - self.checked > STALE):
            self.recheck()

    def recheck(self):
        """Spotify connected or disconnected, the music app changed, or the game reconnected."""
        with self.lock:
            self.uri = None
            gen, title = self.gen, self.title
        if not self.usable():
            self.live.set_like(UNKNOWN)
        elif title:
            self.jobs.put(("check", gen, 0))

    def want(self, liked=None):
        """LK from the game: like (True), unlike (False) or swap (None) the song playing."""
        self.jobs.put(("set", liked))

    # -- the worker --
    def _later(self, seconds, job):
        t = self.delay(seconds, self.jobs.put, (job,))
        t.daemon = True
        t.start()

    def _run(self):
        while True:
            job = self.jobs.get()
            try:
                getattr(self, "_" + job[0])(*job[1:])
            except SpotifyError as e:
                self.log(f"liked songs ({job[0]}): {e}")
                if job[0] == "set":   # the game showed the change already: put the real state back
                    self.recheck()
            except Exception as e:
                self.log(f"liked songs ({job[0]}) crashed: {type(e).__name__}: {e}")

    def _find(self, gen, tries, final):
        """The playing song's Spotify uri, or None (ask again later, unless `final`)."""
        uri, _, _, key = self.web.now_playing()
        name = (key or "").split("\t")[0]
        with self.lock:
            if gen != self.gen:
                return None
            title = self.title
        same = name.casefold() == title.casefold()
        if not uri or (not same and not final):   # (paused a while, Spotify's web side names nothing)
            return None
        if not same:
            self.log(f"liked songs: Spotify says {name!r} is playing, Windows says {title!r}: using Spotify's")
        return uri

    def _check(self, gen, tries):
        with self.lock:
            if gen != self.gen:
                return
        if not self.usable():
            self.live.set_like(UNKNOWN)
            return
        uri = self._find(gen, tries, final=tries + 1 >= TRIES)
        if uri is None:
            with self.lock:
                still = gen == self.gen
            if still and tries + 1 < TRIES:
                self._later(RETRY, ("check", gen, tries + 1))
            elif still:   # (the last try takes any song Spotify names: it names none)
                self.log("liked songs: Spotify's web side names no song playing (paused?): asking again at play")
                self.live.set_like(NO_SONG)
            return
        state = (YES if self.web.is_liked(uri) else NO) if _likeable(uri) else UNKNOWN
        with self.lock:
            if gen != self.gen:
                return
            self.uri, self.checked = uri, time.time()
        self.live.set_like(state)

    def _set(self, liked):
        if not self.usable():
            self.log("liked songs: not Spotify, or Spotify isn't connected: nothing to do")
            self.live.set_like(UNKNOWN)
            return
        with self.lock:
            gen, uri = self.gen, self.uri
        known = uri is not None
        if not known:   # not known yet (just changed): the song playing now, whatever its title
            uri = self._find(gen, 0, final=True)
            if uri is None:
                self.log("liked songs: Spotify's web side names no song playing (paused?): nothing done")
                with self.lock:
                    still = gen == self.gen
                if still:
                    self.live.set_like(NO_SONG)
                return
            with self.lock:
                if gen == self.gen:
                    self.uri = uri
        if not _likeable(uri):
            self.log(f"liked songs: {uri} can't be liked")
            self.live.set_like(UNKNOWN)
            return
        if liked is None:   # swap: from what the heart shows, or (not known yet) from Spotify
            liked = (self.live.like != YES) if known else not self.web.is_liked(uri)
        self.web.set_liked(uri, liked)
        self.log(f"liked songs: {'liked' if liked else 'unliked'} the song playing")
        with self.lock:
            if gen != self.gen:
                return
            self.checked = time.time()
        self.live.set_like(YES if liked else NO)
