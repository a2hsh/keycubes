# -*- coding: UTF-8 -*-
# Keycubes - the secrets that a run has read.
#
# A secret that one action hands to the next is an ordinary text there: a result, a variable, a part of a longer
# text. So it is recognized by its value. The user may tell an action to do anything with a secret. But what Keycubes
# does with a text by itself, such as copying it as a way out, or repeating it in an error, in the log, in the
# history or in the window Running workflows, asks here first.
#
# The values are only here, and gone when the run ends: nothing but the state of the run refers to this object.

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Optional

from ..translation import _

if TYPE_CHECKING:
	from ..private_values import PrivateValues

# Shorter values are not looked for. They turn up in every other text, such as "abc" or "12". The shortest that
# people really use, a PIN, has four digits.
_SHORTEST = 4
# A secret of several lines, such as a private key, counts line by line as well, because an error can quote one of them.
# Shorter lines hold only brackets or a word.
_SHORTEST_LINE = 8
# In a longer text, only the usual ways to write a value are looked for. Decoding a text takes a few seconds for each
# million characters.
_LONGEST_DECODED = 1_000_000


class KnownSecrets:
	"""One for a whole run, with the workflows it runs inline, its failure workflow and what runs meanwhile. Can be
	used on any thread."""

	def __init__(self) -> None:
		self._lock = threading.Lock()
		self._whole: set[str] = set()
		self._values: set[str] = set()
		# Finds the values. Made when it is needed, because that takes a moment.
		self._finder: Optional[PrivateValues] = None

	def add(self, value: str) -> None:
		value = value.strip()
		if len(value) < _SHORTEST:
			return
		with self._lock:
			if value in self._whole:
				return
			self._whole.add(value)
			lines = map(str.strip, value.splitlines())
			self._values |= {value, *(line for line in lines if len(line) >= _SHORTEST_LINE)}
			self._finder = None

	def is_one(self, text: str) -> bool:
		"""Whether ``text`` is a secret and nothing else."""
		with self._lock:
			return text.strip() in self._whole

	def are_in(self, text: str) -> bool:
		"""Whether ``text`` contains one, in whatever encoding, such as in a web address or in Base64."""
		finder = self._current_finder()
		return finder is not None and _finds(finder, text)

	def hide(self, text: str) -> str:
		"""``text`` without the secrets, for a message or the log."""
		finder = self._current_finder()
		if finder is None:
			return text
		text = finder.replace(text)
		if _finds(finder, text):
			# Translators: stands in place of an error message in which a secret cannot be left out.
			return _("The message is left out, because it contains a secret.")
		return text

	def _current_finder(self) -> Optional[PrivateValues]:
		with self._lock:
			if self._finder is None and self._values:
				from ..private_values import PrivateValues  # which needs the package of the actions

				self._finder = PrivateValues(dict.fromkeys(self._values, "***"))
			return self._finder


def _finds(finder: PrivateValues, text: str) -> bool:
	if len(text) > _LONGEST_DECODED:
		return finder.replace(text) != text
	return finder.occur_in([text])
