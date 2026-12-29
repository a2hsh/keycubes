# -*- coding: UTF-8 -*-
# Keycubes - built-in action: press keys, for the current program or for NVDA.
#
# Keys for the program go past NVDA. Keys for NVDA go through its input manager, so that a
# key with an NVDA command, such as NVDA+t, runs that command; NVDA passes a key without one
# on to the program.
#
# The previous result never becomes the keys: a single letter, "enter" or "delete" that
# nobody meant to press can do harm.

from __future__ import annotations

from ..base import Field, KeycubesAction
from ..registry import register
from ...translation import _
from ._util import empty_field, unknown_choice

PROGRAM, NVDA = "program", "nvda"


class PressKeysAction(KeycubesAction):
	id = "pressKeys"
	# Translators: display name of the action that presses keys.
	displayName = _("Press keys")
	# Translators: the action-picker category for keyboard actions.
	category = _("Keyboard")
	fields = [
		# Translators: the field of the Press keys action for the keys. Do not translate the names of the keys.
		Field("keys", _("&Keys (such as control+s)"), "text", optional=False),
		Field(
			"sendTo",
			# Translators: the field of the Press keys action for who gets the keys.
			_("&Send to"),
			"choice",
			choices=[
				# Translators: a choice of the Press keys action for who gets the keys.
				(PROGRAM, _("The current program")),
				# Translators: a choice of the Press keys action for who gets the keys. NVDA then runs the
				# command that belongs to them, such as reading the title for NVDA+t.
				(NVDA, _("NVDA")),
			],
			default=PROGRAM,
			optional=False,
		),
	]
	summaryTemplate = "{keys}"

	def run(self, ctx, params, input):
		from ._keystrokes import gesture_from_name

		keys = ctx.interpolate(params.get("keys", "")).strip()
		if not keys:
			raise empty_field(self, "keys")
		send_to = params.get("sendTo", PROGRAM)
		if send_to not in (PROGRAM, NVDA):
			raise unknown_choice(send_to)
		gesture = gesture_from_name(keys)
		# On the main thread: the scripts of NVDA run there, its record of injected keys is not
		# thread-safe, and Windows reports which modifiers are held down per thread.
		if send_to == NVDA:
			import inputCore

			ctx.call_on_main(inputCore.manager.emulateGesture, gesture)
		else:
			ctx.call_on_main(gesture.send)
		return None


register(PressKeysAction)
