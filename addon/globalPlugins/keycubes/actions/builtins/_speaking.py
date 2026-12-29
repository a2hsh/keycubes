# -*- coding: UTF-8 -*-
# Keycubes - says something and knows when NVDA is silent again (not an action).
#
# NVDA tells when it has come to a certain place in its speech: a CallbackCommand there is called on the main thread.
# It is never called if NVDA has not taken the speech, the user has silenced it, or the synthesizer does not say where
# it is. Whoever waits for it needs an answer in all these cases, see _Speaking.

from __future__ import annotations

import threading
import time
from typing import Any, Callable, Optional

from logHandler import log

#: A synthesizer that says nothing about where it is must not hold up a workflow.
_LONGEST_S = 3.0


# When speak_to_end stops believing in a synthesizer that says nothing about where it is. A slow voice needs a fifth of a
# second for a character, and longer for a digit. The margin is for pauses, and for a device that is slow to begin.
_PER_CHARACTER_S = 0.5
_MARGIN_S = 60.0
# The same for what NVDA was speaking before the message, which can be a text of any length.
_EARLIER_SPEECH_S = 1800.0
# After a change of the synthesizer, the new one either gets the rest of the speech at once, or never.
_NEW_SYNTHESIZER_S = 5.0
# How often that is checked.
_CHECK_S = 1.0

# A voice that is quieter, in percent, is easily missed.
_LEAST_VOLUME = 10


def is_heard() -> bool:
	"""Whether the user hears what NVDA says at the moment: not with another speech mode than "talk", with the
	synthesizer "No speech", or with a volume of almost nothing. Main thread."""
	import speech
	import synthDriverHandler

	synth = synthDriverHandler.getSynth()
	if speech.getState().speechMode != speech.SpeechMode.talk or synth is None or synth.name == "silence":
		return False
	return not synth.isSupported("volume") or synth.volume >= _LEAST_VOLUME


def is_read_in_braille() -> bool:
	"""Whether the messages of NVDA appear on a braille display. Somebody who hears nothing has only that. The Braille
	Viewer is no display: it is a window, for people who see. Main thread."""
	import braille
	import config
	from config.configFlags import BrailleMode, ShowMessages

	handler = braille.handler
	if not (handler and handler.enabled and handler.display and handler.display.numCells):
		return False
	# The other mode shows what is spoken, and no messages.
	settings = config.conf["braille"]
	return settings["showMessages"] != ShowMessages.DISABLED and settings["mode"] == BrailleMode.FOLLOW_CURSORS.value


def say_and_wait(ctx, text: str = "", longest: float = _LONGEST_S) -> None:
	"""Speak and braille ``text`` after what NVDA is saying, and wait until it has been said or the user
	has silenced it. What is still being said after ``longest`` seconds is cut off. Without ``text``, this
	only waits for what NVDA is saying already."""
	silent = threading.Event()
	# NVDA keeps only a weak reference to a handler, so it must be the same object until the end.
	on_silence = silent.set

	def start() -> None:
		import braille
		import speech
		from speech.commands import CallbackCommand

		speech.speechCanceled.register(on_silence)
		if text:
			braille.handler.message(text)
		if speech.getState().speechMode != speech.SpeechMode.talk:
			silent.set()  # NVDA drops the text, and would never say that it is over
			return
		callback = CallbackCommand(on_silence, name="keycubes:silent")
		speech.speak([text, callback] if text else [callback])

	def end() -> None:
		import speech

		speech.speechCanceled.unregister(on_silence)
		if not silent.is_set():
			speech.cancelSpeech()

	ctx.call_on_main(start)
	try:
		ctx.check_cancelled()
		ctx.wait_for(silent, longest)
	finally:
		ctx.call_on_main(end)


def speak_to_end(ctx, speak: Callable, *args) -> None:
	"""Call ``speak(*args)`` on the main thread, which gives NVDA one message, and wait until NVDA has said it to its
	end, or never will. An exception in ``speak`` is raised here.

	Unlike ``say_and_wait``, this never cuts anything off, however long it takes: the message is what the user wants."""
	speaking = _Speaking(speak, args)
	try:
		# Not call_on_main, which gives up after a while: a busy NVDA is no reason for a message to fail.
		ctx._run.queue(speaking.start, is_message=True)
		while not ctx.wait_for(speaking.over, _CHECK_S):
			if speaking.is_late():
				log.warning("Keycubes: the synthesizer did not say that a message was over")
				break
	finally:
		ctx._run.queue(speaking.end)
	if speaking.error is not None:
		raise speaking.error


class _Speaking:
	"""A message from the moment when NVDA gets it. ``over`` is set as soon as NVDA has said it or never will:

	- NVDA has come to its end.
	- NVDA has not taken it, because of the speech mode or because nothing is left of it.
	- All speech has been silenced, by the user or by NVDA, for example before a secure desktop.
	- The synthesizer never says where it is, as "No speech".

	Speech that only interrupts the message is none of these: NVDA goes on with the message after it. For a synthesizer
	that fails without a word, there is ``is_late``.

	The methods with an underscore are called by NVDA in the middle of its speech, on the main thread. They only take
	notes. NVDA keeps weak references to them, so nothing is left behind even if ``end`` is never called."""

	def __init__(self, speak: Callable, args: tuple) -> None:
		self._speak = speak
		self._args = args
		self.over = threading.Event()
		self.error: Optional[Exception] = None
		self._end: Any = None  # the command at the end of the message
		self._is_taken = False
		self._longest = _EARLIER_SPEECH_S
		# When the synthesizer must have said something (time.monotonic). None while nothing is expected: before the
		# start, and while the user has paused speech.
		self._until: Optional[float] = None

	def is_late(self) -> bool:
		"""Whether the synthesizer has had more than enough time. For any thread."""
		until = self._until
		return until is not None and time.monotonic() >= until

	def start(self) -> None:
		"""Main thread. Never raises."""
		try:
			self._start()
		except Exception as e:
			self.error = e
			self.over.set()

	def _start(self) -> None:
		from speech.commands import CallbackCommand
		from speech.extensions import filter_speechSequence, post_speechPaused, pre_speechQueued, speechCanceled
		from synthDriverHandler import pre_synthSpeak, synthChanged

		self._end = CallbackCommand(self.over.set, name="keycubes:spoken")
		self._expect(_EARLIER_SPEECH_S)
		# If nothing else is being spoken, NVDA calls this while it takes the message, and otherwise later.
		pre_synthSpeak.register(self._on_utterance)
		filter_speechSequence.register(self._with_end)
		pre_speechQueued.register(self._on_queued)
		try:
			self._speak(*self._args)
		finally:
			filter_speechSequence.unregister(self._with_end)
			pre_speechQueued.unregister(self._on_queued)
		if not self._is_taken:
			self.over.set()
			return
		# Not before: if speech is paused, NVDA silences it to make room for the message.
		speechCanceled.register(self.over.set)
		post_speechPaused.register(self._on_pause)
		synthChanged.register(self._on_new_synthesizer)

	def end(self) -> None:
		"""Main thread. Has to be called after ``start``, whatever has happened."""
		from speech.extensions import post_speechPaused, speechCanceled
		from synthDriverHandler import pre_synthSpeak, synthChanged

		pre_synthSpeak.unregister(self._on_utterance)
		speechCanceled.unregister(self.over.set)
		post_speechPaused.unregister(self._on_pause)
		synthChanged.unregister(self._on_new_synthesizer)

	def _expect(self, longest: float) -> None:
		self._longest = longest
		self._until = time.monotonic() + longest

	def _with_end(self, speechSequence: list) -> list:
		return [*speechSequence, self._end] if speechSequence else speechSequence

	def _on_queued(self, speechSequence: list) -> None:
		if any(item is self._end for item in speechSequence):
			self._is_taken = True

	def _on_utterance(self, speechSequence: list) -> None:
		"""The synthesizer gets this message, or something before it."""
		from synthDriverHandler import getSynth, synthIndexReached

		if synthIndexReached not in getSynth().supportedNotifications:
			self.over.set()
			return
		characters = sum(len(item) for item in speechSequence if isinstance(item, str))
		self._expect(_MARGIN_S + characters * _PER_CHARACTER_S)

	def _on_pause(self, switch: bool) -> None:
		if switch:
			self._until = None
		else:
			self._expect(self._longest)

	def _on_new_synthesizer(self) -> None:
		self._expect(_NEW_SYNTHESIZER_S)
