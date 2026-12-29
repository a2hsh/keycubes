# -*- coding: UTF-8 -*-
# Keycubes - the placeholders about the computer, such as {computerName}. Each value is only asked for when a
# text has its placeholder, and Windows gives all of them at once. Nothing here is written to the log.

from __future__ import annotations

import ctypes
import os
import socket
import sys
import time
from ctypes import wintypes
from typing import Callable, NamedTuple

from ..translation import _

_GB = 1024**3
_FIRST_BUILD_OF_WINDOWS_11 = 22000


class _MemoryStatus(ctypes.Structure):
	# Windows MEMORYSTATUSEX.
	_fields_ = [
		("dwLength", wintypes.DWORD),
		("dwMemoryLoad", wintypes.DWORD),
		("ullTotalPhys", ctypes.c_ulonglong),
		("ullAvailPhys", ctypes.c_ulonglong),
		("ullTotalPageFile", ctypes.c_ulonglong),
		("ullAvailPageFile", ctypes.c_ulonglong),
		("ullTotalVirtual", ctypes.c_ulonglong),
		("ullAvailVirtual", ctypes.c_ulonglong),
		("ullAvailExtendedVirtual", ctypes.c_ulonglong),
	]


# Private, so these signatures affect nobody else.
_kernel32 = ctypes.WinDLL("kernel32")
_kernel32.GetTickCount64.restype = ctypes.c_ulonglong
_kernel32.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(_MemoryStatus)]
_kernel32.GetDiskFreeSpaceExW.argtypes = [wintypes.LPCWSTR, *[ctypes.POINTER(ctypes.c_ulonglong)] * 3]


def _windows_version() -> str:
	version = sys.getwindowsversion()
	name = "11" if version.build >= _FIRST_BUILD_OF_WINDOWS_11 else version.major
	return "Windows %s, %d.%d.%d" % (name, version.major, version.minor, version.build)


def _memory(member: str) -> str:
	status = _MemoryStatus(dwLength=ctypes.sizeof(_MemoryStatus))
	if not _kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
		return ""
	return "%.1f" % (getattr(status, member) / _GB)


def _free_disk_space() -> str:
	free = ctypes.c_ulonglong(0)
	drive = os.environ.get("SystemDrive", "C:") + "\\"
	if not _kernel32.GetDiskFreeSpaceExW(drive, None, None, ctypes.byref(free)):
		return ""
	return "%.1f" % (free.value / _GB)


class _DeviceValue(NamedTuple):
	#: For the menu "Insert variable".
	label: str
	get: Callable[[], str]


#: Everything by the name of the placeholder. The names have the unit in them, and the values are only
#: numbers, so that a workflow can calculate with them.
DEVICE_VALUES = {
	# Translators: a placeholder: the name of the computer in the network.
	"computerName": _DeviceValue(_("Computer name"), socket.gethostname),
	# Translators: a placeholder: the name of the Windows account.
	"userName": _DeviceValue(_("User name"), lambda: os.environ.get("USERNAME", "")),
	# Translators: a placeholder, such as "Windows 11, 10.0.26200".
	"windowsVersion": _DeviceValue(_("Windows version"), _windows_version),
	# Translators: a placeholder: the time zone of the computer.
	"timeZone": _DeviceValue(_("Time zone"), lambda: time.localtime().tm_zone),
	# Translators: a placeholder: how long the computer has been on.
	"uptimeHours": _DeviceValue(_("Hours since the start of Windows"), lambda: "%.1f" % (_kernel32.GetTickCount64() / 3600000)),
	# Translators: a placeholder: how much space there is on the drive with Windows.
	"freeDiskGB": _DeviceValue(_("Free space on the system drive (GB)"), _free_disk_space),
	# Translators: a placeholder: how much of the memory is not in use.
	"freeMemoryGB": _DeviceValue(_("Available memory (GB)"), lambda: _memory("ullAvailPhys")),
	# Translators: a placeholder: how much memory the computer has.
	"totalMemoryGB": _DeviceValue(_("Total memory (GB)"), lambda: _memory("ullTotalPhys")),
	# Translators: a placeholder: the number of processor cores.
	"cpuCores": _DeviceValue(_("CPU cores"), lambda: str(os.cpu_count() or "")),
}
