# -*- coding: UTF-8 -*-
# Keycubes - built-in actions: a menu whose choices have their own actions.
#
# Every choice is an action of its own type inside the block of the menu, like a question of "Ask several
# questions", and has a block itself. The menu runs the block of the choice that the user makes.

from __future__ import annotations

from ..base import Field, KeycubesAction
from ..registry import register
from ...form_checks import clean_output_name
from ...translation import _

_SLOT = "choices"
_CHOICE = "choice"
_CHOICE_SLOT = "body"


def _new_choice(number: int) -> tuple:
	# Translators: the name of a choice in a new menu, until the user gives it another one. {n} is its number.
	return _CHOICE, {"name": _("Choice {n}").format(n=number)}


class ChooseFromMenuAction(KeycubesAction):
	id = "chooseFromMenu"
	# Translators: the action-picker category for flow-control actions.
	category = _("Flow")
	# Translators: display name of the action that shows a menu. Each choice in it has its own actions.
	displayName = _("Choose from a menu")
	# Translators: other words by which the search finds the action "Choose from a menu". Users never see them.
	searchWords = _("choose a workflow to run, options")
	fields = [
		# Translators: the field for what an action asks the user.
		Field("prompt", _("&Question"), "text"),
		# Translators: the field for the name of a variable that an action sets.
		Field("variable", _("Variable &name"), "text", default="choice", placeholders=False, more=True),
	]
	# Translators: the block that holds the choices of a menu. The tree only shows it if the action has several blocks.
	blocks = [(_SLOT, _("Choices"))]
	blockTypes = {_SLOT: (_CHOICE,)}
	runsOneBlock = True
	isMenu = True
	firstItems = {_SLOT: [_new_choice(1), _new_choice(2)]}
	summaryTemplate = "{prompt}"

	def produced_vars(self, params):
		return [_variable(params)]

	def takes_focus(self, params):
		return True

	def run(self, ctx, params, input):
		from ._dialogs import choose

		choices = ctx.block_items(_SLOT)
		# The manager does not allow anything else there, but an imported file may hold it.
		if any(type_id != _CHOICE for type_id, _params in choices):
			# Translators: error when a menu holds an action that is not a choice.
			raise ValueError(_("A menu can only hold choices."))
		if not choices:
			# Translators: error when a menu has no choices. "Add choice" is a button in the manager.
			raise ValueError(_("The menu has no choices. Select it in the manager and press Add choice."))
		names = [" ".join(ctx.interpolate(choice.get("name", "")).split()) for _type, choice in choices]
		# Translators: default prompt shown when choosing from a list.
		question = ctx.interpolate(params.get("prompt", "")) or _("Choose an item")
		# Translators: stands for a choice in a menu that has no name.
		index = choose(ctx, question, [name or _("(unnamed)") for name in names])
		ctx.set_var(_variable(params), names[index])
		ctx.run_item_block(_SLOT, index, _CHOICE_SLOT)
		return None  # the last result of the block stays the previous result


def _variable(params: dict) -> str:
	return clean_output_name(str(params.get("variable") or "")) or "choice"


class ChoiceAction(KeycubesAction):
	id = _CHOICE
	# Translators: the action-picker category for flow-control actions.
	category = _("Flow")
	# Translators: display name of one choice in the action "Choose from a menu".
	displayName = _("Choice")
	fields = [
		# Translators: the field for the name of a choice in a menu.
		Field("name", _("&Name"), "text", optional=False),
	]
	# Translators: the block with the actions that run if the user makes this choice in a menu. The tree only shows it
	# if the choice has several blocks.
	blocks = [(_CHOICE_SLOT, _("When chosen"))]
	runsOneBlock = True

	def summarize(self, params):
		return params.get("name", "")

	def run(self, ctx, params, input):
		# Translators: error when a choice is somewhere in a workflow where no menu offers it.
		raise RuntimeError(_("A choice only works in Choose from a menu."))


register(ChooseFromMenuAction)
register(ChoiceAction)
