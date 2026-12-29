# -*- coding: UTF-8 -*-
# Keycubes - built-in action: repeat a block of inline actions, either a number of times or once for
# each item of a text. An item is a line, or an entry if the text is a JSON object. It can be the path of
# a file, or of a folder that stands for its files.

from __future__ import annotations

import contextlib
import threading
from typing import Iterator, NamedTuple, Optional

from ..base import Field, FormState, KeycubesAction
from ..engine import MAX_ROUNDS
from ..json_values import ListText, entries
from ..registry import register
from ...form_checks import clean_output_name
from ...translation import _, ngettext, pgettext
from . import _file_list
from ._numbers import parse_number
from ._util import call_in_thread, os_error_text, unknown_choice

_TIMES, _ITEMS = "times", "items"

# How long looking into folders may take: a network drive can be slow, or gone.
_TIMEOUT_S = 300.0

_ITEM = "item"


class _Names(NamedTuple):
	"""The variables that a loop sets."""

	number: str
	count: str
	item: str
	file_name: str
	file_folder: str
	file_extension: str
	entry_name: str


def _names(params: dict) -> _Names:
	"""The variables of a loop. With another name than the usual one, no name is shared with a loop
	around it, except that "file" gives {fileName}, {fileFolder} and {fileExtension} too, and "entry"
	{entryName}."""
	name = clean_output_name(str(params.get("variable") or "")) or _ITEM
	if name == _ITEM:
		return _Names("number", "count", name, "fileName", "fileFolder", "fileExtension", "entryName")
	own = ("Number", "Count", "", "Name", "Folder", "Extension", "EntryName")  # "Name" is that of a file
	return _Names(*(name + ending for ending in own))


class _Item(NamedTuple):
	text: str
	#: The name of the entry it is from, if the items are those of a JSON object.
	entry_name: Optional[str] = None


@contextlib.contextmanager
def _own_variables(ctx, names: tuple) -> Iterator[dict]:
	"""Lets a loop use the variables ``names``, and gives those of a loop around it their values back at
	the end, because that one goes on with its own item. Yields these values."""
	state = ctx._state
	around = state.loop_variables
	outer = {name: ctx.variables[name] for name in names if name in around and name in ctx.variables}
	state.loop_variables = around | set(names)
	try:
		yield outer
	finally:
		state.loop_variables = around
		ctx.variables.update(outer)


class RepeatAction(KeycubesAction):
	id = "repeat"
	# Translators: display name of the action that repeats a block of actions.
	displayName = _("Repeat")
	# Translators: other words by which the search finds the action "Repeat". Users never see them.
	searchWords = _("loop, for each file, for each line, each item, times")
	# Translators: the action-picker category for flow-control actions.
	category = _("Flow")
	consumesInput = True
	blocks = [
		# Translators: the inline block of actions that is repeated.
		("body", _("Repeat")),
	]
	isLoop = True
	mainField = "items"
	fields = [
		Field(
			"mode",
			# Translators: the repeat-mode field of the Repeat action.
			pgettext("how to repeat", "&Mode"),
			"choice",
			choices=[
				# Translators: repeat mode: the user gives the number.
				(_TIMES, _("A number of times")),
				# Translators: repeat mode: once for each item of a list, such as the lines of a text, or files.
				(_ITEMS, _("For each item")),
			],
			default=_TIMES,
			optional=False,
		),
		# Translators: the number-of-times field of the Repeat action.
		Field("count", _("&Times"), "count", default=3, optional=False),
		# Translators: the items that the Repeat action goes through.
		Field("items", _("&Items, one per line"), "multiline", optional=False),
		# Translators: a check box of the Repeat action: a folder among the items stands for the files in it.
		Field("inFolders", _("&Go through the files in folders"), "bool", default=False),
		# Translators: which files of a folder a loop goes through.
		Field("names", _("&Names (such as *.jpg; *.png, blank = all)"), "text", more=True),
		# Translators: a check box: whether a loop also goes through the files in subfolders.
		Field("subfolders", _("Also in s&ubfolders"), "bool", default=False, more=True),
		Field(
			"order",
			# Translators: the choice of the order in which a loop goes through files.
			_("Orde&r"),
			"choice",
			more=True,
			choices=[
				# Translators: an order of files.
				(_file_list.BY_NAME, _("By name")),
				# Translators: an order of files, by the time of the last change.
				(_file_list.NEWEST_FIRST, _("Newest first")),
				# Translators: an order of files, by the time of the last change.
				(_file_list.OLDEST_FIRST, _("Oldest first")),
			],
			default=_file_list.BY_NAME,
			optional=False,
		),
		# Translators: the field for the name of a variable that an action sets.
		Field("variable", _("Variable &name"), "text", default=_ITEM, placeholders=False, more=True),
	]

	def form_state(self, values):
		folder_fields = {"names", "subfolders", "order"}
		if values.get("mode") == _TIMES:
			return FormState(disabled={"items", "inputFrom", "inFolders", *folder_fields})
		return FormState(disabled={"count"} if values.get("inFolders") else {"count", *folder_fields})

	def summarize(self, params):
		return "%s: %s" % (self.displayName, self._rounds_label(params))

	@staticmethod
	def _rounds_label(params: dict) -> str:
		from ...outline import shorten, unknown_option

		if params.get("mode") == _TIMES:
			count = str(params.get("count")).strip()
			# Translators: how often the Repeat action repeats, as in "Repeat: 3 times". {n} is a number, or the
			# name of a variable in braces.
			# For a placeholder, a number that needs the general form in every language: Arabic says two without
			# the digit.
			return ngettext("{n} time", "{n} times", int(count) if count.isdecimal() else 100).format(n=count)
		if params.get("mode") != _ITEMS:
			return unknown_option(params.get("mode"))
		items = shorten(str(params.get("items") or ""))
		if not params.get("inFolders"):
			# Translators: what the Repeat action goes through, as in "Repeat: for each item of workflow input".
			# {items} is where the items come from, or the first one.
			return _("for each item of {items}").format(items=items)
		names = shorten(str(params.get("names") or ""))
		if names:
			# Translators: what the Repeat action goes through, as in "Repeat: for each *.jpg; *.png in C:\Pictures".
			return _("for each {names} in {folder}").format(names=names, folder=items)
		# Translators: what the Repeat action goes through, as in "Repeat: for each file in C:\Pictures".
		return _("for each file in {folder}").format(folder=items)

	def produced_vars(self, params):
		names = _names(params)
		return [names.number, names.count] if params.get("mode") == _TIMES else list(names)

	def run(self, ctx, params, input):
		mode = params.get("mode")
		names = _names(params)
		if mode == _TIMES:
			self._repeat(ctx, (names.number, names.count), [()] * self._times(ctx, params))
		elif mode == _ITEMS:
			# Before the first round, so that files the block creates are not picked up.
			items = self._list_items(ctx, params, input)
			self._repeat(ctx, names, [(item.text, *_file_list.path_parts(item.text), item.entry_name) for item in items])
		else:
			raise unknown_choice(mode)
		return None

	@staticmethod
	def _repeat(ctx, names: tuple, rounds: list) -> None:
		"""Run the block once for each of ``rounds``, which hold the values of all ``names`` but the first
		two. A value that is None stays what it is in the loop around this one."""
		with _own_variables(ctx, names) as outer:

			def set_all(number: int, values: tuple) -> None:
				for name, value in zip(names, (number, len(rounds), *values), strict=True):
					ctx.set_var(name, outer.get(name, "") if value is None else value)

			# If there is nothing to do, {count} must not still be that of an earlier loop.
			set_all(0, (None,) * (len(names) - 2))
			for number, values in enumerate(rounds, 1):
				ctx.check_cancelled()  # an empty block would otherwise never notice
				set_all(number, values)
				# Translators: what the Repeat action is doing, in the list of running workflows, as in "Sort
				# Downloads: round 3 of 10, File operation".
				ctx.set_status(_("round {number} of {count}").format(number=number, count=len(rounds)))
				ctx.run_children("body")

	@staticmethod
	def _times(ctx, params: dict) -> int:
		number = parse_number(ctx.interpolate(str(params.get("count"))))
		if number is None or not 0 <= number <= MAX_ROUNDS or number % 1:
			raise ValueError(
				# Translators: error when the field Times of the Repeat action has something else. {limit} is a number.
				_("Times must be a whole number from 0 to {limit}.").format(limit=MAX_ROUNDS)
			)
		return int(number)

	@staticmethod
	def _read_items(ctx, params: dict, input: str) -> list[_Item]:
		has_list = False

		def insert(value: str) -> str:
			nonlocal has_list
			has_list = has_list or isinstance(value, ListText)
			return value

		text = input or ctx.interpolate(params.get("items", ""), insert)
		# A list has one item per line. If its only item is an object, that is the item, and not its entries.
		found = None if has_list else entries(text)
		if found is None:
			return [_Item(line) for line in _file_list.items_in_text(text)]
		return [_Item(_file_list.clean_item(value), name) for name, value in found]

	def _list_items(self, ctx, params: dict, input: str) -> list[_Item]:
		items = self._read_items(ctx, params, input)
		if params.get("inFolders"):
			names, order = ctx.interpolate(params.get("names", "")), params.get("order")
			subfolders = bool(params.get("subfolders"))

			def look(stop: threading.Event) -> list[_Item]:
				return [
					_Item(file, item.entry_name)
					for item in items
					for file in _file_list.files_in_items([item.text], names, subfolders, order, stop)
				]

			try:
				items = call_in_thread(ctx, look, _TIMEOUT_S)
			except TimeoutError:
				# Translators: error when it takes too long to find out which files a loop has to go through.
				raise RuntimeError(_("Making the list of files takes too long.")) from None
			except OSError as e:
				raise RuntimeError(
					# Translators: error when the files of a folder cannot be listed. {reason} comes from Windows.
					_("The folder cannot be read: {reason}.").format(reason=os_error_text(e))
				) from None
		if len(items) > MAX_ROUNDS:
			raise ValueError(
				# Translators: error when the Repeat action would have to go through too many items. {limit} is a number.
				_("There are more than {limit} items.").format(limit=MAX_ROUNDS)
			)
		return items


register(RepeatAction)
