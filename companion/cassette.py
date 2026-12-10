"""Cassette companion: your music (Spotify, YouTube Music or Apple Music) in WoW.

Runs in the system tray. Reads the Cassette addon's commands off the screen (strip), works the
music app through Windows' media controls and mixer (spotify, players), and sends the song,
cover and play state back into the game through files in the addon's folder (live). Playlists
and search are Spotify's (web, browse).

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
import likes     # noqa: E402
import live      # noqa: E402
import render    # noqa: E402
import connect_window     # noqa: E402
import players  # noqa: E402
import spotify   # noqa: E402
import strip     # noqa: E402
import updates   # noqa: E402
import web       # noqa: E402
import wowfind   # noqa: E402

VERSION = "0.3.1"
DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "Cassette")
OLD_NAME = "Jukebox"  # the working name before release: its data and autostart are carried over
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
LOG_PATH = os.path.join(DATA_DIR, "companion.log")
ADDON = "Cassette"     # the addon's folder name
FLAVOR = "_forever_"  # WoW Forever
DEFAULTS = {
    "addon_dir": "",  # found at start-up (find_addon_dir) unless set here
    "ui_font": "",    # a font file to use when the game's own can't be read
    "check_updates": True,  # ask GitHub for a newer version at start-up and twice a day
    "music_app": "spotify",  # the app to follow (players.NAMES); the game's options change it
}
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
STALE_SECONDS = 5  # commands older than this were drawn while we couldn't see them: drop them

_console = "--console" in sys.argv
_log_lock = threading.Lock()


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


def addon_dir_in(forever):
    return os.path.join(forever, "Interface", "AddOns", ADDON)


def find_addon_dir():
    """Where the addon lives in WoW Forever, wherever the game was installed (wowfind). '' if
    WoW Forever isn't found."""
    forever = wowfind.find_forever()
    return addon_dir_in(forever) if forever else ""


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
            shutil.copy2(os.path.join(dirpath, name), os.path.join(addon_dir, rel, name))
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
    # the game moved, never found yet, or the addon's name changed: look for it again
    if (not cfg.get("addon_dir") or not os.path.isdir(os.path.dirname(cfg["addon_dir"]))
            or os.path.basename(os.path.normpath(cfg["addon_dir"])) != ADDON):
        found = find_addon_dir()
        if found:
            cfg["addon_dir"] = found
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
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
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
        self.last_game = 0.0
        self.live = live.Live(cfg["addon_dir"], cfg["ui_font"], log, os.path.join(DATA_DIR, "session.json"))
        self.spotify = spotify.Spotify(self.on_spotify, log, cfg.get("music_app"))
        self.mixer = spotify.Mixer(self.spotify, log, os.path.join(DATA_DIR, "duck.json"))
        self.strip = strip.StripReader(self.on_message, log)
        self.web = web.WebApi(os.path.join(DATA_DIR, "spotify.bin"), log)
        self.live.spotify_account = self.web.signed_in
        self.spotify.start_spotify = self.start_spotify
        # the addon's last LOOK, kept from the last run too: drawn with it from the start (an
        # app restart or update mid-game), and redrawn once the game's fonts are read
        self.last_look = cfg.get("look")
        self.browser = browse.Browser(self.web, self.live, self.spotify.open_spotify, cfg["ui_font"], log)
        self.likes = likes.Likes(self.web, self.live, log, lambda: self.spotify.app == "spotify")
        self.icon = None
        self.update = None        # a newer release (updates.Release), once one is found
        self.update_told = None   # the version the tray last announced
        self.updating = False
        self.linked = False       # the addon's folder is known and there: talking to the game
        self.look_again = threading.Event()  # wakes the search for the game (a folder was chosen)
        self.install_error = None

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
        self.live.publish()
        self.likes.recheck()

    def on_spotify(self, player, reason):
        if reason in ("song", "opened", "closed"):
            log(f"{reason}: {player.title} - {player.artist}" if player.available else reason)
        if reason in ("song", "closed") or (reason == "opened" and not self.likes.title):
            self.likes.song_changed(player.title if player.available else "")   # (before the record goes out)
        elif reason == "play":
            self.likes.resumed()
        self.live.update(player)
        if reason == "song":
            self.browser.song_changed()

    GAME_FONTS = ("FRIZQT__.TTF", "ARIALN.TTF")  # WoW's own fonts, read from its data once

    def game_root(self):
        return os.path.dirname(os.path.dirname(os.path.dirname(self.cfg["addon_dir"])))  # ...\_forever_

    def font_file(self, wow_path):
        """A font path as WoW names it ("Interface\\AddOns\\X\\font.ttf") -> the file on this PC.
        WoW's own fonts (Fonts\\...) live inside its data: the copies read from there at start-up
        (game_fonts) are used, else the configured font."""
        parts = wow_path.replace("/", "\\").split("\\")
        path = os.path.join(self.game_root(), *parts)
        if os.path.isfile(path):
            return path
        copy = os.path.join(DATA_DIR, "fonts", parts[-1].upper())
        if os.path.isfile(copy) and os.path.getsize(copy) > 0:
            return copy
        if self.cfg.get("ui_font") and os.path.isfile(self.cfg["ui_font"]):
            return self.cfg["ui_font"]
        return os.path.join(DATA_DIR, "fonts", "FRIZQT__.TTF")  # the game's own (if it's been read)

    def game_fonts(self):
        """Read WoW's own fonts out of the player's game files, once (kept in our folder), so song
        names can be drawn in the game's font. Then redraw with it if it's the one in use."""
        try:
            import casc
        except Exception as e:
            log(f"can't read the game's fonts ({e})")
            return
        flavor = self.game_root()  # the whole path: the game may be anywhere (casc.find_wow_root)
        got = []
        for name in self.GAME_FONTS:
            try:
                if casc.font_file(os.path.join(DATA_DIR, "fonts"), name, flavor=flavor):
                    got.append(name)
            except Exception as e:
                log(f"couldn't read {name} from the game files: {e}")
        if got:
            log("the game's fonts are ready: " + ", ".join(got))
        if self.last_look:
            self.on_look(self.last_look)

    def on_look(self, args):
        """LOOK <cover units> <r> <g> <b> <theme> <font path>: the player's layout, accent colour,
        theme and font. (Older addons send no theme.)"""
        if len(args) < 5 or not all(a.isdigit() for a in args[:4]):
            return
        self.last_look = list(args)
        if self.cfg.get("look") != self.last_look:
            self.cfg["look"] = self.last_look
            save_config(self.cfg)
        cover, r, g, b = (int(a) for a in args[:4])
        rest = args[4:]
        look = "ellesmere"
        if rest and rest[0] in render.THEMES:
            look, rest = rest[0], rest[1:]
        font = self.font_file(" ".join(rest))
        log(f"look: cover {cover}, accent {r},{g},{b}, theme {look}, font {os.path.basename(font)}")
        self.browser.set_look((r, g, b), font, look)
        self.live.set_look(max(8, min(400, cover)), font, look, (r, g, b))

    def set_music_app(self, key):
        """MUSIC <spotify|youtube|apple>: the music app chosen in the game's options. Kept, so the
        app follows it from start-up next time too."""
        if key not in players.NAMES:
            return
        if key != self.cfg.get("music_app"):
            self.cfg["music_app"] = key
            save_config(self.cfg)
            log(f"music app: {players.NAMES[key]}")
        self.spotify.set_app(key)
        self.likes.recheck()

    def take_shot(self, args):
        """SHOT <name> <x> <y> <w> <h>: the addon's showcase (/cassette showcase) asks for a picture of
        part of the game window (pixels, from its top-left): saved to the showcase folder for
        the download pages. Only what's on screen there is read; nothing is sent to the game."""
        import re
        from PIL import Image
        if len(args) < 5 or not all(a.isdigit() for a in args[1:5]):
            return
        name = re.sub(r"[^a-z0-9-]", "", args[0].lower())[:40] or "shot"
        x, y, w, h = (int(a) for a in args[1:5])
        hwnd = strip.wow_window()
        if not hwnd or w < 8 or h < 8 or w > 4000 or h > 3000:
            return
        im = Image.frombuffer("RGBA", (w, h), strip.grab(hwnd, w, h, x, y), "raw", "BGRA", 0, 1).convert("RGB")
        folder = os.path.join(DATA_DIR, "showcase")
        os.makedirs(folder, exist_ok=True)
        self.shots = getattr(self, "shots", 0) + 1
        path = os.path.join(folder, f"{time.strftime('%H%M%S')}-{self.shots:02d}-{name}.png")
        im.save(path)
        log(f"showcase: saved {os.path.basename(path)} ({w}x{h})")

    def take_clip(self, args):
        """CLIP <name> <x> <y> <w> <h> <ms>: like SHOT, but that part of the game window for a
        moment, as an animated GIF (the compact player opening, for the download pages).
        Recorded in the background, about 30 pictures a second; nothing is sent to the game."""
        import re
        if len(args) < 6 or not all(a.isdigit() for a in args[1:6]):
            return
        name = re.sub(r"[^a-z0-9-]", "", args[0].lower())[:40] or "clip"
        x, y, w, h, ms = (int(a) for a in args[1:6])
        hwnd = strip.wow_window()
        if not hwnd or w < 8 or h < 8 or w > 2000 or h > 1500 or not 200 <= ms <= 10000:
            return
        folder = os.path.join(DATA_DIR, "showcase")
        threading.Thread(target=record_clip, daemon=True, name="clip",
                         args=(hwnd, x, y, w, h, ms / 1000, folder, name)).start()

    def on_message(self, data):
        """A message from the addon (see Strip.lua): seven 16-bit numbers - time, session, next
        mail, record, art, view, pixels per unit x100 - then the command as text."""
        parts = data[14:].decode("utf-8", "replace").split()
        if len(data) < 15 or not parts:
            log(f"unreadable message: {data!r}")
            return
        t, nonce, mail, record, art, view, ppu = struct.unpack(">7H", data[:14])
        cmd, args = parts[0], parts[1:]
        now = int(time.time())
        age = (now - t) % 65536
        if age > STALE_SECONDS:
            log(f"dropped a {age} s old {cmd} (WoW was covered when it was sent)")
            return
        self.last_game = time.time()
        if self.live.hello(nonce, mail, record, art, view, ppu, now - age) and self.mixer.duck < 0.999:
            self.mixer.do("set_duck", 100)  # a new game session (a /reload) starts undipped
        if cmd == "SHOT":
            self.take_shot(args)
            return
        if cmd == "CLIP":
            self.take_clip(args)
            return
        if cmd == "LOOK":
            self.on_look(args)
            return
        if cmd == "CAPS":   # what the addon understands (1: the heart), once a game session
            if args and args[0].isdigit():
                if self.live.session and self.live.session.caps != int(args[0]):   # (said again while it updates us)
                    log(f"the game understands: {'the heart' if args[0] == '1' else args[0]}")
                self.live.set_caps(int(args[0]))
                self.likes.recheck()
            return
        if cmd in ("BR", "PG", "OP", "PL", "PS", "BK", "FD"):
            log(f"browser {cmd} {' '.join(args)}".rstrip())
            nums = [int(a) for a in args if a.isdigit()]
            if cmd == "BR":
                self.browser.do("browse", (args or ["P"])[0])
            elif cmd == "FD" and args:
                self.browser.do("search", " ".join(args)[:100])
            elif cmd == "BK" and nums:
                self.browser.do("back", nums[0])
            # (a third number, from newer addons: the kind of list the view showed)
            kind = nums[2] if len(nums) >= 3 else None
            if cmd in ("PG", "OP") and len(nums) >= 2:
                self.browser.do({"PG": "page", "OP": "open"}[cmd], nums[0], nums[1], kind)
            elif cmd in ("PL", "PS") and len(nums) >= 2:
                self.browser.do("play", nums[0], nums[1], cmd == "PS", kind)
            # the new page or the song changing answers these; a slow Spotify (search) mustn't
            # look like the companion stopped, so say we heard if nothing's out in a moment
            timer = threading.Timer(1.2, self.live.ack, (time.time(),))
            timer.daemon = True
            timer.start()
            return
        if cmd == "D":
            if args and args[0].isdigit():
                if (int(args[0]) < 100) != (self.mixer.duck < 0.999):
                    log("music dip " + ("on" if int(args[0]) < 100 else "off"))
                self.mixer.do("set_duck", int(args[0]))
            return  # no ack needed: the widget shows the dip itself
        if cmd != "H":
            log(f"command {cmd} {' '.join(args)}".rstrip())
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
            self.live.update_started()
            self.install_update("game")
        elif cmd == "MUSIC":   # the music app chosen in the game's options (and at connecting)
            self.set_music_app(args[0] if args else "")
        elif cmd == "LK":      # the heart: LK 1 like, LK 0 unlike, LK swap
            # (an addon that sends LK knows the heart: this app may have been updated after its CAPS)
            if self.live.session and not self.live.session.caps:
                self.live.set_caps(1)
            self.likes.want({"1": True, "0": False}.get(args[0]) if args else None)
        # answered even when nothing changes; a check-in (H) too: the addon may be asking if we're there
        timer = threading.Timer(1.2, self.live.ack, (time.time(),))
        timer.daemon = True
        timer.start()

    def check_pools(self):
        """An addon manager (CurseForge, WowUp) updating the addon replaces its whole folder, and
        the placeholder files in live\\ go with it, so nothing can reach the game. Make them again,
        and ask for the /reload WoW needs to see new files."""
        addon_dir = self.cfg["addon_dir"]
        if os.path.exists(self.live.path("m0")) or not os.path.isfile(os.path.join(addon_dir, ADDON + ".toc")):
            return
        log("the addon's folder was replaced (an addon update?): making the placeholder files again")
        t0 = time.time()
        self.status = "preparing files"
        try:
            created = self.live.ensure_pools(lambda i, n: setattr(self, "status", f"preparing files {100 * i // n}%"))
        finally:
            self.status = "running"
        log(f"created {created} placeholder files in {time.time() - t0:.1f} s")
        self.tell_game_versions()
        if strip.wow_window():
            self.notify(f"The {ADDON} addon was updated: type /reload once in WoW so it can show your music.")

    # -- new versions (updates.py) --
    def tell_game_versions(self):
        """This app's version and the newest one found (0: none) go to the game (live: app_0/1)."""
        if not self.linked:
            return
        newest = self.update.version if self.update else None
        try:
            self.live.set_app_info(updates.code(updates.parse(VERSION)), updates.code(newest))
        except OSError as e:
            log(f"couldn't tell the game the app's version: {e}")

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
            self.install_update("start-up question")
        else:
            log(f"update to {new}: not now")

    def install_update(self, source):
        """Download the new version, check it, and let its installer replace this app. The
        installer starts the new one when it's done, and WoW carries on without a /reload."""
        if self.updating:
            return
        if not getattr(sys, "frozen", False):  # running from source: there's nothing to replace
            log("update: not the installed app, so opening the releases page instead")
            self.live.update_failed()
            import webbrowser
            webbrowser.open(updates.PAGE)
            return
        self.updating = True
        threading.Thread(target=self._update, args=(source,), daemon=True, name="update").start()

    def _update(self, source):
        try:
            rel = self.update or self.check_updates(manual=True)
            if not rel:
                self.live.update_failed()   # (none to install: check_updates said why by the clock)
                return
            log(f"update to {updates.text(rel.version)} (from the {source}): downloading")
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
            self.live.update_failed()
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

    def keep_window_filled(self):
        while True:
            time.sleep(3)
            try:
                self.check_pools()
            except OSError as e:
                log(f"couldn't make the placeholder files: {e}")
            try:
                self.live.top_up()
            except Exception as e:
                log(f"top-up failed: {e}")
            if not self.strip.wow_seen and self.mixer.duck < 0.999:
                log("WoW closed during a music dip: back to full")
                self.mixer.do("set_duck", 100)

    def start(self):
        for th in (self.spotify, self.mixer):  # music control works without the game too
            th.start()
        threading.Thread(target=self.update_loop, daemon=True, name="updates").start()
        if self.game_ready():
            self.connect_game()
            return
        if not self.cfg["addon_dir"]:
            log("WoW Forever wasn't found: looking again every few seconds, and when the game starts")
            self.status = "WoW Forever not found"
            self.notify("Cassette couldn't find WoW Forever. Start the game and Cassette finds it, or "
                        "choose Find WoW Forever in this icon's menu.")
        else:
            self.status = f"the {ADDON} addon isn't installed"
            self.notify(f"Install the {ADDON} addon in WoW Forever: Cassette connects as soon as it's there.")
        threading.Thread(target=self.wait_for_game, daemon=True, name="find-wow").start()

    def use_game(self, forever):
        """WoW Forever is in this folder (...\\_forever_): remember it."""
        addon_dir = addon_dir_in(forever)
        self.cfg["addon_dir"] = addon_dir
        save_config(self.cfg)
        self.live.dir = os.path.join(addon_dir, "live")
        log(f"WoW Forever: {forever}")

    def game_ready(self):
        """Find WoW Forever if it isn't known yet, and put this app's addon in it (or update it).
        True once the addon's folder is there."""
        addon_dir = self.cfg["addon_dir"]
        if not addon_dir:
            forever = wowfind.find_forever()
            if not forever:
                return False
            self.use_game(forever)
            addon_dir = self.cfg["addon_dir"]
        try:
            did = install_addon(addon_dir)
            if did:
                log(f"{did} the addon in {addon_dir}")
                self.notify(f"The {ADDON} addon was {did}. If WoW is open, type /reload once.")
        except OSError as e:
            if str(e) != self.install_error:
                log(f"couldn't put the addon in {addon_dir}: {e}")
            self.install_error = str(e)
        ok = os.path.isdir(addon_dir)
        if not ok and self.install_error is None:
            log(f"the {ADDON} addon isn't installed at {addon_dir}")
            self.install_error = ""
        return ok

    def wait_for_game(self):
        """Not found at start-up: look again now and then (the game starting tells us where it
        is), or as soon as a folder is chosen from the tray."""
        while not self.linked:
            self.look_again.wait(10)
            self.look_again.clear()
            if self.game_ready():
                self.connect_game()
                self.notify("Cassette found WoW Forever. If the game is open, type /reload once.")
                self.refresh_menu()

    def choose_game_folder(self):
        """The tray's Find WoW Forever: pick the World of Warcraft folder by hand."""
        try:
            import tkinter as tk
            from tkinter import filedialog
            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            path = filedialog.askdirectory(parent=root, mustexist=True,
                                           title="Choose your World of Warcraft folder (the one with _forever_ in it)")
            root.destroy()
        except Exception as e:
            log(f"couldn't show the folder picker: {e}")
            return
        if not path:
            return
        forever = wowfind.from_chosen(path)
        if not forever:
            log(f"chosen folder isn't WoW Forever's: {path}")
            MB_ICONWARNING, MB_TOPMOST = 0x30, 0x40000
            ctypes.windll.user32.MessageBoxW(
                None, f"WoW Forever isn't in {os.path.normpath(path)}.\n\nChoose the World of Warcraft "
                "folder: the one with _forever_ in it.", "Cassette", MB_ICONWARNING | MB_TOPMOST)
            return
        self.use_game(forever)
        self.look_again.set()

    def connect_game(self):
        """The addon's folder is there: get it ready and start talking to the game."""
        self.status = "preparing files"
        t0 = time.time()
        created = self.live.ensure_pools(lambda i, n: setattr(self, "status", f"preparing files {100 * i // n}%"))
        if created:
            log(f"created {created} placeholder files in {time.time() - t0:.1f} s")
            if strip.wow_window():
                log("WoW was already running: it needs one /reload to see the new files")
                self.notify("WoW was already running: type /reload once so Cassette can show your music.")
        if not created and strip.wow_window():
            if self.live.restore_session():  # restarted while WoW was running: pick up where we were
                # the looks too: the game only says when they change
                self.browser.set_look(self.live.accent, self.live.ui_font, self.live.look)
                # and say hello: the music may not change for a while, and the game waits to hear
                # from us after an update. (If the music app's first news came before the session
                # was back, it was dropped; if it hasn't come yet, it publishes when it does.)
                if self.live.player is not None:
                    self.live.publish()
        self.linked = True
        self.tell_game_versions()
        self.strip.start()
        threading.Thread(target=self.keep_window_filled, daemon=True, name="top-up").start()
        threading.Thread(target=self.game_fonts, daemon=True, name="game-fonts").start()
        self.status = "running"
        log(f"Cassette companion {VERSION} running")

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
        song = (f"{p.title} - {p.artist}" if p.available and p.title
                else f"{players.NAMES[self.spotify.app]} isn't playing")
        game = "in game" if time.time() - self.last_game < 30 else "waiting for WoW"
        return f"{song}  ({game})"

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
                             lambda icon, item: self.install_update("tray"), visible=lambda item: bool(self.update)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Find WoW Forever...", find_game, visible=lambda item: not self.linked),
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
