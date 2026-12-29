"""How much more work this computer can carry at this moment. Standard library only."""
import ctypes
import os
import sys
import time

FREE_GB, FREE_PERCENT = 6, 25  # of memory and of the processor, set by the user: this much always stays free
MEMBER_GB, MEMBER_CORES = 0.4, 0.25  # what one member took that ran tests, with everything it started
SAMPLE_SECONDS = 3


def linux_memory() -> int:
    with open("/proc/meminfo", encoding="ascii") as file:
        return next(int(line.split()[1]) * 1024 for line in file if line.startswith("MemAvailable:"))


def linux_times() -> tuple:
    with open("/proc/stat", encoding="ascii") as file:
        times = [int(part) for part in file.readline().split()[1:9]]
    return times[3] + times[4], sum(times)  # waiting for a disk leaves the processor free


def windows_memory() -> int:
    status = (ctypes.c_ulonglong * 8)(64)  # MEMORYSTATUSEX: its own size comes first, and the free memory is the third number
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise OSError("Windows did not say how much memory is free")
    return status[2]


def windows_times() -> tuple:
    idle, kernel, user = (ctypes.c_ulonglong() for _ in range(3))
    if not ctypes.windll.kernel32.GetSystemTimes(*map(ctypes.byref, (idle, kernel, user))):
        raise OSError("Windows did not say how busy the processor is")
    return idle.value, kernel.value + user.value  # the time of the kernel includes the idle time


def free_now() -> tuple:
    """GB of memory and percent of the processor. Nothing where they cannot be read."""
    readers = {"linux": (linux_memory, linux_times), "win32": (windows_memory, windows_times)}.get(sys.platform)
    if not readers:
        return ()
    memory, times = readers
    idle, total = times()
    time.sleep(SAMPLE_SECONDS)
    idle_after, total_after = times()
    return memory() / 1024 ** 3, 100 * (idle_after - idle) / (total_after - total)


def look() -> tuple:
    """For how many more members at work there is room, and the line that says so."""
    free = free_now()
    if not free:
        return 1, "This computer cannot be measured, only Linux and Windows can. So nothing here limits new work."
    memory, processor = free
    share = 100 * MEMBER_CORES / (os.cpu_count() or 1)
    fitting = {"memory": (memory - FREE_GB) / MEMBER_GB, "processor": (processor - FREE_PERCENT) / share}
    short = [name for name, members in fitting.items() if members < 1]
    count = 0 if short else int(min(fitting.values()))
    said = f"No room for another member at work, short of {' and '.join(short)}" if short else f"Room for about {count} more members at work"
    return count, (f"{said}. Free now: {memory:.1f} GB of memory and {processor:.0f}% of the processor. {FREE_GB} GB and {FREE_PERCENT}% always stay free, "
                   f"and a member at work takes about {MEMBER_GB} GB and {share:.0f}%.")
