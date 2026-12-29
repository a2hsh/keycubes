# -*- coding: UTF-8 -*-
# Keycubes - built-in action: read or change a setting of NVDA.

from __future__ import annotations

from typing import Any

from logHandler import log

from ..base import Field, FormState, KeycubesAction
from ..registry import register
from ...setup_needed import SetupNeeded
from ...translation import _
from ._util import unknown_choice
from . import _settings, _synthesizer, _temporary
from ._settings import SETTINGS, Setting
from ._synthesizer import SynthSetting

GET, SET, TOGGLE = "get", "set", "toggle"
OPERATIONS = [
	# Translators: something to do with a setting of NVDA.
	(GET, _("Get the value")),
	# Translators: something to do with a setting of NVDA. The value is in another field.
	(SET, _("Set to")),
	# Translators: something to do with a setting of NVDA: change it, and change it back the next time.
	(TOGGLE, _("Toggle")),
]

# For Toggle, by setting and synthesizer: the value it had before, the value asked for, and the
# value it got, which differs if the synthesizer rounds it. Main thread only.
_toggled: dict[tuple, tuple] = {}


def _toggle_key(setting: Setting, place: Any) -> tuple:
	# The voices of another synthesizer mean nothing to this one.
	return setting.id, place[0] if isinstance(setting, SynthSetting) else ""


def _other_value(setting: Setting, place: Any, current: Any, wanted: Any) -> Any:
	"""What Toggle switches to: ``wanted``, or back to what it has replaced."""
	if setting.has_two_values:
		return next(raw for raw in setting.values.values() if raw != current)
	before, asked, got = _toggled.get(_toggle_key(setting, place), (setting.usual, None, None))
	if current == wanted or (asked == wanted and current == got):
		return current if before is None else before
	return wanted


def _needs_value(setting: Setting, operation: str) -> bool:
	return operation == SET or (operation == TOGGLE and not setting.has_two_values)


def _apply(ctx, id: str, operation: str, text: str, put_back: bool) -> tuple:
	"""Carry out the operation. Returns the name of the value the setting has then, and what to
	announce. Main thread only."""
	setting = _settings.find(id)
	if setting is None:
		raise unknown_choice(id)
	wanted = setting.parse(text) if _needs_value(setting, operation) else None
	place = setting.place()
	after = before = setting.read(place)
	if operation != GET:
		raw = _other_value(setting, place, before, wanted) if operation == TOGGLE else wanted
		if put_back:
			# A block that runs meanwhile may have been told to stop, and then nothing begins any more.
			ctx.check_cancelled()
			# One wish for the whole run: such a block is another part of the run in every round of a loop.
			_temporary.change(setting, place, raw, ctx._run.whole, ctx.at_end)
		else:
			_temporary.settle(setting, place)
			setting.write(place, raw)
		after = setting.read(place)
		if operation == TOGGLE and raw == wanted != before:
			_toggled[_toggle_key(setting, place)] = (before, wanted, after)
	return setting.name(after), setting.announcement(after)


def _unavailable(label: str) -> str:
	# Translators: in the list of the settings of NVDA: a setting that the current synthesizer does not
	# have. {setting} is, for example, Variant.
	return _("{setting} (not available)").format(setting=label)


def _voice_needed(ctx, id: str, message: str) -> SetupNeeded:
	def show(parent) -> bool:
		from ...dialogs import PickDialog, show_error

		voices = _settings.find(id).suggestions()
		index = PickDialog.ask(
			parent,
			# Translators: title of the dialog for choosing another voice for an action.
			_("Choose a voice"),
			# Translators: the label of the list of the voices of the current synthesizer.
			_("&Voices"),
			voices,
		)
		if index is None:
			return False
		if not ctx._replace_param("value", voices[index]):
			# Translators: error when a change to a workflow could not be written to disk.
			show_error(parent, _("The workflow could not be saved. The change will work until NVDA restarts."))
		return True

	# Translators: added to the error that the synthesizer does not have the voice of an action.
	return SetupNeeded(message, message + " " + _("Do you want to choose another one for this workflow?"), show)


class ChangeSettingAction(KeycubesAction):
	id = "changeSetting"
	# Translators: display name of the action that reads or changes a setting of NVDA.
	displayName = _("NVDA setting")
	# Translators: the action-picker category for NVDA actions.
	category = _("NVDA")
	fields = [
		Field(
			"setting",
			# Translators: the field for the setting that the NVDA setting action reads or changes.
			_("&Setting"),
			"choice",
			choices=[(setting.id, setting.label) for setting in SETTINGS.values()],
			default="speech.symbolLevel",
			optional=False,
			suggestions=True,
		),
		Field(
			"operation",
			# Translators: the field for what the NVDA setting action does: get the value, set or toggle it.
			_("&Do"),
			"choice",
			choices=OPERATIONS,
			default=GET,
			optional=False,
		),
		# Translators: the field for the new value of a setting of NVDA, for example on, all or a voice.
		Field("value", _("&Value"), suggestions=True),
		# Translators: a check box: a setting returns to its earlier value at the end of the workflow.
		Field("putBack", _("&Put it back when the workflow ends"), "bool", default=False),
		# Translators: a check box: whether NVDA says the new value of the setting.
		Field("announce", _("&Announce the change"), "bool", default=False),
	]
	producesOutput = True

	def summarize(self, params):
		operation = params.get("operation", GET)
		parts = [_settings.label(str(params.get("setting", ""))), dict(OPERATIONS).get(operation, "")]
		if "value" not in self.form_state(params).disabled:
			parts.append(str(params.get("value", "")))
		return ": ".join(text for text in (self.displayName, *parts) if text)

	def form_state(self, values):
		operation = values.get("operation", GET)
		if operation == GET:
			return FormState(disabled={"value", "putBack", "announce"})
		# Before the editor or a run has asked the synthesizer, it is not known whether a setting of it
		# is an on-off setting. The value is then ignored.
		setting = _settings.peek(values.get("setting"))
		if operation == TOGGLE and setting is not None and setting.has_two_values:
			return FormState(disabled={"value"})
		return FormState()

	def suggestions(self, name, values):
		chosen = values.get("setting", "")
		if name == "value":
			try:
				setting = _settings.find(chosen)
				return setting.suggestions() if setting is not None else []
			except RuntimeError:
				# The synthesizer does not have it, or cannot tell. A run says so.
				log.debugWarning("Keycubes: no values to suggest for %s" % chosen, exc_info=True)
				return []
		available = _settings.available()
		pairs = [
			(setting.id, _unavailable(setting.label) if _synthesizer.lacks(setting) else setting.label)
			for setting in available
		]
		if _synthesizer.is_id(chosen) and chosen not in dict(pairs):
			pairs.insert(0, (chosen, _unavailable(_settings.label(chosen))))
		return pairs

	def run(self, ctx, params, input):
		operation = params.get("operation", GET)
		if operation not in dict(OPERATIONS):
			raise unknown_choice(operation)
		setting, template = str(params.get("setting", "")), params.get("value", "")
		value = "" if operation == GET else ctx.interpolate(template).strip()
		try:
			name, announcement = ctx.call_on_main(
				_apply, ctx, setting, operation, value, bool(params.get("putBack"))
			)
		except _synthesizer.VoiceMissing as e:
			if value != template.strip():
				raise  # it comes from a variable, so there is no voice in the action to replace
			raise _voice_needed(ctx, setting, str(e)) from None
		if operation != GET and params.get("announce"):
			ctx.speak(announcement)
		return name


register(ChangeSettingAction)
