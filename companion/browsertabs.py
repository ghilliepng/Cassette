"""Whether a browser's sound is a YouTube tab's, from the browser's tab names.

A browser has one media session in Windows for all its tabs, so when YouTube Music is chosen,
any tab's sound would otherwise show in the player and take its buttons. The tab names are read
through Windows' accessibility interface (UI Automation, as screen readers use it), in the
background, once for each new song or video: reading every tab strip takes about a second.

Only the browsers' own tab strips are read, never the pages in them (asking for a page's
contents can make a browser switch on accessibility for every page, which slows it down). The
names stay on this PC and aren't written to the log.
"""
import queue
import threading

import players

WINDOW_CLASSES = ("Chrome_WidgetWin_1", "MozillaWindowClass")   # Chromium browsers, Firefox
SKIP_CLASSES = {"Chrome_RenderWidgetHostHWND", "Intermediate D3D Window", "MozillaContentWindowClass"}
MAX_DEPTH = 14


class TabCheck(threading.Thread):
    """is_youtube(app_id, title): True or False once this song's tabs are read; None while
    they're being read (the player waits that second rather than show another tab's sound)."""

    def __init__(self, log, read_tabs=None):
        super().__init__(daemon=True, name="browser-tabs")
        self.log = log
        self.read_tabs = read_tabs or self._read_tabs   # (program) -> tab names; swappable for tests
        self.known = {}     # (app ID, title) -> bool
        self.pending = set()
        self.jobs = queue.Queue()
        self.uia = None
        self.failed_once = False

    def is_youtube(self, app_id, title):
        key = (app_id, title or "")
        if key in self.known:
            return self.known[key]
        if key not in self.pending:
            self.pending.add(key)
            self.jobs.put(key)
            if not self.is_alive():
                self.start()
        return None

    def run(self):
        while True:
            key = self.jobs.get()
            self.known[key] = self.check(*key)
            self.pending.discard(key)
            if len(self.known) > 200:
                self.known = {key: self.known[key]}

    def check(self, app_id, title):
        program = players.browser_program(app_id)
        try:
            yes = players.is_youtube_media(title, self.read_tabs(program))
        except Exception as e:   # can't tell: follow it, as before this check
            if not self.failed_once:
                self.failed_once = True
                self.log(f"couldn't read the browser's tabs ({e}): following whatever it plays")
            return True
        if not yes:
            self.log(f"not following {program}'s sound: it isn't from a YouTube tab")
        return yes

    # -- reading the tab strips --
    def _read_tabs(self, program):
        """The names of the tabs in every window of this browser (its program's file name)."""
        import psutil
        if self.uia is None:
            import comtypes
            import comtypes.client
            comtypes.CoInitialize()
            comtypes.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen import UIAutomationClient as U
            self.U = U
            self.uia = comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation)
        U, uia = self.U, self.uia
        conds = [uia.CreatePropertyCondition(U.UIA_ClassNamePropertyId, c) for c in WINDOW_CLASSES]
        windows = uia.GetRootElement().FindAll(U.TreeScope_Children, uia.CreateOrCondition(*conds))
        names = []
        for i in range(windows.Length):
            w = windows.GetElement(i)
            try:
                if psutil.Process(w.CurrentProcessId).name().lower() != program:
                    continue
            except psutil.Error:
                continue
            self._tabs_in(w, names, 0)
        return names

    def _tabs_in(self, element, names, depth):
        if depth > MAX_DEPTH:
            return
        U, walker = self.U, self.uia.ControlViewWalker
        child = walker.GetFirstChildElement(element)
        while child:
            kind = child.CurrentControlType
            if kind == U.UIA_TabItemControlTypeId:
                names.append(child.CurrentName or "")
            elif kind != U.UIA_DocumentControlTypeId and child.CurrentClassName not in SKIP_CLASSES:
                self._tabs_in(child, names, depth + 1)   # (pages are documents: never gone into)
            child = walker.GetNextSiblingElement(child)
