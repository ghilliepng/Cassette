"""The WoW games Cassette talks to, each with its own state.

A Game is one installed version of WoW (wowfind): its folder, the files its addon reads (Live),
its browser, its look and its session file. The music, the mixer, the Spotify sign-in, the heart
and updates are the app's, shared by all of them: Everyone passes their news to every game, and
Dips keeps whose music dip is whose.
"""
import os
import threading
import time
import zlib

import wowfind


class Game:
    def __init__(self, folder, name, live, browser):
        self.folder, self.live, self.browser = folder, live, browser
        self.key = wowfind.key(folder)
        self.name = name            # as players know it: "Retail"
        self.addon_dir = live.addon_dir
        self.look = None            # the addon's last LOOK, as it came
        self.open = False           # one of its windows is there
        self.ready = False          # the addon and its placeholder files are there: talking to the game
        self.checked = False        # this start of the app has put (or updated) the addon in it
        self.settling = None        # its files went missing: how many were left at the last look
        self.problem = None         # what stopped the addon going in, as last logged
        self.failed = 0.0           # time.time() its placeholder files last couldn't be made
        self.last_message = 0.0     # time.time() of its last message

    def has_addon(self):
        return os.path.isfile(os.path.join(self.addon_dir, wowfind.ADDON + ".toc"))

    def files_left(self):
        """How many files are in its live folder (-1: no folder)."""
        try:
            return len(os.listdir(self.live.dir))
        except OSError:
            return -1

    def sync(self):
        """Its files are written to only while it's open and they're all there."""
        self.live.set_open(self.open and self.ready)


def session_file(folder):
    """The name of a game's session file: "session-retail-1a2b3c4d.json" (two installs of the same
    version have their own)."""
    return f"session-{wowfind.flavor(folder).strip('_')}-{zlib.crc32(wowfind.key(folder).encode('utf-8')):08x}.json"


def names(games):
    """"Retail, Classic Era and WoW Forever"."""
    n = [g.name for g in games]
    return n[0] if len(n) == 1 else ", ".join(n[:-1]) + " and " + n[-1] if n else ""


class Everyone:
    """What's the same for every game: the music and the heart. Used by likes.py as if it were one
    Live. A game that isn't open only notes it (Live.set_open)."""

    def __init__(self, games, log):
        self.games, self.log = games, log   # games() -> the list of them
        self.lock = threading.Lock()
        self.player, self.like = None, 0

    def _each(self, what, *args):
        for game in self.games():
            try:
                getattr(game.live, what)(*args)
            except Exception as e:   # one game's folder in trouble mustn't keep the news from the rest
                self.log(f"{game.name}: {what} failed: {e}")

    def update(self, player):
        with self.lock:
            self.player = player
            self._each("update", player)

    def publish(self):
        self._each("publish")

    def set_like(self, like, publish=True):
        with self.lock:
            self.like = like
            self._each("set_like", like, publish)

    def welcome(self, game):
        """A game that was just added hears what's playing."""
        with self.lock:
            game.live.set_like(self.like, False)
            if self.player is not None:
                game.live.update(self.player)


class Dips:
    """Which games are asking for the music to dip (during dialogue), and how low. The
    lowest one counts. A game's dip ends when it says so, closes, reloads or stops asking, and
    nothing another game does ends it."""

    def __init__(self, mixer, log, clock=time.time):
        self.mixer, self.log, self.clock = mixer, log, clock
        self.lock = threading.Lock()
        self.asked = {}   # game -> (percent, until)

    def ask(self, game, percent):
        with self.lock:
            now = self.clock()
            self.asked = {g: v for g, v in self.asked.items() if v[1] > now}   # (the rest ran out)
            had = self.asked.pop(game, None)
            if percent < 100:
                self.asked[game] = (percent, now + self.mixer.DUCK_LEASE)
            elif had is None and self.asked:
                return     # (it had no dip to end, and another game's stays)
            if (percent < 100) != (had is not None):
                self.log(f"music dip {'on' if percent < 100 else 'off'} ({game.name})")
            # (sent again even if it's the same: that's what keeps the mixer's dip going)
            self.mixer.do("set_duck", min((p for p, _ in self.asked.values()), default=100))

    def end(self, game, why):
        """The game closed or reloaded: its dip, if it has one, is over."""
        with self.lock:
            asking = game in self.asked
        if asking:
            self.log(f"{game.name} {why} during a music dip")
            self.ask(game, 100)


class Pauses:
    """Which games are asking for the music to pause (during a cinematic or movie). Music
    pauses when the first game asks, and resumes (if Cassette paused it and the player didn't
    take over meanwhile) only once every game that asked has ended, closed or reloaded."""

    def __init__(self, spotify, log):
        self.spotify, self.log = spotify, log
        self.lock = threading.Lock()
        self.active = set()

    def ask(self, game, on):
        action = None
        with self.lock:
            had = game in self.active
            if on:
                was_empty = not self.active
                self.active.add(game)
                if was_empty:
                    action = "pause"
            else:
                if not had:
                    return
                self.active.discard(game)
                if not self.active:
                    action = "resume"
        if action == "pause":
            self.log(f"cutscene pause on ({game.name})")
            self.spotify.cutscene_pause()
        elif action == "resume":
            self.log(f"cutscene pause off ({game.name})")
            self.spotify.cutscene_resume()

    def end(self, game, why):
        """The game closed or reloaded: its cutscene pause, if it has one, is over."""
        with self.lock:
            asking = game in self.active
        if asking:
            self.log(f"{game.name} {why} during a cutscene pause")
            self.ask(game, False)
