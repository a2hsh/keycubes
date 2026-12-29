# -*- coding: UTF-8 -*-
# Keycubes - the public action base class and field descriptor.
#
# This is the heart of the extensibility API. A community add-on subclasses
# `KeycubesAction`, declares its `fields` (so the manager GUI can render an editor
# form) and implements `run()`. It imports these from the stable `keycubes.api`
# module, never from here directly.
#
# base.py deliberately imports nothing from the rest of the package, so it can be
# imported from anywhere without circular-import risk.

from __future__ import annotations

import string
from dataclasses import dataclass, field, replace
from typing import Any, Iterable, Optional


# Field control kinds understood by the manager GUI:
#   "text"      single-line text
#   "multiline" multi-line text
#   "path"      text + Browse button (file / folder / URL); see Field.pathMode
#   "choice"    dropdown from `choices` (list of (value, label))
#   "bool"      checkbox
#   "int"       integer text
#   "count"     a whole number of 0 or more, or a text with {placeholders} that gives one
#   "workflow"  dropdown of the user's other workflows (value = workflow id)
#   "category"  dropdown of the user's categories (value = category id)
#   "nvdaCommand" a command of NVDA or an add-on, chosen in a dialog (value = see
#               nvda_commands.Command); has no placeholders. Not public: only the actions
#               here can run such a value
NVDA_COMMAND = "nvdaCommand"

# What the Browse button of a "path" field picks (Field.pathMode).
PATH_OPEN = "open"  # a file that exists
PATH_SAVE = "save"  # a file that may not exist yet
PATH_FOLDER = "folder"  # a folder


# Where a workflow can go on instead of with its next action (ActionContext.jump).
STOP = "stop"  # nowhere: it ends as done
PREVIOUS_MENU = "previousMenu"  # at the menu around the nearest one, which is shown again
SAME_MENU = "menu"  # at the nearest menu, which is shown again
END_LOOP = "endLoop"  # after the nearest repetition
NEXT_ROUND = "nextRound"  # with the next round of the nearest repetition
JUMPS = (STOP, PREVIOUS_MENU, SAME_MENU, END_LOOP, NEXT_ROUND)


@dataclass
class Field:
	"""One editable parameter of an action.

	``pathMode`` applies to ``kind == "path"`` only and says what Browse picks: "open" an
	existing file (the default), a file to "save" to, which may be new, or a "folder".
	It does not restrict what the user can type into the field.
	"""

	name: str
	label: str
	kind: str = "text"
	choices: Optional[list[tuple[str, str]]] = None  # (value, label) for kind == "choice"
	default: Any = ""
	optional: bool = True
	pathMode: str = PATH_OPEN
	#: Whether ``run`` expands {placeholders} in this field. The editor offers "Insert
	#: variable" only then.
	placeholders: bool = True
	#: Whether the editor offers the values that ``KeycubesAction.suggestions`` returns. For the
	#: kinds "text", which gets an editable combo box, and "choice".
	suggestions: bool = False
	#: Whether the field belongs to "More options": the editor shows it only while that check
	#: box is checked. For what most users never change.
	more: bool = False


@dataclass
class FormState:
	"""How the editor should treat fields and options given the current values.

	``disabled`` holds field names (from ``fields``) and/or the reserved envelope
	ids ``"inputFrom"``, ``"outputTo"``, ``"waitUntilFinished"``, ``"timeout"``. The editor
	greys those out but keeps them in place. Everything not listed stays enabled.

	``literal`` holds the names of fields in which ``run`` does not expand {placeholders} with
	these values, although it does with others. The editor then offers no "Insert variable".

	``choices`` maps names of "choice" fields to the values that make sense with the others. The editor
	offers only these. Every other field has all of its choices.
	"""

	disabled: set = field(default_factory=set)
	literal: set = field(default_factory=set)
	choices: dict = field(default_factory=dict)


def _template_keys(tpl: str) -> list[str]:
	return [fn for _t, fn, _s, _c in string.Formatter().parse(tpl) if fn]


class KeycubesAction:
	"""Base class for every Keycubes action, built-in or community-provided.

	Subclass it, set the class attributes, implement ``run`` and register the
	class with ``register_action`` of api.py. One instance is created per registered
	action and reused for its whole lifetime, so keep instances stateless (all
	per-run state lives in ``params`` and the ``ActionContext``).
	"""

	#: Unique, stable identifier stored in saved workflows. Namespace community
	#: actions to avoid clashes, e.g. "myAddon.doThing". Built-ins use bare names
	#: ("announce", "wait", ...) for backwards compatibility. Never change
	#: an id once released or existing user workflows break.
	id: str = ""

	#: Human-readable, translatable name shown in the action-type picker.
	displayName: str = ""

	#: Group this action is shown under in the picker (translatable), e.g. _("Text").
	category: str = ""

	#: Other words for which the search in the picker finds this action (translatable), such as
	#: ``_("dialog, prompt")``. It finds the name, the group and the labels of the choices in ``fields``
	#: anyway. Nobody sees these words.
	searchWords: str = ""

	#: What the action does, takes and gives, and what its fields mean, as a translatable text with Markdown. The
	#: button "Help" and the key F1 show it. Without it, the button is unavailable. The actions of
	#: Keycubes itself have their section in the user guide instead.
	description: str = ""

	#: Editor fields for this action's parameters.
	fields: list[Field] = []

	#: Show the check box "Wait until this is done", for an action that starts something and can go on
	#: without it. ``run()`` follows ``ctx.wait_until_finished``.
	supportsWait: bool = False
	#: Whether that check box is checked at first.
	waitsByDefault: bool = True
	#: Show the option for the longest time to wait. ``run()`` follows ``ctx.timeout_seconds()``.
	supportsTimeout: bool = False
	#: Show the "Input from" option (the action can consume input).
	consumesInput: bool = False
	#: The name of the field that the input stands in for, such as the text to speak. If the
	#: user leaves it blank, the action gets the previous result as its ``input``, and the
	#: editor says so in the label. If the user chooses an "Input from", the field is disabled.
	#: ``run`` uses ``input or ctx.interpolate(params.get(...))``. With ``optional=False`` in
	#: the field, a run without any previous result is an error; the editor accepts a blank
	#: field in any case. Leave this empty if something could go wrong with a result nobody
	#: meant for it: an action must never run code that it got this way.
	mainField: str = ""
	#: Show the "Output to" option (the action can produce output).
	producesOutput: bool = False
	#: Whether what ``run`` returns is meant for the next action although there is no "Output to",
	#: as in Set variable, which has already stored it. The tree then names this action as the
	#: source, unless ``form_state`` disables ``"outputTo"``. ``producesOutput`` says it for all other actions.
	handsOnResult: bool = False

	#: Inline block slots this action runs itself, as ``[(slot_id, label)]`` - e.g.
	#: ``[("then", _("Then")), ("else", _("Else"))]`` for a conditional, or
	#: ``[("body", _("Repeat"))]`` for a loop. ``run()`` executes a slot via
	#: ``ctx.run_children``. The manager shows each slot as an item in the tree. If there is only one,
	#: its actions are directly under the action instead, and nobody sees its label.
	blocks: list = []

	#: For blocks that hold data rather than steps: slot id -> the ids of the only action
	#: types it can hold. The manager offers these types nowhere else. ``run()`` reads such a
	#: block with ``ctx.block_items``. If an item has blocks itself, ``run()`` executes them with
	#: ``ctx.run_item_block``.
	blockTypes: dict = {}

	#: Whether at most one of the blocks runs, and only once, as in If condition. If the blocks hold
	#: items that have blocks themselves, it is about the blocks of these items, as in Choose from a
	#: menu. Otherwise, the manager reckons with loops: the first action of a block can then get the
	#: result of the last one. The ``meanwhileBlock`` does not count here.
	runsOneBlock: bool = False

	#: The block in ``blocks`` that runs at the same time as another one, as in Do something meanwhile, or "".
	#: ``run()`` starts both with ``ctx.run_children(slot, meanwhile=True)``. In this block, the editor offers
	#: {progress}, and actions that take the focus are refused.
	meanwhileBlock: str = ""

	#: Whether the block runs once for each round, as in Repeat. Stop or go back can then end the round or all of
	#: them. Both work without anything in ``run()``: ``ctx.run_children`` returns after a round that has
	#: been ended, and ``run()`` is left if the user wants no more of them.
	isLoop: bool = False

	#: Whether the user chooses here what to do, as in Choose from a menu. Stop or go back can then show it again:
	#: ``run()`` is called again with the same input.
	isMenu: bool = False

	#: What the blocks of a new action hold at first: slot id -> list of ``(type id, params)``, for a
	#: block that would be useless without anything in it.
	firstItems: dict = {}

	#: The field that says what the action is about if its main field is blank, such as the instructions of
	#: Ask AI. The tree shows it.
	aboutField: str = ""

	#: Optional str.format template used by the default ``summarize``; {field}
	#: placeholders are filled from the action's params.
	summaryTemplate: str = ""

	def summarize(self, params: dict) -> str:
		"""One-line description for the actions list. Override for custom text."""
		if not self.summaryTemplate:
			return self.displayName
		try:
			values = {k: params.get(k, "") for k in _template_keys(self.summaryTemplate)}
			detail = self.summaryTemplate.format(**values)
			return "%s: %s" % (self.displayName, detail) if detail.strip() else self.displayName
		except Exception:
			return self.displayName

	def form_state(self, values: dict) -> FormState:
		"""Reactive editor rules: return which fields to disable given the current
		form values. Override to make the editor respond as the user changes things.

		``values`` maps each field name to its current editor value, PLUS the
		reserved envelope keys ``"inputFrom"``, ``"outputTo"`` and
		``"waitUntilFinished"``, and ``"jumps"``: which ``ctx.jump`` is possible where the action
		is in its workflow. Return a ``FormState`` whose ``disabled`` set names
		the fields / envelope ids to grey out. Default: nothing disabled. (The editor
		also applies a generic rule on top: when "Wait until this is done" is off, the
		timeout and output-to options are disabled automatically.)
		"""
		return FormState()

	def suggestions(self, name: str, values: dict) -> list:
		"""The values to offer for the field ``name``, if it has ``suggestions=True``.

		For a "text" field, a list of texts; the user can still type anything else. For a
		"choice" field, ``(value, label)`` pairs to show instead of ``Field.choices``, which
		stay in use where there is no editor.

		``values`` is the same as for ``form_state``. Called only by the editor, on the main
		thread: for a choice when the form is built, and for a text when the field gets the
		focus and another value has changed since the last time. So NVDA can be used here, but
		the user waits for it. An error is logged, and nothing is suggested.
		"""
		return []

	def produced_vars(self, params: dict) -> list:
		"""Names of variables this action stores for LATER actions to read, beyond
		the generic "Output to -> variable" envelope (which the manager already
		knows about). The manager's context-aware "Insert variable" menu offers
		these to actions that come after this one. Default: none.
		"""
		return []

	def _remembered_vars(self, params: dict) -> list:
		"""Names of variables of ``produced_vars`` whose values stay after the workflow. Not public: only
		Set variable can keep one."""
		return []

	def takes_focus(self, params: dict) -> bool:
		"""Whether the action needs the user for itself with these ``params``: it opens a window, asks
		something, brings another window to the front, or records what the user says. Such an action cannot run
		meanwhile, in the block of another action that runs beside its main one: with two windows at once, the user
		would not know where they are. Default: no.
		"""
		return False

	def run(self, ctx: "Any", params: dict, input: str) -> Optional[str]:
		"""Perform the action. Called on a background thread.

		``ctx`` is an ActionContext offering the only NVDA-safe helpers you need:
		``ctx.speak(text)``, ``ctx.interpolate(text)``, ``ctx.get_var/set_var``,
		``ctx.run_on_main(fn, *args)``, ``ctx.timeout_seconds()``,
		``ctx.wait_until_finished``, ``ctx.run_workflow_inline(wf)`` and
		``ctx.find_workflow(id)``. NEVER touch NVDA speech/GUI/config directly from
		here without ``ctx.run_on_main`` - this thread is not the main thread.

		``params`` is the saved parameter dict; ``input`` is the resolved input: what
		"Input from" says, or the previous result if ``mainField`` is blank. Return a
		string to make it the previous result for the next action (this also honours the
		"Output to" setting), or ``None`` for no output. Raise to
		report an error - the engine speaks it and applies the on-error policy.
		"""
		raise NotImplementedError


def effective_state(action: KeycubesAction, values: dict) -> FormState:
	"""The ``form_state`` of an action plus the rule for the main field. For the editor and the
	engine. Not a method, so that no add-on overrides it."""
	state = action.form_state(values)
	if action.mainField and values.get("inputFrom", "none") != "none":
		state = replace(state, disabled={*state.disabled, action.mainField})
	return state


def possible_jumps(around: Iterable[KeycubesAction]) -> list[str]:
	"""The JUMPS that are possible inside of the actions ``around``. For the editor and the engine."""
	around = list(around)
	menus = sum(action.isMenu for action in around)
	loop = any(action.isLoop for action in around)
	possible = {STOP: True, PREVIOUS_MENU: menus > 1, SAME_MENU: menus > 0, END_LOOP: loop, NEXT_ROUND: loop}
	return [jump for jump in JUMPS if possible[jump]]


def all_params(action: KeycubesAction, params: dict) -> dict:
	"""``params`` with the default for every field that has no saved value, because the workflow is
	from before the action had the field, or from a file that somebody wrote."""
	return {**{field.name: field.default for field in action.fields}, **params}


def waits(action: Optional[KeycubesAction], saved) -> bool:
	"""Whether the workflow waits until ``saved``, a model.Action of the type ``action``, is done."""
	if action is None or not action.supportsWait:
		return True
	return action.waitsByDefault if saved.waitUntilFinished is None else saved.waitUntilFinished


def form_values(action: KeycubesAction, saved) -> dict:
	"""What ``form_state`` gets for ``saved``, a model.Action of the type ``action``."""
	return {
		**all_params(action, saved.params),
		"inputFrom": saved.inputFrom or "none",
		"outputTo": saved.outputTo or "none",
		"waitUntilFinished": waits(action, saved),
		"jumps": list(JUMPS),  # only the editor knows the place, and nothing else depends on it
	}
