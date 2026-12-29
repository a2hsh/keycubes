# -*- coding: UTF-8 -*-
# Keycubes - the settings of NVDA that workflows can read and change (not an action).
#
# The list is picked by hand. It has nothing that can make NVDA unusable or silent for good, and
# nothing that needs a restart. Each entry was checked in the source of NVDA 2026.1 and 2026.3.3;
# tests/dialogs/check_settings.py compares the list with the specification of the configuration.
#
# Everything except SETTINGS, peek(), label() and the attributes of a setting needs NVDA's main thread.

from __future__ import annotations

import os
from typing import Union

from ...translation import _
from . import _synthesizer
from ._setting_base import ON_OFF, SPEECH, Setting
from ._synthesizer import SynthSetting

# config.configFlags.TypingEcho
_TYPING_ECHO = {"off": 0, "edit controls": 1, "always": 2}
# config.configFlags.ReportSpellingErrors: 1 is speech, 2 a sound, 4 braille.
_SPELLING_ERRORS = {
	"off": 0,
	"speech": 1,
	"sound": 2,
	"speech and sound": 3,
	"braille": 4,
	"speech and braille": 5,
	"sound and braille": 6,
	"all": 7,
}


class _Stored(Setting):
	"""A setting that NVDA looks up in its configuration each time it needs it.

	A section of the configuration (config.AggregatedSection) looks in its cache first. Changing
	only the cache is enough for NVDA, and nothing of it is ever saved. A profile switch replaces
	the sections, so it ends the change.
	"""

	stored = True

	def __init__(self, id, path: tuple, *args, **kwargs) -> None:
		super().__init__(id, *args, **kwargs)
		self.path = path
		self._key = path[-1]

	def place(self):
		import config

		section = config.conf
		for name in self.path[:-1]:
			section = section[name]
		return section

	def is_current(self, section) -> bool:
		return self.place() is section

	def read(self, section):
		return section[self._key]

	def write(self, section, raw) -> None:
		section[self._key] = raw

	def lend(self, section, raw) -> None:
		section._cache[self._key] = raw

	def release(self, section) -> None:
		section._cache.pop(self._key, None)

	def give_back(self, section, lent, original) -> None:
		self.release(section)
		# NVDA itself may have stored the lent value. Its support for the Windows calculator, for
		# one, sets typed characters for a moment and then writes back what it had read.
		if section[self._key] == lent:
			section[self._key] = original


class _SpeechMode(Setting):
	"""NVDA does not store the speech mode: after a restart it is "talk"."""

	def place(self):
		return "speech"

	def read(self, place):
		import speech

		return speech.getState().speechMode.name

	def write(self, place, raw) -> None:
		import speech

		speech.setSpeechMode(speech.SpeechMode[raw])


class _DocumentMode(Setting):
	"""Browse mode (False) or focus mode (True) of the document with the focus."""

	def place(self):
		import api
		from browseMode import BrowseModeTreeInterceptor

		document = api.getFocusObject().treeInterceptor
		if not isinstance(document, BrowseModeTreeInterceptor):
			# Translators: error when a workflow should read or change the mode, but there is no document.
			raise RuntimeError(_("There is no browse mode here."))
		return document

	def is_current(self, document) -> bool:
		import treeInterceptorHandler

		return document in treeInterceptorHandler.runningTable

	def read(self, document) -> bool:
		return bool(document.passThrough)

	def write(self, document, raw) -> None:
		# As if the user had pressed NVDA+Space: NVDA stays in focus mode until told otherwise.
		self._set(document, raw, raw)

	def _set(self, document, passThrough: bool, disableAutoPassThrough: bool) -> None:
		from browseMode import reportPassThrough

		document.passThrough = passThrough
		document.disableAutoPassThrough = disableAutoPassThrough
		# NVDA reports the mode when it differs from the last one it has reported.
		reportPassThrough.last = passThrough

	def snapshot(self, document):
		return bool(document.passThrough), document.disableAutoPassThrough

	def give_back(self, document, lent, original) -> None:
		self._set(document, *original)


class _SleepMode(Setting):
	"""Sleep mode of the program with the focus. NVDA forgets it when the program ends."""

	def place(self):
		import api

		appModule = api.getFocusObject().appModule
		if appModule is None:
			# Translators: error when NVDA does not know which program has the focus.
			raise RuntimeError(_("NVDA does not know the current program."))
		return appModule

	def read(self, appModule) -> bool:
		return bool(appModule.sleepMode)

	def write(self, appModule, raw) -> None:
		from winAPI.sessionTracking import isLockScreenModeActive

		# In both places the user could not go on without help.
		if raw and (appModule.processID == os.getpid() or isLockScreenModeActive()):
			# Translators: error when a workflow should turn on sleep mode in NVDA or on the lock screen.
			raise RuntimeError(_("Sleep mode cannot be turned on in NVDA itself or on the lock screen."))
		self._set(appModule, raw)

	def give_back(self, appModule, lent, original) -> None:
		self._set(appModule, original)

	def _set(self, appModule, raw: bool) -> None:
		"""As globalCommands.script_toggleCurrentAppSleepMode does it. When NVDA wakes up, it
		has to handle the focus again, and reads it."""
		import api
		import eventHandler

		if raw == self.read(appModule):
			return
		focus = api.getFocusObject()
		is_here = focus.appModule is appModule
		if raw and is_here:
			eventHandler.executeEvent("loseFocus", focus)
		appModule.sleepMode = raw
		if not raw and is_here:
			eventHandler.executeEvent("gainFocus", focus)


# The names of NVDA's settings categories.
# Translators: a category in NVDA's settings dialog. Use the wording of NVDA.
_KEYBOARD = _("Keyboard")
# Translators: a category in NVDA's settings dialog. Use the wording of NVDA.
_MOUSE = _("Mouse")
# Translators: a category in NVDA's settings dialog. Use the wording of NVDA.
_REVIEW_CURSOR = _("Review Cursor")
# Translators: a category in NVDA's settings dialog. Use the wording of NVDA.
_OBJECT_PRESENTATION = _("Object Presentation")
# Translators: a category in NVDA's settings dialog. Use the wording of NVDA.
_BROWSE_MODE = _("Browse Mode")
# Translators: a category in NVDA's settings dialog. Use the wording of NVDA.
_DOCUMENT_FORMATTING = _("Document Formatting")

_ALL = [
	_Stored(
		"speech.symbolLevel",
		("speech", "symbolLevel"),
		SPEECH,
		# Translators: a setting of NVDA. Use the wording of NVDA.
		_("Punctuation/symbol level"),
		# Not "character": NVDA uses it by itself, and its settings dialog fails to open with it.
		{"none": 0, "some": 100, "most": 200, "all": 300},
		usual=100,
		# Translators: spoken before the new symbol level, for example "Symbol level all".
		spoken=_("Symbol level"),
	),
	# Translators: a setting of NVDA. Use the wording of NVDA.
	SynthSetting("rate", SPEECH, _("Rate"), range(101), usual=50),
	# Translators: a setting of NVDA. Use the wording of NVDA.
	SynthSetting("pitch", SPEECH, _("Pitch"), range(101), usual=50),
	# Not below 10: the user would not hear NVDA any more, not even its settings dialog.
	# Translators: a setting of NVDA. Use the wording of NVDA.
	SynthSetting("volume", SPEECH, _("Volume"), range(10, 101), usual=100),
	_SpeechMode(
		"speechMode",
		SPEECH,
		# Translators: a setting of NVDA. Use the wording of NVDA.
		_("Speech mode"),
		{"talk": "talk", "on-demand": "onDemand", "beeps": "beeps", "off": "off"},
		usual="talk",
	),
	_Stored(
		"speech.autoLanguageSwitching",
		("speech", "autoLanguageSwitching"),
		SPEECH,
		# Translators: a setting of NVDA. Use the wording of NVDA.
		_("Automatic language switching"),
		ON_OFF,
	),
	_Stored(
		"keyboard.speakTypedCharacters",
		("keyboard", "speakTypedCharacters"),
		_KEYBOARD,
		# Translators: a setting of NVDA. Use the wording of NVDA.
		_("Speak typed characters"),
		_TYPING_ECHO,
		usual=1,
	),
	_Stored(
		"keyboard.speakTypedWords",
		("keyboard", "speakTypedWords"),
		_KEYBOARD,
		# Translators: a setting of NVDA. Use the wording of NVDA.
		_("Speak typed words"),
		_TYPING_ECHO,
		usual=0,
	),
	_Stored(
		"keyboard.speakCommandKeys",
		("keyboard", "speakCommandKeys"),
		_KEYBOARD,
		# Translators: a setting of NVDA. Use the wording of NVDA.
		_("Speak command keys"),
		ON_OFF,
	),
	_Stored(
		"mouse.enableMouseTracking",
		("mouse", "enableMouseTracking"),
		_MOUSE,
		# Translators: a setting of NVDA. Use the wording of NVDA.
		_("Mouse tracking"),
		ON_OFF,
	),
	_Stored(
		"reviewCursor.followFocus",
		("reviewCursor", "followFocus"),
		_REVIEW_CURSOR,
		# Translators: a setting of NVDA. Use the wording of NVDA.
		_("Follow system focus"),
		ON_OFF,
	),
	_Stored(
		"reviewCursor.followCaret",
		("reviewCursor", "followCaret"),
		_REVIEW_CURSOR,
		# Translators: a setting of NVDA. Use the wording of NVDA.
		_("Follow System Caret"),
		ON_OFF,
	),
	_Stored(
		"reviewCursor.followMouse",
		("reviewCursor", "followMouse"),
		_REVIEW_CURSOR,
		# Translators: a setting of NVDA. Use the wording of NVDA.
		_("Follow mouse cursor"),
		ON_OFF,
	),
	_Stored(
		"reviewCursor.simpleReviewMode",
		("reviewCursor", "simpleReviewMode"),
		_REVIEW_CURSOR,
		# Translators: a setting of NVDA. Use the wording of NVDA.
		_("Simple review mode"),
		ON_OFF,
	),
	_Stored(
		"presentation.reportTooltips",
		("presentation", "reportTooltips"),
		_OBJECT_PRESENTATION,
		# Translators: a setting of NVDA. Use the wording of NVDA.
		_("Report tooltips"),
		ON_OFF,
	),
	_Stored(
		"presentation.progressBarOutput",
		("presentation", "progressBarUpdates", "progressBarOutputMode"),
		_OBJECT_PRESENTATION,
		# Translators: a setting of NVDA. Use the wording of NVDA.
		_("Progress bar output"),
		{"off": "off", "speak": "speak", "beep": "beep", "both": "both"},
		usual="beep",
	),
	_DocumentMode(
		"documentMode",
		_BROWSE_MODE,
		# Translators: a setting of NVDA: whether the current document is in browse mode or in focus mode.
		_("Browse mode or focus mode in the current document"),
		{"browse": False, "focus": True},
		# Translators: spoken before "browse" or "focus", the mode of the current document.
		spoken=_("Document mode"),
	),
	_Stored(
		"virtualBuffers.autoPassThroughOnFocusChange",
		("virtualBuffers", "autoPassThroughOnFocusChange"),
		_BROWSE_MODE,
		# Translators: a setting of NVDA. Use the wording of NVDA.
		_("Automatic focus mode for focus changes"),
		ON_OFF,
	),
	_Stored(
		"documentFormatting.reportSpellingErrors",
		("documentFormatting", "reportSpellingErrors2"),
		_DOCUMENT_FORMATTING,
		# Translators: a setting of NVDA. Use the wording of NVDA.
		_("Spelling or grammar errors"),
		_SPELLING_ERRORS,
		usual=1,
	),
	_Stored(
		"documentFormatting.reportLineNumber",
		("documentFormatting", "reportLineNumber"),
		_DOCUMENT_FORMATTING,
		# Translators: a setting of NVDA. Use the wording of NVDA.
		_("Line numbers"),
		ON_OFF,
	),
	_Stored(
		"documentFormatting.reportLineIndentation",
		("documentFormatting", "reportLineIndentation"),
		_DOCUMENT_FORMATTING,
		# Translators: a setting of NVDA. Use the wording of NVDA.
		_("Line indentation reporting"),
		# config.configFlags.ReportLineIndentation
		{"off": 0, "speech": 1, "tones": 2, "both": 3},
		usual=0,
	),
	_Stored(
		"documentFormatting.reportTables",
		("documentFormatting", "reportTables"),
		_DOCUMENT_FORMATTING,
		# Translators: a setting of NVDA: whether it reports tables. Use the wording of NVDA.
		_("Tables"),
		ON_OFF,
	),
	_Stored(
		"documentFormatting.reportHeadings",
		("documentFormatting", "reportHeadings"),
		_DOCUMENT_FORMATTING,
		# Translators: a setting of NVDA: whether it reports headings. Use the wording of NVDA.
		_("Headings"),
		ON_OFF,
	),
	_Stored(
		"documentFormatting.reportLinks",
		("documentFormatting", "reportLinks"),
		_DOCUMENT_FORMATTING,
		# Translators: a setting of NVDA: whether it reports links. Use the wording of NVDA.
		_("Links"),
		ON_OFF,
	),
	_SleepMode(
		"sleepMode",
		"",
		# Translators: a setting of NVDA: in sleep mode, NVDA does nothing in a program.
		_("Sleep mode in the current program"),
		ON_OFF,
		# Translators: spoken before "on" or "off".
		spoken=_("Sleep mode"),
	),
]

#: The settings by id, in the order for the user.
SETTINGS: dict[str, Setting] = {setting.id: setting for setting in _ALL}


def available() -> list:
	"""The settings to choose from, in the order for the user: those of the list, and the others
	of the current synthesizer next to its volume."""
	found = []
	for setting in _ALL:
		found.append(setting)
		if setting.id == "speech.volume":
			found += _synthesizer.settings()
	return found


def find(id: str) -> Union[Setting, None]:
	"""The setting with this id, or None if Keycubes does not know such a setting. Raises RuntimeError
	with a message for the user if the current synthesizer does not have it."""
	return SETTINGS.get(id) or _synthesizer.find(id)


def peek(id: str) -> Union[Setting, None]:
	"""Like find(), for any thread and without asking the synthesizer: None as well if its setting
	has not been seen yet."""
	return SETTINGS.get(id) or _synthesizer.seen.get(id)


def label(id: str) -> str:
	"""What to call a setting, whether it is available or not. Any thread."""
	setting = peek(id)
	return setting.label if setting is not None else _synthesizer.label(id)
