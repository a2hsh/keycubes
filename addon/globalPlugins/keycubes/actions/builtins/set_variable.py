# -*- coding: UTF-8 -*-
# Keycubes - built-in action: set a named variable, count with it, or delete it. It is gone when the
# workflow ends, unless it is remembered in state.py. A remembered variable has its value again when a
# workflow with this action starts (see engine._RunState.begin), and is {global:name} everywhere else.

from __future__ import annotations

from ..base import Field, FormState, KeycubesAction
from ..registry import register
from ...form_checks import check_variable
from ...translation import _
from ._numbers import add, number_text, parse_number
from ._util import empty_field, unknown_choice

SET, ADD, DELETE = "set", "add", "delete"

OPERATIONS = [
	# Translators: something to do with a variable.
	(SET, _("Set to the value")),
	# Translators: something to do with a variable: count with it.
	(ADD, _("Add a number")),
	# Translators: something to do with a variable.
	(DELETE, _("Delete")),
]


class SetVariableAction(KeycubesAction):
	id = "setVariable"
	# Translators: the action-picker category for data actions.
	category = _("Data")
	# Translators: display name of the action that sets a variable.
	displayName = _("Set variable")
	# Translators: other words by which the search finds the action "Set variable". Users never see them.
	searchWords = _("saved value, global, remember, counter, count, add, delete, store")
	consumesInput = True
	mainField = "value"
	handsOnResult = True
	fields = [
		# Translators: the variable-name field of the Set variable action.
		Field("name", _("Variable &name"), "text", optional=False),
		# Translators: the field for what the Set variable action does: set, add a number or delete.
		Field("operation", _("&Do"), "choice", choices=OPERATIONS, default=SET, optional=False),
		# Translators: the value field of the Set variable action. Without any earlier result, blank makes
		# the variable empty.
		Field("value", _("&Value"), "multiline"),
		# Translators: the field for the number to add to a variable. A negative one is subtracted.
		Field("number", _("N&umber to add"), "text", default="1", optional=False),
		# Translators: a check box of the Set variable action: whether the value is there again the next time.
		Field("remember", _("&Remember it after the workflow ends"), "bool", default=False),
	]

	def summarize(self, params):
		from ...outline import shorten

		name, operation = params.get("name", ""), params.get("operation")
		value = shorten(params.get("value", ""), 40)
		if not name:
			return self.displayName
		if operation == ADD:
			# Translators: what the Set variable action does, as in "Set variable: add 1 to visits".
			change = _("add {number} to {name}").format(number=params.get("number", ""), name=name)
		elif operation == DELETE:
			# Translators: what the Set variable action does, as in "Set variable: delete visits".
			return "%s: %s" % (self.displayName, _("delete {name}").format(name=name))
		elif value:
			# Translators: what the Set variable action does, as in "Set variable: city to Riyadh".
			change = _("{name} to {value}").format(name=name, value=value)
		else:
			change = name
		if params.get("remember"):
			# Translators: the end of what the Set variable action does, if the variable is there again the next
			# time, as in "Set variable: city to Riyadh, remembered".
			change = _("{change}, remembered").format(change=change)
		return "%s: %s" % (self.displayName, change)

	def form_state(self, values):
		operation = values.get("operation")
		disabled = set()
		if operation != SET:
			disabled |= {"value", "inputFrom"}
		if operation != ADD:
			disabled.add("number")
		if operation == DELETE:
			disabled |= {"remember", "outputTo"}
		# Nothing could read a variable of this run by a name that is only known now.
		remembered = operation == DELETE or values.get("remember")
		return FormState(disabled, literal=set() if remembered else {"name"})

	def produced_vars(self, params):
		return [] if params.get("operation") == DELETE else _fixed_name(params)

	def _remembered_vars(self, params):
		return _fixed_name(params) if params.get("remember") or params.get("operation") == DELETE else []

	def run(self, ctx, params, input):
		from ... import state

		operation, remember = params.get("operation", SET), params.get("remember")
		name = params.get("name") or ""
		name = (ctx.interpolate(name) if remember or operation == DELETE else name).strip()
		if not name:
			raise empty_field(self, "name")
		if operation == DELETE:
			ctx.variables.pop(name, None)
			state.delete(name)
			return None
		if not remember:
			check_variable(name)
		if operation == ADD:
			number = parse_number(ctx.interpolate(str(params.get("number", "1"))))
			if number is None:
				# Translators: error when the Set variable action should add something that is not a number.
				raise ValueError(_("What to add is not a number."))
			if remember:
				value = state.change(name, lambda old: _sum(old, number))
			else:
				value = _sum(ctx.get_var(name), number)
		elif operation == SET:
			value = input if input else ctx.interpolate(params.get("value", ""))
			if remember:
				state.set(name, value)
		else:
			raise unknown_choice(operation)
		ctx.set_var(name, value)
		return value  # also the previous result for the next action


def _fixed_name(params) -> list:
	"""The name of the variable in a list, or [] if it depends on what a placeholder stands for."""
	name = (params.get("name") or "").strip()
	return [name] if name and "{" not in name else []


def _sum(old: str, number) -> str:
	start = parse_number(old) if old.strip() else 0
	if start is None:
		# Translators: error when a number should be added to a variable that is, for example, a text.
		raise ValueError(_("The value of the variable is not a number."))
	return number_text(add(start, number))


register(SetVariableAction)
