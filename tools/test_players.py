"""Following YouTube Music and Apple Music as well as Spotify (companion/players.py, spotify.py).

Run with the companion's Python:  companion\\.venv\\Scripts\\python.exe tools\\test_players.py
Uses stand-in media sessions: nothing on this PC is read or changed, and nothing is opened.
"""
import asyncio
import datetime
import os
import sys
import threading
import time
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "companion"))
import players  # noqa: E402
import spotify  # noqa: E402

failures = []


def check(what, got, want):
    ok = got == want
    print(("ok   " if ok else "FAIL ") + what + ("" if ok else f": got {got!r}, want {want!r}"))
    if not ok:
        failures.append(what)


# app IDs as Windows' media controls give them
SPOTIFY = "Spotify.exe"
SPOTIFY_STORE = "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"
CHROME, EDGE, FIREFOX = "Chrome", "MSEdge", "308046B0AF4A39CB"
YTM_PWA = "Chrome._crx_cinhimbnkkaeohfgghhklpknlkffjgod"
YTM_PWA_EDGE = "MSEdge._crx_cinhimbnkkaeohfgghhklpknlkffjgod"
PEAR = "com.github.th-ch.youtube-music"
APPLE = "AppleInc.AppleMusicWin_nzyj5cx40ttqa!App"
ITUNES = "Apple.iTunes"
OTHER = "Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic"   # Media Player

# -- which sessions fit which app --
check("Spotify fits Spotify", players.rank("spotify", SPOTIFY) > 0, True)
check("Spotify (Store) fits Spotify", players.rank("spotify", SPOTIFY_STORE) > 0, True)
check("a browser doesn't fit Spotify", players.rank("spotify", CHROME), 0)
check("a browser fits YouTube Music", players.rank("youtube", CHROME), 1)
check("Edge fits YouTube Music", players.rank("youtube", EDGE), 1)
check("Firefox fits YouTube Music", players.rank("youtube", FIREFOX), 1)
check("the web app fits YouTube Music better", players.rank("youtube", YTM_PWA), 2)
check("Edge's web app too", players.rank("youtube", YTM_PWA_EDGE), 2)
check("Pear Desktop fits YouTube Music", players.rank("youtube", PEAR), 2)
check("Spotify doesn't fit YouTube Music", players.rank("youtube", SPOTIFY), 0)
check("Apple Music fits Apple Music", players.rank("apple", APPLE) > 0, True)
check("iTunes fits Apple Music", players.rank("apple", ITUNES) > 0, True)
check("Media Player fits nothing", [players.rank(a, OTHER) for a in players.NAMES], [0, 0, 0])
check("an unknown choice means Spotify", players.known("tidal"), "spotify")

# -- whose volume --
check("Spotify's volume", players.owns("spotify", SPOTIFY, "Spotify.exe"), True)
check("not Discord's", players.owns("spotify", SPOTIFY, "Discord.exe"), False)
check("in Chrome: Chrome's", players.owns("youtube", CHROME, "chrome.exe"), True)
check("in Chrome: not Edge's", players.owns("youtube", CHROME, "msedge.exe"), False)
check("web app in Chrome: Chrome's", players.owns("youtube", YTM_PWA, "chrome.exe"), True)
check("in Firefox: Firefox's", players.owns("youtube", FIREFOX, "firefox.exe"), True)
check("Pear Desktop: its own", players.owns("youtube", PEAR, "YouTube Music.exe"), True)
check("YTMDesktop: its own", players.owns("youtube", "app.ytmd", "YouTube Music Desktop App.exe"), True)
check("Pear Desktop: not Chrome's", players.owns("youtube", PEAR, "chrome.exe"), False)
check("nothing followed: nobody's", players.owns("youtube", None, "chrome.exe"), False)
check("Apple Music's", players.owns("apple", APPLE, "AppleMusic.exe"), True)

# -- which session to follow --
check("YouTube Music's own window over a browser",
      players.pick("youtube", [(CHROME, True), (YTM_PWA, False)]), YTM_PWA)
check("of two browsers, the one playing",
      players.pick("youtube", [(CHROME, False), (EDGE, True)]), EDGE)
check("of two paused browsers, the one already followed",
      players.pick("youtube", [(CHROME, False), (EDGE, False)], EDGE), EDGE)
check("Spotify chosen: ignores the playing browser",
      players.pick("spotify", [(CHROME, True), (SPOTIFY, False)]), SPOTIFY)
check("nothing fits", players.pick("apple", [(CHROME, True), (SPOTIFY, True)]), None)

# -- opening the app when play is pressed with nothing to control --
opened = []
real_startfile = os.startfile
os.startfile = lambda path: opened.append(path)
logs = []
try:
    apps = {"YouTube Music": YTM_PWA, "Spotify": r"C:\Users\x\AppData\Roaming\Spotify\Spotify.exe"}
    players.open_app("youtube", logs.append, apps)
    check("opens YouTube Music's installed app", opened[-1], "shell:AppsFolder\\" + YTM_PWA)
    players.open_app("youtube", logs.append, {})
    check("no app: the web player", opened[-1], players.YTM_WEB)
    players.open_app("spotify", logs.append, apps)
    check("opens Spotify from the Start menu", opened[-1], apps["Spotify"])
    players.open_app("apple", logs.append, {"iTunes": ITUNES})
    check("Apple Music: falls back to iTunes", opened[-1], "shell:AppsFolder\\" + ITUNES)
    n = len(opened)
    check("Apple Music not installed: opens nothing", players.open_app("apple", logs.append, {}), None)
    check("(nothing opened)", len(opened), n)
finally:
    os.startfile = real_startfile


# -- the watcher, with stand-in media sessions --
class Session:
    def __init__(self, app_id, title, playing, shuffle_ok=True):
        self.source_app_user_model_id = app_id
        self.title, self.playing, self.shuffle_ok = title, playing, shuffle_ok
        self.seekable = True
        self.calls = []

    async def try_get_media_properties_async(self):
        return NS(title=self.title, artist="Artist", album_title="Album", thumbnail=None)

    def get_timeline_properties(self):
        td = datetime.timedelta
        return NS(start_time=td(0), end_time=td(seconds=200), position=td(seconds=10),
                  last_updated_time=None)

    def get_playback_info(self):
        return NS(playback_status=spotify.PLAYING if self.playing else 5, is_shuffle_active=False,
                  controls=NS(is_shuffle_enabled=self.shuffle_ok,
                              is_playback_position_enabled=self.seekable))

    async def try_toggle_play_pause_async(self):
        self.calls.append("toggle")

    async def try_change_shuffle_active_async(self, on):
        self.calls.append("shuffle")

    async def try_pause_async(self):
        self.calls.append("pause")

    async def try_change_playback_position_async(self, ticks):
        self.calls.append(("seek", ticks))
        return True


class Manager:
    def __init__(self, sessions):
        self.sessions = sessions

    def get_sessions(self):
        return self.sessions


# -- YouTube Music in a browser: only a YouTube tab's sound (the browser's tab names decide) --
yt = players.is_youtube_media
check("a YouTube tab named after the video: yes",
      yt("Never Gonna Give You Up", ["Inbox - Mail", "(3) Never Gonna Give You Up - YouTube - Audio playing"]), True)
check("YouTube Music's tab named after the song: yes", yt("Insomniac", ["Insomniac - YouTube Music"]), True)
check("...as Brave names it (| and an en dash)",
      yt("ALL I WANT FOR CHRISTMAS (IS TO HOLD YOUR HAND)",
         ["ALL I WANT FOR CHRISTMAS (IS TO HOLD YOUR HAND) | YouTube Music \u2013 Audio playing - Memory usage - 459 MB",
          "YouTube - Memory usage - 411 MB"]), True)
check("another site's tab named after it: no",
      yt("Some Stream", ["Some Stream - Twitch", "YouTube Music"]), False)
check("YouTube Music open, its tab not named after the song: yes", yt("Insomniac", ["Docs", "YouTube Music - Memory usage - 300 MB"]), True)
check("no YouTube tab at all: no", yt("Podcast 12", ["News", "Mail"]), False)
check("only a YouTube home page, the sound from elsewhere: no", yt("Clip", ["(16) YouTube", "Clip - Reddit"]), False)
check("a search about YouTube isn't YouTube", yt("Clip", ["youtube downloader - Google Search"]), False)

import browsertabs  # noqa: E402
reads = []
go = threading.Event()   # the stand-in reader waits for this, like a real read taking a second


def fake_tabs(program):
    go.wait(2)
    reads.append(program)
    return ["Song A - YouTube Music"] if program == "brave.exe" else ["Song A - Twitch"]


tc = browsertabs.TabCheck(logs.append, fake_tabs)
check("a new song: no answer (None) until its tabs are read", tc.is_youtube("Brave", "Song A"), None)
go.set()
for _ in range(50):
    if ("Brave", "Song A") in tc.known:
        break
    time.sleep(0.02)
check("...then followed, its browser's tabs read once", (tc.is_youtube("Brave", "Song A"), reads), (True, ["brave.exe"]))
check("the next song: no answer again while it's read", tc.is_youtube("Brave", "Song B"), None)
check("another browser: its own tabs", tc.check("MSEdge", "Song A"), False)
tc_broken = browsertabs.TabCheck(logs.append, lambda program: 1 / 0)
check("tabs can't be read: followed, as before", tc_broken.check("Chrome", "X"), True)

changes = []
watch = spotify.Spotify(lambda p, reason: changes.append((reason, p.title)), logs.append)
not_youtube = set()   # titles the stand-in tab check says aren't from a YouTube tab
watch.tabs = NS(is_youtube=lambda app_id, title: title not in not_youtube)
threading.Thread(target=watch.loop.run_forever, daemon=True).start()   # (for its pause)
spot = Session(SPOTIFY, "Spotify song", True)
chrome = Session(CHROME, "Browser video", True, shuffle_ok=False)
m = Manager([spot, chrome])


async def poll():
    await watch._poll(m)

asyncio.run(poll())
check("follows Spotify by default", (watch.player.title, watch.app_id), ("Spotify song", SPOTIFY))
watch.set_app("youtube")
time.sleep(0.2)
check("switching away from a playing Spotify pauses it", spot.calls, ["pause"])
asyncio.run(poll())
check("switched to YouTube Music: follows the browser", (watch.player.title, watch.app_id),
      ("Browser video", CHROME))
check("...and doesn't press anything there", chrome.calls, [])
check("...and says the song changed", changes[-1], ("song", "Browser video"))
not_youtube.add("Browser video")   # (as if another tab's video took the browser's controls)
asyncio.run(poll())
check("another tab takes the browser's controls: YouTube's video stays, paused",
      (watch.player.title, watch.player.available, watch.player.playing, changes[-1][0]), ("Browser video", True, False, "pause"))
check("...the artist line saying how to carry on, in that browser's name",
      watch.player.artist, "Paused: press play in Chrome to carry on")
n = len(changes)
asyncio.run(poll())
check("...said once, not every look", len(changes), n)
asyncio.run(watch._command("toggle"))
check("...and play isn't sent (it would reach the other tab)", chrome.calls, [])
not_youtube.clear()
asyncio.run(poll())
check("...until YouTube has them again", (watch.player.playing, watch.held, watch.player.artist), (True, False, "Artist"))
check("browser names", [players.browser_name(a) for a in (CHROME, EDGE, "Brave", FIREFOX, "SomethingElse")],
      ["Chrome", "Edge", "Brave", "Firefox", "your browser"])
pwa = Session(YTM_PWA, "Web app song", False, shuffle_ok=False)
m.sessions.append(pwa)
asyncio.run(poll())
check("the web app opens: follows it instead", watch.player.title, "Web app song")
asyncio.run(watch._command("shuffle"))
check("no shuffle sent where the player can't take it", pwa.calls, [])
asyncio.run(watch._command("toggle"))
check("play/pause goes to the followed session", pwa.calls, ["toggle"])
m.sessions.remove(pwa)
m.sessions.remove(chrome)
asyncio.run(poll())
check("no YouTube Music left: says it's closed", (changes[-1][0], watch.player.available), ("closed", False))
watch.set_app("spotify")
asyncio.run(poll())
check("back to Spotify", (watch.player.title, watch.player.available), ("Spotify song", True))

# -- seeking (the player's progress bar); the stand-in songs are 200 s long --
spot.calls.clear()
asyncio.run(watch._seek(42))
check("seek: goes to the followed session, in 100 ns units", spot.calls, [("seek", 420_000_000)])
spot.calls.clear()
asyncio.run(watch._seek(500))
check("seek past the end: a second short of it, so the song isn't skipped", spot.calls,
      [("seek", 1_990_000_000)])
spot.calls.clear()
spot.seekable = False
asyncio.run(watch._seek(42))
check("an app that doesn't take seeking: nothing sent", spot.calls, [])
spot.seekable = True
watch.set_app("apple")
asyncio.run(poll())
opened = []
os.startfile = lambda path: opened.append(path)
real_open = players.open_app
players.open_app = lambda app, log, apps=None: opened.append(app)
try:
    asyncio.run(watch._command("toggle"))
    asyncio.run(watch._command("toggle"))
    check("play with no Apple Music: opens it, once", opened, ["apple"])

    # Spotify open but not listed by Windows (it hasn't played since it started): play asks the
    # app's start_spotify (Spotify's Web API) instead of opening an app that's already open
    started = []
    watch.start_spotify = lambda: started.append("web")
    watch.set_app("spotify")
    m.sessions = [chrome]
    asyncio.run(poll())
    watch.opened_at = 0.0
    opened.clear()
    asyncio.run(watch._command("toggle"))
    time.sleep(0.2)
    check("play with Spotify not listed: started through start_spotify, nothing opened",
          (started, opened), (["web"], []))
finally:
    os.startfile = real_startfile
    players.open_app = real_open

# -- the app's start_spotify: resume on this PC through the Web API, or open the app --
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "companion"))
import cassette  # noqa: E402
import web  # noqa: E402
from types import SimpleNamespace as NS  # noqa: E402


class FakeWeb:
    def __init__(self, signed_in, devices):
        self.signed, self.devices, self.calls = signed_in, devices, []

    def signed_in(self):
        return self.signed

    def call(self, method, path, params=None, body=None):
        self.calls.append((method, path, params, body))
        if path == "/me/player/devices":
            return {"devices": self.devices}
        return {}

    resume_here = web.WebApi.resume_here
    _play_on_this_pc = web.WebApi._play_on_this_pc
    _this_pc_device = web.WebApi._this_pc_device


def start_with(fake):
    c = cassette.Companion.__new__(cassette.Companion)
    c.web, c.spotify = fake, NS(open_spotify=lambda: opened.append("spotify.exe"))
    got = []
    real = players.open_app
    players.open_app = lambda app, log, apps=None: got.append(app)
    cassette.log = lambda msg: None
    try:
        c.start_spotify()
    finally:
        players.open_app = real
    return got


opened = []
fake = FakeWeb(True, [{"id": "pc", "type": "Computer", "name": "x"}])
check("connected, Spotify open: plays on its device, opens nothing",
      (start_with(fake), fake.calls[-1][:3]), ([], ("PUT", "/me/player/play", {"device_id": "pc"})))
fake = FakeWeb(False, [])
check("not connected: opens the app", (start_with(fake), fake.calls), (["spotify"], []))
web.time.sleep = lambda s: None
fake = FakeWeb(True, [])
check("connected, Spotify closed and never shows up: opened once, not twice",
      (start_with(fake), opened), ([], ["spotify.exe"]))

# -- the player's look (LOOK): kept, so an app restarted mid-game draws in the game's font --
saved = []
real_save = cassette.save_config
cassette.save_config = lambda cfg: saved.append(dict(cfg))
try:
    looks = []
    c = cassette.Companion.__new__(cassette.Companion)
    c.cfg = {"addon_dir": r"C:\nowhere\_forever_\Interface\AddOns\Cassette"}
    game = NS(name="WoW Forever", folder=r"C:\nowhere\_forever_", addon_dir=c.cfg["addon_dir"],
              browser=NS(set_look=lambda *a: None), live=NS(set_look=lambda *a: looks.append(a)))
    look = ["40", "30", "215", "96", "ellesmere", "Interface/AddOns/X/font.ttf"]
    c.on_look(game, look)
    check("a look from the game is kept in the config", (len(saved), saved[-1].get("look")), (1, look))
    c.on_look(game, list(look))
    check("...and not saved again when it's the same", len(saved), 1)
    check("...and drawn with both times", len(looks), 2)
finally:
    cassette.save_config = real_save

print()
print("ALL PASSED" if not failures else f"{len(failures)} FAILED")
sys.exit(1 if failures else 0)
