# -*- coding: UTF-8 -*-
# Keycubes - Unicode: normalization that takes no longer than the text deserves, and direction marks. Imports nothing
# from NVDA or the package.

from __future__ import annotations

import re
from itertools import groupby
from unicodedata import combining, normalize

#: Characters that change the direction of the text after them, and so what it looks like.
DIRECTION_RE = re.compile("[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")
# Up to this length, the slow way takes about a millisecond.
_SHORT = 1000


def normalized(form: str, text: str) -> str:
	"""unicodedata.normalize(). The Python of NVDA 2026.1 puts the marks on a letter in order with a sort whose time
	grows with the square of their number, and all threads of NVDA stand still meanwhile. Marks that are in order
	already take no time, so do it here first."""
	if len(text) > _SHORT and not text.isascii():
		runs = groupby(text, key=lambda character: combining(character) > 0)
		text = "".join("".join(sorted(run, key=combining) if marks else run) for marks, run in runs)
	return normalize(form, text)
