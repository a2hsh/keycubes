# -*- coding: UTF-8 -*-
# Keycubes - built-in action: lock the computer or put it to sleep.

from __future__ import annotations

import ctypes
from ctypes import wintypes

from ..base import Field, KeycubesAction
from ..registry import register
from ...translation import _

MODES = [
	# Translators: a choice of the Lock or sleep action.
	("lock", _("Lock the computer")),
	# Translators: a choice of the Lock or sleep action.
	("sleep", _("Put the computer to sleep")),
]


def _lock() -> bool:
	user32 = ctypes.WinDLL("user32")
	user32.LockWorkStation.restype = wintypes.BOOL
	return bool(user32.LockWorkStation())


def _sleep() -> bool:
	powrprof = ctypes.WinDLL("powrprof")
	powrprof.SetSuspendState.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, ctypes.c_ubyte]
	powrprof.SetSuspendState.restype = ctypes.c_ubyte
	# Sleep rather than hibernate, and leave scheduled wake-ups on. It returns once the
	# computer has woken up again.
	return bool(powrprof.SetSuspendState(False, False, False))


class PowerAction(KeycubesAction):
	id = "power"
	# Translators: the action-picker category for system actions.
	category = _("System")
	# Translators: display name of the action that locks the computer or puts it to sleep.
	displayName = _("Lock or sleep")
	fields = [
		# Translators: the field that chooses between locking and sleeping.
		Field("mode", _("&Do"), "choice", choices=MODES, default="lock", optional=False),
	]
	summaryTemplate = "{mode}"

	def run(self, ctx, params, input):
		if params.get("mode", "lock") == "sleep":
			if not _sleep():
				# Translators: error when Windows did not put the computer to sleep.
				raise RuntimeError(_("Windows could not put the computer to sleep."))
		elif not _lock():
			# Translators: error when Windows did not lock the computer.
			raise RuntimeError(_("Windows could not lock the computer."))
		return None


register(PowerAction)
