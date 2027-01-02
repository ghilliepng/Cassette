"""Companion cutscene pause/resume and dialogue ducking across all supported music providers
(Spotify, YouTube Music browser/PWA, Apple Music) and manual playback/volume edge cases.

Run with the companion's Python:  companion\\.venv\\Scripts\\python.exe tools\\test_cutscenes.py
Uses stand-in Windows media sessions and mixer: nothing on this PC is read or changed.
"""
import asyncio
import datetime
import os
import sys
import tempfile
import time
from types import SimpleNamespace as NS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "companion"))

import games    # noqa: E402
import players  # noqa: E402
import spotify  # noqa: E402

SPOTIFY = "Spotify.exe"
CHROME = "Chrome"
YTM_PWA = "Chrome._crx_cinhimbnkkaeohfgghhklpknlkffjgod"
APPLE = "AppleInc.AppleMusicWin_nzyj5cx40ttqa!App"

failures = []


def check(label, cond, detail=""):
    print(("OK   " if cond else "FAIL ") + label + ("" if cond else f"  ({detail})"))
    if not cond:
        failures.append(label)


class MockSession:
    def __init__(self, app_id, title, playing=True, pause_ok=True, play_ok=True, toggle_ok=True):
        self.source_app_user_model_id = app_id
        self.title = title
        self.playing = playing
        self.pause_ok = pause_ok
        self.play_ok = play_ok
        self.toggle_ok = toggle_ok
        self.calls = []

    async def try_get_media_properties_async(self):
        return NS(title=self.title, artist="Artist", album_title="Album", thumbnail=None)

    def get_timeline_properties(self):
        td = datetime.timedelta
        return NS(start_time=td(0), end_time=td(seconds=200), position=td(seconds=30), last_updated_time=None)

    def get_playback_info(self):
        return NS(
            playback_status=spotify.PLAYING if self.playing else 5,
            is_shuffle_active=False,
            controls=NS(
                is_shuffle_enabled=True,
                is_playback_position_enabled=True,
                is_play_pause_toggle_enabled=self.toggle_ok,
            ),
        )

    async def try_pause_async(self):
        self.calls.append("pause")
        if not self.pause_ok:
            return False
        self.playing = False
        return True

    async def try_play_async(self):
        self.calls.append("play")
        if not self.play_ok:
            return False
        self.playing = True
        return True

    async def try_toggle_play_pause_async(self):
        self.calls.append("toggle")
        self.playing = not self.playing
        return True


class MockManager:
    def __init__(self, sessions):
        self.sessions = sessions

    def get_sessions(self):
        return self.sessions


class FakeVolume:
    def __init__(self, level=0.8):
        self.level, self.muted = level, 0

    def GetMasterVolume(self):
        return self.level

    def SetMasterVolume(self, level, _):
        self.level = level

    def GetMute(self):
        return self.muted

    def SetMute(self, on, _):
        self.muted = on


def make_watch(app="spotify"):
    changes, logs = [], []
    watch = spotify.Spotify(lambda p, r: changes.append((r, p.playing, p.title)), logs.append, app=app)
    not_yt = set()
    watch.tabs = NS(is_youtube=lambda app_id, title: title not in not_yt)
    return watch, changes, logs, not_yt


def main():
    # 1. Spotify: playing -> cutscene pauses -> ends -> resumes
    watch, changes, logs, _ = make_watch("spotify")
    spot = MockSession(SPOTIFY, "Song A", playing=True)
    mgr = MockManager([spot])
    asyncio.run(watch._poll(mgr))
    asyncio.run(watch._cutscene_pause())
    check("Spotify playing: cutscene pauses it", spot.calls == ["pause"] and not spot.playing and watch._cutscene_paused)
    asyncio.run(watch._poll(mgr))
    check("...poll seeing our own pause keeps auto-resume armed", watch._cutscene_paused)
    asyncio.run(watch._cutscene_resume())
    check("...cutscene ends: resumes Spotify", spot.calls == ["pause", "play"] and spot.playing and not watch._cutscene_paused)

    # 2. Already paused before cutscene: never pauses or resumes
    spot.calls.clear()
    spot.playing = False
    asyncio.run(watch._poll(mgr))
    asyncio.run(watch._cutscene_pause())
    check("already paused before cutscene: sends nothing, not armed", spot.calls == [] and not watch._cutscene_paused)
    asyncio.run(watch._cutscene_resume())
    check("...and cutscene ending does not start music", spot.calls == [] and not spot.playing)

    # 3. User manually resumes and then manually pauses during cutscene -> must NOT restart
    spot.calls.clear()
    spot.playing = True
    asyncio.run(watch._poll(mgr))
    asyncio.run(watch._cutscene_pause())
    asyncio.run(watch._poll(mgr))
    check("armed after cutscene pause", not spot.playing and watch._cutscene_paused)
    spot.playing = True   # user hits play in Spotify / keyboard media key
    asyncio.run(watch._poll(mgr))
    check("user manually resumes during cutscene -> disarms auto-resume", not watch._cutscene_paused)
    spot.playing = False  # user manually pauses again
    asyncio.run(watch._poll(mgr))
    spot.calls.clear()
    asyncio.run(watch._cutscene_resume())
    check("...cutscene ends -> does NOT restart manually paused music", spot.calls == [] and not spot.playing)

    # 4. User clicks Cassette Play/Pause (P) during cutscene -> disarms auto-resume
    spot.calls.clear()
    spot.playing = True
    asyncio.run(watch._poll(mgr))
    asyncio.run(watch._cutscene_pause())
    asyncio.run(watch._poll(mgr))
    asyncio.run(watch._command("toggle"))   # user toggles play in Cassette
    check("Cassette P during cutscene disarms auto-resume", not watch._cutscene_paused and spot.playing)
    asyncio.run(watch._command("toggle"))   # user toggles back to pause in Cassette
    spot.calls.clear()
    asyncio.run(watch._cutscene_resume())
    check("...and cutscene end does not restart after Cassette P pause", spot.calls == [] and not spot.playing)

    # 5. User presses Cassette P to pause right before C 1 arrives (even if GSMTC still reports stale PLAYING)
    spot.calls.clear()
    spot.playing = True
    asyncio.run(watch._poll(mgr))
    # Simulate laggy GSMTC: toggle doesn't flip spot.playing immediately
    orig_toggle = spot.try_toggle_play_pause_async

    async def laggy_toggle():
        spot.calls.append("toggle")
        return True
    spot.try_toggle_play_pause_async = laggy_toggle
    asyncio.run(watch._command("toggle"))
    asyncio.run(watch._cutscene_pause())
    check("C 1 right after manual P pause respects manual pause grace",
          spot.calls == ["toggle"] and not watch._cutscene_paused, (spot.calls, watch._cutscene_paused))
    spot.try_toggle_play_pause_async = orig_toggle
    spot.playing = False
    asyncio.run(watch._poll(mgr))
    spot.calls.clear()
    asyncio.run(watch._cutscene_resume())
    check("...and does not restart on cutscene end", spot.calls == [])

    # 6. User starts a different song during cutscene (poll reports reason='song' with playing=True) -> disarms
    spot.calls.clear()
    spot.playing = True
    asyncio.run(watch._poll(mgr))
    asyncio.run(watch._cutscene_pause())
    asyncio.run(watch._poll(mgr))
    spot.title = "Song B"
    spot.playing = True
    asyncio.run(watch._poll(mgr))
    check("starting a new song during cutscene disarms auto-resume", not watch._cutscene_paused)
    spot.playing = False
    asyncio.run(watch._poll(mgr))
    spot.calls.clear()
    asyncio.run(watch._cutscene_resume())
    check("...then pausing it keeps it paused on cutscene end", spot.calls == [])

    # 7. Music app closes during cutscene -> never tries to launch/open app on resume
    opened = []
    real_open = players.open_app
    players.open_app = lambda *a, **k: opened.append(a)
    try:
        spot.calls.clear()
        spot.playing = True
        asyncio.run(watch._poll(mgr))
        asyncio.run(watch._cutscene_pause())
        mgr.sessions = []
        asyncio.run(watch._poll(mgr))
        check("music app closed mid-cutscene disarms auto-resume", not watch._cutscene_paused)
        asyncio.run(watch._cutscene_resume())
        check("...and cutscene end never launches closed music app", opened == [] and spot.calls == ["pause"])
    finally:
        players.open_app = real_open

    # 8. YouTube Music in browser: normal pause/resume + another tab taking browser controls (held)
    watch_yt, _, _, not_yt = make_watch("youtube")
    chrome = MockSession(CHROME, "YT Music Song", playing=True)
    mgr_yt = MockManager([chrome])
    asyncio.run(watch_yt._poll(mgr_yt))
    asyncio.run(watch_yt._cutscene_pause())
    check("YouTube Music (browser): cutscene pauses", chrome.calls == ["pause"] and not chrome.playing and watch_yt._cutscene_paused)
    asyncio.run(watch_yt._cutscene_resume())
    check("YouTube Music (browser): cutscene resumes", chrome.calls == ["pause", "play"] and chrome.playing)
    # Another tab (Twitch) takes browser controls during cutscene
    chrome.calls.clear()
    asyncio.run(watch_yt._cutscene_pause())
    not_yt.add("YT Music Song")
    asyncio.run(watch_yt._poll(mgr_yt))
    check("YouTube Music held by another tab mid-cutscene: disarms auto-resume", watch_yt.held and not watch_yt._cutscene_paused)
    chrome.calls.clear()
    asyncio.run(watch_yt._cutscene_resume())
    check("...never plays the other browser tab on cutscene end", chrome.calls == [])

    # 9. YouTube Music PWA + Apple Music + toggle fallback when try_pause/try_play returns False
    watch_ap, _, _, _ = make_watch("apple")
    apple = MockSession(APPLE, "Apple Song", playing=True)
    mgr_ap = MockManager([apple])
    asyncio.run(watch_ap._poll(mgr_ap))
    asyncio.run(watch_ap._cutscene_pause())
    check("Apple Music: cutscene pauses", apple.calls == ["pause"] and not apple.playing)
    asyncio.run(watch_ap._cutscene_resume())
    check("Apple Music: cutscene resumes", apple.calls == ["pause", "play"] and apple.playing)

    # Provider returning False from try_pause_async / try_play_async -> safe toggle fallback
    quirky = MockSession(YTM_PWA, "PWA Song", playing=True, pause_ok=False, play_ok=False)
    watch_q, _, _, _ = make_watch("youtube")
    asyncio.run(watch_q._poll(MockManager([quirky])))
    asyncio.run(watch_q._cutscene_pause())
    check("provider refusing try_pause falls back safely to toggle",
          quirky.calls == ["pause", "toggle"] and not quirky.playing and watch_q._cutscene_paused)
    asyncio.run(watch_q._cutscene_resume())
    check("provider refusing try_play falls back safely to toggle",
          quirky.calls == ["pause", "toggle", "play", "toggle"] and quirky.playing)

    # 10. Switching music provider mid-cutscene does not start the new provider on cutscene end
    watch_sw, _, _, _ = make_watch("spotify")
    s1 = MockSession(SPOTIFY, "S1", playing=True)
    a1 = MockSession(APPLE, "A1", playing=False)
    mgr_sw = MockManager([s1, a1])
    asyncio.run(watch_sw._poll(mgr_sw))
    asyncio.run(watch_sw._cutscene_pause())
    check("provider switch setup: Spotify paused", not s1.playing and watch_sw._cutscene_paused)
    watch_sw.set_app("apple")
    asyncio.run(watch_sw._poll(mgr_sw))
    asyncio.run(watch_sw._cutscene_resume())
    check("switching provider mid-cutscene does not auto-play new provider", a1.calls == [] and not a1.playing)

    # 11. Combined dialogue ducking + cutscene pause + manual volume change
    duck_file = os.path.join(tempfile.mkdtemp(), "duck.json")
    vol = FakeVolume(0.80)
    watch_c, _, logs_c, _ = make_watch("spotify")
    spot_c = MockSession(SPOTIFY, "Combo Song", playing=True)
    asyncio.run(watch_c._poll(MockManager([spot_c])))
    mixer = spotify.Mixer(watch_c, logs_c.append, duck_file)
    mixer._sessions = lambda: [NS(SimpleAudioVolume=vol)]
    mixer._read()
    # Talking Head ducks volume to 30% of 80 = 0.24
    mixer._set_duck(30)
    check("dialogue ducks volume to 0.24", abs(vol.level - 0.24) < 0.001)
    # Cutscene pauses music
    asyncio.run(watch_c._cutscene_pause())
    check("cutscene pauses while ducked", not spot_c.playing and watch_c._cutscene_paused)
    # User adjusts volume up to 85 while paused & ducked
    mixer._step(1)
    check("manual volume change during ducked cutscene updates player volume to 85", mixer.volume == 85)
    # Dialogue ends mid-cutscene -> volume restores to 0.85
    mixer._set_duck(100)
    check("dialogue ends mid-cutscene: restores to updated volume 0.85", abs(vol.level - 0.85) < 0.001)
    # Cutscene ends -> music resumes at updated volume 0.85
    asyncio.run(watch_c._cutscene_resume())
    check("cutscene ends: resumes music at full updated volume", spot_c.playing and abs(vol.level - 0.85) < 0.001)

    print()
    print("ALL PASSED" if not failures else f"{len(failures)} FAILED")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
