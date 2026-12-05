"""Finding WoW Forever on this PC (read only): the folder holding _forever_.

Looked for, in order:
  - Battle.net's own list of installed games (ProgramData\\Battle.net\\Agent\\product.db),
    which knows the folder wherever it was installed
  - the game itself, if it's running
  - the folders Blizzard's installer wrote in the registry
  - the usual install folders, on every drive

find_forever() -> the _forever_ folder, or ''. from_chosen(path) turns a folder someone picked
(the WoW folder, _forever_, Interface, AddOns or the addon's own) into the _forever_ folder.
"""
import ctypes
import os
import string
from ctypes import wintypes

FLAVOR = "_forever_"
PRODUCT_DB = os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "Battle.net", "Agent", "product.db")
USUAL = ("World of Warcraft", r"Games\World of Warcraft", r"Program Files (x86)\World of Warcraft",
         r"Program Files\World of Warcraft", r"Battle.net\World of Warcraft", r"Blizzard\World of Warcraft",
         r"Games\Battle.net\World of Warcraft", r"Games\Blizzard\World of Warcraft",
         r"Blizzard Games\World of Warcraft", r"Program Files (x86)\Battle.net\World of Warcraft")


def is_forever(path):
    """A WoW Forever game folder: _forever_ with the game or its Interface folder in it."""
    return bool(path) and os.path.basename(os.path.normpath(path)).lower() == FLAVOR and (
        os.path.isfile(os.path.join(path, "Wow.exe")) or os.path.isdir(os.path.join(path, "Interface"))
        or os.path.isfile(os.path.join(path, ".flavor.info")))


def forever_in(path):
    """The _forever_ folder for a WoW folder, or a folder inside it; '' if there's none."""
    if not path:
        return ""
    path = os.path.normpath(path)
    for _ in range(5):  # ...\World of Warcraft\_forever_\Interface\AddOns\Cassette at most
        for c in (path, os.path.join(path, FLAVOR)):
            if is_forever(c):
                return c
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return ""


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
    """The install folders in Battle.net's list, WoW Forever's ('wowf') first."""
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
                (first if code == "wowf" else rest).append(os.path.normpath(folder))
    except (ValueError, IndexError):
        pass
    return first + rest


# -- the running game --
def running_games():
    """The folders of running Wow.exe / WowClassic.exe ... programs."""
    folders = []
    try:
        k32, psapi = ctypes.windll.kernel32, ctypes.windll.psapi
        k32.OpenProcess.restype = wintypes.HANDLE
        ids = (wintypes.DWORD * 4096)()
        got = wintypes.DWORD()
        if not psapi.EnumProcesses(ids, ctypes.sizeof(ids), ctypes.byref(got)):
            return folders
        for pid in ids[:got.value // ctypes.sizeof(wintypes.DWORD)]:
            h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                continue
            try:
                buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
                if k32.QueryFullProcessImageNameW(wintypes.HANDLE(h), 0, buf, ctypes.byref(size)):
                    name = os.path.basename(buf.value).lower()
                    if name.startswith("wow") and name.endswith(".exe"):
                        folders.append(os.path.dirname(buf.value))
            finally:
                k32.CloseHandle(wintypes.HANDLE(h))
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


def find_forever(sources=None):
    """The WoW Forever folder (...\\_forever_), or '' if it isn't on this PC."""
    sources = sources or (battlenet_folders, running_games, registry_folders, usual_folders)
    for source in sources:
        try:
            folders = source()
        except Exception:
            continue
        for folder in folders:
            found = forever_in(folder)
            if found:
                return found
    return ""


def from_chosen(path):
    """A folder someone picked -> its _forever_ folder ('' if it isn't WoW Forever's). The
    folder the WoW folder is in does too."""
    return forever_in(path) or (forever_in(os.path.join(path, "World of Warcraft")) if path else "")
