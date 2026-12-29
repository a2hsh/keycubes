# -*- coding: UTF-8 -*-
# Keycubes - built-in action: If condition, run the "Then" (or "Else") block of
# inline actions.

from __future__ import annotations

from ..base import KeycubesAction
from ..registry import register
from . import _condition
from ...translation import _


class ConditionalAction(KeycubesAction):
	id = "conditional"
	# Translators: display name of the action that runs a block if a condition is met.
	displayName = _("If condition")
	# Translators: other words by which the search finds the action "If condition". Users never see them.
	searchWords = _("network, internet, online, ping, host, port, reachable, compare, check")
	# Translators: the action-picker category for flow-control actions.
	category = _("Flow")
	consumesInput = True  # for the subject "Input"
	blocks = [
		# Translators: the inline block run when the condition is true.
		("then", _("Then")),
		# Translators: the inline block run when the condition is false.
		("else", _("Else")),
	]
	runsOneBlock = True
	fields = _condition.condition_fields()
	summaryTemplate = "{subject} {op}"

	def form_state(self, values):
		return _condition.form_state(values)

	def run(self, ctx, params, input):
		if _condition.evaluate(ctx, params):
			ctx.run_children("then")
		else:
			ctx.run_children("else")
		return None


register(ConditionalAction)
