"""Cassette companion: your music (Spotify, YouTube Music or Apple Music) in WoW.

Runs in the system tray. Reads the Cassette addon's commands off the screen (strip), works the
music app through Windows' media controls and mixer (spotify, players), and sends the song,
cover and play state back into the game through files in the addon's folder (live). Playlists
and search are Spotify's (web, browse). Every WoW version on the PC gets the addon (wowfind), and
each has its own state (games), so several can be open at once.

  pythonw cassette.py          normal start (tray icon, no window)
  python cassette.py --console same, and print the log to the console too
"""
import ctypes
import json
import struct
import os
import sys
import threading
import time
import winreg

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import browse    # noqa: E402
import games     # noqa: E402
import likes     # noqa: E402
import live      # noqa: E402
import render    # noqa: E402
import connect_window     # noqa: E402
import players  # noqa: E402
import spotify   # noqa: E402
import strip     # noqa: E402
import tga       # noqa: E402
import updates   # noqa: E402
import web       # noqa: E402
import wowfind   # noqa: E402

VERSION = "0.4.2"
DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "Cassette")
OLD_NAME = "Jukebox"  # the working name before release: its data and autostart are carried over
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
LOG_PATH = os.path.join(DATA_DIR, "companion.log")
ADDON = "Cassette"     # the addon's folder name
DEFAULTS = {
    "addon_dir": "",  # the addon's folder in WoW Forever: found at start-up unless set here
    "ui_font": "",    # a font file to use when the game's own can't be read
    "check_updates": True,  # ask GitHub for a newer version at start-up and twice a day
    "music_app": "spotify",  # the app to follow (players.NAMES); the game's options change it
}
# Also kept in the settings:
#   look        LOOK from the game at addon_dir. It, addon_dir and session.json are as version 0.3.1
#               had them (it only knew WoW Forever), so either version can follow the other.
#   looks       the other games' LOOKs, by their addon folders
#   addon_dirs  every addon folder Cassette has been in: one deleted since isn't put back, and the
#               uninstaller offers to remove them
#   last_game   the addon folder of the game last played
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
STALE_SECONDS = 5  # commands older than this were drawn while we couldn't see them: drop them

_console = "--console" in sys.argv
_log_lock = threading.Lock()
_config_lock = threading.RLock()   # held to change or save the settings


def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    with _log_lock:
        if _console:
            print(line, flush=True)
        try:
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass


def game_folder(addon_dir):
    """The game an addon folder is in: ...\\_retail_"""
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.normpath(addon_dir))))


def same_path(a, b):
    return bool(a and b) and os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def _toc_version(folder):
    """The addon's version (## Version in its .toc), as a tuple; () if none."""
    try:
        for name in os.listdir(folder):
            if name.lower().endswith(".toc"):
                with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as f:
                    for line in f:
                        if line.lower().startswith("## version:"):
                            raw = line.split(":", 1)[1].strip()
                            return tuple(int(p) for p in raw.split(".") if p.isdigit())
    except OSError:
        pass
    return ()


def install_addon(addon_dir):
    """Put the addon this app ships with (an 'addon' folder beside it) into the game, if the
    game has none or an older one, keeping the companion's files (live). Returns what it did."""
    import shutil
    base = getattr(sys, "_MEIPASS", HERE)
    bundled = os.path.join(base, "addon", ADDON)
    if not addon_dir or not os.path.isdir(bundled):
        return ""
    have, ship = _toc_version(addon_dir), _toc_version(bundled)
    if os.path.isdir(addon_dir) and have >= ship:
        return ""
    for dirpath, dirnames, filenames in os.walk(bundled):
        rel = os.path.relpath(dirpath, bundled)
        if rel.split(os.sep)[0] == "live":
            continue
        os.makedirs(os.path.join(addon_dir, rel), exist_ok=True)
        for name in filenames:
            if name.lower().endswith(".toc"):
                continue
            shutil.copy2(os.path.join(dirpath, name), os.path.join(addon_dir, rel, name))
    # the .toc last: it says the addon is there, and its version, so a copy cut short is done again
    for name in os.listdir(bundled):
        if name.lower().endswith(".toc"):
            shutil.copy2(os.path.join(bundled, name), os.path.join(addon_dir, name))
    return "updated" if have else "installed"


def carry_over_old_name():
    """Bring the working name's data (Spotify sign-in, settings, the game's fonts) and its
    start-with-Windows entry over to this name, once."""
    import shutil
    old = os.path.join(os.path.dirname(DATA_DIR), OLD_NAME)
    if not os.path.isdir(DATA_DIR) and os.path.isdir(old):
        shutil.copytree(old, DATA_DIR, ignore=shutil.ignore_patterns("*.log", "*.old", "*.tmp"))
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE) as k:
            try:
                winreg.QueryValueEx(k, OLD_NAME)
            except OSError:
                return
            winreg.DeleteValue(k, OLD_NAME)
            winreg.SetValueEx(k, ADDON, 0, winreg.REG_SZ, autostart_command())
    except OSError:
        pass


def load_config():
    carry_over_old_name()
    os.makedirs(DATA_DIR, exist_ok=True)
    if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 1_000_000:
        os.replace(LOG_PATH, LOG_PATH + ".old")
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg.update(json.load(f))
    except (OSError, ValueError):
        pass
    if not isinstance(cfg.get("addon_dirs"), list):
        # from 0.3.1 or before, which put the addon in one game (WoW Forever)
        one = cfg.get("addon_dir")
        cfg["addon_dirs"] = [one] if one and os.path.basename(os.path.normpath(one)) == ADDON else []
    save_config(cfg)
    return cfg


def record_clip(hwnd, x, y, w, h, seconds, folder, name, grab=None, fps=30):
    """Records part of the window for `seconds` and saves it as a looping GIF. One palette for
    every frame, from the first, middle and last together (closed and open), so colours don't
    shimmer. (Frames that come out the same are merged into one, longer frame.)"""
    from PIL import Image
    grab = grab or strip.grab
    frames, step = [], 1 / fps
    start = time.time()
    due = start
    while time.time() - start < seconds:
        frames.append(Image.frombuffer("RGBA", (w, h), grab(hwnd, w, h, x, y), "raw", "BGRA", 0, 1).convert("RGB"))
        due += step
        time.sleep(max(0.0, due - time.time()))
    if not frames:
        return None
    picks = [frames[0], frames[len(frames) // 2], frames[-1]]
    strip_ = Image.new("RGB", (w * len(picks), h))
    for i, f in enumerate(picks):
        strip_.paste(f, (i * w, 0))
    palette = strip_.quantize(colors=255, method=Image.Quantize.MEDIANCUT)
    out = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{time.strftime('%H%M%S')}-{name}.gif")
    out[0].save(path, save_all=True, append_images=out[1:], duration=round(1000 * step), loop=0)
    log(f"showcase: saved {os.path.basename(path)} ({w}x{h}, {len(frames)} frames)")
    return path


def save_config(cfg):
    with _config_lock:
        try:
            tga.write(CONFIG_PATH, json.dumps(cfg, indent=2).encode("utf-8"))   # (in one step)
        except OSError:
            pass


def appdata_redirected():
    """Programs started from a packaged Windows app (the Claude desktop app, for one) can have
    their AppData writes kept private to that app. Cassette's settings and sign-in would then
    vanish when it's started normally. Returns the package's folder name if that's happening:
    a probe file written to our data folder turns up in the package's private copy."""
    probe = f"probe-{os.getpid()}.tmp"
    path = os.path.join(DATA_DIR, probe)
    try:
        open(path, "w").close()
        packages = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Packages")
        for name in os.listdir(packages):
            if os.path.exists(os.path.join(packages, name, "LocalCache", "Local", "Cassette", probe)):
                return name
    except OSError:
        pass
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    return None


_mutex = None


def single_instance():
    global _mutex
    _mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\CassetteCompanion")
    return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


def release_instance():
    """Let go of the one-copy mutex: the installer waits for it to be gone (AppMutex)."""
    global _mutex
    if _mutex:
        ctypes.windll.kernel32.CloseHandle(_mutex)
        _mutex = None


# -- start with Windows (per-user Run key, off unless turned on from the tray) --
def autostart_command():
    if getattr(sys, "frozen", False):  # the installed app
        return f'"{sys.executable}"'
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return f'"{pythonw}" "{os.path.join(HERE, "cassette.py")}"'


def autostart_on():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return winreg.QueryValueEx(k, "Cassette")[0] == autostart_command()
    except OSError:
        return False


def set_autostart(on):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, "Cassette", 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(k, "Cassette")
            except OSError:
                pass
    log(f"start with Windows: {'on' if on else 'off'}")


class Companion:
    def __init__(self, cfg):
        self.cfg = cfg
        self.status = "starting"
        self.preparing = None     # (game, percent) while its placeholder files are made
        self.games = []           # the installed games. Replaced whole, never changed in place, so
        self.games_lock = threading.Lock()      # it's read without this lock: that's for adding one
        self.windows_lock = threading.Lock()    # held to change a game's open and ready
        self.strangers = set()    # folders WoW was seen running from that aren't among the games
        self.everyone = games.Everyone(lambda: self.games, log)
        self.spotify = spotify.Spotify(self.on_spotify, log, cfg.get("music_app"))
        self.mixer = spotify.Mixer(self.spotify, log, os.path.join(DATA_DIR, "duck.json"))
        self.dips = games.Dips(self.mixer, log)
        self.pauses = games.Pauses(self.spotify, log)
        self.strip = strip.StripReader(self.on_message, self.on_windows, log)
        self.web = web.WebApi(os.path.join(DATA_DIR, "spotify.bin"), log)
        self.spotify.start_spotify = self.start_spotify
        self.likes = likes.Likes(self.web, self.everyone, log, lambda: self.spotify.app == "spotify")
        self.icon = None
        self.update = None        # a newer release (updates.Release), once one is found
        self.update_told = None   # the version the tray last announced
        self.updating = False
        self.update_askers = set()   # the games that asked for the update
        self.chosen = []          # game folders picked from the tray, for the next setup_round
        self.none_told = False    # the player was told there's no game to talk to yet
        self.look_again = threading.Event()  # wakes setup_games (a folder was chosen, a game appeared)
        self.fonts_lock = threading.Lock()

    # -- the games --
    def remember(self, **settings):
        with _config_lock:
            self.cfg.update(settings)
            save_config(self.cfg)

    def is_main(self, addon_dir):
        """The game version 0.3.1 knew (WoW Forever): its look and session stay where 0.3.1 has them."""
        return same_path(addon_dir, self.cfg.get("addon_dir"))

    def add_game(self, folder):
        """Start keeping track of an installed game. Returns its Game (the same one every time)."""
        with self.games_lock:
            key = wowfind.key(folder)
            for game in self.games:
                if game.key == key:
                    return game
            addon_dir, name = wowfind.addon_dir_in(folder), wowfind.game_name(folder)
            if any(g.name == name for g in self.games):   # another copy of it, on another drive say
                name = f"{name} ({os.path.dirname(folder)})"
            main = self.is_main(addon_dir)
            state = "session.json" if main else games.session_file(folder)

            def say(msg):
                log(f"{name}: {msg}")
            lv = live.Live(addon_dir, self.cfg.get("ui_font"), say, os.path.join(DATA_DIR, state))
            lv.set_open(False)   # (until its window is seen and its files are there)
            lv.spotify_account = self.web.signed_in
            game = games.Game(folder, name, lv, browse.Browser(self.web, lv, self.spotify.open_spotify,
                                                         self.cfg.get("ui_font"), say))
            # the addon's last LOOK, kept from the last run too: drawn with it from the start (an
            # app restart or update mid-game), and redrawn once the game's fonts are read
            game.look = self.cfg.get("look") if main else (self.cfg.get("looks") or {}).get(addon_dir)
            self.games = self.games + [game]
        self.everyone.welcome(game)
        log(f"{game.name}: {folder}")
        return game

    def find_games(self, chosen=()):
        """Look for installed games (`chosen`: also here), and keep track of the new ones."""
        found = wowfind.find_games([*chosen, *(game_folder(d) for d in self.cfg.get("addon_dirs") or [])])
        main = self.cfg.get("addon_dir")
        if (main and os.path.isdir(os.path.dirname(main)) and os.path.basename(os.path.normpath(main)) == ADDON
                and wowfind.listed(game_folder(main)) is not False):
            found.insert(0, game_folder(main))   # (set by hand, maybe: used as it is)
        else:   # the game moved, or was never found yet
            forever = next((f for f in found if wowfind.flavor(f) == "_forever_"), None)
            if forever and not self.is_main(wowfind.addon_dir_in(forever)):
                self.remember(addon_dir=wowfind.addon_dir_in(forever))
        for folder in found:
            self.add_game(folder)

    def game_of(self, window, alone=True):
        """The game a WoW window is, or None. If Windows won't say what it runs from, and it's the
        only one open (`alone`), it's the game version 0.3.1 would have taken it for."""
        if window.folder:
            key = wowfind.key(window.folder)
            return next((g for g in self.games if g.key == key), None)
        if not alone:
            return None
        return next((g for g in self.games if self.is_main(g.addon_dir)), None) or next(iter(self.games), None)

    def on_windows(self, windows):
        """The WoW windows open now, every few seconds: which games are open?"""
        seen = set()
        for w in windows:
            game = self.game_of(w, len(windows) == 1)
            if game:
                seen.add(game)
            elif w.folder not in self.strangers:   # installed since the last look, perhaps
                self.strangers.add(w.folder)
                log(f"WoW is running from {w.folder or 'a folder Windows does not tell'}: not one of the games so far")
                self.look_again.set()
        for game in self.games:
            self.set_open(game, game in seen)

    def set_open(self, game, is_open):
        with self.windows_lock:
            if game.open == is_open:
                return
            game.open = is_open
            game.sync()
        log(f"{game.name} is open" if is_open else f"{game.name} closed")
        if is_open:
            self.tell_game_versions(game)
        else:
            self.dips.end(game, "closed")
            self.pauses.end(game, "closed")

    def set_ready(self, game, ready):
        with self.windows_lock:
            game.ready = ready
            game.sync()

    def open_setup(self):
        connect_window.open_setup(self.web, log, self.on_spotify_account)

    def start_spotify(self):
        """Play pressed with no Spotify in Windows' media controls. Spotify may be closed, or open
        but not have played anything since it started (Windows only lists it once it has). With
        Spotify connected, ask Spotify itself to carry on, on this PC; otherwise open the app."""
        if self.web.signed_in():
            try:
                self.web.resume_here(self.spotify.open_spotify)
                log("asked Spotify to play on this PC")
                return
            except web.SpotifyError as e:
                log(f"couldn't start Spotify through its Web API: {e}")
                if e.reason == "no_device":
                    return   # (it was opened, and didn't show up in time)
        players.open_app("spotify", log)

    def on_spotify_account(self):
        """Signed in or out: the tray menu and the game show it."""
        try:
            if self.icon:
                self.icon.update_menu()
        except Exception:
            pass
        self.everyone.publish()
        self.likes.recheck()

    def on_spotify(self, player, reason):
        if reason in ("song", "opened", "closed"):
            log(f"{reason}: {player.title} - {player.artist}" if player.available else reason)
        if reason in ("song", "closed") or (reason == "opened" and not self.likes.title):
            self.likes.song_changed(player.title if player.available else "")   # (before the record goes out)
        elif reason == "play":
            self.likes.resumed()
        self.everyone.update(player)
        if reason == "song":
            for game in self.games:
                if game.open:
                    game.browser.song_changed()

    GAME_FONTS = ("FRIZQT__.TTF", "ARIALN.TTF")  # WoW's own fonts, read from its data once

    def font_file(self, game, wow_path):
        """A font path as WoW names it ("Interface\\AddOns\\X\\font.ttf") -> the file on this PC, in
        the game that asked. WoW's own fonts (Fonts\\...) live inside its data: the copies read from
        there at start-up (game_fonts) are used, else the configured font."""
        parts = wow_path.replace("/", "\\").split("\\")
        path = os.path.join(game.folder, *parts)
        if os.path.isfile(path):
            return path
        copy = os.path.join(DATA_DIR, "fonts", parts[-1].upper())
        if os.path.isfile(copy) and os.path.getsize(copy) > 0:
            return copy
        if self.cfg.get("ui_font") and os.path.isfile(self.cfg["ui_font"]):
            return self.cfg["ui_font"]
        return os.path.join(DATA_DIR, "fonts", "FRIZQT__.TTF")  # the game's own (if it's been read)

    def game_fonts(self, game):
        """Read WoW's own fonts out of the player's game files, once (kept in our folder), so song
        names can be drawn in the game's font. They're the same in every version, so any installed
        one will do. Then draw this game with it, if it's the one in use."""
        try:
            import casc
            with self.fonts_lock:
                self._read_fonts(casc, [game] + [g for g in self.games if g is not game])
        except Exception as e:
            log(f"can't read the game's fonts ({e})")
        if game.look:
            self.on_look(game, game.look)

    def _read_fonts(self, casc, sources):
        folder = os.path.join(DATA_DIR, "fonts")
        got = []
        for name in self.GAME_FONTS:
            path = os.path.join(folder, name)
            if os.path.isfile(path) and os.path.getsize(path) > 0:
                continue
            for game in sources:
                try:
                    # (the whole path: the game may be anywhere, casc.find_wow_root)
                    if casc.font_file(folder, name, flavor=game.folder):
                        got.append(name)
                        break
                except Exception as e:
                    log(f"couldn't read {name} from {game.name}'s files: {e}")
        if got:
            log("the game's fonts are ready: " + ", ".join(got))

    def on_look(self, game, args):
        """LOOK <cover units> <r> <g> <b> <theme> <font path>: the player's layout, accent colour,
        theme and font in this game. (Older addons send no theme.)"""
        if len(args) < 5 or not all(a.isdigit() for a in args[:4]):
            return
        game.look = list(args)
        with _config_lock:
            if self.is_main(game.addon_dir):
                if self.cfg.get("look") != game.look:
                    self.remember(look=game.look)
            elif (self.cfg.get("looks") or {}).get(game.addon_dir) != game.look:
                self.remember(looks={**(self.cfg.get("looks") or {}), game.addon_dir: game.look})
        cover, r, g, b = (int(a) for a in args[:4])
        rest = args[4:]
        look = "ellesmere"
        if rest and rest[0] in render.THEMES:
            look, rest = rest[0], rest[1:]
        font = self.font_file(game, " ".join(rest))
        log(f"{game.name}: look: cover {cover}, accent {r},{g},{b}, theme {look}, font {os.path.basename(font)}")
        game.browser.set_look((r, g, b), font, look)
        game.live.set_look(max(8, min(400, cover)), font, look, (r, g, b))

    def set_music_app(self, key):
        """MUSIC <spotify|youtube|apple>: the music app chosen in the game's options. Kept, so the
        app follows it from start-up next time too."""
        if key not in players.NAMES:
            return
        if key != self.cfg.get("music_app"):
            self.remember(music_app=key)
            log(f"music app: {players.NAMES[key]}")
        self.spotify.set_app(key)
        self.likes.recheck()

    def take_shot(self, args, hwnd):
        """SHOT <name> <x> <y> <w> <h>: the addon's showcase (/cassette showcase) asks for a picture of
        part of the game window (pixels, from its top-left): saved to the showcase folder for
        the download pages. Only what's on screen there is read; nothing is sent to the game."""
        import re
        from PIL import Image
        if len(args) < 5 or not all(a.isdigit() for a in args[1:5]):
            return
        name = re.sub(r"[^a-z0-9-]", "", args[0].lower())[:40] or "shot"
        x, y, w, h = (int(a) for a in args[1:5])
        if w < 8 or h < 8 or w > 4000 or h > 3000:
            return
        im = Image.frombuffer("RGBA", (w, h), strip.grab(hwnd, w, h, x, y), "raw", "BGRA", 0, 1).convert("RGB")
        folder = os.path.join(DATA_DIR, "showcase")
        os.makedirs(folder, exist_ok=True)
        self.shots = getattr(self, "shots", 0) + 1
        path = os.path.join(folder, f"{time.strftime('%H%M%S')}-{self.shots:02d}-{name}.png")
        im.save(path)
        log(f"showcase: saved {os.path.basename(path)} ({w}x{h})")

    def take_clip(self, args, hwnd):
        """CLIP <name> <x> <y> <w> <h> <ms>: like SHOT, but that part of the game window for a
        moment, as an animated GIF (the compact player opening, for the download pages).
        Recorded in the background, about 30 pictures a second; nothing is sent to the game."""
        import re
        if len(args) < 6 or not all(a.isdigit() for a in args[1:6]):
            return
        name = re.sub(r"[^a-z0-9-]", "", args[0].lower())[:40] or "clip"
        x, y, w, h, ms = (int(a) for a in args[1:6])
        if w < 8 or h < 8 or w > 2000 or h > 1500 or not 200 <= ms <= 10000:
            return
        folder = os.path.join(DATA_DIR, "showcase")
        threading.Thread(target=record_clip, daemon=True, name="clip",
                         args=(hwnd, x, y, w, h, ms / 1000, folder, name)).start()

    def on_message(self, data, window):
        """A message from the addon in this window (see Strip.lua): seven 16-bit numbers - time,
        session, next mail, record, art, view, pixels per unit x100 - then the command as text.
        What answers it goes to its game alone; the music is everyone's."""
        parts = data[14:].decode("utf-8", "replace").split()
        if len(data) < 15 or not parts:
            log(f"unreadable message: {data!r}")
            return
        game = self.game_of(window, len(self.strip.windows) <= 1)
        if game is None or not game.ready:
            return   # (setup_games is on it; the addon asks again until it's answered)
        t, nonce, mail, record, art, view, ppu = struct.unpack(">7H", data[:14])
        cmd, args = parts[0], parts[1:]
        now = int(time.time())
        age = (now - t) % 65536
        if age > STALE_SECONDS:
            log(f"dropped a {age} s old {cmd} (WoW was covered when it was sent)")
            return
        game.last_message = time.time()
        self.set_open(game, True)   # (its window may be newer than the last look)
        if game.live.hello(nonce, mail, record, art, view, ppu, now - age):   # a new game session
            self.dips.end(game, "reloaded")   # starts undipped
            self.pauses.end(game, "reloaded")  # starts unpaused
            if not same_path(self.cfg.get("last_game"), game.addon_dir):
                self.remember(last_game=game.addon_dir)
        if cmd == "SHOT":
            self.take_shot(args, window.hwnd)
            return
        if cmd == "CLIP":
            self.take_clip(args, window.hwnd)
            return
        if cmd == "LOOK":
            self.on_look(game, args)
            return
        if cmd == "CAPS":   # what the addon understands (1: the heart), once a game session
            if args and args[0].isdigit():
                if game.live.session and game.live.session.caps != int(args[0]):   # (said again while it updates us)
                    log(f"{game.name} understands: {'the heart' if args[0] == '1' else args[0]}")
                game.live.set_caps(int(args[0]))
                self.likes.recheck()
            return
        if cmd in ("BR", "PG", "OP", "PL", "PS", "BK", "FD"):
            log(f"{game.name}: browser {cmd} {' '.join(args)}".rstrip())
            nums = [int(a) for a in args if a.isdigit()]
            if cmd == "BR":
                game.browser.do("browse", (args or ["P"])[0])
            elif cmd == "FD" and args:
                game.browser.do("search", " ".join(args)[:100])
            elif cmd == "BK" and nums:
                game.browser.do("back", nums[0])
            # (a third number, from newer addons: the kind of list the view showed)
            kind = nums[2] if len(nums) >= 3 else None
            if cmd in ("PG", "OP") and len(nums) >= 2:
                game.browser.do({"PG": "page", "OP": "open"}[cmd], nums[0], nums[1], kind)
            elif cmd in ("PL", "PS") and len(nums) >= 2:
                self.spotify.clear_cutscene_pause()
                game.browser.do("play", nums[0], nums[1], cmd == "PS", kind)
            # the new page or the song changing answers these; a slow Spotify (search) mustn't
            # look like the companion stopped, so say we heard if nothing's out in a moment
            timer = threading.Timer(1.2, game.live.ack, (time.time(),))
            timer.daemon = True
            timer.start()
            return
        if cmd == "D":
            if args and args[0].isdigit():
                self.dips.ask(game, int(args[0]))
            return  # no ack needed: the widget shows the dip itself
        if cmd == "C":
            if args and args[0] in ("0", "1"):
                self.pauses.ask(game, args[0] == "1")
            timer = threading.Timer(1.2, game.live.ack, (time.time(),))
            timer.daemon = True
            timer.start()
            return
        if cmd != "H":
            log(f"{game.name}: command {cmd} {' '.join(args)}".rstrip())
        if cmd == "P":
            self.spotify.command("toggle")
        elif cmd == "N":
            self.spotify.command("next")
        elif cmd == "B":
            self.spotify.command("prev")
        elif cmd == "S":
            self.spotify.command("shuffle")
        elif cmd == "SK" and args and args[0].isdigit():   # the progress bar: seconds into the song
            self.spotify.seek(int(args[0]))
        elif cmd == "VU":
            self.mixer.do("step", 1)
        elif cmd == "VD":
            self.mixer.do("step", -1)
        elif cmd == "V" and args and args[0].isdigit():
            self.mixer.do("set", int(args[0]))
        elif cmd == "M":
            self.mixer.do("mute")
        elif cmd == "SETUP":
            self.open_setup()
            return
        elif cmd == "UPDATE":
            game.live.update_started()
            self.install_update(game.name, game)
        elif cmd == "MUSIC":   # the music app chosen in the game's options (and at connecting)
            self.set_music_app(args[0] if args else "")
        elif cmd == "LK":      # the heart: LK 1 like, LK 0 unlike, LK swap
            # (an addon that sends LK knows the heart: this app may have been updated after its CAPS)
            if game.live.session and not game.live.session.caps:
                game.live.set_caps(1)
            self.likes.want({"1": True, "0": False}.get(args[0]) if args else None)
        # answered even when nothing changes; a check-in (H) too: the addon may be asking if we're there
        timer = threading.Timer(1.2, game.live.ack, (time.time(),))
        timer.daemon = True
        timer.start()

    def check_files(self):
        """An addon manager (CurseForge, WowUp) updating the addon replaces its whole folder, and
        the placeholder files in live\\ go with it, so nothing can reach the game: setup_games
        makes them again. Not until the folder has stopped changing: deleting 30,000 files takes a
        while, and new ones appearing meanwhile would get in the way of whoever is deleting it.
        It's woken for an addon that has turned up since, too."""
        for game in self.games:
            if game.ready and not os.path.exists(game.live.path("m0")):
                self.set_ready(game, False)
                game.settling = game.files_left()
                log(f"{game.name}: the addon's files are going")
                continue
            if game.settling is not None:
                left = game.files_left()
                if left != game.settling:
                    game.settling = left
                    continue
                game.settling = None
                log(f"{game.name}: the addon's folder was replaced (an addon update?)" if game.has_addon()
                    else f"{game.name}: the addon was removed")
            if not game.ready and game.has_addon() and time.time() - game.failed > 60:
                self.look_again.set()

    # -- new versions (updates.py) --
    def tell_game_versions(self, only=None):
        """This app's version and the newest one found (0: none) go to the games that are open
        (live: app_0/1), and to the others when they open."""
        newest = self.update.version if self.update else None
        for game in [only] if only else self.games:
            if not (game.open and game.ready):
                continue
            try:
                game.live.set_app_info(updates.code(updates.parse(VERSION)), updates.code(newest))
            except OSError as e:
                log(f"couldn't tell {game.name} the app's version: {e}")

    def check_updates(self, manual=False, announce=True):
        """Ask GitHub for the newest release. Returns it if it's newer than this app, else None.
        self.checked says whether GitHub answered."""
        self.checked = False
        try:
            rel = updates.latest()
        except Exception as e:
            log(f"couldn't check for updates: {e}")
            if manual:
                self.notify("Cassette couldn't check for updates. Is this PC online?")
            return None
        self.checked = True
        if not announce and rel:
            self.update_told = rel.version  # (asked about it instead: no notification too)
        if not rel or rel.version <= updates.parse(VERSION):
            if self.update:
                self.update = None
                self.tell_game_versions()
                self.refresh_menu()
            if manual:
                self.notify(f"You have the newest version of Cassette ({VERSION}).")
            return None
        self.update = rel
        self.tell_game_versions()
        self.refresh_menu()
        if manual or self.update_told != rel.version:
            self.update_told = rel.version
            log(f"a new version is out: {updates.text(rel.version)}")
            self.notify(f"Cassette {updates.text(rel.version)} is out. Choose Update in this icon's menu, "
                        "or Update app in Cassette's options in WoW.")
        elif not announce:
            log(f"a new version is out: {updates.text(rel.version)}")
        return rel

    def update_loop(self):
        """Look for a new version soon after starting, and then twice a day. The first time GitHub
        answers, a new version gets a question box; later ones, a notification."""
        updates.clear_downloads(os.path.join(DATA_DIR, "updates"))
        time.sleep(8)
        first, failures = True, 0
        while True:
            wait = 12 * 3600
            if self.cfg.get("check_updates", True):
                rel = self.check_updates(announce=not first or bool(strip.wow_window()))
                if self.checked:
                    if rel and first:
                        self.ask_to_update(rel)
                    first, failures = False, 0
                elif first and failures < 10:  # not online yet, just after Windows starts: again soon
                    failures += 1
                    wait = 60
            time.sleep(wait)

    def ask_to_update(self, rel):
        """At start-up: a new version is out, so ask whether to install it now. Not while WoW is
        open, where a box would jump in front of the game (and an Enter meant for chat would
        answer it): the game shows the news itself."""
        if strip.wow_window():
            return
        new = updates.text(rel.version)
        text = (f"Cassette {new} is out. You have {VERSION}.\n\n"
                "Update now? It takes a few seconds, and Cassette starts again by itself. "
                "Your music keeps playing.\n\n"
                "Choose No to update later, from the Cassette icon by the clock or in Cassette's "
                "options in WoW.")
        MB_YESNO, MB_ICONINFORMATION, MB_SETFOREGROUND, MB_TOPMOST, IDYES = 0x4, 0x40, 0x10000, 0x40000, 6
        answer = ctypes.windll.user32.MessageBoxW(None, text, "Cassette update",
                                                  MB_YESNO | MB_ICONINFORMATION | MB_SETFOREGROUND | MB_TOPMOST)
        if answer == IDYES:
            self.install_update("the start-up question")
        else:
            log(f"update to {new}: not now")

    def install_update(self, source, game=None):
        """Download the new version, check it, and let its installer replace this app. The
        installer starts the new one when it's done, and WoW carries on without a /reload.
        `game`: the one that asked, told if it fails."""
        if game:
            self.update_askers.add(game)
        if self.updating:
            return
        if not getattr(sys, "frozen", False):  # running from source: there's nothing to replace
            log("update: not the installed app, so opening the releases page instead")
            self.update_failed()
            import webbrowser
            webbrowser.open(updates.PAGE)
            return
        self.updating = True
        threading.Thread(target=self._update, args=(source,), daemon=True, name="update").start()

    def update_failed(self):
        askers, self.update_askers = self.update_askers, set()
        for game in askers:
            game.live.update_failed()

    def _update(self, source):
        try:
            rel = self.update or self.check_updates(manual=True)
            if not rel:
                self.update_failed()   # (none to install: check_updates said why by the clock)
                return
            log(f"update to {updates.text(rel.version)} (from {source}): downloading")
            self.status = f"downloading {updates.text(rel.version)}"
            path = updates.download(rel, os.path.join(DATA_DIR, "updates"))
            log(f"update: {rel.name} downloaded and checked; starting it")
            release_instance()
            try:
                updates.run_installer(path)
            except OSError:
                single_instance()
                raise
            self.quit()  # out of the installer's way; it starts the new app
        except Exception as e:
            log(f"update failed: {e}")
            self.update_failed()
            self.notify(f"Cassette couldn't update itself ({e}). The new version is at {updates.PAGE}")
        finally:
            self.updating = False
            if self.status.startswith("downloading"):
                self.status = "running"

    def refresh_menu(self):
        try:
            if self.icon:
                self.icon.update_menu()
        except Exception:
            pass

    def quit(self):
        try:
            self.mixer.restore_now()
        except Exception as e:
            log(f"couldn't end the music dip: {e}")
        if self.icon:
            self.icon.stop()

    def keep_windows_filled(self):
        while True:
            time.sleep(3)
            self.check_files()
            for game in self.games:
                if not (game.open and game.ready):
                    continue
                try:
                    game.live.top_up()
                except Exception as e:
                    log(f"{game.name}: top-up failed: {e}")

    def start(self):
        for th in (self.spotify, self.mixer):  # music control works without the game too
            th.start()
        threading.Thread(target=self.update_loop, daemon=True, name="updates").start()
        self.status = "running"
        log(f"Cassette companion {VERSION} running")
        self.setup_games()

    # -- getting the games ready (all on one thread: one game at a time) --
    def setup_games(self):
        """Find the installed games and get each one ready, now and whenever one is added. Looks
        every minute (every 10 s while there's no game to talk to), or when woken (look_again)."""
        while True:
            try:
                self.setup_round()
            except Exception as e:
                log(f"setting up the games failed: {type(e).__name__}: {e}")
            ready = any(g.ready for g in self.games)
            if not ready and not self.none_told:
                self.tell_none()
            self.refresh_menu()
            self.look_again.wait(60 if ready else 10)
            self.look_again.clear()

    def listen(self):
        """Start reading the games' messages (once the games are known, so windows can be told
        apart). They're answered as each game gets ready."""
        if not self.strip.is_alive():
            self.strip.start()
            threading.Thread(target=self.keep_windows_filled, daemon=True, name="top-up").start()

    def tell_none(self):
        self.none_told = True
        if not self.games:
            log("World of Warcraft wasn't found: looking again every few seconds, and when a game starts")
            self.notify("Cassette couldn't find World of Warcraft. Start the game and Cassette finds it, or "
                        "choose Find World of Warcraft in this icon's menu.")
        else:
            self.notify(f"Install the {ADDON} addon in World of Warcraft: Cassette connects as soon as it's there. "
                        "(Or choose Find World of Warcraft in this icon's menu.)")

    def setup_round(self):
        """Put the addon in the games that need it, then make their placeholder files, open games
        first. One notification says it all, once the open games are ready."""
        chosen, self.chosen = self.chosen, []
        self.find_games(chosen)
        picked = [self.add_game(folder) for folder in chosen]
        self.on_windows(strip.wow_windows())
        did = {}   # "installed" / "updated" -> games
        for game in self.games:
            what = self.put_addon(game, game in picked)
            if what:
                did.setdefault(what, []).append(game)
        reload_ = [g for gs in did.values() for g in gs if g.open]
        told, tried = False, set()
        self.listen()
        while True:
            game = self.next_to_prepare(tried)
            if not told and not (game and game.open):
                self.tell_setup(did, reload_, picked)
                told = True
            if game is None:
                return
            tried.add(game)
            if self.prepare(game) and game.open:   # it doesn't see new files until a /reload
                log(f"{game.name} was already running: it needs one /reload to see the new files")
                if told:
                    self.tell_setup({}, [game], [])
                elif game not in reload_:
                    reload_.append(game)

    def next_to_prepare(self, tried):
        """Open games first, then the last one played."""
        waiting = [g for g in self.games
                   if not g.ready and g.settling is None and g not in tried and g.has_addon()]
        last = self.cfg.get("last_game") or self.cfg.get("addon_dir")
        return min(waiting, key=lambda g: (not g.open, not same_path(g.addon_dir, last)), default=None)

    def tell_setup(self, did, reload_, picked):
        there = [g for g in self.games if g.has_addon()]
        text = []
        if did:
            text.append(f"The {ADDON} addon was " + ", and ".join(
                f"{what} in {games.names(did[what])}" for what in ("installed", "updated") if what in did) + ".")
        elif picked or (self.none_told and there):
            text.append(f"Cassette found {games.names(picked or there)}.")
        if there:
            self.none_told = False
        if reload_:
            text.append(f"Type /reload once in {games.names(reload_)} to finish.")
        if text:
            self.notify(" ".join(text))

    def put_addon(self, game, again=False):
        """Put this app's addon in a game that hasn't had it, or update it: once for each start of
        the app. One the player has deleted stays deleted, until they pick the game's folder from
        the tray (`again`). Returns what it did."""
        if game.checked and not again:
            if game.has_addon():
                self.note_addon(game)
            return ""
        had_it = any(same_path(d, game.addon_dir) for d in self.cfg["addon_dirs"])
        if had_it and not game.has_addon() and not again:
            log(f"{game.name}: the addon was deleted, so it's left out (Find World of Warcraft in the "
                "tray menu puts it back)")
            game.checked = True
            return ""
        try:
            did = install_addon(game.addon_dir)
        except OSError as e:   # (tried again at the next look)
            if str(e) != game.problem:
                log(f"{game.name}: couldn't put the addon in {game.addon_dir}: {e}")
            game.problem = str(e)
            return ""
        game.checked = True
        if did:
            log(f"{game.name}: {did} the addon in {game.addon_dir}")
        if game.has_addon():
            self.note_addon(game)
        else:
            log(f"{game.name}: the {ADDON} addon isn't installed at {game.addon_dir}")
        return did

    def note_addon(self, game):
        """The addon is in this game: if it's gone at another start, the player deleted it."""
        with _config_lock:
            if not any(same_path(d, game.addon_dir) for d in self.cfg["addon_dirs"]):
                self.remember(addon_dirs=self.cfg["addon_dirs"] + [game.addon_dir])

    def prepare(self, game):
        """The addon is there: make its placeholder files, and start talking to the game. Returns
        how many files had to be made."""
        lv = game.live
        t0 = time.time()
        self.preparing = (game, 0)

        def progress(i, n):
            self.preparing = (game, 100 * i // n)
        try:
            created = lv.ensure_pools(progress)
        except OSError as e:
            log(f"{game.name}: couldn't make the placeholder files: {e}")
            game.failed = time.time()
            return 0
        finally:
            self.preparing = None
        if created:
            log(f"{game.name}: created {created} placeholder files in {time.time() - t0:.1f} s")
            if lv.session is not None:
                lv.files_replaced()
        restored = False
        if not created and game.open and lv.session is None:
            restored = lv.restore_session()  # restarted while WoW was running: pick up where we were
            if restored:   # the looks too: the game only says when they change
                game.browser.set_look(lv.accent, lv.ui_font, lv.look)
        self.set_ready(game, True)
        self.tell_game_versions(game)
        if restored and lv.player is not None:
            # and say hello: the music may not change for a while, and the game waits to hear
            # from us after an update. (If the music app's first news came before the session
            # was back, it was dropped; if it hasn't come yet, it publishes when it does.)
            lv.publish()
        threading.Thread(target=self.game_fonts, args=(game,), daemon=True, name="game-fonts").start()
        log(f"{game.name}: ready")
        return created

    def choose_game_folder(self):
        """The tray's Find World of Warcraft: pick the World of Warcraft folder by hand, or one
        game's folder inside it."""
        try:
            import tkinter as tk
            from tkinter import filedialog
            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            path = filedialog.askdirectory(parent=root, mustexist=True,
                                           title="Choose your World of Warcraft folder, or one game's folder in it")
            root.destroy()
        except Exception as e:
            log(f"couldn't show the folder picker: {e}")
            return
        if path and not self.use_folder(path):
            MB_ICONWARNING, MB_TOPMOST = 0x30, 0x40000
            ctypes.windll.user32.MessageBoxW(
                None, f"World of Warcraft isn't in {os.path.normpath(path)}.\n\nChoose the World of Warcraft "
                "folder: the one with folders like _retail_ or _classic_era_ in it.", "Cassette",
                MB_ICONWARNING | MB_TOPMOST)

    def use_folder(self, path):
        """Set up the games in a folder the player picked. False if there are none."""
        found = wowfind.from_chosen(path)
        if not found:
            log(f"no WoW game in the chosen folder: {path}")
            return False
        self.chosen = self.chosen + found
        self.look_again.set()
        return True

    def notify(self, text):
        try:
            if self.icon:
                self.icon.notify(text, "Cassette")
        except Exception:
            pass

    # -- tray --
    def describe(self):
        p = self.spotify.player
        if self.status != "running":
            return f"Cassette: {self.status}"
        preparing = self.preparing
        doing = f"preparing files for {preparing[0].name} {preparing[1]}%" if preparing else ""
        if not any(g.ready for g in self.games):
            return "Cassette: " + (doing or ("starting" if not self.none_told else "the addon isn't installed"
                                             if self.games else "World of Warcraft not found"))
        song = (f"{p.title} - {p.artist}" if p.available and p.title
                else f"{players.NAMES[self.spotify.app]} isn't playing")
        playing = [g for g in self.games if time.time() - g.last_message < 30]
        game = f"in {games.names(playing)}" if playing else "waiting for WoW"
        return f"{song}  ({doing or game})"

    def run_tray(self):
        import pystray
        from PIL import Image, ImageDraw

        try:  # Cassette's logo (tools/make_logo.py), carried with the app
            im = Image.open(os.path.join(getattr(sys, "_MEIPASS", HERE), "logo.png")).convert("RGBA")
        except OSError:
            im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            ImageDraw.Draw(im).rounded_rectangle((2, 2, 62, 62), 14, fill=(30, 215, 96, 255))

        def toggle_autostart(icon, item):
            set_autostart(not autostart_on())

        def open_log(icon, item):
            os.startfile(LOG_PATH)

        def quit_(icon, item):
            log("quit from the tray")
            self.quit()

        def check(icon, item):
            threading.Thread(target=self.check_updates, args=(True,), daemon=True, name="check").start()

        # the installed app's uninstaller (Inno Setup puts it beside the app)
        uninstaller = os.path.join(os.path.dirname(sys.executable), "unins000.exe")

        def uninstall(icon, item):
            log("uninstall from the tray")
            import subprocess
            subprocess.Popen([uninstaller], close_fds=True)
            quit_(icon, item)  # out of the way, so nothing is in use while it's removed

        def find_game(icon, item):
            threading.Thread(target=self.choose_game_folder, daemon=True, name="choose-wow").start()

        def spotify_item(item):
            if self.web.signed_in():
                return f"Spotify: {self.web.user or 'connected'}..."
            return "Connect Spotify (playlists and search)..."

        menu = pystray.Menu(
            pystray.MenuItem(lambda item: self.describe(), None, enabled=False),
            pystray.MenuItem(lambda item: f"Update to {updates.text(self.update.version)}" if self.update else "Update",
                             lambda icon, item: self.install_update("the tray"), visible=lambda item: bool(self.update)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Find World of Warcraft...", find_game),
            pystray.MenuItem(spotify_item, lambda icon, item: self.open_setup()),
            pystray.MenuItem("Start with Windows", toggle_autostart, checked=lambda item: autostart_on()),
            pystray.MenuItem("Check for updates", check),
            pystray.MenuItem("Open log", open_log),
            pystray.MenuItem("Uninstall Cassette...", uninstall,
                             visible=getattr(sys, "frozen", False) and os.path.exists(uninstaller)),
            pystray.MenuItem("Quit", quit_),
        )
        self.icon = pystray.Icon("Cassette", im, "Cassette", menu)

        def setup(icon):
            icon.visible = True
            threading.Thread(target=self.start, daemon=True, name="start").start()

            def tooltip():
                while True:
                    try:
                        icon.title = self.describe()[:127]
                    except Exception:
                        pass
                    time.sleep(2)
            threading.Thread(target=tooltip, daemon=True, name="tooltip").start()

        self.icon.run(setup)


def check_tabs():
    """Cassette.exe --check-tabs: log how many tabs each browser's strip shows (never their names),
    or why they can't be read. YouTube Music mode needs this to tell YouTube's sound from other tabs'."""
    import browsertabs
    reader = browsertabs.TabCheck(log)
    for program in sorted(set(players.BROWSER_NAMES)):
        try:
            started = time.time()
            n = len(reader._read_tabs(program))
            log(f"tab check: {program}: {n} tabs ({time.time() - started:.1f} s)")
        except Exception as e:
            log(f"tab check: {program}: can't read the tabs ({type(e).__name__}: {e})")


def main():
    if "--version" in sys.argv:
        print(VERSION)
        return
    if "--check-tabs" in sys.argv:   # can it read the browsers' tab strips? (counts only, no names)
        check_tabs()
        return
    cfg = load_config()
    if not single_instance():
        log("already running; this copy exits")
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # real screen pixels for the strip
    except Exception:
        pass
    log(f"starting Cassette companion {VERSION}")
    package = appdata_redirected()
    if package:
        log(f"WARNING: started from inside {package}: Windows keeps this copy's settings and sign-in "
            "private to that app. Start Cassette with Start-Cassette.bat or at Windows sign-in instead.")
    Companion(cfg).run_tray()
    os._exit(0)  # the worker threads are daemons; leave promptly


if __name__ == "__main__":
    main()
