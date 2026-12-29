# -*- coding: UTF-8 -*-
# Keycubes - built-in action: record from the microphone, until the user starts the workflow again.
#
# PRIVACY: a microphone never records unnoticed. Only the user can start a recording, and a signal comes
# before it that can be heard, whatever a workflow has done to speech and volumes. It ends when the workflow is stopped, when the computer is locked or goes to sleep, and
# when the plugin ends. Escape drops it. The device is only used in _record(), and is closed there on every way out. What
# was recorded is in memory until then, so there is no file to delete if the recording is not wanted.

from __future__ import annotations

import array
import contextlib
import threading
import time
from typing import Callable, Iterator, Optional

from logHandler import log

from ... import escape_key, sounds, temp_files
from ...background import Task
from ...translation import _
from ..base import Field, KeycubesAction
from ..registry import register
from . import _microphone
from ._microphone import BYTES_PER_SECOND, Microphone, save, where_to_allow
from ._numbers import whole_number
from ._speaking import is_heard, is_read_in_braille, say_and_wait

_DEFAULT_LONGEST_S = 300
# A longer recording does not fit in a request to an AI service together with a question. See _attachments.py.
_MAX_LONGEST_S = 340
_SHORTEST_S = 0.5
# So long before the end, the user is warned, unless the whole recording is not much longer.
_WARNING_S = 10
_SHORTEST_WITH_WARNING_S = 30

# How long the signal waits for what NVDA is saying, such as the message of an earlier action.
_EARLIER_SPEECH_S = 5.0
_TONE_S = 3.0
# How often the recording looks whether it should end.
_POLL_S = 0.05
# A microphone that gives nothing for so long is gone, for example unplugged.
_LOST_S = 3.0
# The difference between the lowest and the highest sample. A microphone that is muted, or that Windows
# does not give access to, has none or nearly none. Even a very quiet room has more.
_LEAST_SIGNAL = 16
# The editor asks for the microphones again after so many seconds, because one may have been connected.
_NAMES_STAY_S = 5.0
# How long NVDA waits for the microphone to be released before the computer sleeps or the plugin ends.
_RELEASE_S = 1.0

_POWER_BROADCAST, _GOES_TO_SLEEP = 0x0218, 0x4

class _Names:
	"""The names of the microphones, for the editor, which must not wait for them. Main thread."""

	def __init__(self) -> None:
		self._names: list[str] = []
		self._until = 0.0
		self._waiting: list[Callable[[], None]] = []
		self._task: Optional[Task] = None

	def get(self, ready: Optional[Callable[[], None]] = None) -> list[str]:
		"""What is known so far. If that is old, it is asked for in the background, and ``ready()`` is called
		afterwards."""
		if time.monotonic() >= self._until:
			if ready is not None:
				self._waiting.append(ready)
			if self._task is None:
				self._task = Task(lambda _task: _microphone.names(), self._arrived)
		return self._names

	def _arrived(self, names: Optional[list[str]], error: Optional[Exception]) -> None:
		if error is not None:  # any name can be typed
			log.debugWarning("Keycubes: could not list the microphones: %r" % error)
		self._names = names or []
		self._until = time.monotonic() + _NAMES_STAY_S
		self._task = None
		waiting, self._waiting = self._waiting, []
		for ready in waiting:
			ready()


_names = _Names()

# Whether NVDA has said since its start that Escape cancels a recording.
_escape_explained = False

# Two recordings at once would only confuse, also by two quick presses of the same key.
_recording = threading.Lock()


class RecordAudioAction(KeycubesAction):
	id = "recordAudio"
	# Translators: the action-picker category for system actions.
	category = _("System")
	# Translators: display name of the action that records from the microphone.
	displayName = _("Record audio")
	# Translators: other words by which the search finds the action "Record audio". Users never see them.
	searchWords = _("microphone, mic, voice, dictate, dictation, sound recorder")
	producesOutput = True
	fields = [
		# Translators: a check box of the Record audio action: tones say when the recording starts and ends.
		Field("beep", _("&Beep when the recording starts and ends"), "bool", default=True),
		# Translators: a check box of the Record audio action: NVDA says when the recording starts and ends.
		Field("speak", _("&Speak when the recording starts and ends"), "bool", default=False),
		Field(
			"microphone",
			# Translators: a field of the Record audio action: the name of a microphone. The part in parentheses says
			# what a blank field means: the one that is the default in the sound settings of Windows.
			_("&Microphone (blank = the default one of Windows)"),
			"text",
			placeholders=False,
			suggestions=True,
			more=True,
		),
		# Translators: a field of the Record audio action: when the recording ends by itself.
		Field("longest", _("&Longest duration (seconds)"), "int", default=_DEFAULT_LONGEST_S, more=True),
	]

	def summarize(self, params):
		# Translators: in the tree, for the Record audio action. {action} is its name. It says how a recording ends.
		return _("{action}, until you start the workflow again").format(action=self.displayName)

	def suggestions(self, name, values):
		return self._suggestions_from(None, name, values, None)

	def _suggestions_from(self, _store, _name, _values, ready):
		"""Like ``suggestions``, for an editor that is told when the names are there."""
		return ["", *_names.get(ready)]  # the default one is a choice too

	def takes_focus(self, params):
		return True

	def run(self, ctx, params, input):
		if ctx._automatic:
			# Translators: error when a workflow would record without the user having started it.
			raise RuntimeError(_("Only you can start a recording, not an automatic trigger."))
		signal = _Signal(ctx, bool(params.get("beep")), bool(params.get("speak")))
		longest = min(max(whole_number(params.get("longest"), _DEFAULT_LONGEST_S), 1), _MAX_LONGEST_S)
		if not _recording.acquire(blocking=False):
			# Translators: error when a workflow should record while another recording is not over.
			raise RuntimeError(_("Another recording is in progress."))
		try:
			microphone = params.get("microphone") or ""
			_microphone.find(microphone)  # before the signal, because the user would start to speak
			with ctx._finished_by_next_start() as finish, _watching(ctx) as watch:
				signal.start()
				sound = _record(ctx, finish, watch, longest, signal, microphone)
				signal.end()
				return _saved(sound)
		finally:
			_recording.release()


def _saved(sound: bytes) -> str:
	try:
		path = temp_files.new_path(".wav", temp_files.RECORDING)
		save(sound, path)
	except OSError:
		# Translators: error when a recording could not be written to the disk.
		raise RuntimeError(_("The recording could not be saved. The disk may be full.")) from None
	return path


# ---------------------------------------------------------------------------
# What the user hears
# ---------------------------------------------------------------------------
class _Signal:
	"""Tells the user, with tones, speech or both, that the microphone is about to record or has stopped. If nobody
	hears the speech, there are tones in any case. If nothing can be heard at all, a braille display is enough: it
	is how somebody who is deafblind reads NVDA."""

	def __init__(self, ctx, beep: bool, speak: bool) -> None:
		if not (beep or speak):
			raise ValueError(
				# Translators: error when both check boxes of the Record audio action are not checked. "Beep" and
				# "Speak" are the first words of their labels.
				_("Check Beep or Speak in the action, so that no recording starts unnoticed.")
			)
		self._ctx, self._beep, self._speak = ctx, beep, speak
		self._only_braille = False

	def start(self) -> None:
		"""Returns when it is over and NVDA is silent, so that the recording does not have it. Raises RuntimeError with a
		message for the user if they could not hear it."""
		if not self._ctx.call_on_main(sounds.is_muted):
			self._start_with_sound()
			# Once more, because Windows can take a moment to act on the mute key that an earlier step has pressed.
			if self._only_braille or not self._ctx.call_on_main(sounds.is_muted):
				return
		if not self._starts_in_braille():
			raise RuntimeError(
				# Translators: error when a recording did not start because the sound of the computer is muted or very quiet.
				_("The sound is off or too quiet to hear that the recording starts. Turn it up first.")
			)

	def _start_with_sound(self) -> None:
		say_and_wait(self._ctx, longest=_EARLIER_SPEECH_S)
		if self._speak:
			self._say_start()
		if not self._beep and self._ctx.call_on_main(is_heard):
			return
		# Last, because the user starts to speak when they hear it.
		playback = self._ctx.call_on_main(self._play, "start")
		if playback is not None:
			self._ctx.wait_for(playback.done, _TONE_S)
		elif not self._ctx.call_on_main(is_heard):
			if self._starts_in_braille():
				return
			raise RuntimeError(
				# Translators: error when a recording did not start because there is no sound output for its signal.
				_("The recording did not start, because neither a tone nor speech can be heard.")
			)
		elif not self._speak:
			self._say_start()

	def _say_start(self) -> None:
		global _escape_explained
		if _escape_explained:
			# Translators: spoken right before the recording starts.
			text = _("Recording")
		else:
			# Translators: spoken right before the first recording after the start of NVDA. Escape is the key.
			text = _("Recording. Escape cancels.")
			_escape_explained = True
		say_and_wait(self._ctx, text)

	def _starts_in_braille(self) -> bool:
		self._only_braille = self._ctx.call_on_main(is_read_in_braille)
		if self._only_braille:
			self._say_start()
		return self._only_braille

	def warn(self) -> None:
		# Translators: spoken shortly before a recording ends by itself. {seconds} is a number.
		self._now("attention", _("{seconds} seconds left").format(seconds=_WARNING_S))

	def end(self) -> None:
		# Translators: spoken when a recording is over and the microphone is off.
		self._now("done", _("Recording finished"))

	def cancelled(self) -> None:
		# Translators: spoken when the user has pressed Escape during a recording. It is deleted.
		self._now("cancelled", _("Recording cancelled"))

	def _now(self, tone: str, text: str) -> None:
		"""Without waiting until it is over."""

		def play() -> None:
			import ui

			beeps = self._beep or not is_heard()
			if (beeps and self._play(tone) is None) or self._speak or self._only_braille:
				ui.message(text)

		self._ctx.run_on_main(play)

	def _play(self, tone: str):
		"""The sound that is being played, or None if there is no audio device for it. Main thread."""
		try:
			return self._ctx._play(sounds.tone(tone), must_be_heard=True)
		except (OSError, RuntimeError):
			log.debugWarning("Keycubes: could not play a tone for a recording", exc_info=True)
			return None


# ---------------------------------------------------------------------------
# When a recording has to end
# ---------------------------------------------------------------------------
class _Watch:
	"""Notices what ends a recording from outside. The handlers are called on the main thread."""

	def __init__(self) -> None:
		#: The computer was locked, goes to sleep or shows a secure screen.
		self.interrupted = threading.Event()
		#: The plugin ends.
		self.closing = threading.Event()
		#: Not set while the microphone is open.
		self.released = threading.Event()
		self.released.set()

	def start(self) -> None:
		from utils.security import post_sessionLockStateChanged
		from winAPI.messageWindow import pre_handleWindowMessage
		from winAPI.secureDesktop import post_secureDesktopStateChange
		from winAPI.sessionTracking import isLockScreenModeActive

		post_sessionLockStateChanged.register(self._on_lock)
		post_secureDesktopStateChange.register(self._on_secure_screen)
		pre_handleWindowMessage.register(self._on_window_message)
		if isLockScreenModeActive():
			self.interrupted.set()

	def stop(self) -> None:
		from utils.security import post_sessionLockStateChanged
		from winAPI.messageWindow import pre_handleWindowMessage
		from winAPI.secureDesktop import post_secureDesktopStateChange

		post_sessionLockStateChanged.unregister(self._on_lock)
		post_secureDesktopStateChange.unregister(self._on_secure_screen)
		pre_handleWindowMessage.unregister(self._on_window_message)

	def close(self) -> None:
		"""At the end of the run, which can come before the end of the recording if the plugin ends."""
		self.closing.set()
		self.released.wait(_RELEASE_S)

	def _on_lock(self, isNowLocked: bool) -> None:
		if isNowLocked:
			self.interrupted.set()

	def _on_secure_screen(self, isSecureDesktop: bool) -> None:
		if isSecureDesktop:
			self.interrupted.set()

	def _on_window_message(self, msg: int, wParam: int, lParam: int) -> None:
		if msg == _POWER_BROADCAST and wParam == _GOES_TO_SLEEP:
			self.interrupted.set()
			self.released.wait(_RELEASE_S)

	def check(self, ctx) -> None:
		"""Raise if the recording must not start or go on."""
		ctx.check_cancelled()
		if self.closing.is_set():
			ctx.cancel()
		if self.interrupted.is_set():
			raise RuntimeError(
				_(
					# Translators: error when a recording is not possible any more and was deleted.
					"The recording was dropped, because the computer was locked, went to sleep or showed a "
					"secure screen."
				)
			)


@contextlib.contextmanager
def _watching(ctx) -> Iterator[_Watch]:
	watch = _Watch()
	ctx.call_on_main(watch.start)
	try:
		yield watch
	finally:
		ctx.run_on_main(watch.stop)


# ---------------------------------------------------------------------------
# The recording
# ---------------------------------------------------------------------------
def _record(
	ctx, finish: threading.Event, watch: _Watch, longest: int, signal: _Signal, microphone_name: str
) -> bytes:
	"""Record until ``finish`` is set, or for ``longest`` seconds. Returns the samples. Ends the workflow if the user
	presses Escape. Raises RuntimeError with a message for the user, also if there is nothing to hear in the samples."""
	sound = bytearray()
	loudest = 0
	size = longest * BYTES_PER_SECOND
	warns = longest >= _SHORTEST_WITH_WARNING_S

	def add(data: bytes) -> None:
		nonlocal loudest
		if data:
			samples = array.array("h", data)
			loudest = max(loudest, max(samples) - min(samples))
			sound.extend(data)

	ctx.check_cancelled()
	watch.check(ctx)
	if finish.is_set():
		raise _too_short()
	ctx.at_end(watch.close)
	watch.released.clear()
	try:
		# From here on, because a microphone can need a second to start and the user has heard the signal.
		with escape_key.pressed(ctx) as escape:
			# Its number may have changed since the signal.
			microphone = Microphone(_microphone.find(microphone_name))
			# Translators: what the Record audio action is doing, in the list of running workflows and in the Keycubes
			# menu, as in "Dictate: recording, 12 seconds". Keep it short.
			ctx.set_status(_("recording"))
			try:
				last_data = time.monotonic()
				while not (finish.is_set() or escape.is_set() or microphone.lost) and len(sound) < size:
					ctx.sleep(_POLL_S)
					watch.check(ctx)
					data = microphone.read()
					add(data)
					now = time.monotonic()
					if data:
						last_data = now
					elif now - last_data > _LOST_S:
						microphone.lost = True
					if warns and size > len(sound) >= size - _WARNING_S * BYTES_PER_SECOND:
						warns = False
						signal.warn()
			finally:
				add(microphone.close())
	finally:
		watch.released.set()
	watch.check(ctx)
	if escape.is_set():
		signal.cancelled()
		ctx.cancel()
	if len(sound) < _SHORTEST_S * BYTES_PER_SECOND:
		raise _stopped_working() if microphone.lost else _too_short()
	if loudest < _LEAST_SIGNAL:
		raise RuntimeError(
			# Translators: error when a recording is completely silent.
			_("There is no sound in the recording. The microphone may be muted.") + " " + where_to_allow()
		)
	if microphone.lost:
		# Translators: spoken when a recording ended early because the microphone was unplugged.
		ctx.speak(_("The microphone stopped working. What you said before that was recorded."))
	return bytes(sound[:size])


def _too_short() -> RuntimeError:
	# Translators: error when a recording ended right after it had started.
	return RuntimeError(_("Nothing was recorded, because the recording was too short."))


def _stopped_working() -> RuntimeError:
	# Translators: error when a microphone gives no sound, for example because it was unplugged.
	return RuntimeError(_("The microphone stopped working, and nothing was recorded."))


register(RecordAudioAction)
