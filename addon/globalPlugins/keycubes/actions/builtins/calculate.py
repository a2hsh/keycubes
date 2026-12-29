# -*- coding: UTF-8 -*-
# Keycubes - built-in action: calculate the value of an expression, and write it the way the user wants it.

from __future__ import annotations

from ..base import Field, FormState, KeycubesAction
from ..registry import register
from ...translation import _
from ._expression import MAX_LENGTH, TooLong, evaluate, operand
from ._numbers import duration_in_words, number_text, round_half_up, whole_number
from ._util import empty_field, unknown_choice

AS_IT_IS, ROUNDED, SEPARATORS, DURATION = "asItIs", "rounded", "separators", "duration"
# The format specification of Python for each base.
_BASES = {"binary": "b", "octal": "o", "hexadecimal": "x"}

RESULTS = [
	# Translators: how the result of a calculation is given: without any change.
	(AS_IT_IS, _("As it is")),
	# Translators: how the result of a calculation is given.
	(ROUNDED, _("Rounded")),
	# Translators: how the result of a calculation is given: with a comma between thousands.
	(SEPARATORS, _("With separators (such as 1,234,567)")),
	# Translators: how the result of a calculation is given: 7500 becomes "2 hours, 5 minutes".
	(DURATION, _("Seconds in words (such as 2 hours, 5 minutes)")),
	# Translators: how the result of a calculation is given: in this number base.
	("binary", _("Binary")),
	# Translators: how the result of a calculation is given: in this number base.
	("octal", _("Octal")),
	# Translators: how the result of a calculation is given: in this number base.
	("hexadecimal", _("Hexadecimal")),
]


class CalculateAction(KeycubesAction):
	id = "calculate"
	# Translators: the action-picker category for data actions.
	category = _("Data")
	# Translators: display name of the action that calculates the value of an expression.
	displayName = _("Calculate")
	# Translators: other words by which the search finds the action "Calculate". Users never see them.
	searchWords = _("format number, round, thousands, separators, duration, seconds, binary, octal, hexadecimal, minimum, maximum, absolute, math")
	consumesInput = True
	producesOutput = True
	mainField = "expression"
	fields = [
		# Translators: the field for what to calculate. {count} stands for a variable.
		Field("expression", _("&Expression, such as {count} * 2"), "text", optional=False),
		# Translators: the field for how the result of a calculation is given.
		Field("result", _("&Give the result"), "choice", choices=RESULTS, default=AS_IT_IS, optional=False),
		# Translators: the field for how many decimal places a rounded result has.
		Field("decimals", _("&Decimals"), "int", default=2),
	]

	def summarize(self, params):
		from ...outline import field_name, shorten, unknown_option

		expression, result = shorten(params.get("expression", ""), 40), params.get("result")
		if result != AS_IT_IS:
			label = field_name(dict(RESULTS).get(result) or unknown_option(result))
			# Translators: what the action Calculate does, as in "Calculate: {price} / 3, Rounded".
			expression = _("{expression}, {result}").format(expression=expression, result=label)
		return "%s: %s" % (self.displayName, expression) if expression else self.displayName

	def form_state(self, values):
		return FormState(disabled=set() if values.get("result") == ROUNDED else {"decimals"})

	def run(self, ctx, params, input):
		expression = input if input else ctx.interpolate(params.get("expression", ""), operand)
		if not expression.strip():
			raise empty_field(self, "expression")
		try:
			value = evaluate(expression)
		# The expression is left out of the messages: it may contain a secret.
		except ZeroDivisionError:
			# Translators: error spoken when a calculation divides by zero.
			raise ValueError(_("The calculation divides by zero.")) from None
		except TooLong:
			raise ValueError(
				# Translators: error when the Calculate action gets a text that is too long. {limit} is a number.
				_("The expression is too long. It can have up to {limit} characters.").format(limit=MAX_LENGTH)
			) from None
		except Exception:
			raise ValueError(
				_(
					# Translators: error spoken when the arithmetic expression could not be calculated. Keep the names of
					# the functions.
					"The value could not be calculated. Use only numbers, parentheses, + - * / // % ** and the functions "
					"round, min, max and abs."
				)
			) from None
		result = params.get("result", AS_IT_IS)
		if result == AS_IT_IS:
			return number_text(value)
		if result == ROUNDED:
			return number_text(round_half_up(value, whole_number(params.get("decimals"), 2)))
		if result == SEPARATORS:
			return number_text(value, ",")
		if result == DURATION:
			return duration_in_words(abs(int(value)))
		if result in _BASES:
			return format(int(value), _BASES[result])
		raise unknown_choice(result)


register(CalculateAction)
