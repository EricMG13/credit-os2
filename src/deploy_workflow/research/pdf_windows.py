"""Apply kernel resource limits in the isolated Windows PDF worker."""

import ctypes
import sys

# ERROR_NOT_ENOUGH_QUOTA (JOB_OBJECT_LIMIT_JOB_TIME) and STATUS_QUOTA_EXCEEDED
# (JOB_OBJECT_LIMIT_PROCESS_TIME, unsigned or signed 32-bit).
CPU_LIMIT_EXIT = 1816
CPU_LIMIT_PROCESS_EXIT = 0xC0000044
CPU_LIMIT_EXITS = frozenset((CPU_LIMIT_EXIT, CPU_LIMIT_PROCESS_EXIT, -1073741756))
_EXTENDED_LIMIT_INFORMATION = 9
_PROCESS_TIME = 0x00000002
_JOB_TIME = 0x00000004
_ACTIVE_PROCESS = 0x00000008
_JOB_MEMORY = 0x00000200
_TICKS_PER_SECOND = 10_000_000
_JOB_HANDLES: list[int] = []


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", ctypes.c_uint32),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", ctypes.c_uint32),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", ctypes.c_uint32),
        ("SchedulingClass", ctypes.c_uint32),
    ]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BasicLimits),
        ("IoInfo", ctypes.c_uint64 * 6),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


def apply_job_limits(cpu_seconds: int, memory_bytes: int) -> None:
    """Assign this worker only. A parent job can impose tighter limits or refuse admission."""
    if sys.platform != "win32":
        raise OSError("Windows Job Objects are unavailable")
    if not 0 < cpu_seconds <= ((1 << 63) - 1) // _TICKS_PER_SECOND:
        raise ValueError("invalid PDF worker CPU limit")
    if not 0 < memory_bytes <= ctypes.c_size_t(-1).value:
        raise ValueError("invalid PDF worker memory limit")

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    kernel.CreateJobObjectW.restype = ctypes.c_void_p
    kernel.SetInformationJobObject.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.c_uint32,
    ]
    kernel.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]

    limits = _ExtendedLimits()
    basic = limits.BasicLimitInformation
    ticks = cpu_seconds * _TICKS_PER_SECOND
    basic.LimitFlags = _PROCESS_TIME | _JOB_TIME | _ACTIVE_PROCESS | _JOB_MEMORY
    basic.PerProcessUserTimeLimit = ticks
    basic.PerJobUserTimeLimit = ticks
    basic.ActiveProcessLimit = 1
    limits.JobMemoryLimit = memory_bytes

    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if not kernel.SetInformationJobObject(
            job, _EXTENDED_LIMIT_INFORMATION, ctypes.byref(limits), ctypes.sizeof(limits)
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        if not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess()):
            raise ctypes.WinError(ctypes.get_last_error())
    except BaseException:
        kernel.CloseHandle(job)
        raise

    # Keep the job open so its limits stay in effect until the one-shot worker exits.
    _JOB_HANDLES.append(int(job))
