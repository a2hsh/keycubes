# -*- coding: UTF-8 -*-
# Keycubes - replaces everything in a text that is in a list such as "pdf, docx = Documents", for "Transform text".
# Not itself an action; imports nothing from NVDA.
#
# The text and the values in the list are divided into the same tokens: a word, a number, a space, or a single
# character of any other kind. So only whole words can fit. An automaton (Aho-Corasick) then goes through the
# tokens once, whatever is in the list and in the text, so the time grows only with the length of both.

from __future__ import annotations

import re
import unicodedata
from array import array
from collections import deque
from functools import lru_cache
from typing import Callable, Hashable, Iterable, Iterator, NamedTuple, Optional

from ...normalization import normalized
from ...translation import _
from ._numbers import MAX_DIGITS, parse_number

# With spaces around it, the sign comes before any other "=", so that a value or a result can have one too.
_SPACED_SIGN_RE = re.compile(r"(?:^|\s)=(?:\s|$)")
_COMMA_RE = re.compile("[,\u060c]")
# How many tokens to go through before looking whether the user has stopped the workflow.
_TOKENS_AT_ONCE = 1 << 14


# ---------------------------------------------------------------------------
# The list
# ---------------------------------------------------------------------------
class _Entry(NamedTuple):
	values: list[str]
	result: str  # may still have placeholders
	expand: Callable[[str], str]


def _entries(text: str, expand: Callable[[str], str]) -> Iterator[_Entry]:
	for number, line in enumerate(text.splitlines(), 1):
		if not line.strip():
			continue
		sign = _SPACED_SIGN_RE.search(line) or re.search("=", line)
		if sign:
			names = line[: sign.start()]
			# What a placeholder stands for is inserted after the line has been divided, and so is always one value.
			parts = [part for part in _COMMA_RE.split(names) if part.strip()]
			if len(parts) != 1:
				parts.append(names)  # is a value too, so one that has a comma can be written as it is
			yield _Entry([expand(part) for part in parts], line[sign.end() :].strip(), expand)
			continue
		inserted = expand(line)
		if inserted == line:
			# Translators: error when a line of the list by which Transform text replaces is incomplete. {number} is
			# the position of the line.
			raise ValueError(_('Line {number} of the list has no "=".').format(number=number))
		# A placeholder can also stand for a whole list, for example from a file.
		yield from _entries(inserted, str)


# ---------------------------------------------------------------------------
# Tokens
# ---------------------------------------------------------------------------
# Writing without spaces between the words: Thai, Lao, Tibetan, Burmese, Khmer, Japanese and Chinese. Nothing says
# where a word ends there, so each letter is a token, and a value fits wherever it stands.
_WITHOUT_SPACES = (
	(0x0E00, 0x0FFF), (0x1000, 0x109F), (0x1780, 0x17FF), (0x3005, 0x3007), (0x3040, 0x30FF), (0x31F0, 0x31FF),
	(0x3400, 0x9FFF), (0xA9E0, 0xA9FF), (0xAA60, 0xAA7F), (0xF900, 0xFAFF), (0xFF66, 0xFF9F), (0x1B000, 0x1B16F),
	(0x20000, 0x3FFFF),
)  # fmt: skip
# Vowel marks of Arabic and the lengthening character. Hardly anybody types them in a list.
_TASHKEEL_RE = re.compile("[\u0610-\u061a\u0640\u064b-\u0652\u0656-\u065f\u0670\u06d6-\u06dc\u06df-\u06e8\u06ea-\u06ed]+")


def _in_ranges(points: Iterable[int]) -> str:
	"""What stands for these code points, which are in order, within the brackets of a regular expression."""
	ranges: list[list[int]] = []
	for point in points:
		if ranges and ranges[-1][1] == point - 1:
			ranges[-1][1] = point
		else:
			ranges.append([point, point])
	return "".join("\\U%08x-\\U%08x" % (first, last) for first, last in ranges)


@lru_cache(maxsize=1)
def _token_re() -> re.Pattern:
	"""Made when it is needed for the first time, because it takes some milliseconds.

	A sign belongs to a number, unless it stands right after a word, as in "A-2". So does what joins digits: "2.5",
	"10:30" and "2026-12-28" are one token, and "1,500" too. "61,63" are two numbers, as in the list.

	All threads of NVDA stand still while a token is found, so it has a longest length. No word comes near it."""
	categories = ((point, unicodedata.category(chr(point))) for point in (*range(0xAD, 0x1F000), *range(0xE0001, 0xE01F0)))
	# Python does not count vowel marks as part of a word, nor invisible characters such as direction marks.
	marks = _in_ranges(point for point, category in categories if category[0] == "M" or category == "Cf")
	letters = _in_ranges(
		point for first, last in _WITHOUT_SPACES for point in range(first, last + 1) if unicodedata.category(chr(point))[0] == "L"
	)
	word = r"(?:[^\W%s]{1,1000}+|[%s]{1,100}+){1,%%d}+" % (letters, marks)
	joint = r"(?:(?<=\d)[-.:/\u2212\u066b](?=\d)|(?<=\d)[,\u066c](?=\d{3}(?!\d)))"
	return re.compile(
		r"(?:(?<![\w.])[-+\u2212]?\.?(?=\d))?%s(?:%s%s){0,100}+|[%s][%s]{0,100}+|\s{1,100000}+|." % (word % 1000, joint, word % 10, letters, marks), re.DOTALL
	)


def _key(token: str) -> Hashable:
	"""What is the same for two tokens that mean the same: 0 and 0.0, PDF and pdf, or a word with and without tashkeel.
	"" for invisible characters that stand alone."""
	if token.isspace():
		return " "
	if token.isascii():
		visible = token
	else:
		visible = "".join(
			character
			for character in _TASHKEEL_RE.sub("", normalized("NFC", token))
			if unicodedata.category(character) != "Cf" and not "\ufe00" <= character <= "\ufe0f"
		)
	if len(visible) <= 2 * MAX_DIGITS and any(map(str.isdigit, visible)):
		number = parse_number(visible.replace("\u2212", "-"))
		if number is not None:
			return number
	return visible.casefold()


def _keys(value: str) -> list:
	"""The keys of the tokens of a value in the list. Two spaces are the same as one."""
	keys: list = []
	for token in _token_re().finditer(value.strip()):
		key = _key(token[0])
		if key != "" and not (key == " " and keys and keys[-1] == " "):
			keys.append(key)
	return keys


# ---------------------------------------------------------------------------
# Finding and replacing
# ---------------------------------------------------------------------------
class _Match(NamedTuple):
	length: int  # in tokens
	entry: _Entry


class _Automaton:
	"""Finds the longest value that begins at each token. For this, it goes from the end of the text to its start, and
	knows the values backwards."""

	def __init__(self, values: dict[tuple[int, ...], _Entry], check_cancelled: Callable[[], None]) -> None:
		self._next: list[dict[int, int]] = [{}]
		self._matches: list[Optional[_Match]] = [None]
		for number, (tokens, entry) in enumerate(values.items()):
			if not number % _TOKENS_AT_ONCE:
				check_cancelled()
			state = 0
			for token in reversed(tokens):
				following = self._next[state].get(token)
				if following is None:
					following = self._next[state][token] = len(self._next)
					self._next.append({})
					self._matches.append(None)
				state = following
			self._matches[state] = _Match(len(tokens), entry)
		self._fallback = [0] * len(self._next)
		waiting = deque(self._next[0].values())
		while waiting:
			state = waiting.popleft()
			fallback = self._fallback[state]
			self._matches[state] = self._matches[state] or self._matches[fallback]
			for token, following in self._next[state].items():
				self._fallback[following] = self._step(fallback, token)
				waiting.append(following)

	def _step(self, state: int, token: int) -> int:
		while state and token not in self._next[state]:
			state = self._fallback[state]
		return self._next[state].get(token, 0)

	def matches(self, tokens: array, check_cancelled: Callable[[], None]) -> Iterator[tuple[int, _Match]]:
		"""``(position, match)`` for each token at which a value begins, without those inside of a match before."""
		states = array("i", bytes(len(tokens) * tokens.itemsize))
		state = 0
		start = self._next[0]
		for position in range(len(tokens) - 1, -1, -1):
			if not position % _TOKENS_AT_ONCE:
				check_cancelled()
			token = tokens[position]
			states[position] = state = self._step(state, token) if state else start.get(token, 0)
		following = 0
		for position, state in enumerate(states):
			if state and position >= following and (match := self._matches[state]):
				following = position + match.length
				yield position, match


def replace_by_list(
	text: str, entries: str, expand: Callable[[str], str], check_cancelled: Callable[[], None] = lambda: None
) -> Optional[str]:
	"""``text`` with everything in it that is in the list ``entries`` replaced, or None if there is nothing.

	Of several values that fit at one place, the longest counts, and of two entries for the same value the first.
	What has been inserted is not replaced again. Spaces around a text that is only one value go with it.
	``expand`` replaces the placeholders in a part of the list. Raises ValueError with a message for the user if a
	line is not an entry, also if nothing needs it."""
	numbers: dict[Hashable, int] = {}  # of all tokens in the list, from 1 on
	values: dict[tuple[int, ...], _Entry] = {}
	for entry in _entries(entries, expand):
		for value in entry.values:
			values.setdefault(tuple(numbers.setdefault(key, len(numbers) + 1) for key in _keys(value)), entry)
	for_nothing = values.pop((), None)
	if not text.strip():
		return for_nothing.expand(for_nothing.result) if for_nothing else None

	@lru_cache(maxsize=1 << 14)
	def number_of(token: str) -> int:
		"""0 for a token that is not in the list, and -1 for one that is invisible."""
		key = _key(token)
		return -1 if key == "" else numbers.get(key, 0)

	space = numbers.get(" ", 0)
	tokens, starts = array("i"), array("q")
	for count, token in enumerate(_token_re().finditer(text)):
		if not count % _TOKENS_AT_ONCE:
			check_cancelled()
		number = number_of(token[0])
		# Several tokens that are not in the list count as one, and so do several spaces.
		if number > 0 and number != space or number >= 0 and (not tokens or tokens[-1] != number):
			tokens.append(number)
			starts.append(token.start())
	starts.append(len(text))

	results: dict[int, str] = {}
	parts = []
	end = 0
	for position, (length, entry) in _Automaton(values, check_cancelled).matches(tokens, check_cancelled):
		if id(entry) not in results:
			results[id(entry)] = entry.expand(entry.result)
		parts += (text[end : starts[position]], results[id(entry)])
		end = starts[position + length]
	if not parts:
		return None
	parts.append(text[end:])
	if len(parts) == 3 and not (parts[0] + parts[2]).strip():
		return parts[1]
	return "".join(parts)
