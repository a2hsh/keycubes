# -*- coding: UTF-8 -*-
# Keycubes - shared helper: collects the text of documents and windows (not an action).

from __future__ import annotations

from typing import Any, Iterator, Optional

from ._screen import (
	LONGEST_LOOK_S,
	NAMED_BY_CONTENT,
	NotResponding,
	Transcript,
	ask,
	has_state,
	in_slices,
	is_content,
	is_web_page,
	page_or_browse_document,
	require_loaded,
	role_name,
	uia_windows,
	window_in_front,
	window_objects,
)
from ._uia import nvda_automation
from ._util import call_in_thread

_TEXT_ROLES = frozenset(("EDITABLETEXT", "DOCUMENT", "TERMINAL", "RICHEDIT"))


def window_text(ctx) -> Iterator[str]:
	"""The lines of everything there is to read in the window in front."""
	window = window_in_front(ctx)
	windows = ctx.call_on_main(uia_windows, window)
	automation = nvda_automation() if windows else None
	if automation is not None:
		from comtypes import COMError

		try:
			yield from call_in_thread(
				ctx, lambda abandoned: automation.lines(windows, abandoned), LONGEST_LOOK_S
			)
			return
		except TimeoutError:
			raise NotResponding() from None
		except COMError:
			pass  # NVDA's objects may still work
	yield from in_slices(ctx, window_lines(window), LONGEST_LOOK_S, window)


def page_or_window_text(ctx) -> Iterator[str]:
	"""As ``window_text``, but only the page or document if that is what the user works with."""
	window = window_in_front(ctx)
	if ctx.call_on_main(lambda: page_or_browse_document() is not None):
		yield from in_slices(ctx, _page_lines(), LONGEST_LOOK_S, window)
	else:
		yield from window_text(ctx)


def _page_lines() -> Iterator[str]:
	document = page_or_browse_document()
	if document is not None:
		yield from document_lines(document)


def document_lines(document) -> Iterator[str]:
	"""The text of a document, paragraph by paragraph. Main thread."""
	import textInfos

	require_loaded(document)
	for text in document.makeTextInfo(textInfos.POSITION_ALL).getTextInChunks(textInfos.UNIT_PARAGRAPH):
		yield _clean(text)


def object_lines(obj) -> Iterator[str]:
	"""The text of a text field, or what NVDA has instead for other objects. Main thread."""
	import textInfos
	from compoundDocuments import CompoundTextInfo
	from exceptions import CallCancelled

	if ask(obj, "isProtected"):
		return
	try:
		info = obj.makeTextInfo(textInfos.POSITION_ALL)
	except CallCancelled:
		raise NotResponding() from None
	except Exception:  # it has no text, or has just disappeared
		return
	if isinstance(info, CompoundTextInfo):
		# It is put together from many objects, for example in the editor of a web mail.
		for text in info.getTextInChunks(textInfos.UNIT_PARAGRAPH):
			yield _clean(text)
	else:
		yield _clean(info.text)


def window_lines(window: int) -> Iterator[Optional[str]]:
	"""Everything there is to read in the window in front. Main thread."""
	transcript = Transcript()
	for obj in window_objects(window, lambda obj: is_content(obj) and _page_of(obj) is None):
		yield None
		if not is_content(obj) or has_state(obj, "INVISIBLE", "OFFSCREEN"):
			continue
		page = _page_of(obj)
		if page is not None:
			yield from document_lines(page)
			continue
		role = role_name(obj)
		texts = [ask(obj, "name")]
		if role not in _TEXT_ROLES and not ask(obj, "isProtected"):
			texts.append(ask(obj, "value"))
		yield from transcript.new_lines(texts, role in NAMED_BY_CONTENT)
		if role in _TEXT_ROLES:
			for text in object_lines(obj):
				yield from transcript.new_lines([text], False)


def _page_of(obj) -> Any:
	"""The web page of which ``obj`` is the root, if its text is available. Main thread."""
	if role_name(obj) != "DOCUMENT":
		return None
	document = ask(obj, "treeInterceptor")
	if document is None or not is_web_page(document) or not document.isReady:
		return None
	return document if document.rootNVDAObject == obj else None


def _clean(text: Optional[str]) -> str:
	# U+FFFC stands for a picture or another object in the text.
	return (text or "").replace("\ufffc", "").strip("\r\n")
