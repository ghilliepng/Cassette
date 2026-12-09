"""The showcase's GIF recording (companion/cassette.py: record_clip), fed made-up frames.

Run with the companion's Python:  companion\\.venv\\Scripts\\python.exe tools\\test_showcase.py
Nothing on the screen is read; the GIF goes to a temporary folder, deleted afterwards.
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "companion"))
import cassette  # noqa: E402
from PIL import Image  # noqa: E402

failures = []


def check(what, got, want):
    ok = got == want
    print(("ok   " if ok else "FAIL ") + what + ("" if ok else f": got {got!r}, want {want!r}"))
    if not ok:
        failures.append(what)


calls = []


def fake_grab(hwnd, w, h, x, y):   # a picture that gets brighter each time: BGRA, top-down
    calls.append((hwnd, w, h, x, y))
    v = min(255, 40 * len(calls))
    return bytes([v, 0, 255 - v, 255]) * (w * h)


cassette.log = lambda msg: None
folder = tempfile.mkdtemp(prefix="cassette-clip-")
try:
    path = cassette.record_clip(7, 10, 20, 32, 16, 0.25, folder, "peek-hover", grab=fake_grab, fps=20)
    check("a GIF is saved in the showcase folder", (path is not None and os.path.dirname(path) == folder
                                                    and path.endswith("-peek-hover.gif")), True)
    check("the part of the window asked for", calls[0], (7, 32, 16, 10, 20))
    im = Image.open(path)
    check("its size", im.size, (32, 16))
    total, n = 0, 0
    for i in range(im.n_frames):
        im.seek(i)
        total += im.info.get("duration", 0)
        n += 1
    check("about 5 pictures taken (0.25 s at 20 a second)", 4 <= len(calls) <= 6, True)
    check("it lasts as long as was recorded (each picture 1/20 s)", total, 50 * len(calls))
    check("the change from first to last shows (more than one frame)", n > 1, True)
    im.seek(0)
    check("it loops", im.info.get("loop"), 0)
finally:
    shutil.rmtree(folder, ignore_errors=True)

print()
print("ALL PASSED" if not failures else f"{len(failures)} FAILED")
sys.exit(1 if failures else 0)
