# -*- coding: UTF-8 -*-
# Keycubes - reads numbers in any notation and writes them, for several actions (not an action).

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext

from ...translation import join_list, ngettext

# Digits of any script, with optional thousands grouping ("1,500" or Arabic "١٬٥٠٠").
_NUMBER_RE = re.compile(r"[-+]?(?:\d{1,3}(?:[,\u066c]\d{3})+(?!\d)|\d+)(?:[.\u066b]\d+)?")
#: Numbers with more digits are not used.
MAX_DIGITS = 1000
_SEPARATORS = str.maketrans({",": None, "\u066c": None, "\u066b": "."})


def _to_decimal(text: str) -> Decimal | None:
	try:
		value = Decimal(text.translate(_SEPARATORS))
	except InvalidOperation:
		return None
	# "1e99999999" is a valid number, but writing it out would take minutes and gigabytes.
	if not value.is_finite() or abs(value.adjusted()) > MAX_DIGITS or len(value.as_tuple().digits) > MAX_DIGITS:
		return None
	return value


def parse_number(text) -> Decimal | None:
	"""``text`` as a number, or None if it is anything else."""
	text = str(text).strip()
	return _to_decimal(text) if _NUMBER_RE.fullmatch(text) else _parse_plain(text)


def _parse_plain(text: str) -> Decimal | None:
	"""Forms such as "1e6" and ".5", which carry no grouping."""
	return _to_decimal(text) if text and "," not in text else None


def first_number(text) -> Decimal | None:
	"""The first number found in ``text`` ("85%" gives 85), or None."""
	match = _NUMBER_RE.search(text or "")
	return _to_decimal(match.group(0)) if match else None


def add(a: Decimal | int, b: Decimal | int) -> Decimal:
	"""The exact sum. With the usual 28 digits, a long number would lose some."""
	with localcontext(prec=3 * MAX_DIGITS):
		return Decimal(a) + b


def round_half_up(value: Decimal, decimals: int) -> Decimal:
	"""``value`` with 0 to 20 decimal places. A half is rounded up, as people do it."""
	decimals = max(0, min(decimals, 20))
	# The default 28 digits make quantize fail on longer numbers.
	with localcontext(prec=max(28, len(value.as_tuple().digits) + abs(value.adjusted()) + decimals + 2)):
		return value.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)


def number_text(value: Decimal, group: str = "") -> str:
	"""A number without an exponent or zeros at the end, with ``group`` between thousands. Decimal rather than
	float, so long numbers (account numbers, ids) keep every digit."""
	text = format(value or Decimal(0), group + "f")  # not "-0", which rounding -0.3 gives
	return text.rstrip("0").rstrip(".") if "." in text else text


def whole_number(value, default: int) -> int:
	"""The value of an "int" field, which may come from an imported or edited file."""
	try:
		return int(value)
	except (TypeError, ValueError):
		return default


def duration_in_words(seconds: int, with_days: bool = False) -> str:
	"""A duration such as "2 hours, 5 minutes", without the parts that are zero."""
	days, rest = divmod(seconds, 86400) if with_days else (0, seconds)
	hours, rest = divmod(rest, 3600)
	minutes, seconds = divmod(rest, 60)
	parts = []
	if days:
		# Translators: a part of a duration, as in "3 days, 2 hours".
		parts.append(ngettext("{n} day", "{n} days", days).format(n=days))
	if hours:
		# Translators: a part of a duration, as in "2 hours, 5 minutes".
		parts.append(ngettext("{n} hour", "{n} hours", hours).format(n=hours))
	if minutes:
		# Translators: a part of a duration, as in "2 hours, 5 minutes".
		parts.append(ngettext("{n} minute", "{n} minutes", minutes).format(n=minutes))
	if seconds or not parts:
		# Translators: a part of a duration, as in "5 minutes, 10 seconds".
		parts.append(ngettext("{n} second", "{n} seconds", seconds).format(n=seconds))
	return join_list(parts)
