# -*- coding: UTF-8 -*-
# Keycubes - built-in action: get text from the screen, also by text recognition (OCR).

from __future__ import annotations

import threading
from typing import Iterator

from ..base import Field, FormState, KeycubesAction
from ..registry import register
from ...translation import _
from ._util import unknown_choice
from ._capture import PICTURES, area_of, capture, image_info
from ._reading import document_lines, object_lines, window_text
from ._screen import (
	OBJECTS,
	WHOLE_SCREEN,
	WINDOW,
	ask,
	browse_document,
	chosen_object,
	in_slices,
	window_in_front,
)

SOURCES = [
	*OBJECTS,
	# Translators: a text on the screen to get.
	("line", _("Current line")),
	# Translators: a text on the screen to get.
	("paragraph", _("Current paragraph")),
	# Translators: a text on the screen to get.
	("document", _("Whole document or text field")),
	WINDOW,
	WHOLE_SCREEN,
	# Translators: a text on the screen to get.
	("statusBar", _("Status bar")),
]
READ = "read"
OCR = "ocr"

# The limit for reading a long document. The user can stop it earlier.
_LONGEST_READ_S = 120.0
_OCR_TIMEOUT_S = 30.0


class ScreenTextAction(KeycubesAction):
	id = "screenText"
	# Translators: the action-picker category for actions that read or use what is on the screen.
	category = _("Screen")
	# Translators: display name of the action that reads text from the screen.
	displayName = _("Get text from the screen")
	producesOutput = True
	fields = [
		# Translators: which text on the screen to get.
		Field("source", _("&From"), "choice", choices=SOURCES, default="item", optional=False),
		Field(
			"how",
			# Translators: how to get a text from the screen.
			_("&How"),
			"choice",
			choices=[
				# Translators: how to get a text from the screen: as NVDA reads it.
				(READ, _("Read it")),
				# Translators: how to get a text from the screen: with the text recognition of Windows.
				(OCR, _("Recognize the text in the picture (OCR)")),
			],
			default=READ,
		),
	]

	def summarize(self, params):
		source = params.get("source", "item")
		label = dict(SOURCES).get(source, source)
		if _recognizes(params):
			# Translators: in the tree, after "Get text from the screen:". {source} is a choice such as "Window".
			label = _("{source}, OCR").format(source=label)
		return "%s: %s" % (self.displayName, label)

	def form_state(self, values):
		source = values.get("source")
		# There is only one way to get the text of the others.
		return FormState(disabled=set() if source in PICTURES and source != WHOLE_SCREEN[0] else {"how"})

	def run(self, ctx, params, input):
		source = params.get("source", "item")
		recognizes = _recognizes(params)
		if source == "window" and not recognizes:
			return "\n".join(window_text(ctx))
		window_in_front(ctx)  # an earlier action may just have opened it
		if source == "statusBar":
			return ctx.call_on_main(_status_bar)
		if recognizes:
			return _recognize(ctx, source)
		if source in dict(OBJECTS):
			steps = _object_lines(source)
		elif source in _READERS:
			steps = _READERS[source]()
		else:
			raise unknown_choice(source)
		return "\n".join(in_slices(ctx, steps, _LONGEST_READ_S)).strip("\n")


def _recognizes(params) -> bool:
	"""Whether the text comes from a picture. Of the whole screen there is nothing else."""
	source = params.get("source", "item")
	return source == WHOLE_SCREEN[0] or (source in PICTURES and params.get("how") == OCR)


# ---------------------------------------------------------------------------
# On the main thread
# ---------------------------------------------------------------------------
def _object_lines(choice: str) -> Iterator[str]:
	"""The name and value of an object, or else its text."""
	obj = chosen_object(choice)
	if obj is None:
		return
	name = ask(obj, "name")
	value = None if ask(obj, "isProtected") else ask(obj, "value")
	texts = [text.strip() for text in (name, value) if isinstance(text, str) and text.strip()]
	if texts:
		yield " ".join(dict.fromkeys(texts))
	else:  # a paragraph, for example
		yield from object_lines(obj)


def _document_lines() -> Iterator[str]:
	import api

	document = browse_document()
	if document is not None:
		yield from document_lines(document)
	else:
		yield from object_lines(api.getFocusObject())


def _line() -> Iterator[str]:
	import textInfos

	yield _text_at_cursor(textInfos.UNIT_LINE)


def _paragraph() -> Iterator[str]:
	import textInfos

	try:
		yield _text_at_cursor(textInfos.UNIT_PARAGRAPH)
	except (NotImplementedError, ValueError):  # this control only knows lines
		yield _text_at_cursor(textInfos.UNIT_LINE)


_READERS = {"line": _line, "paragraph": _paragraph, "document": _document_lines}


def _text_at_cursor(unit: str) -> str:
	"""As NVDA's command to report the current line."""
	import api
	import textInfos

	place = browse_document() or api.getFocusObject()
	if ask(place, "isProtected"):
		return ""
	try:
		info = place.makeTextInfo(textInfos.POSITION_CARET)
	except (NotImplementedError, RuntimeError):
		info = place.makeTextInfo(textInfos.POSITION_FIRST)
	info.expand(unit)
	return (info.text or "").replace("\ufffc", "").strip("\r\n")


def _status_bar() -> str:
	import api

	bar = api.getStatusBar()
	return (api.getStatusBarText(bar) or "").strip() if bar else ""


# ---------------------------------------------------------------------------
# Text recognition
# ---------------------------------------------------------------------------
# Recognitions under way. Windows calls back into them, also when nobody waits any more.
_recognizing: set = set()


def _recognize(ctx, source: str) -> str:
	done = threading.Event()
	box: dict = {}

	def _start() -> None:
		import winVersion

		if not winVersion.isUwpOcrAvailable():
			raise _not_available()
		from contentRecog import uwpOcr

		area = area_of(source)
		try:
			recognizer = uwpOcr.UwpOcr()
		except LookupError:  # Windows has no language for it
			raise _not_available() from None
		info = image_info(area, recognizer)
		pixels = capture(info)

		def _finish(result) -> None:  # on a thread of Windows
			box["result"] = result
			_recognizing.discard(recognizer)
			done.set()

		_recognizing.add(recognizer)
		recognizer.recognize(pixels, info, _finish)

	ctx.call_on_main(_start)
	finished = ctx.wait_for(done, _OCR_TIMEOUT_S)
	if not finished or isinstance(box["result"], Exception):
		# Translators: error when the text in a picture of the screen could not be recognized.
		raise RuntimeError(_("Text recognition failed."))
	return box["result"].text.strip()


def _not_available() -> RuntimeError:
	# Translators: error when Windows cannot recognize text in pictures.
	return RuntimeError(_("Windows OCR is not available on this computer."))


register(ScreenTextAction)
