"""Finding the World of Warcraft games on this PC (read only).

A WoW folder holds a folder for each version of the game: _forever_, _retail_, _classic_ and so
on (GAMES). Looked for in:
  - Battle.net's own list of installed games (ProgramData\\Battle.net\\Agent\\product.db),
    which knows the folder wherever it was installed
  - the games that are running
  - the folders Blizzard's installer wrote in the registry
  - the usual install folders, on every drive

find_games() -> the game folders (...\\_retail_), from every WoW folder found. from_chosen(path)
turns a folder someone picked into the game folders it means: all those in a WoW folder, or the
one game's. Test versions (PTR, beta) only count once the Cassette addon is in them.

A folder left behind by a game that was uninstalled isn't an installed game: WoW's own list
(.build.info, beside the game folders) says which are.

  python wowfind.py      prints each game's name, folder name and folder (for tools\\deploy.ps1)
"""
import ctypes
import os
import string
from ctypes import wintypes

ADDON = "Cassette"
GAMES = {  # the released versions: folder -> name, in the order they're listed
    "_forever_": "WoW Forever",
    "_retail_": "Retail",
    "_classic_": "MoP Classic",
    "_classic_era_": "Classic Era",
    "_anniversary_": "TBC Anniversary",
}
TEST_NAMES = {"_ptr_": "Retail PTR", "_xptr_": "Retail PTR 2", "_beta_": "Retail Beta",
              "_classic_ptr_": "Classic PTR", "_classic_beta_": "Classic Beta", "_classic_era_ptr_": "Classic Era PTR"}
PRODUCT_DB = os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "Battle.net", "Agent", "product.db")
USUAL = ("World of Warcraft", r"Games\World of Warcraft", r"Program Files (x86)\World of Warcraft",
         r"Program Files\World of Warcraft", r"Battle.net\World of Warcraft", r"Blizzard\World of Warcraft",
         r"Games\Battle.net\World of Warcraft", r"Games\Blizzard\World of Warcraft",
         r"Blizzard Games\World of Warcraft", r"Program Files (x86)\Battle.net\World of Warcraft")


def flavor(folder):
    """A game folder's own name: "_retail_"."""
    return os.path.basename(os.path.normpath(folder)).lower()


def game_name(folder):
    """The game in this folder, as players know it."""
    f = flavor(folder)
    return GAMES.get(f) or TEST_NAMES.get(f) or f.strip("_").replace("_", " ").title() or "World of Warcraft"


def key(folder):
    """The same folder, however it was written (another case, a link), gives the same key."""
    return os.path.normcase(os.path.realpath(folder))


def addon_dir_in(folder):
    return os.path.join(folder, "Interface", "AddOns", ADDON)


def has_addon(folder):
    return os.path.isfile(os.path.join(addon_dir_in(folder), ADDON + ".toc"))


def has_program(folder):
    """The game itself is there: Wow.exe, WowClassic.exe, WowT.exe ..."""
    try:
        return any(n.lower().startswith("wow") and n.lower().endswith(".exe") for n in os.listdir(folder))
    except OSError:
        return False


def listed(folder):
    """Whether WoW's own list of installed products (.build.info) has this folder's (.flavor.info).
    None if either can't be read."""
    try:
        import casc
        products = {r.get("Product") for r in casc._read_bar_table(
            os.path.join(os.path.dirname(os.path.normpath(folder)), ".build.info"))} - {None, ""}
        mine = [r.get("Product Flavor") for r in casc._read_bar_table(os.path.join(folder, ".flavor.info"))]
    except (OSError, ImportError):
        return None
    return mine[0] in products if products and mine and mine[0] else None


def is_game(folder, known=False):
    """An installed WoW game's folder. `known`: the player picked it, or the addon was put there
    before, so its Interface folder is enough where WoW's own lists can't tell. (Found any other
    way, it needs the game's program: an uninstalled game leaves its Interface folder behind.)"""
    f = flavor(folder) if folder else ""
    if len(f) < 3 or not (f.startswith("_") and f.endswith("_")) or not os.path.isdir(folder):
        return False
    if f not in GAMES and not known and not has_addon(folder):
        return False
    on_list = listed(folder)
    if on_list is not None:
        return on_list
    return has_program(folder) or known and (os.path.isdir(os.path.join(folder, "Interface"))
                                             or os.path.isfile(os.path.join(folder, ".flavor.info")))


def _in_order(folders):
    order = list(GAMES)
    return sorted(folders, key=lambda p: (order.index(flavor(p)) if flavor(p) in GAMES else len(order), flavor(p)))


def _games_here(path):
    """The installed games in this very folder."""
    try:
        names = [n for n in os.listdir(path) if n.startswith("_") and n.endswith("_")]
    except OSError:
        return []
    return _in_order(os.path.join(path, n) for n in names if is_game(os.path.join(path, n)))


def games_in(path):
    """The installed games in a WoW folder, or in the one that a folder inside it belongs to."""
    if not path:
        return []
    path = os.path.normpath(path)
    for _ in range(5):  # ...\World of Warcraft\_retail_\Interface\AddOns\Cassette at most
        found = _games_here(path)
        if found:
            return found
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return []


# -- Battle.net's list: a protobuf of installs, each with its folder (field 1 > 3 > 1) --
def _varint(b, i):
    n = shift = 0
    while True:
        c = b[i]
        i += 1
        n |= (c & 0x7F) << shift
        if c < 0x80:
            return n, i
        shift += 7


def _fields(b):
    """(field number, value) for each field of a protobuf message; values of
    length-delimited fields are bytes, the rest are skipped."""
    i = 0
    while i < len(b):
        key, i = _varint(b, i)
        kind = key & 7
        if kind == 0:
            _, i = _varint(b, i)
        elif kind == 1:
            i += 8
        elif kind == 2:
            n, i = _varint(b, i)
            yield key >> 3, b[i:i + n]
            i += n
        elif kind == 5:
            i += 4
        else:
            raise ValueError("not a protobuf")


def battlenet_folders(db=PRODUCT_DB):
    """The install folders in Battle.net's list, WoW's first."""
    try:
        with open(db, "rb") as f:
            data = f.read()
    except OSError:
        return []
    first, rest = [], []
    try:
        for num, install in _fields(data):
            if num != 1:
                continue
            code, folder = "", ""
            for n, v in _fields(install):
                if n == 2:
                    code = v.decode("utf-8", "replace")
                elif n == 3:
                    for n2, v2 in _fields(v):
                        if n2 == 1:
                            folder = v2.decode("utf-8", "replace")
            if folder:
                (first if code.startswith("wow") else rest).append(os.path.normpath(folder))
    except (ValueError, IndexError):
        pass
    return first + rest


# -- the running games --
def exe_path(pid):
    """A running program's file, or ''."""
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = wintypes.HANDLE
    h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        ok = k32.QueryFullProcessImageNameW(wintypes.HANDLE(h), 0, buf, ctypes.byref(size))
        return buf.value if ok else ""
    finally:
        k32.CloseHandle(wintypes.HANDLE(h))


def is_wow(path):
    """Wow.exe, WowClassic.exe, ..."""
    name = os.path.basename(path).lower()
    return name.startswith("wow") and name.endswith(".exe")


def running_games():
    """The folders of running Wow.exe / WowClassic.exe ... programs."""
    folders = []
    try:
        ids = (wintypes.DWORD * 4096)()
        got = wintypes.DWORD()
        if not ctypes.windll.psapi.EnumProcesses(ids, ctypes.sizeof(ids), ctypes.byref(got)):
            return folders
        for pid in ids[:got.value // ctypes.sizeof(wintypes.DWORD)]:
            path = exe_path(pid)
            if path and is_wow(path):
                folders.append(os.path.dirname(path))
    except (OSError, AttributeError):
        pass
    return folders


# -- the registry --
def registry_folders():
    """InstallPath from Blizzard's key, and InstallLocation of every 'World of Warcraft...'
    in the installed programs list."""
    folders = []
    try:
        import winreg
    except ImportError:
        return folders
    views = (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY)
    for view in views:
        for sub in (r"SOFTWARE\Blizzard Entertainment\World of Warcraft",):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, sub, 0, winreg.KEY_READ | view) as k:
                    folders.append(str(winreg.QueryValueEx(k, "InstallPath")[0]))
            except OSError:
                pass
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for view in views:
            try:
                root = winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
                                      0, winreg.KEY_READ | view)
            except OSError:
                continue
            with root:
                i = 0
                while True:
                    try:
                        name = winreg.EnumKey(root, i)
                    except OSError:
                        break
                    i += 1
                    try:
                        with winreg.OpenKey(root, name) as k:
                            if str(winreg.QueryValueEx(k, "DisplayName")[0]).startswith("World of Warcraft"):
                                folders.append(str(winreg.QueryValueEx(k, "InstallLocation")[0]))
                    except OSError:
                        pass
    return [f for f in folders if f]


def drives():
    """Letters of the PC's fixed drives (C:\\, D:\\ ...)."""
    try:
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        get_type = ctypes.windll.kernel32.GetDriveTypeW
    except (OSError, AttributeError):
        return ["C:\\"]
    out = []
    for i, letter in enumerate(string.ascii_uppercase):
        if mask >> i & 1:
            d = letter + ":\\"
            if get_type(d) == 3:  # DRIVE_FIXED
                out.append(d)
    return out


def usual_folders():
    return [os.path.join(d, u) for d in drives() for u in USUAL]


def find_games(known=(), sources=None):
    """Every installed WoW game's folder, once each. `known`: game folders Cassette has been used
    in, which may be somewhere none of the sources would look."""
    sources = sources or (battlenet_folders, running_games, registry_folders, usual_folders)
    found, looked = {}, set()
    for folder in known:
        if is_game(folder, known=True):
            found.setdefault(key(folder), os.path.normpath(folder))
    for source in [lambda: known, *sources]:
        try:
            folders = source()
        except Exception:
            continue
        for folder in folders:
            if not folder or key(folder) in looked:
                continue
            looked.add(key(folder))
            for game in games_in(folder):
                found.setdefault(key(game), game)
    return _in_order(found.values())


def from_chosen(path):
    """A folder someone picked -> the game folders it means: a game's own folder (or one inside
    it) is that game; a WoW folder, or the folder it's in, all its games. [] if there are none."""
    if not path:
        return []
    inside = os.path.normpath(path)
    for _ in range(4):  # ..._retail_\Interface\AddOns\Cassette at most
        if is_game(inside, known=True):
            return [inside]
        inside = os.path.dirname(inside)
    path = os.path.normpath(path)
    return _games_here(path) or _games_here(os.path.join(path, "World of Warcraft"))


if __name__ == "__main__":
    for g in find_games():
        print(game_name(g), flavor(g), g, sep="\t")
