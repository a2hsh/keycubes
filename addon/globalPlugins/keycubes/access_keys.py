# -*- coding: UTF-8 -*-
# Keycubes - unique access keys (Alt+letter) within a dialog.
#
# When two controls share an access key, Windows only moves focus between them instead of
# pressing one. The action editor mixes its own controls with fields declared by any
# action, and translators choose letters without seeing the whole dialog, so clashes
# cannot be ruled out in the source strings. They are resolved when a dialog is built.

from __future__ import annotations

import unicodedata


def _split(label: str) -> tuple:
	"""``(text without markup, index of the access key or -1)``; "&&" is a plain "&"."""
	text = ""
	key = -1
	i = 0
	while i < len(label):
		if label[i] == "&" and i + 1 < len(label):
			i += 1
			if label[i] != "&" and key < 0:
				key = len(text)
		text += label[i]
		i += 1
	return text, key


def _join(text: str, key: int) -> str:
	return "".join(("&" if i == key else "") + ("&&" if ch == "&" else ch) for i, ch in enumerate(text))


# On an Arabic keyboard, an alef with a hamza or madda needs Shift, which an access key
# cannot have.
_NEEDS_SHIFT = "أإآ"


def _is_latin(ch: str) -> bool:
	return unicodedata.name(ch, "").startswith(("LATIN", "DIGIT"))


def _candidates(text: str) -> list:
	"""Positions to try for a new access key: first letters of words, then any letter.

	In a label that is not in Latin script, the letters of names such as "JSON" come last:
	typing one takes a change of keyboard layout.
	"""
	letters = [i for i, ch in enumerate(text) if ch.isalnum() and ch not in _NEEDS_SHIFT]
	other_script = not all(_is_latin(text[i]) for i in letters)
	return sorted(
		letters,
		key=lambda i: (other_script and _is_latin(text[i]), i > 0 and text[i - 1].isalnum()),
	)


def make_unique(labels: list) -> list:
	"""Return ``labels`` with no access key used twice.

	The first label to use a key keeps it. A later one gets another letter of its own
	text, or loses its access key when none is free. Labels without one stay as they are.
	"""
	parsed = [_split(label) for label in labels]
	used: set = set()
	clashing = []
	for index, (text, key) in enumerate(parsed):
		if key < 0:
			continue
		letter = text[key].casefold()
		if letter in used:
			clashing.append(index)
		used.add(letter)
	result = list(labels)
	for index in clashing:
		text, _key = parsed[index]
		key = next((i for i in _candidates(text) if text[i].casefold() not in used), -1)
		if key >= 0:
			used.add(text[key].casefold())
		result[index] = _join(text, key)
	return result
