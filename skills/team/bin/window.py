"""Windows only: VS Code opens a link in the window of its own that was used last, which may belong to another project.
So the window of this project comes to the front first. Get-Process shows one title for all windows of VS Code, so they are read one by one."""
import ctypes
import functools
import json
import os
import re
import time
from ctypes import wintypes
from pathlib import Path

SETTLE = 1.5  # seconds in front before VS Code counts the window as the one used last; after 0.4 a link still went to the other one
COMES = 5  # seconds for the window to come to the front by itself
USER_COMES = 600  # seconds for the user to go to it
PAUSE = 0.1
CODE = r"Visual Studio Code( \[Administrator\])?$"  # the end of the title of each of its windows


def code_windows() -> dict:
    """The handle and the title of every window of VS Code, in the order of Windows: the one in front first, the minimized ones last."""
    user32, found = ctypes.WinDLL("user32"), {}

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def take(window, _):
        title = ctypes.create_unicode_buffer(1000)
        if user32.IsWindowVisible(wintypes.HWND(window)) and user32.GetWindowTextW(wintypes.HWND(window), title, 1000) and re.search(CODE, title.value):
            found[window] = title.value
        return True
    user32.EnumWindows(take, 0)
    return found


def front_window() -> int:
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = wintypes.HWND
    return user32.GetForegroundWindow()


def is_minimized(window: int) -> bool:
    return bool(ctypes.WinDLL("user32").IsIconic(wintypes.HWND(window)))


def bring_to_front(window: int) -> None:
    user32 = ctypes.WinDLL("user32")
    if is_minimized(window):
        user32.ShowWindowAsync(wintypes.HWND(window), 9)  # back from the taskbar, in its size from before
    user32.SetForegroundWindow(wintypes.HWND(window))


@functools.cache
def profiles() -> list:
    """The names of the user's profiles in VS Code. Only its own list tells `shop` with the profile `Work` from a project `shop - Work`."""
    try:
        stored = json.loads((Path(os.environ["APPDATA"]) / "Code" / "User" / "globalStorage" / "storage.json").read_text(encoding="utf-8"))
        return [str(profile["name"]) for profile in stored.get("userDataProfiles", [])]
    except (OSError, ValueError, LookupError, TypeError, AttributeError):  # missing, not readable, or of another form
        return []


def own_windows(windows: dict, project: str) -> list:
    """Those with the name of the project at the end, such as `a.py - shop - Visual Studio Code`. After the name VS Code itself writes only `(Workspace)` and the profile.
    Its `[WSL: Ubuntu]` and the like stand for a folder that is not on this Windows, so never for this project."""
    title = re.compile(rf"(^| - ){re.escape(project)}( \(Workspace\))?( - ({'|'.join(map(re.escape, profiles()))}))? - {CODE}", re.IGNORECASE)
    return [window for window, text in windows.items() if title.search(text)]


def is_used_last(windows: dict, own: list) -> bool:
    """In front of every program, or in front of every other window of VS Code. A minimized one is last in that order, also when it was used last, so then only the front counts."""
    return front_window() in own or next(iter(windows)) in own and not any(is_minimized(window) for window in windows if window not in own)


def waits_for_window(project: str, seconds: float) -> bool:
    """With one window there is nothing to mix up. With more, the one of this project has to stay the one used last for a moment."""
    end, settled = time.monotonic() + seconds, time.monotonic() + SETTLE
    while len(windows := code_windows()) > 1:
        now = time.monotonic()
        if not is_used_last(windows, own_windows(windows, project)):
            if now >= end:
                return False
            settled = now + SETTLE
        elif now >= settled:
            return True
        time.sleep(PAUSE)
    return True


def is_own_window_used_last(project: str) -> bool:
    """Before every link. False when neither this command nor the user brought the window to the front."""
    if len(windows := code_windows()) > 1 and (own := own_windows(windows, project)) and not is_used_last(windows, own):
        bring_to_front(own[0])
    if waits_for_window(project, COMES):
        return True
    print(f"The VS Code window of {project} does not come to the front by itself. Go to that window, and the rest opens there. This waits {USER_COMES // 60} minutes.", flush=True)
    return waits_for_window(project, USER_COMES)
