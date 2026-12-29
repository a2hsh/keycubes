# -*- coding: UTF-8 -*-
# Keycubes - finding the values that an exported file must not contain.
#
# A value is not always written the way the user knows it. A password with a "&" in it reads
# "%26" in a web address, "&amp;" in HTML and something else entirely in Base64. So:
#   - replace() knows the usual spellings and puts an import question in their place.
#   - occur_in() decodes the finished text again and again, and finds a value in any mixture
#     of encodings. It cannot replace what it finds, so the export is then refused.
#
# Both have to be fast: they run on NVDA's main thread, and a pack can hold megabytes.

from __future__ import annotations

import base64
import binascii
import html
import json
import re
import urllib.parse
from typing import Iterable, Iterator, Optional

from .outline import SECRET_RE

# A value of up to three characters only counts as a whole word. Otherwise leaving out an
# "m" would tear every word with that letter apart, and hide nothing.
_MAX_SHORT = 3

# How many encodings inside each other are undone, such as JSON in a web address in Base64.
_MAX_DEPTH = 5

# Between texts that are searched as one. No value contains it, and no encoding uses it.
_SEPARATOR = "\0"


# ---------------------------------------------------------------------------
# Encoding
# ---------------------------------------------------------------------------
def _in_json(value: str) -> set:
	"""``value`` inside a JSON text or program code."""
	found = {json.dumps(value)[1:-1], json.dumps(value, ensure_ascii=False)[1:-1]}
	return found | {text.replace("/", "\\/") for text in found}


def _in_url(value: str) -> set:
	"""``value`` inside a web address or the body of a web form."""
	# The last two leave alone what JavaScript's encodeURIComponent and encodeURI do.
	found = {
		urllib.parse.quote(value, safe=safe, errors="replace") for safe in ("", "/", "!'()*", ";,/?:@&=+$!*'()#")
	}
	found.add(urllib.parse.quote_plus(value, errors="replace"))
	return found | {re.sub(r"%[0-9A-F]{2}", lambda m: m.group().lower(), text) for text in found}


def _in_html(value: str) -> set:
	escaped = html.escape(value)  # writes ' as &#x27;
	return {
		escaped,
		html.escape(value, quote=False),
		*(escaped.replace("&#x27;", other) for other in ("'", "&#39;", "&apos;")),
	}


def _in_base64(value: str) -> set:
	if len(value) <= _MAX_SHORT:
		return set()
	data = value.encode("utf-8", "replace")
	found = {base64.b64encode(data).decode(), base64.urlsafe_b64encode(data).decode()}
	return found | {text.rstrip("=") for text in found}


def _spellings(value: str) -> dict:
	"""The usual ways to write ``value``: ``{spelling: whether it is Base64}``."""
	json_texts = _in_json(value)
	twice = {text for once in json_texts for text in _in_json(once)}
	plain = {value} | json_texts | twice | _in_url(value) | _in_html(value)
	return {**dict.fromkeys(_in_base64(value), True), **dict.fromkeys(plain, False)}


# ---------------------------------------------------------------------------
# Decoding
# ---------------------------------------------------------------------------
_ESCAPE_RE = re.compile(
	r"(?P<percent>(?:%[0-9A-Fa-f]{2})+)"
	r"|%u(?P<script>[0-9A-Fa-f]{4})"
	r"|'\\''"  # how bash writes ' inside single quotes
	r"|(?P<bytes>(?:\\x[0-9A-Fa-f]{2})+)"
	r"|\\u(?P<unit>[0-9A-Fa-f]{4})"
	r"|\\(?P<other>.)",
	re.DOTALL,
)
_CONTROLS = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f"}


def _decode_escape(match) -> str:
	if match["other"]:
		return _CONTROLS.get(match["other"], match["other"])
	if match["percent"]:
		return bytes.fromhex(match["percent"].replace("%", "")).decode("utf-8", "replace")
	if match["bytes"]:
		return bytes.fromhex(match["bytes"].replace("\\x", "")).decode("utf-8", "replace")
	unit = match["script"] or match["unit"]
	return chr(int(unit, 16)) if unit else "'"


def _unescape(text: str) -> str:
	"""Undo one layer of the escapes of HTML, JSON, bash and web addresses."""
	if "&" in text:
		text = html.unescape(text)
	if "%" in text or "\\" in text:
		text = _ESCAPE_RE.sub(_decode_escape, text)
		if re.search("[\ud800-\udbff][\udc00-\udfff]", text):
			# JSON writes characters beyond U+FFFF as two escapes, which belong together.
			text = text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
	return text


def _unescaped(text: str) -> set:
	"""``text`` with one layer of escapes less, in every way it can be read."""
	return {
		_unescape(text),
		html.unescape(text),
		_unescape(text.replace("+", " ")),  # which it is in web addresses alone
		re.sub(r"\^(.)", r"\1", text, flags=re.DOTALL),  # the escape character of the command prompt
	} - {text}


# What can be text in decoded Base64, long enough to hold something encoded once more.
_READABLE_RE = re.compile("[\t\r\n -~\xa0-\u07ff\u2000-\u206f\U0001f000-\U0001faff]{6,}")


def _from_base64(text: str, runs: re.Pattern) -> Iterator[str]:
	"""What the parts of ``text`` that look like Base64 could mean."""
	found = [re.sub(r"\s+", "", run).replace("-", "+").replace("_", "/") for run in runs.findall(text)]
	if not found:
		return
	# Characters in front, such as "/" in an address, can look like a part of the Base64.
	# One of these four starting points is right.
	for start in range(4):
		pieces = []
		for run in found:
			piece = run[start:]
			if len(piece) % 4 == 1:
				piece = piece[:-1]
			pieces.append(piece + "A" * (-len(piece) % 4))
		data = binascii.a2b_base64("////".join(pieces))  # decoded at once, which is much faster
		yield data.decode("utf-8", "replace")
		# PowerShell encodes commands in UTF-16.
		yield data.decode("utf-16-le", "replace")
		yield data[1:].decode("utf-16-le", "replace")


def _decoded(text: str, runs: re.Pattern) -> Iterator[tuple]:
	"""``text`` and everything it could mean when decoded, as ``(copy, from Base64)``."""
	seen = set()
	queue = [(text, False, 0)]
	while queue:
		text, guessed, depth = queue.pop()
		if text in seen:
			continue
		seen.add(text)
		yield text, guessed
		if depth == _MAX_DEPTH:
			continue
		queue += [(copy, guessed, depth + 1) for copy in _unescaped(text)]
		for copy in _from_base64(text, runs):
			yield copy, True
			readable = "\n".join(_READABLE_RE.findall(copy))
			if readable:
				queue.append((readable, True, depth + 1))


# ---------------------------------------------------------------------------
# Searching
# ---------------------------------------------------------------------------
def _is_word(char: str) -> bool:
	return char.isalnum() or char == "_"


def _alternatives(texts: Iterable[str]) -> str:
	"""A pattern for any of ``texts``. Grouped by the first character, because Python tries
	the alternatives one after another."""
	groups: dict = {}
	for text in sorted(set(texts)):
		groups.setdefault(text[0], []).append(re.escape(text[1:]))
	return "|".join("%s(?:%s)" % (re.escape(first), "|".join(rest)) for first, rest in groups.items())


class _Matcher:
	"""Finds any of many texts, the longest first. A single pattern with all of them would be
	slow to compile and to search with, so it only holds their first characters."""

	_PREFIX = 4

	def __init__(self, texts: dict) -> None:
		"""``texts`` maps each text to whether it counts only as a complete run of Base64."""
		self._texts = texts
		self._starting: dict = {}
		for text in sorted(texts, key=len, reverse=True):
			self._starting.setdefault(text[: self._PREFIX], []).append(text)
		self.pattern = _alternatives(self._starting) or r"(?!)"
		self._start = re.compile(self.pattern)

	def at(self, text: str, start: int) -> Optional[str]:
		"""The longest of the texts that stands at ``start``."""
		for length in range(self._PREFIX, 0, -1):
			for wanted in self._starting.get(text[start : start + length], ()):
				if text.startswith(wanted, start) and self._stands_alone(text, start, wanted):
					return wanted
		return None

	def _stands_alone(self, text: str, start: int, wanted: str) -> bool:
		before, after = text[start - 1 : start], text[start + len(wanted) :][:1]
		if len(wanted) <= _MAX_SHORT:
			return not _is_word(before) and not _is_word(after)
		if self._texts[wanted]:
			# A part of a longer run means something else, and a question cannot stand for it.
			return not (before.isalnum() or before == "+" or after.isalnum() or after in tuple("+/="))
		return True

	def occurs_in(self, text: str) -> bool:
		position = 0
		while match := self._start.search(text, position):
			if self.at(text, match.start()):
				return True
			position = match.start() + 1
		return False


class PrivateValues:
	"""Values that must not reach an exported file."""

	def __init__(self, replacements: dict) -> None:
		"""``replacements`` maps each value, which must not be blank, to what replaces it."""
		self._replacements: dict = {}  # spelling -> what replaces it
		spellings: dict = {}
		for value, replacement in replacements.items():
			for spelling, is_base64 in _spellings(value).items():
				# What one value looks like in some encoding can be another value.
				if spelling not in replacements or spelling == value:
					self._replacements[spelling] = replacement
					spellings[spelling] = is_base64
		self._usual = _Matcher(spellings)
		self._usual_or_secret = re.compile("%s|%s" % (self._usual.pattern, SECRET_RE.pattern))

		wanted = set(replacements)
		for value in replacements:
			wanted |= _meanings(value)
		long = {text for text in wanted if len(text) > _MAX_SHORT}
		self._any = _Matcher(dict.fromkeys(wanted, False))
		# Decoded Base64 is mostly noise, in which every short word turns up sooner or later.
		self._long = _Matcher(dict.fromkeys(long, False))
		shortest = max(6, min(map(len, long), default=_MAX_SHORT + 1) * 4 // 3)
		self._base64_runs = re.compile(
			# In mails and certificates, Base64 is broken into lines.
			r"(?:[A-Za-z0-9+/_-]{60,}+\r?\n[ \t]*)++[A-Za-z0-9+/_-]*+|[A-Za-z0-9+/_-]{%d,}+" % shortest
		)

	def replace(self, text: str) -> str:
		"""``text`` with every usual spelling of a value replaced, the longest first.

		Steps over each {secret:name}, so that leaving out the word "secret" does not tear
		them apart. A private value that includes one goes as a whole.
		"""
		pieces = []
		copied = position = literal_until = 0
		while match := self._usual_or_secret.search(text, position):
			start = match.start()
			spelling = self._usual.at(text, start)
			if spelling:
				pieces += [text[copied:start], self._replacements[spelling]]
				copied = position = start + len(spelling)
				continue
			position = start + 1
			secret = SECRET_RE.match(text, start) if start >= literal_until else None
			if secret and secret["secret"]:
				position = secret.end()
			elif secret:
				literal_until = secret.end()  # "{{...}}" is ordinary text
		return "".join([*pieces, text[copied:]])

	def occur_in(self, texts: Iterable[str]) -> bool:
		"""Whether a value is anywhere in ``texts``, in whatever encoding."""
		text = _SEPARATOR.join(texts)
		return any(
			(self._long if from_base64 else self._any).occurs_in(copy)
			for copy, from_base64 in _decoded(text, self._base64_runs)
		)


def _meanings(value: str) -> set:
	"""What becomes of ``value`` itself when the text around it is decoded."""
	found: set = set()
	# A "\\" at its end can belong to the character that follows it.
	latest = {value, value + _SEPARATOR}
	for _layer in range(_MAX_DEPTH):
		latest = {copy for text in latest for copy in _unescaped(text)} - found
		found |= latest
	# Short remains, such as the "\" of "\\\\", are found everywhere.
	texts = {text.rstrip(_SEPARATOR) for text in found}
	return {text for text in texts if len(text.strip()) > _MAX_SHORT}
