"""Finding WoW Forever wherever it's installed (companion/wowfind.py), and the app's handling of
not finding it at start-up (cassette.py: game_ready, wait_for_game, use_game).

Run with the companion's Python:  companion\\.venv\\Scripts\\python.exe tools\\test_wowfind.py
Works in a temporary folder of stand-in installs: nothing on this PC is read or changed.
"""
import os
import sys
import tempfile
import threading
import time
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "companion"))
import wowfind  # noqa: E402

failures = []


def check(label, cond):
    print(("OK   " if cond else "FAIL ") + label)
    if not cond:
        failures.append(label)


def make_wow(base, flavors=("_retail_", "_forever_")):
    """A stand-in World of Warcraft folder."""
    os.makedirs(os.path.join(base, "Data"), exist_ok=True)
    open(os.path.join(base, ".build.info"), "w").close()
    for f in flavors:
        os.makedirs(os.path.join(base, f, "Interface", "AddOns"), exist_ok=True)
        open(os.path.join(base, f, "Wow.exe"), "w").close()
    return base


# -- a product.db as Battle.net writes it: installs (1) with a code (2) and settings (3 > 1: folder) --
def varint(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def field(num, data):
    data = data.encode() if isinstance(data, str) else data
    return varint(num << 3 | 2) + varint(len(data)) + data


def install(uid, code, folder):
    settings = field(1, folder) + field(2, "EU") + varint(3 << 3 | 0) + varint(1)  # a number field too
    return field(1, field(1, uid) + field(2, code) + field(3, settings))


tmp = tempfile.mkdtemp()
games = make_wow(os.path.join(tmp, "E", "Games", "World of Warcraft"))
forever = os.path.join(games, "_forever_")
retail_only = make_wow(os.path.join(tmp, "C", "World of Warcraft"), ("_retail_",))

db = os.path.join(tmp, "product.db")
with open(db, "wb") as f:
    f.write(install("battle.net", "battle.net", tmp.replace("\\", "/") + "/Battle.net")
            + install("wow", "wow", retail_only.replace("\\", "/"))
            + install("wowf", "wowf", games.replace("\\", "/"))
            + field(2, field(1, "something else")))

folders = wowfind.battlenet_folders(db)
check("Battle.net's list is read, WoW Forever's install first",
      folders[:1] == [os.path.normpath(games)] and os.path.normpath(retail_only) in folders)
check("no Battle.net list: nothing, no error", wowfind.battlenet_folders(os.path.join(tmp, "none.db")) == [])
with open(os.path.join(tmp, "bad.db"), "wb") as f:
    f.write(b"\x0f\xff\xff not a protobuf")
check("a damaged list: nothing, no error", wowfind.battlenet_folders(os.path.join(tmp, "bad.db")) == [])

check("the WoW folder -> its _forever_", wowfind.forever_in(games) == forever)
check("_forever_ itself", wowfind.forever_in(forever) == forever)
check("a folder inside it (the addon's)",
      wowfind.forever_in(os.path.join(forever, "Interface", "AddOns", "Cassette")) == forever)
check("the running retail game's folder -> the same install's _forever_",
      wowfind.forever_in(os.path.join(games, "_retail_")) == forever)
check("a WoW install without Forever: ''", wowfind.forever_in(retail_only) == "")
check("an empty _forever_ folder isn't the game",
      not wowfind.is_forever(os.makedirs(os.path.join(tmp, "x", "_forever_")) or os.path.join(tmp, "x", "_forever_")))

check("chosen: the folder the WoW folder is in", wowfind.from_chosen(os.path.dirname(games)) == forever)
check("chosen: somewhere else entirely: ''", wowfind.from_chosen(os.path.join(tmp, "C")) == "")

check("the first source that has it wins, past ones without it",
      wowfind.find_forever([lambda: [retail_only], lambda: 1 / 0, lambda: [games]]) == forever)
check("nowhere: ''", wowfind.find_forever([lambda: [retail_only], lambda: []]) == "")

# the real sources on this PC run without errors (whatever they find)
for source in (wowfind.running_games, wowfind.registry_folders, wowfind.usual_folders, wowfind.drives):
    try:
        check(f"{source.__name__} runs", isinstance(source(), list))
    except Exception as e:
        check(f"{source.__name__} runs ({e})", False)

# -- the app: not found at start-up, then found --
import cassette  # noqa: E402

saved = []
cassette.save_config = lambda cfg: saved.append(dict(cfg))
cassette.log = lambda msg: None  # not the real app's log
cassette.install_addon = lambda addon_dir: ""  # (the source checkout ships no built addon)


def companion():
    c = cassette.Companion.__new__(cassette.Companion)
    c.cfg = {"addon_dir": ""}
    c.linked, c.install_error, c.look_again = False, None, threading.Event()
    c.live = NS(dir="live")
    c.notes = []
    c.notify = c.notes.append
    c.refresh_menu = lambda: None
    c.connect_game = lambda: setattr(c, "linked", True)
    return c


where = {"found": ""}
wowfind.find_forever = lambda sources=None: where["found"]

c = companion()
check("not found: not ready", not c.game_ready() and c.cfg["addon_dir"] == "")
t = threading.Thread(target=c.wait_for_game, daemon=True)
t.start()
os.makedirs(os.path.join(forever, "Interface", "AddOns", "Cassette"))
where["found"] = forever
c.look_again.set()  # (instead of waiting the 10 s)
t.join(5)
addon = os.path.join(forever, "Interface", "AddOns", "Cassette")
check("found later: linked, remembered, the live folder moved there",
      c.linked and c.cfg["addon_dir"] == addon and saved[-1]["addon_dir"] == addon
      and c.live.dir == os.path.join(addon, "live"))
check("...and the player is told", any("found WoW Forever" in n for n in c.notes))

c = companion()
where["found"] = ""
t = threading.Thread(target=c.wait_for_game, daemon=True)
t.start()
c.use_game(forever)  # chosen from the tray
c.look_again.set()
t.join(5)
check("a folder chosen from the tray links straight away", c.linked and c.cfg["addon_dir"] == addon)

c = companion()
c.cfg["addon_dir"] = os.path.join(retail_only, "_forever_", "Interface", "AddOns", "Cassette")
check("the addon's folder isn't there: not ready, said once in the log",
      not c.game_ready() and not c.game_ready() and c.install_error == "")

print()
print("all passed" if not failures else f"{len(failures)} failed")
sys.exit(1 if failures else 0)
