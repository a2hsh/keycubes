# -*- coding: UTF-8 -*-
# Keycubes - NVDA's commands by name: which there are, and running one without its keys.
#
# NVDA calls a command a script: a method "script_<name>" of a global plugin, an app module,
# a document in browse mode, an object or NVDA itself. NVDA only looks scripts up by gesture,
# so this module looks in the same places for the method itself.
#
# Everything except parse() and name_of() needs NVDA's main thread.

from __future__ import annotations

import functools
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator, Optional

from logHandler import log

from .translation import _

# Scripts of NVDA itself that ask the gesture for something only a real one has: a braille
# cell, dots, a position on the touch screen, or the key to hold back from the remote computer.
_NEEDS_GESTURE = {
	("globalCommands", name)
	for name in (
		"braille_routeTo",
		"braille_reportFormatting",
		"braille_selectRange",
		"braille_dots",
		"touch_newExplore",
		"touch_explore",
		"sendKeys",
	)
}
# The leader menu takes over the keyboard, which a running workflow has no use for.
_NOT_OFFERED = _NEEDS_GESTURE | {(__package__, "openLayer")}


@dataclass(frozen=True)
class Command:
	"""One command. ``name`` is the description NVDA showed when the command was chosen. A file from
	somebody else can have any text there, so only show the name of a command that comes from
	available(), and ask name_of() for that of a stored one."""

	module: str
	className: str
	script: str
	name: str = field(default="", compare=False)

	def __str__(self) -> str:
		"""The text that is stored in a workflow."""
		return ":".join((self.module, self.className, self.script, self.name))


def parse(text: str) -> Optional[Command]:
	"""The command stored as ``text``, or None if it is not one."""
	parts = str(text or "").split(":", 3)
	return Command(*parts) if len(parts) == 4 and all(parts[:3]) else None


def name_of(text: str) -> str:
	"""How to show a stored command: with the description that NVDA has for it. If NVDA does not have the
	command at the moment, for example because it belongs to a program that is not running, with its
	internal name."""
	from .outline import unknown_option  # outline needs this module

	command = parse(text)
	if command is None:
		return str(text or "")
	owner = getattr(sys.modules.get(command.module), command.className, None)
	script = getattr(owner, "script_" + command.script, None)
	if callable(script) and script.__doc__:
		return script.__doc__
	return command.script if command.script.isidentifier() else unknown_option(command.script)


# ---------------------------------------------------------------------------
# Which commands there are
# ---------------------------------------------------------------------------
def origin() -> tuple:
	"""Where the user was before NVDA opened a dialog, as ``(object, its ancestors)``. NVDA
	forgets it as soon as the dialog is open."""
	import gui

	return gui.mainFrame.prevFocus, gui.mainFrame.prevFocusAncestors


def available(place: tuple = (None, None)) -> dict:
	"""The commands that can be chosen: ``{category: [Command, ...]}``, both sorted by name.

	As in NVDA's Input Gestures dialog, commands of a program or of browse mode are included
	only if they apply to ``place``, the result of origin().
	"""
	import inputCore

	from .outline import search_key  # outline needs this module

	try:
		found = inputCore.manager.getAllGestureMappings(*place)
	except Exception:
		# The program the user came from may have closed.
		log.debugWarning("Keycubes: could not list the commands of the previous place", exc_info=True)
		found = inputCore.manager.getAllGestureMappings()
	groups = {}
	for category in sorted(found, key=search_key):
		if category == inputCore.SCRCAT_KBEMU:
			continue  # keys that other keys stand for; there are actions that press keys
		commands = [
			Command(info.moduleName, info.className, info.scriptName, name)
			for name, info in found[category].items()
			if (info.moduleName, info.scriptName) not in _NOT_OFFERED
		]
		if commands:
			groups[category] = sorted(commands, key=lambda command: search_key(command.name))
	return groups


# ---------------------------------------------------------------------------
# Running one
# ---------------------------------------------------------------------------
def _places(focus) -> Iterator[tuple]:
	"""Where NVDA looks for a script, in its order, as ``(object, test or None)``. A script
	counts only if it passes the test. See scriptHandler._yieldObjectsForFindScript."""
	import api
	import braille
	import globalCommands
	import globalPluginHandler
	import vision

	for plugin in globalPluginHandler.runningPlugins:
		yield plugin, None
	yield focus.appModule, None
	if braille.handler:
		yield braille.handler.display, None
	if vision.handler:
		for provider in vision.handler.getActiveProviderInstances():
			yield provider, None
	document = focus.treeInterceptor
	if document and document.isReady:
		yield (
			document,
			lambda script: not document.passThrough
			or getattr(script, "ignoreTreeInterceptorPassThrough", False),
		)
	yield focus, None
	for ancestor in reversed(api.getFocusAncestors()):
		yield ancestor, lambda script: getattr(script, "canPropagate", False)
	yield globalCommands.configProfileActivationCommands, None
	yield globalCommands.commands, None


def _find(command: Command, focus) -> Optional[Callable]:
	for owner, test in _places(focus):
		if not any(
			(c.__module__, c.__name__) == (command.module, command.className) for c in type(owner).__mro__
		):
			continue
		script = getattr(owner, "script_" + command.script, None)
		if script and (test is None or test(script)):
			return script
	return None


# A command that says nothing while it runs may do so a moment later.
_FIRST_SPEECH_S = 0.5
_QUIET_S = 0.1
_LONGEST_LISTENING_S = 3.0


class Recorder:
	"""Runs a command and collects what NVDA says because of it.
	``silent`` also keeps the speech from being spoken.

	A command normally speaks while it runs, so listening ends with it. That way it does not
	catch, or silence, what NVDA says about something else. What a workflow says meanwhile, such as
	an error in the other block of "Do something meanwhile", is none of this command either, and is
	spoken as always. If NVDA should be too busy to stop the recorder, it still has no effect after
	_LONGEST_LISTENING_S.
	"""

	def __init__(self, silent: bool = False) -> None:
		self._silent = silent
		self._said: list[str] = []
		self._started = self._last = 0.0
		self._done = False
		# See engine.main_call(), and what it returns for run().
		self._main_call: Callable[[], Optional[object]] = lambda: None
		self._own_call: Optional[object] = None

	@property
	def text(self) -> str:
		return "\n".join(self._said)

	def run(self, command: Command) -> None:
		"""Run the command and listen. Main thread only, like stop()."""
		from speech.extensions import filter_speechSequence

		from .actions import engine  # not at the top, because its actions import this module

		self._main_call, self._own_call = engine.main_call, engine.main_call()
		self._started = time.monotonic()
		filter_speechSequence.register(self._filter)
		run(command)
		self._done = bool(self._said)

	def finished(self) -> bool:
		"""Whether nothing more is expected."""
		now = time.monotonic()
		if self._said:
			return self._done or now - self._last >= _QUIET_S
		return now - self._started >= _FIRST_SPEECH_S

	def stop(self) -> None:
		from speech.extensions import filter_speechSequence

		filter_speechSequence.unregister(self._filter)

	def _filter(self, value: list) -> list:
		now = time.monotonic()
		if now - self._started > _LONGEST_LISTENING_S:
			return value
		call = self._main_call()
		if call is not None and call is not self._own_call:
			return value
		# The rest of the sequence are commands for the synthesizer, such as a change of language.
		text = " ".join(item.strip() for item in value if isinstance(item, str) and item.strip())
		if text:
			self._said.append(text)
			self._last = now
		return [] if self._silent else value


class _NeedsKey(NotImplementedError, AttributeError):
	"""The script wants to pass its key on, or to know which one it was."""


@functools.cache
def _gesture_class() -> type:
	import inputCore

	class CommandGesture(inputCore.InputGesture):
		"""Stands for the user's gesture, which every script gets, when nothing was pressed."""

		def _get_identifiers(self):
			return ("keycubes:command",)

		def _get_displayName(self):
			return "Keycubes"

		def send(self):
			raise _NeedsKey

		def __getattr__(self, name: str) -> Any:
			raise _NeedsKey(name)

	return CommandGesture


def run(command: Command) -> None:
	"""Run a command as if the user had pressed its gesture once. Raises an exception with a
	message for the user if it is not available here, or if it fails."""
	import api
	import scriptHandler
	from winAPI.sessionTracking import isLockScreenModeActive

	if isLockScreenModeActive():
		# Translators: error when a workflow should run an NVDA command on the lock screen.
		raise RuntimeError(_("NVDA commands cannot run while Windows is locked."))
	focus = api.getFocusObject()
	script = _find(command, focus)
	if script is None:
		raise LookupError(
			_(
				# Translators: error when a workflow should run an NVDA command that does not exist at the
				# moment. {name} is its description.
				'The command "{name}" is not available here. It may belong to another program, to browse '
				"mode, or to an add-on that is not running."
			).format(name=name_of(str(command)))
		)
	if focus.sleepMode and (
		focus.sleepMode == focus.SLEEP_FULL or not getattr(script, "allowInSleepMode", False)
	):
		# Translators: error when a workflow should run an NVDA command in a program NVDA does not handle.
		raise RuntimeError(_("NVDA is in sleep mode in this program."))
	errors = []

	# A function of its own for every run: NVDA counts how often the same one ran in a row, and
	# would otherwise take two runs in a workflow for a double press.
	@functools.wraps(script)
	def call(gesture):
		try:
			script(gesture)
		except Exception as e:
			errors.append(e)  # executeScript would only log it

	scriptHandler.executeScript(call, _gesture_class()())
	if not errors:
		return
	if isinstance(errors[0], _NeedsKey):
		raise RuntimeError(
			_(
				# Translators: error when a workflow ran an NVDA command that depends on the pressed key. The
				# text in quotation marks is the name of an action, and "Send to" one of its fields.
				'This command only works with its key. Use the action "Press keys" and send them to NVDA.'
			)
		) from errors[0]
	# Translators: error when an NVDA command that a workflow ran has failed.
	raise RuntimeError(_("The NVDA command failed. The NVDA log has the details.")) from errors[0]
