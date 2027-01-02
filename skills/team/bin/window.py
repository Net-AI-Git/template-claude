"""Windows only: VS Code opens a link in the window of its own that was used last, which may belong to another project.
So the window of this project comes to the front first. Get-Process shows one title for all windows of VS Code, so they are read one by one."""
import ctypes
import time
from ctypes import wintypes

SETTLE = 1.5  # seconds in front before VS Code counts the window as the one used last; after 0.4 a link still went to the other one
COMES = 5  # seconds for the window to come to the front by itself
USER_COMES = 600  # seconds for the user to go to it
PAUSE = 0.1


def code_windows() -> dict:
    """The handle and the title of every window of VS Code, the one in front first."""
    user32, kernel32, found = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32"), {}
    kernel32.OpenProcess.restype = wintypes.HANDLE

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def take(window, _):
        title, program = ctypes.create_unicode_buffer(1000), ctypes.create_unicode_buffer(1000)
        number, size = wintypes.DWORD(), wintypes.DWORD(1000)
        if user32.IsWindowVisible(wintypes.HWND(window)) and user32.GetWindowTextW(wintypes.HWND(window), title, 1000):
            user32.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(number))
            process = wintypes.HANDLE(kernel32.OpenProcess(0x1000, False, number))  # may ask for its name, and nothing else
            kernel32.QueryFullProcessImageNameW(process, 0, program, ctypes.byref(size))
            kernel32.CloseHandle(process)
            if program.value.lower().endswith("\\code.exe"):
                found[window] = title.value
        return True
    user32.EnumWindows(take, 0)
    return found


def front_window() -> int:
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = wintypes.HWND
    return user32.GetForegroundWindow()


def bring_to_front(window: int) -> None:
    user32 = ctypes.WinDLL("user32")
    if user32.IsIconic(wintypes.HWND(window)):
        user32.ShowWindowAsync(wintypes.HWND(window), 9)  # back from the taskbar, in its size from before
    user32.SetForegroundWindow(wintypes.HWND(window))


def own_windows(windows: dict, project: str) -> list:
    """Those with the name of the project as a whole part of the title, such as `a.py - shop - Visual Studio Code`, and not `shop-api`."""
    return [window for window, title in windows.items() if f" - {project} - ".casefold() in f" - {title} - ".casefold()]


def is_link_safe(project: str) -> bool:
    """With one window there is nothing to mix up. With more, the one of this project has to stay in front for a moment."""
    until = time.monotonic() + SETTLE
    while len(windows := code_windows()) > 1:
        if front_window() not in own_windows(windows, project):
            return False
        if time.monotonic() >= until:
            return True
        time.sleep(PAUSE)
    return True


def waits_for_window(project: str, seconds: float) -> bool:
    until = time.monotonic() + seconds
    while not is_link_safe(project):
        if time.monotonic() >= until:
            return False
        time.sleep(PAUSE)
    return True


def is_own_window_used_last(project: str) -> bool:
    """Before every link. False when neither this command nor the user brought the window to the front."""
    if len(windows := code_windows()) > 1 and (own := own_windows(windows, project)):
        bring_to_front(own[0])
    if waits_for_window(project, COMES):
        return True
    print(f"The VS Code window of {project} does not come to the front by itself. Go to that window, and the rest opens there. This waits {USER_COMES // 60} minutes.", flush=True)
    return waits_for_window(project, USER_COMES)
