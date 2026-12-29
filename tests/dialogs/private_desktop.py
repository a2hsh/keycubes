"""Import this before wx. It moves the check to a Windows desktop of its own.

The checks create real windows and do not process messages. On the user's desktop NVDA notices
these windows, asks them for information and waits for the answer: it once went silent for ten
seconds. NVDA does not see windows on another desktop.
"""
import ctypes
import os

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.CreateDesktopW.restype = ctypes.c_void_p
_user32.SetThreadDesktop.argtypes = [ctypes.c_void_p]
_GENERIC_ALL = 0x10000000
desktop = _user32.CreateDesktopW("keycubesChecks%d" % os.getpid(), None, None, 0, _GENERIC_ALL, None)
if not desktop or not _user32.SetThreadDesktop(desktop):
	raise ctypes.WinError(ctypes.get_last_error())
