"""One app, several WoW games: setting them up, telling their windows apart, and answering the right
one (companion/games.py, strip.py, and cassette.py's Companion).

Run with the companion's Python:  companion\\.venv\\Scripts\\python.exe tools\\test_games.py
Everything is a stand-in in a temporary folder: the games, their windows, the screen, the mixer
and the app's own data folder. Nothing of the real app, WoW or the registry is touched.
"""
import json
import os
import shutil
import struct
import sys
import tempfile
import time
import webbrowser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "companion"))

tmp = tempfile.mkdtemp(prefix="cassette-games-")
os.environ["LOCALAPPDATA"] = os.path.join(tmp, "AppData")   # (before cassette works out its data folder)

import casc  # noqa: E402
import cassette  # noqa: E402
import live  # noqa: E402
import strip  # noqa: E402
import tga  # noqa: E402
import updates  # noqa: E402
import wowfind  # noqa: E402
from spotify import Player  # noqa: E402

assert cassette.DATA_DIR.startswith(tmp)
failures = []


def check(label, cond, detail=""):
    print(("OK   " if cond else "FAIL ") + label + ("" if cond else f"  ({detail})"))
    if not cond:
        failures.append(label)


# -- stand-ins --
live.MAIL, live.RECORDS, live.ART, live.VIEWS = 700, 80, 60, 40   # small pools: made quickly
cassette.carry_over_old_name = lambda: None                       # (it looks in the registry)
logged = []
cassette.log = logged.append
casc.font_file = lambda *a, **k: None
pages = []
webbrowser.open = pages.append   # (an update asked for from source opens the releases page)
real_find = wowfind.find_games
install = {"wow": None}     # where the stand-in WoW is
wowfind.find_games = lambda known=(), sources=None: real_find(known, [lambda: [install["wow"]]])
screen = []                 # the open WoW windows, front to back
strip.wow_windows = lambda: list(screen)
strip.wow_window = lambda: screen[0].hwnd if screen else None

cassette.HERE = os.path.join(tmp, "app")     # the app, with the addon it ships
PRODUCTS = {"_retail_": "wow", "_forever_": "wowf", "_classic_": "wow_classic", "_classic_era_": "wow_classic_era",
            "_anniversary_": "wow_anniversary", "_ptr_": "wowt"}


def write_addon(folder, version):
    os.makedirs(folder, exist_ok=True)
    for name, text in (("Cassette.toc", f"## Version: {version}\n"), ("Core.lua", f"-- {version}")):
        with open(os.path.join(folder, name), "w") as f:
            f.write(text)


write_addon(os.path.join(cassette.HERE, "addon", "Cassette"), "0.4.0")


def make_wow(name, flavors, listed=None):
    base = os.path.join(tmp, name, "World of Warcraft")
    for f in flavors:
        os.makedirs(os.path.join(base, f))
        open(os.path.join(base, f, "Wow.exe"), "w").close()
        with open(os.path.join(base, f, ".flavor.info"), "w") as g:
            g.write(f"Product Flavor!STRING:0\n{PRODUCTS[f]}\n")
    list_products(base, listed or flavors)
    install["wow"] = base
    return base


def list_products(base, flavors):
    with open(os.path.join(base, ".build.info"), "w") as f:
        f.write("Branch!STRING:0|Active!DEC:1|Product!STRING:0\n" + "".join(f"eu|1|{PRODUCTS[x]}\n" for x in flavors))


class FakeMixer:
    DUCK_LEASE = 40

    def __init__(self):
        self.jobs, self.duck = [], 1.0

    def do(self, job, *args):
        self.jobs.append((job, *args))


def start_app(config=None):
    """A fresh app (its data folder kept unless `config` is given), not started: the tests turn
    its wheels by hand."""
    if config is not None:
        shutil.rmtree(cassette.DATA_DIR, ignore_errors=True)
        os.makedirs(cassette.DATA_DIR)
        with open(cassette.CONFIG_PATH, "w") as f:
            json.dump(config, f)
    c = cassette.Companion(cassette.load_config())
    c.listen = lambda: None
    c.game_fonts = lambda game: None
    c.mixer = c.dips.mixer = FakeMixer()
    c.notes = []
    c.notify = c.notes.append
    c.status = "running"
    return c


def game(c, flavor):
    return next((g for g in c.games if wowfind.flavor(g.folder) == flavor), None)


def window(base, flavor, hwnd):
    return strip.Window(hwnd, os.path.join(base, flavor))


def say(c, w, text, nonce=100, mail=0, record=1, art=1, view=1, when=None):
    """A message from the addon in window w."""
    t = int(when or time.time()) % 65536
    c.on_message(struct.pack(">7H", t, nonce, mail, record, art, view, 100) + text.encode(), w)


def number(folder, name):
    with open(os.path.join(folder, "live", name + ".tga"), "rb") as f:
        return tga.number_value(*struct.unpack("<HH", f.read(18)[12:16]))


def files(g):
    """Everything in the game's folder, by name: (time, size) of each file."""
    out = {}
    for d, _, names in os.walk(g.folder):
        for n in names:
            st = os.stat(os.path.join(d, n))
            out[os.path.join(d, n)] = (st.st_mtime_ns, st.st_size)
    return out


def settle(c):
    """Let news go out (live waits 0.15 s for more), and the background cleaning finish."""
    time.sleep(0.05)
    for g in c.games:
        if g.live.debounce:
            g.live.debounce.join(5)
        if g.live.cleaner:
            g.live.cleaner.join(10)


def song(title):
    return Player(available=True, key=title, title=title, artist="A", duration=200, playing=True, sample=time.time())


def saved():
    with open(cassette.CONFIG_PATH, encoding="utf-8") as f:
        return json.load(f)


def main():
    # -- several games, a leftover, a PTR --
    screen.clear()
    wow = make_wow("one", ("_retail_", "_forever_", "_classic_", "_classic_era_", "_ptr_"),
                   listed=("_retail_", "_forever_", "_classic_era_", "_ptr_"))
    c = start_app({})
    c.setup_round()
    check("the installed games are found; not a leftover _classic_, nor a PTR without the addon",
          [g.name for g in c.games] == ["WoW Forever", "Retail", "Classic Era"], [g.name for g in c.games])
    check("the addon is put in each, and each gets its placeholder files",
          all(g.has_addon() and g.ready and os.path.exists(g.live.path("m699")) for g in c.games))
    check("...and not in the others", not wowfind.has_addon(os.path.join(wow, "_classic_"))
          and not wowfind.has_addon(os.path.join(wow, "_ptr_")))
    check("one notification for all of them", c.notes ==
          ["The Cassette addon was installed in WoW Forever, Retail and Classic Era."], c.notes)
    check("where it's been put is remembered, for the uninstaller too",
          saved()["addon_dirs"] == [g.addon_dir for g in c.games])
    check("WoW Forever is the game 0.3.1 would find in the settings", saved()["addon_dir"] == game(c, "_forever_").addon_dir)
    c.setup_round()
    check("looking again changes nothing and says nothing", len(c.games) == 3 and len(c.notes) == 1)

    # -- two open at once: the right one is answered --
    forever, retail, era = (game(c, f) for f in ("_forever_", "_retail_", "_classic_era_"))
    before = {g: files(g) for g in c.games}
    fw, rw = window(wow, "_forever_", 11), window(wow, "_retail_", 22)
    screen[:] = [fw, rw]
    c.on_windows(screen)
    check("both open games are known", forever.open and retail.open and not era.open)
    c.on_spotify(song("One"), "song")
    say(c, fw, "H", nonce=501)
    say(c, rw, "H", nonce=602)
    settle(c)
    check("each game has its own session", forever.live.session.nonce == 501 and retail.live.session.nonce == 602)
    check("...and hears the song", forever.live.record > 0 and retail.live.record > 0
          and number(forever.addon_dir, f"r{forever.live.record}_0") == 1)
    check("a closed game isn't written to", files(era) == before[era])
    f0, r0 = forever.live.record, retail.live.record
    c.on_spotify(song("Two"), "song")
    settle(c)
    check("a song change goes to every open game", forever.live.record > f0 and retail.live.record > r0)
    f0, r0 = forever.live.record, retail.live.record
    say(c, rw, "V 40", nonce=602, record=r0 + 1)
    check("the volume is everyone's", c.mixer.jobs[-1] == ("set", 40))
    time.sleep(1.4)   # (the "heard you" goes out after 1.2 s)
    check("the answer to a command goes to the game that asked", retail.live.record > r0 and forever.live.record == f0,
          (retail.live.record, r0, forever.live.record, f0))
    say(c, rw, "BR P", nonce=602, record=retail.live.record + 1)
    time.sleep(0.5)
    check("a browser page too", retail.live.view == 1 and forever.live.view == 0)
    say(c, fw, "UPDATE", nonce=501)
    check("an update that fails is told to the game that asked",
          forever.live.failed_until > 0 and retail.live.failed_until == 0 and pages == [updates.PAGE])

    # -- looks are each game's own --
    os.makedirs(os.path.join(retail.folder, "Interface", "AddOns", "X"))
    font = os.path.join(retail.folder, "Interface", "AddOns", "X", "f.ttf")
    shutil.copy(os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "arial.ttf"), font)
    say(c, rw, r"LOOK 60 1 2 3 classic Interface\AddOns\X\f.ttf", nonce=602)
    say(c, fw, r"LOOK 44 9 8 7 modern Interface\AddOns\X\f.ttf", nonce=501)
    check("a look belongs to its game", (retail.live.cover_units, retail.live.look, forever.live.cover_units, forever.live.look)
          == (60, "classic", 44, "modern"))
    check("a font is looked up in the game that asked", retail.live.ui_font == font and forever.live.ui_font != font)
    cfg = saved()
    check("WoW Forever's look is kept where 0.3.1 has it, the other's beside it",
          cfg["look"][0] == "44" and cfg["looks"][retail.addon_dir][0] == "60", cfg)

    # -- the dip's owner --
    c.mixer.jobs.clear()
    say(c, rw, "D 30", nonce=602)
    check("Retail dips the music", c.mixer.jobs == [("set_duck", 30)])
    say(c, fw, "H", nonce=501)
    say(c, fw, "D 100", nonce=501)
    say(c, fw, "H", nonce=777)    # (WoW Forever reloads)
    check("...and nothing WoW Forever says ends it, not even its /reload", c.mixer.jobs == [("set_duck", 30)], c.mixer.jobs)
    screen[:] = [rw]
    c.on_windows(screen)
    check("...or closing it", c.mixer.jobs == [("set_duck", 30)] and not forever.open)
    say(c, rw, "H", nonce=603)
    check("Retail's own /reload ends it", c.mixer.jobs[-1] == ("set_duck", 100))
    say(c, rw, "D 30", nonce=603)
    screen[:] = [fw]
    c.on_windows(screen)
    check("and so does closing Retail", c.mixer.jobs[-1] == ("set_duck", 100) and not retail.open and forever.open)
    say(c, rw, "D 30", nonce=603)
    say(c, fw, "D 60", nonce=777)
    check("two dips at once: the lower one counts", c.mixer.jobs[-1] == ("set_duck", 30))
    say(c, rw, "D 100", nonce=603)
    check("...and when it ends, the other's goes on", c.mixer.jobs[-1] == ("set_duck", 60))
    say(c, fw, "D 100", nonce=777)
    check("...until it ends too", c.mixer.jobs[-1] == ("set_duck", 100))

    # -- cutscene pause's owner --
    cut_calls = []
    c.pauses.spotify = type("FakeSpot", (), {
        "cutscene_pause": lambda self: cut_calls.append("pause"),
        "cutscene_resume": lambda self: cut_calls.append("resume"),
    })()
    say(c, rw, "C 1", nonce=603)
    check("Retail starts a cutscene: pauses music", cut_calls == ["pause"], cut_calls)
    say(c, fw, "H", nonce=777)
    say(c, fw, "C 0", nonce=777)
    say(c, fw, "H", nonce=778)   # WoW Forever reloads
    check("...nothing WoW Forever says ends Retail's cutscene pause", cut_calls == ["pause"], cut_calls)
    say(c, fw, "C 1", nonce=778)
    check("two games in cutscenes at once: no double-pause", cut_calls == ["pause"], cut_calls)
    say(c, rw, "C 0", nonce=603)
    check("...Retail ending doesn't resume while WoW Forever is still in a cutscene", cut_calls == ["pause"], cut_calls)
    say(c, fw, "C 0", nonce=778)
    check("...resumes once both cutscenes end", cut_calls == ["pause", "resume"], cut_calls)
    say(c, rw, "C 1", nonce=603)
    say(c, rw, "H", nonce=605)   # Retail reloads mid-cutscene
    check("Retail reloading ends its cutscene pause", cut_calls[-2:] == ["pause", "resume"], cut_calls)
    say(c, rw, "C 1", nonce=605)
    screen[:] = [fw]
    c.on_windows(screen)
    check("and closing Retail ends its cutscene pause too", cut_calls[-2:] == ["pause", "resume"], cut_calls)
    screen[:] = [fw, rw]
    c.on_windows(screen)
    say(c, rw, "H", nonce=603)

    # -- closed: nothing written, whatever happens; open again: up to date with its first message --
    screen[:] = [fw]
    c.on_windows(screen)
    settle(c)
    before, nr = files(retail), retail.live.next_record
    c.on_spotify(song("Three"), "song")
    c.everyone.set_like(2)
    c.everyone.publish()
    retail.live.top_up()
    c.tell_game_versions()
    settle(c)
    check("a game that has closed isn't written to, whatever the news", files(retail) == before and retail.live.next_record == nr)
    screen[:] = [fw, rw]
    say(c, rw, "H", nonce=604)
    settle(c)
    n = retail.live.record
    check("open again: its first message is answered with what's playing now",
          retail.open and n >= 1 and number(retail.addon_dir, f"r{n}_0") > 0 and retail.live.player.title == "Three")
    code = updates.code(updates.parse(cassette.VERSION))
    check("...and the app's version is there for it", number(retail.addon_dir, "app_0") == code)
    check("the last game played is remembered", saved()["last_game"] == retail.addon_dir)

    # -- the same window lost for a moment, same session --
    c.on_windows([fw])
    c.on_spotify(song("Four"), "song")
    settle(c)
    n = retail.live.record
    c.on_windows([fw, rw])
    retail.live.top_up()
    settle(c)
    check("news missed while a window was away goes out when it's back", retail.live.record > n
          and retail.live.art_key[0] == "Four", retail.live.art_key)

    # -- an unknown program, a window Windows won't name --
    stranger = strip.Window(33, os.path.join(wow, "_ptr_"))
    c.look_again.clear()
    f0 = forever.live.session.nonce
    c.on_windows([fw, stranger])
    say(c, stranger, "H", nonce=999)
    check("a game Cassette isn't in isn't mistaken for another", forever.live.session.nonce == f0 and c.look_again.is_set())
    check("a lone window with no folder to be had is the game 0.3.1 knew",
          c.game_of(strip.Window(1, ""), True) is forever and c.game_of(strip.Window(1, ""), False) is None)

    # -- the addon's folder replaced by an addon manager, in one game --
    c.on_windows(screen)
    c.notes.clear()
    names = sorted(os.listdir(retail.live.dir))
    os.remove(retail.live.path("m0"))
    c.look_again.clear()
    c.check_files()
    for n in names[:50]:
        if n != "m0.tga":
            os.remove(os.path.join(retail.live.dir, n))
    c.check_files()
    c.setup_round()
    check("an addon folder that's being deleted is left alone meanwhile", not retail.ready and not c.look_again.is_set()
          and not os.path.exists(retail.live.path("m0")))
    shutil.rmtree(retail.addon_dir)
    write_addon(retail.addon_dir, "0.4.0")
    c.check_files()
    c.everyone.publish()
    check("news while an addon's folder is being replaced: no error, nothing left there",
          not os.path.exists(retail.live.dir) and not any("failed" in m for m in logged), logged[-3:])
    c.check_files()
    check("an addon folder that was replaced is noticed", not retail.ready and forever.ready and c.look_again.is_set())
    c.setup_round()
    check("...and its files made again, with the /reload it needs", retail.ready and os.path.exists(retail.live.path("m0"))
          and c.notes == ["Type /reload once in Retail to finish."], c.notes)

    # -- deleted stays deleted --
    shutil.rmtree(era.addon_dir)
    c.check_files()
    c.setup_round()
    check("an addon deleted while the app runs isn't put back", not era.has_addon() and not era.ready)
    screen.clear()
    c = start_app()
    c.setup_round()
    era, retail = game(c, "_classic_era_"), game(c, "_retail_")
    check("...nor at the next start; the others carry on", not era.has_addon() and not era.ready and retail.ready
          and c.notes == [], c.notes)
    check("...and it's still on the uninstaller's list, which checks it's there", era.addon_dir in saved()["addon_dirs"])
    check("a folder with no game in it is refused", not c.use_folder(tmp))
    c.use_folder(era.folder)
    c.setup_round()
    check("choosing its folder from the tray puts it back", era.has_addon() and era.ready
          and c.notes == ["The Cassette addon was installed in Classic Era."], c.notes)

    # -- a game installed while the app runs; a PTR the player put the addon in --
    c.notes.clear()
    os.makedirs(os.path.join(wow, "_anniversary_"))
    open(os.path.join(wow, "_anniversary_", "WowClassic.exe"), "w").close()
    with open(os.path.join(wow, "_anniversary_", ".flavor.info"), "w") as f:
        f.write("Product Flavor!STRING:0\nwow_anniversary\n")
    list_products(wow, ("_retail_", "_forever_", "_classic_era_", "_ptr_", "_anniversary_"))
    write_addon(os.path.join(wow, "_ptr_", "Interface", "AddOns", "Cassette"), "0.3.1")
    c.setup_round()
    check("a game installed later is set up without a restart", game(c, "_anniversary_").ready)
    check("...and a PTR with the addon in it", game(c, "_ptr_").ready and c.notes ==
          ["The Cassette addon was installed in TBC Anniversary, and updated in Retail PTR."], c.notes)

    # -- the order files are made in, and the notifications, with a game open --
    wow = make_wow("two", ("_forever_", "_retail_", "_classic_era_"))
    screen[:] = [window(wow, "_classic_era_", 5)]
    c = start_app({"last_game": os.path.join(wow, "_retail_", "Interface", "AddOns", "Cassette")})
    order, real = [], c.prepare
    c.prepare = lambda g: (order.append((g.name, len(c.notes))), real(g))[1]
    c.setup_round()
    check("the open game first, then the last one played", [n for n, _ in order] == ["Classic Era", "Retail", "WoW Forever"], order)
    check("told once, as soon as the open game is ready", [k for _, k in order] == [0, 1, 1] and c.notes ==
          ["The Cassette addon was installed in WoW Forever, Retail and Classic Era. "
           "Type /reload once in Classic Era to finish."], (order, c.notes))

    # -- one game's folder can't be written: the others work --
    wow = make_wow("three", ("_forever_", "_retail_"))
    screen.clear()
    c = start_app({})
    real_install = cassette.install_addon

    def refuse(d):
        if "_forever_" in d:
            raise PermissionError("no")
        return real_install(d)
    cassette.install_addon = refuse
    c.setup_round()
    check("a game that can't be written to doesn't hold up the others", game(c, "_retail_").ready and not game(c, "_forever_").ready)
    cassette.install_addon = real_install
    c.setup_round()
    check("...and is tried again", game(c, "_forever_").ready)

    # -- nothing at all --
    install["wow"] = os.path.join(tmp, "nowhere")
    c = start_app({})
    c.setup_round()
    c.tell_none()
    check("no game: said once, by its name", c.games == [] and len(c.notes) == 1
          and "couldn't find World of Warcraft" in c.notes[0] and c.describe() == "Cassette: World of Warcraft not found")
    install["wow"] = wow
    c.setup_round()
    check("...and when one turns up, that's said", c.notes[-1] == "Cassette found WoW Forever and Retail.", c.notes)

    upgrade()
    windows()


def upgrade():
    """From 0.3.1, with WoW Forever open: its settings and session as 0.3.1 leaves them."""
    wow = make_wow("four", ("_forever_", "_retail_"))
    addon = os.path.join(wow, "_forever_", "Interface", "AddOns", "Cassette")
    write_addon(addon, "0.3.1")
    old = live.Live(addon, "", lambda m: None, os.path.join(tmp, "session-0.3.1.json"))
    old.ensure_pools()
    old.player = song("Before")
    old.boot = 2
    old.hello(1234, 0, 1, 1, 1, 100)
    old.set_caps(1)
    old.publish()
    old.cleaner.join(10)
    last, art = old.record, old.art
    config = {"addon_dir": addon, "ui_font": "", "check_updates": True, "music_app": "spotify",
              "look": ["52", "1", "2", "3", "classic", "Fonts\\FRIZQT__.TTF"]}
    fw = window(wow, "_forever_", 9)
    screen[:] = [fw]
    c = start_app(config)
    shutil.copy(os.path.join(tmp, "session-0.3.1.json"), os.path.join(cassette.DATA_DIR, "session.json"))
    c.on_spotify(song("Before"), "opened")   # (the music's news usually comes first)
    c.setup_round()
    settle(c)
    g = game(c, "_forever_")
    check("0.3.1 upgraded with the game open: its session carries on",
          g.live.session and g.live.session.nonce == 1234 and g.live.next_art > art)
    n = last + 1
    check("...and the game hears at once, in the next record it will read", g.live.record >= n and number(addon, "m0") >= n)
    v = [number(addon, f"r{n}_{f}") for f in range(7)]
    check("...that passes its checksum, with the start number moved on (the update is seen to finish)",
          (sum(v[:6]) + 1234) % 4096 == v[6] and v[5] // 1024 == 3, v)
    check("the addon was updated, its files kept", cassette._toc_version(addon) == (0, 4, 0) and c.notes ==
          ["The Cassette addon was installed in Retail, and updated in WoW Forever. Type /reload once in WoW Forever to finish."],
          c.notes)
    check("Retail is new", game(c, "_retail_").ready)
    cfg = saved()
    check("the settings still have all 0.3.1 needs", all(cfg[k] == config[k] for k in config), cfg)
    with open(os.path.join(cassette.DATA_DIR, "session.json"), encoding="utf-8") as f:
        s = json.load(f)
    check("...and so does session.json: WoW Forever's", s["nonce"] == 1234 and s["boot"] == 3 and s["record"] == g.live.next_record)
    say(c, fw, "H", nonce=1234, record=n + 1, art=art + 1)
    check("the look carries over", g.look == config["look"])
    # WoW Forever with the addon deleted before the upgrade: it stays that way
    shutil.rmtree(addon)
    screen.clear()
    c = start_app(config)
    c.setup_round()
    check("a 0.3.1 player's deleted addon isn't put back either", not wowfind.has_addon(os.path.join(wow, "_forever_"))
          and game(c, "_retail_").ready)


# -- the screen: which window's line is it? --
def line(seq, data):
    """A message as the addon draws it (Strip.lua): the top row's pixels, BGRA."""
    raw = [seq, len(data), strip.checksum(seq, data), *data]
    bits = "".join(f"{b:08b}" for b in raw)
    bits += "0" * (-len(bits) % 3)
    px = [(0, 1, 1), (1, 1, 0)] + [tuple(int(b) for b in bits[i:i + 3]) for i in range(0, len(bits), 3)]
    px += [(0, 0, 0)] * (strip.MAXSQ - len(px))
    return b"".join(bytes([b * 255, g * 255, r * 255, 255]) for r, g, b in px)


class Desktop:
    """Windows on a screen, front to back: hwnd -> [folder, frame, the line it's showing, minimised]."""

    def __init__(self):
        self.stack, self.grabs, self.lists = [], [], 0
        strip._exists = lambda h: any(w["hwnd"] == h for w in self.stack)
        strip._shown = lambda h: any(w["hwnd"] == h and not w["down"] for w in self.stack)
        strip._visible = lambda h: True
        strip._corner = lambda h: self.of(h)["frame"][:2]
        strip._frame = lambda h: self.of(h)["frame"]
        strip._in_front_order = self.order
        strip.grab = self.grab
        strip.wow_window = lambda: self.stack[0]["hwnd"] if self.stack else None
        strip.wow_windows = lambda: [strip.Window(w["hwnd"], w["folder"]) for w in self.stack]

    def of(self, h):
        return next(w for w in self.stack if w["hwnd"] == h)

    def add(self, hwnd, folder, frame):
        self.stack.insert(0, dict(hwnd=hwnd, folder=folder, frame=frame, line=None, down=False))

    def front(self, hwnd):
        w = self.of(hwnd)
        self.stack.remove(w)
        self.stack.insert(0, w)

    def order(self, windows):
        self.lists += 1
        by = {w.hwnd: w for w in windows}
        return [by[w["hwnd"]] for w in self.stack if w["hwnd"] in by]

    def grab(self, hwnd, w, h, x=0, y=0):
        """What the SCREEN shows at the window's corner: the front window there."""
        self.grabs.append(hwnd)
        cx, cy = self.of(hwnd)["frame"][:2]
        for o in self.stack:
            left, top, right, bottom = o["frame"]
            if not o["down"] and left <= cx < right and top <= cy < bottom:
                at_corner = (cx, cy) == (left, top)
                return (o["line"] if at_corner and o["line"] else bytes(4 * w))
        return bytes(4 * w)


def windows():
    d = Desktop()
    heard, opens = [], []
    r = strip.StripReader(lambda data, w: heard.append((os.path.basename(w.folder), data.decode())),
                          lambda ws: opens.append([w.hwnd for w in ws]), lambda m: None)

    def look():
        r.look()
        r.read()

    # one window: as before
    full = (0, 0, 2560, 1440)
    d.add(1, r"W:\_forever_", full)
    d.of(1)["line"] = line(1, b"one")
    look()
    check("one window: its message is read at the first look", heard == [("_forever_", "one")] and opens == [[1]])
    look()
    check("...once", len(heard) == 1)
    check("...without going through the PC's windows", d.lists == 0)

    # another game opens in front of it, over the same corner
    d.add(2, r"W:\_retail_", full)
    r.looked = 0
    d.of(1)["line"] = None
    look()
    d.of(2)["line"] = line(1, b"two")
    look()
    look()
    check("a window behind another isn't given the front one's message", heard[1:] == [("_retail_", "two")], heard)
    heard.clear()
    d.of(2)["line"] = line(2, b"late")
    d.front(1)             # alt-tab: the order has changed, but the screen may not have caught up
    look()
    check("right after they change places, nothing is read", heard == [])
    d.of(2)["line"] = None
    d.of(1)["line"] = line(2, b"mine")
    look()
    check("...and then the one in front is", heard == [("_forever_", "mine")], heard)

    # side by side: both
    heard.clear()
    d.of(1)["frame"], d.of(2)["frame"] = (0, 0, 1280, 1440), (1280, 0, 2560, 1440)
    d.of(1)["line"], d.of(2)["line"] = line(3, b"left"), line(3, b"right")
    look()
    check("side by side, both are read", sorted(heard) == [("_forever_", "left"), ("_retail_", "right")], heard)
    look()
    check("...once each", len(heard) == 2)

    # the front one minimised: the other is read
    heard.clear()
    d.of(1)["frame"] = d.of(2)["frame"] = full
    d.front(2)
    look()
    d.of(2)["down"], d.of(2)["line"] = True, None
    d.of(1)["line"] = line(4, b"behind")
    look()
    look()
    check("the front one minimised: the other is read", heard == [("_forever_", "behind")], heard)

    # they swap while the screen is being read
    heard.clear()
    d.of(2)["down"] = False
    look()
    real = d.grab

    def swapped(*a, **k):
        d.front(1)
        d.of(1)["line"] = line(5, b"whose")
        return real(2, *a[1:], **k)
    strip.grab = swapped
    look()
    check("they change places while being read: thrown away", heard == [], heard)
    strip.grab = real
    look()
    look()
    check("...and read again", heard == [("_forever_", "whose")], heard)

    # two copies of one game
    heard.clear()
    d.add(3, r"W:\_forever_", (100, 100, 900, 900))
    d.of(1)["frame"] = (1000, 0, 2560, 1440)
    d.of(2)["down"] = True
    d.of(1)["line"], d.of(3)["line"] = line(6, b"old copy"), line(6, b"front copy")
    r.looked = 0
    look()
    look()
    check("two copies of the same game: the front one", heard == [("_forever_", "front copy")], heard)

    # closing
    opens.clear()
    d.stack = [w for w in d.stack if w["hwnd"] != 3]
    look()
    check("a window that closes is noticed at once", opens == [[2, 1]] or opens == [[1, 2]], opens)

    check("messages from a window are matched against its own last one", set(r.last) <= {1, 2})


try:
    main()
finally:
    for _ in range(3):
        shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASSED" if not failures else f"{len(failures)} FAILED")
sys.stdout.flush()
os._exit(1 if failures else 0)
