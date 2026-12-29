# -*- coding: UTF-8 -*-
# Keycubes - built-in action: go on somewhere else than with the next action. End the workflow, go back to a menu, or
# leave a repetition or one round of it.
#
# The work is in ActionContext.jump. The id is from the first of these possibilities.

from __future__ import annotations

from ..base import END_LOOP, JUMPS, NEXT_ROUND, PREVIOUS_MENU, SAME_MENU, STOP, Field, FormState, KeycubesAction
from ..registry import register
from ...translation import _, join_list
from ._util import unknown_choice

_OPERATIONS = [
	# Translators: a choice of the action "Stop or go back".
	(STOP, _("Stop the workflow")),
	# Translators: a choice of the action "Stop or go back": show the menu again in which the nearest menu is.
	(PREVIOUS_MENU, _("Back to the previous menu")),
	# Translators: a choice of the action "Stop or go back": show the nearest menu again.
	(SAME_MENU, _("Show this menu again")),
	# Translators: a choice of the action "Stop or go back": go on after the nearest Repeat, or While condition, repeat.
	(END_LOOP, _("End this repetition")),
	# Translators: a choice of the action "Stop or go back": begin the next round of the nearest Repeat, or While
	# condition, repeat.
	(NEXT_ROUND, _("Go on with the next item")),
]


class StopWorkflowAction(KeycubesAction):
	id = "stopWorkflow"
	# Translators: the action-picker category for flow-control actions.
	category = _("Flow")
	# Translators: display name of the action that stops the workflow, goes back to a menu or leaves a repetition.
	displayName = _("Stop or go back")
	# Translators: other words by which the search finds the action "Stop or go back". Users never see them.
	searchWords = _("exit, break, continue, skip, cancel, stop this workflow")
	fields = [
		Field(
			"operation",
			# Translators: the field of the action "Stop or go back" for where the workflow goes on.
			_("&What to do"),
			"choice",
			choices=_OPERATIONS,
			default=STOP,
			optional=False,
		),
		# Translators: the field of the action "Stop or go back" for what NVDA says before the workflow ends.
		Field("message", _("&Message (optional)"), "multiline"),
	]

	def form_state(self, values):
		operation = values.get("operation")
		return FormState(
			disabled=set() if operation == STOP else {"message"},
			# What is chosen stays there, also if the action has got to a place where it cannot work.
			choices={"operation": [*values.get("jumps", JUMPS), operation]},
		)

	def summarize(self, params):
		from ...outline import unknown_option

		operation = params.get("operation")
		parts = [dict(_OPERATIONS).get(operation) or unknown_option(operation)]
		if operation == STOP and str(params.get("message") or "").strip():
			parts.append(params["message"].strip())
		return "%s: %s" % (self.displayName, join_list(parts))

	def run(self, ctx, params, input):
		operation = params["operation"]
		if operation not in JUMPS:
			raise unknown_choice(operation)
		message = ctx.interpolate(params["message"])
		if message.strip():
			ctx.speak(message)
		ctx.jump(operation)


register(StopWorkflowAction)
