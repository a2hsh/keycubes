# -*- coding: UTF-8 -*-
# Keycubes - the operations of Transform text for Arabic (Buckwalter transliteration,
# remove tashkeel, normalize). Not itself an action.

from __future__ import annotations

import re
import unicodedata

# Standard Buckwalter Arabic <-> ASCII transliteration (reversible, deterministic).
_BW = {
	"ء": "'", "آ": "|", "أ": ">", "ؤ": "&", "إ": "<",
	"ئ": "}", "ا": "A", "ب": "b", "ة": "p", "ت": "t",
	"ث": "v", "ج": "j", "ح": "H", "خ": "x", "د": "d",
	"ذ": "*", "ر": "r", "ز": "z", "س": "s", "ش": "$",
	"ص": "S", "ض": "D", "ط": "T", "ظ": "Z", "ع": "E",
	"غ": "g", "ـ": "_", "ف": "f", "ق": "q", "ك": "k",
	"ل": "l", "م": "m", "ن": "n", "ه": "h", "و": "w",
	"ى": "Y", "ي": "y", "ً": "F", "ٌ": "N", "ٍ": "K",
	"َ": "a", "ُ": "u", "ِ": "i", "ّ": "~", "ْ": "o",
}
_BW_REV = {v: k for k, v in _BW.items()}
_TATWEEL = "ـ"  # Arabic tatweel (kashida) elongation


def to_buckwalter(text: str) -> str:
	return "".join(_BW.get(c, c) for c in text)


def from_buckwalter(text: str) -> str:
	return "".join(_BW_REV.get(c, c) for c in text)


def remove_tashkeel(text: str) -> str:
	"""Drop Arabic diacritics (all combining marks) and the tatweel elongation."""
	return "".join(c for c in text if not unicodedata.combining(c) and c != _TATWEEL)


def normalize(text: str) -> str:
	"""One form for the letters that are often written loosely, to compare texts."""
	text = remove_tashkeel(text)
	text = re.sub(r"[آأإٱ]", "ا", text)  # alef variants -> plain alef
	text = text.replace("ى", "ي")  # alef maksura -> ya
	text = text.replace("ة", "ه")  # ta marbuta -> ha
	return text
