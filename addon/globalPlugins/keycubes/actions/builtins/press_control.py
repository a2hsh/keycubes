# -*- coding: UTF-8 -*-
# Keycubes - built-in action: find a control in the window or web page by its name, and press it.
#
# There is no main field: a press cannot be undone, so the name of the control never comes
# from the previous result unless the user asks for it with {previous}.

from __future__ import annotations

from ..base import Field, KeycubesAction
from ..registry import register
from ...translation import _
from ._util import empty_field
from ._controls import (
	ANY,
	CONTAINS,
	Search,
	comparable,
	find_control,
	kind_field,
	match_field,
	matcher,
	one_line,
)
from ._numbers import whole_number
from ._screen import poll

PRESS = "press"
FOCUS = "focus"
FIND = "find"


class PressControlAction(KeycubesAction):
	id = "pressControl"
	# Translators: the action-picker category for actions that read or use what is on the screen.
	category = _("Screen")
	# Translators: display name of the action that presses a button, link or other control.
	displayName = _("Press a control by name")
	producesOutput = True
	fields = [
		# Translators: a field for the name of the button, link or other control to press.
		Field("name", _("&Name of the control"), optional=False),
		kind_field(),
		Field(
			"then",
			# Translators: what to do with a control after it was found.
			_("T&hen"),
			"choice",
			choices=[
				# Translators: what to do with a control after it was found.
				(PRESS, _("Press it")),
				# Translators: what to do with a control after it was found.
				(FOCUS, _("Move the focus to it")),
				# Translators: what to do with a control after it was found: nothing.
				(FIND, _("Only find it")),
			],
			default=PRESS,
		),
		match_field(),
		# Translators: a number field: which of several controls with a matching name to use.
		Field("number", _("Which &one (1 = first)"), "int", default=1, more=True),
		# Translators: a number field: how long to keep looking for a control.
		Field("wait", _("&Wait up to (seconds)"), "int", default=5, more=True),
	]
	summaryTemplate = "{name}"

	def run(self, ctx, params, input):
		wanted = ctx.interpolate(params.get("name", ""))
		if not comparable(wanted):
			raise empty_field(self, "name")
		matches = matcher(wanted, params.get("match", CONTAINS))
		number = max(1, whole_number(params.get("number"), 1))
		saw_unavailable = False

		def _look():
			nonlocal saw_unavailable
			search = Search(matches, params.get("type", ANY), number)
			control = find_control(ctx, search)
			saw_unavailable = search.saw_unavailable
			return control

		control = poll(ctx, _look, whole_number(params.get("wait"), 5))
		if not control:
			# As the user typed it: a placeholder may stand for something private.
			name = one_line(params.get("name", ""))
			if saw_unavailable:
				# Translators: error when a control was found but is greyed out. {name} is what the
				# user typed.
				raise RuntimeError(_("{name} is unavailable.").format(name=name))
			# Translators: error when no control has the name. {name} is what the user typed.
			raise RuntimeError(_("{name} was not found.").format(name=name))
		# Not while polling: after an error, the control may have been pressed all the same.
		try:
			then = params.get("then", PRESS)
			if then == PRESS:
				control.press(ctx)
			elif then == FOCUS:
				control.focus(ctx)
			return control.name
		finally:
			control.release(ctx)


register(PressControlAction)
