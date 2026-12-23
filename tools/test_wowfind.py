"""Finding the WoW games wherever they're installed (companion/wowfind.py). What the app does with
them is in test_games.py.

Run with the companion's Python:  companion\\.venv\\Scripts\\python.exe tools\\test_wowfind.py
Works in a temporary folder of stand-in installs: nothing on this PC is read or changed.
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "companion"))
import wowfind  # noqa: E402

failures = []


def check(label, cond):
    print(("OK   " if cond else "FAIL ") + label)
    if not cond:
        failures.append(label)


PRODUCTS = {"_retail_": "wow", "_forever_": "wowf", "_classic_": "wow_classic", "_classic_era_": "wow_classic_era",
            "_anniversary_": "wow_anniversary", "_ptr_": "wowt"}


def make_wow(base, flavors=("_retail_", "_forever_"), listed=None, info=False):
    """A stand-in World of Warcraft folder. `listed`: the flavors in its .build.info (else it's
    empty, which counts as unreadable). `info`: with .flavor.info files."""
    os.makedirs(os.path.join(base, "Data"), exist_ok=True)
    with open(os.path.join(base, ".build.info"), "w") as f:
        if listed is not None:
            f.write("Branch!STRING:0|Active!DEC:1|Product!STRING:0\n"
                    + "".join(f"eu|1|{PRODUCTS[x]}\n" for x in listed))
    for f in flavors:
        os.makedirs(os.path.join(base, f, "Interface", "AddOns"), exist_ok=True)
        open(os.path.join(base, f, "WowClassic.exe" if "classic" in f else "Wow.exe"), "w").close()
        if info:
            with open(os.path.join(base, f, ".flavor.info"), "w") as g:
                g.write(f"Product Flavor!STRING:0\n{PRODUCTS[f]}\n")
    return base


def put_addon(folder):
    d = os.path.join(folder, "Interface", "AddOns", "Cassette")
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "Cassette.toc"), "w").close()
    return d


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
check("Battle.net's list is read, WoW's installs first",
      folders[:2] == [os.path.normpath(retail_only), os.path.normpath(games)] and len(folders) == 3)
check("no Battle.net list: nothing, no error", wowfind.battlenet_folders(os.path.join(tmp, "none.db")) == [])
with open(os.path.join(tmp, "bad.db"), "wb") as f:
    f.write(b"\x0f\xff\xff not a protobuf")
check("a damaged list: nothing, no error", wowfind.battlenet_folders(os.path.join(tmp, "bad.db")) == [])

retail, only = os.path.join(games, "_retail_"), os.path.join(retail_only, "_retail_")
check("the WoW folder -> its games, WoW Forever first", wowfind.games_in(games) == [forever, retail])
check("a game folder, or one inside it -> the same install's games",
      wowfind.games_in(retail) == [forever, retail]
      and wowfind.games_in(os.path.join(forever, "Interface", "AddOns", "Cassette")) == [forever, retail])
os.makedirs(os.path.join(tmp, "x", "_forever_"))
check("an empty _forever_ folder isn't the game", not wowfind.is_game(os.path.join(tmp, "x", "_forever_")))
check("names players know", [wowfind.game_name(f) for f in (forever, r"D:\w\_classic_", r"D:\w\_anniversary_", r"D:\w\_ptr_")]
      == ["WoW Forever", "MoP Classic", "TBC Anniversary", "Retail PTR"])

# -- every source, every install --
check("games from every WoW folder found, on different drives, once each",
      wowfind.find_games((), [lambda: [games, retail_only], lambda: 1 / 0, lambda: [games.upper()]])
      == [forever, retail, only] or
      wowfind.find_games((), [lambda: [games, retail_only], lambda: 1 / 0, lambda: [games.upper()]])
      == [forever, only, retail])
check("nowhere: none", wowfind.find_games((), [lambda: [os.path.join(tmp, "C", "none")], lambda: []]) == [])
check("a game Cassette was used in is found even if no source knows its folder",
      wowfind.find_games([only], [lambda: []]) == [only])

# -- leftovers and test versions --
wow = make_wow(os.path.join(tmp, "F", "World of Warcraft"), ("_retail_", "_classic_", "_classic_era_", "_ptr_"),
               listed=("_retail_", "_classic_era_", "_ptr_"), info=True)
names = lambda path: [wowfind.flavor(g) for g in wowfind.games_in(path)]  # noqa: E731
check("a leftover _classic_, not on WoW's own list, isn't an installed game (its old program is there)",
      names(wow) == ["_retail_", "_classic_era_"])
check("...even if Cassette was in it once, or it's picked by hand",
      wowfind.find_games([os.path.join(wow, "_classic_")], [lambda: []]) == [os.path.join(wow, f) for f in ("_retail_", "_classic_era_")]
      and wowfind.from_chosen(os.path.join(wow, "_classic_")) == [])
put_addon(os.path.join(wow, "_ptr_"))
check("a PTR only counts once the addon is in it", names(wow) == ["_retail_", "_classic_era_", "_ptr_"])
gone = os.path.join(tmp, "G", "World of Warcraft")
os.makedirs(os.path.join(gone, "_retail_", "Interface"))
check("an uninstalled game's Interface folder alone isn't a game", wowfind.games_in(gone) == [])
check("...unless it's picked by hand", wowfind.from_chosen(os.path.join(gone, "_retail_")) == [os.path.join(gone, "_retail_")])

# -- picked by hand --
check("chosen: the WoW folder, or the one it's in -> all its games",
      wowfind.from_chosen(games) == [forever, retail] and wowfind.from_chosen(os.path.dirname(games)) == [forever, retail])
check("chosen: one game's folder, or one inside it -> that game",
      wowfind.from_chosen(retail) == [retail] and wowfind.from_chosen(os.path.join(retail, "Interface", "AddOns")) == [retail])
check("chosen: somewhere else entirely: none", wowfind.from_chosen(os.path.join(tmp, "x")) == [] and wowfind.from_chosen("") == [])

# the real sources on this PC run without errors (whatever they find)
for source in (wowfind.running_games, wowfind.registry_folders, wowfind.usual_folders, wowfind.drives):
    try:
        check(f"{source.__name__} runs", isinstance(source(), list))
    except Exception as e:
        check(f"{source.__name__} runs ({e})", False)

print()
print("all passed" if not failures else f"{len(failures)} failed")
sys.exit(1 if failures else 0)
