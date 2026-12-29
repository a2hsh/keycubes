# -*- coding: UTF-8 -*-
# Keycubes - calculates the value of an expression such as "round(3 * 1.15, 1)". Not itself an action.
#
# Nothing of what the user typed is ever run as code: the parser of Python only says how the expression is
# built, and everything but numbers, the operators and the functions below is refused. Whole numbers stay
# exact, and the others are decimal numbers, so that 100 * 1.15 is 115 and not 114.99999999999999.

from __future__ import annotations

import ast
import re
import unicodedata
from decimal import ROUND_FLOOR, Context, Decimal, Inexact, localcontext

from ._numbers import MAX_DIGITS, parse_number, round_half_up

#: The longest expression in characters. The longest number that is used, with commas between thousands, fits.
#: Anything much longer is no calculation, but a page or a file, which the parser of Python takes long to refuse.
MAX_LENGTH = 1500
# Guard against a memory-exhausting `**` from an interpolated/imported expression.
_MAX_POW_EXPONENT = 1000
_MAX_RESULT_BITS = 14000
# A result that has no end, such as 1 / 3, has so many digits.
_SHOWN_DIGITS = 15

# Characters that people and other actions write in numbers and formulas, but Python does
# not read: the Arabic decimal and thousands separators and comma, and typographic operators.
_CHARACTERS = str.maketrans(
	{"\u066b": ".", "\u066c": "", "\u060c": ",", "\u00d7": "*", "\u00f7": "/", "\u2212": "-"}
)
_SEPARATORS = str.maketrans({",": None, "\u066c": None})
# "007" is a number for people, but not for Python.
_LEADING_ZEROS_RE = re.compile(r"(?<![\w.])0+(?=\d)")
_STRUCTURE_RE = re.compile(r"(?<!\w)\w*\(|\)|(?<=\d),(?=\d{3}(?!\d))")


class TooLong(ValueError):
	"""The text has more than MAX_LENGTH characters."""


def evaluate(text: str) -> Decimal:
	"""The value of an expression. Raises ZeroDivisionError, TooLong, or another exception if it is not one. A text
	that is only a number is one too, in any notation."""
	text = text.strip()
	if len(text) > MAX_LENGTH:
		raise TooLong
	number = parse_number(text)
	if number is not None:
		return number
	expression = _normalize(text)
	tree = ast.parse(expression, mode="eval").body
	with localcontext(Context()) as context:
		value = Decimal(_value(tree, expression))
		if context.flags[Inexact]:
			value = Context(prec=_SHOWN_DIGITS).plus(value)
	if not value.is_finite() or value.adjusted() > MAX_DIGITS:
		raise ValueError("not a number")
	return value


def operand(value: str) -> str:
	"""What a placeholder stands for, as it has to be in an expression. A comma between thousands must not
	separate the values of a function, and a minus sign belongs to its number, as in {x} ** 2."""
	if len(value.strip()) > MAX_LENGTH or parse_number(value) is None:
		return value
	number = value.strip().translate(_SEPARATORS)
	return "(%s)" % number if number.startswith("-") else number


def _normalize(text: str) -> str:
	"""Rewrite digits of any script (such as Arabic ones) and separators for Python."""
	text = text.translate(_CHARACTERS).strip()
	text = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text)
	return _LEADING_ZEROS_RE.sub("", _without_thousands(text))


def _without_thousands(text: str) -> str:
	"""``text`` without commas between thousands. In the parentheses of a function, every comma separates two
	values."""
	open_functions: list[bool] = []

	def replace(match) -> str:
		found = match.group()
		if found.endswith("("):
			open_functions.append(len(found) > 1)
		elif found == ")":
			del open_functions[-1:]
		elif not any(open_functions):
			return ""
		return found

	return _STRUCTURE_RE.sub(replace, text)


# ---------------------------------------------------------------------------
# Operators and functions. A number is an int or a Decimal.
# ---------------------------------------------------------------------------
def _divide(a, b):
	if isinstance(a, int) and isinstance(b, int) and a % b == 0:
		return a // b
	return Decimal(a) / Decimal(b)


def _floor_divide(a, b):
	if isinstance(a, int) and isinstance(b, int):
		return a // b
	return (Decimal(a) / Decimal(b)).to_integral_value(ROUND_FLOOR)


def _modulo(a, b):
	"""With the sign of ``b``, also for decimal numbers."""
	return a % b if isinstance(a, int) and isinstance(b, int) else a - b * _floor_divide(a, b)


def _power(a, b):
	if abs(b) > _MAX_POW_EXPONENT:
		raise ValueError("result too large")
	if isinstance(a, int) and isinstance(b, int) and b >= 0:
		# The size of the result in bits; a chain such as (9**999)**999 grows without this.
		if a.bit_length() * b > _MAX_RESULT_BITS:
			raise ValueError("result too large")
		return a**b
	return Decimal(a) ** Decimal(b)


def _round(number, decimals=0):
	return round_half_up(Decimal(number), int(decimals))


_BIN_OPS = {
	ast.Add: lambda a, b: a + b,
	ast.Sub: lambda a, b: a - b,
	ast.Mult: lambda a, b: a * b,
	ast.Div: _divide,
	ast.FloorDiv: _floor_divide,
	ast.Mod: _modulo,
	ast.Pow: _power,
}
_UNARY_OPS = {
	ast.USub: lambda a: -a,
	ast.UAdd: lambda a: a,
}
_FUNCTIONS = {"round": _round, "min": min, "max": max, "abs": abs}


def _value(node, expression: str):
	if isinstance(node, ast.Constant) and type(node.value) is int:
		return node.value
	if isinstance(node, ast.Constant) and type(node.value) is float:
		# From the text, because the value of Python has lost some digits.
		return Decimal(ast.get_source_segment(expression, node).replace("_", ""))
	if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
		return _BIN_OPS[type(node.op)](_value(node.left, expression), _value(node.right, expression))
	if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
		return _UNARY_OPS[type(node.op)](_value(node.operand, expression))
	if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
		values = [_value(argument, expression) for argument in node.args]
		name = node.func.id.lower()
		if name in ("min", "max"):
			return _FUNCTIONS[name](values)  # one value is enough
		if name in _FUNCTIONS:
			return _FUNCTIONS[name](*values)
	raise ValueError("unsupported expression")
