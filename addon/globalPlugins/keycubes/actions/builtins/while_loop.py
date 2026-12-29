# -*- coding: UTF-8 -*-
# Keycubes - built-in action: While a condition holds, repeat a block of inline
# actions (with an iteration safety cap).

from __future__ import annotations

from ..base import KeycubesAction
from ..engine import MAX_ROUNDS
from ..registry import register
from . import _condition
from ...translation import _


class WhileAction(KeycubesAction):
	id = "while"
	# Translators: display name of the action that repeats a block while a condition holds.
	displayName = _("While condition, repeat")
	# Translators: other words by which the search finds the action "While condition, repeat". Users never see them.
	searchWords = _("loop, network, internet, online, ping, host, port, reachable")
	# Translators: the action-picker category for flow-control actions.
	category = _("Flow")
	consumesInput = True  # for the subject "Input"
	blocks = [
		# Translators: the inline block repeated while the condition is true.
		("body", _("Repeat while true")),
	]
	isLoop = True
	fields = _condition.condition_fields(_condition.CHANGING_SUBJECTS)
	summaryTemplate = "{subject} {op}"

	def form_state(self, values):
		return _condition.form_state(values)

	def run(self, ctx, params, input):
		count = 0
		while True:
			ctx.check_cancelled()  # an empty body would otherwise never notice
			ctx.refresh_input()
			if not _condition.evaluate(ctx, params):
				return None
			if count >= MAX_ROUNDS:
				# An action after the loop relies on the condition being over.
				# Translators: error when the condition of a loop does not change. {limit} is always 10000.
				raise RuntimeError(_("The condition is still true after {limit} rounds.").format(limit=MAX_ROUNDS))
			count += 1
			# Translators: what a loop is doing, in the list of running workflows, as in "My workflow: round 3, Wait".
			ctx.set_status(_("round {number}").format(number=count))
			ctx.run_children("body")


register(WhileAction)
