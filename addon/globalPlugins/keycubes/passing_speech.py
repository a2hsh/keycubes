# -*- coding: UTF-8 -*-
# Keycubes - speech that is over as soon as nobody needs it any more, even in the middle of a sentence.
#
# speech.cancelSpeech would silence everything, also the message that the workflow has just said after it. So this
# uses what NVDA has for the focus: a command in the speech that says whether it is still wanted. NVDA then skips
# or cuts off only this speech, and goes on with what comes after it. The command is not a part of NVDA's public
# interface. If it changes, or the user has turned it off in NVDA's advanced settings, the speech goes on to its end.

from __future__ import annotations

import contextlib
from typing import Callable, Iterator

from logHandler import log


@contextlib.contextmanager
def only_until(is_over: Callable[[], bool]) -> Iterator[None]:
	"""Everything that is spoken inside of this is wanted until ``is_over()``. Main thread only."""
	try:
		from speech.extensions import filter_speechSequence

		mark = _marker(is_over)
	except Exception:
		log.error("Keycubes: speech cannot be cut off", exc_info=True)
		yield
		return
	filter_speechSequence.register(mark)  # NVDA keeps only a weak reference, so ``mark`` has to stay until the end
	try:
		yield
	finally:
		filter_speechSequence.unregister(mark)


def _marker(is_over: Callable[[], bool]) -> Callable[[list], list]:
	from speech.commands import _CancellableSpeechCommand

	class Passing(_CancellableSpeechCommand):
		def _checkIfValid(self) -> bool:
			return not is_over()

		def _getDevInfo(self) -> str:
			return "Keycubes"

	def mark(speechSequence: list) -> list:
		# Without that setting, NVDA would hand the command on to the synthesizer.
		return [Passing(), *speechSequence] if speechSequence and _is_on() else speechSequence

	return mark


def _is_on() -> bool:
	"""Whether NVDA cancels speech that is not wanted any more."""
	from speech.manager import _shouldCancelExpiredFocusEvents

	try:
		return bool(_shouldCancelExpiredFocusEvents())
	except Exception:
		log.error("Keycubes: speech cannot be cut off", exc_info=True)
		return False


def cut_off() -> None:
	"""End what is being spoken if it is not wanted any more. Main thread only; never raises."""
	try:
		import speech

		speech._manager.removeCancelledSpeechCommands()
	except Exception:
		log.error("Keycubes: speech could not be cut off", exc_info=True)
