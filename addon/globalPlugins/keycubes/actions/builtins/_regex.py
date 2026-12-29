# -*- coding: UTF-8 -*-
# Keycubes - using regular expressions that users type (not an action).
#
# Python's matcher keeps the interpreter lock, so while it works, all of NVDA stands still: speech, the
# keyboard, and the command that stops workflows. Neither a thread nor a timeout can interrupt it. How
# long it takes depends on the expression and the text together: "\s+$" is harmless, except on a text
# with 40,000 spaces in a row, and "(\w+\s?)*$" needs more than a lifetime for forty letters.
#
# So the time is worked out before the matcher runs. The matcher tries one way after another to match
# the text, and what is left to try depends only on the place in the expression and in the text. For
# every such pair, _Simulation works out how long the matcher is busy from there on, and where the match
# ends, from the end of the text to its beginning. That takes a few steps for each character, however
# many ways there are, and it is ordinary Python code, so other threads go on meanwhile. An expression is
# refused only together with a text on which it would be slow.
#
# A few things are not simulated exactly, such as a reference to a group. Then the matcher is assumed to
# fail there and to try everything else too, which can only make the result larger.

from __future__ import annotations

import re
import time
from array import array
from re import _compiler, _parser
from re import _constants as sre
from typing import Callable, Optional

from ...translation import _

# How long the matcher may keep the lock, and how long its steps take, in nanoseconds. The steps are
# rounded up from measurements on a fast computer. A slow one needs about twice as long.
_LONGEST = 250_000_000
_STEP = 4  # going on to the next part of the expression, or finding that a character does not match
_SCAN = 6  # another character of a repeat such as \w*
_SCAN_ANY = 1  # another character of .*
_EXIT = 8  # trying to go on after a repeat
_LOOP = 35  # another round of a repeated group
_COMPARE = 1  # with one of the characters or ranges beyond U+FFFF in a set. The others are found at once
# Larger numbers are all the same. This keeps the sums for a long text exact.
_FOREVER = 4 * _LONGEST

# Repeats of a group are simulated round by round up to this number.
_MAX_ROUNDS = 12
# The parts of an expression that are simulated for each character.
_MAX_PARTS = 500
# A simulation takes up to three seconds, and about a hundred megabytes, for a million characters.
_MAX_SIMULATED = 2_000_000
# So often the workflow can be stopped: after this number of characters.
_CHECK_EVERY = 2048

_REPEATS = (sre.MAX_REPEAT, sre.MIN_REPEAT)
_CHARACTERS = (sre.LITERAL, sre.NOT_LITERAL, sre.IN, sre.ANY)


def search(pattern: str, text: str, check_cancelled: Optional[Callable[[], None]] = None) -> Optional[re.Match]:
	"""re.search for a pattern the user typed. ``check_cancelled`` is called all the time, and may raise.
	On the main thread, leave it out: then the text is refused if it already takes too long to work out
	how long the search takes.

	Raises ValueError, with a message to be spoken, if the pattern is not valid, or if NVDA would stand
	still for too long."""
	compiled = _compile(pattern, text, check_cancelled, everywhere=False)
	return compiled.search(text)


def replace(pattern: str, replacement: str, text: str, check_cancelled: Callable[[], None]) -> str:
	"""re.sub for a pattern the user typed. See search()."""
	compiled = _compile(pattern, text, check_cancelled, everywhere=True)
	try:
		compiled.sub(replacement, "")  # reports a mistake in the replacement also if nothing matches
		# With a function, other threads can go on after every match.
		return compiled.sub(lambda match: match.expand(replacement), text)
	except (re.error, IndexError):
		# Translators: error when the replacement refers to a group that does not exist.
		raise ValueError(_("The replacement is not valid for this regular expression.")) from None


def _compile(pattern: str, text: str, check_cancelled: Optional[Callable[[], None]], everywhere: bool) -> re.Pattern:
	try:
		compiled = re.compile(pattern)
		tree = _parser.parse(pattern)
	except (re.error, RecursionError, OverflowError) as e:
		reason = e.msg if isinstance(e, re.error) else type(e).__name__
		# Translators: error when a regular expression is not valid. {error} says why.
		raise ValueError(_("The regular expression is not valid: {error}").format(error=reason)) from None
	if duration(tree, text, check_cancelled or _time_limit(), everywhere) > _LONGEST:
		raise ValueError(
			_(
				# Translators: error when a regular expression would take too long. The text in parentheses is an
				# example of an expression.
				"The regular expression would take too long on this text, and NVDA could not respond "
				"meanwhile. Use a shorter text, or say more exactly what may be repeated, for example "
				"[^,]* instead of .*"
			)
		)
	return compiled


def duration(tree, text: str, check_cancelled: Callable[[], None], everywhere: bool) -> int:
	"""About how many nanoseconds the matcher needs at most to find the first match of a parsed pattern in
	``text``, or all of them."""
	try:
		return _duration(tree, _Text(text, tree, check_cancelled), everywhere)
	except (_TooLong, RecursionError):
		return _FOREVER


def _duration(tree, text: _Text, everywhere: bool) -> int:
	estimate = _rough_duration(tree, text)
	if estimate <= _LONGEST or text.length > _MAX_SIMULATED:
		return estimate
	simulation = _Simulation(tree, tree.state.flags, text)
	costs, ends = simulation.run()
	if not everywhere:
		total = 0
		for cost, end in zip(reversed(costs), reversed(ends), strict=True):
			total += cost
			if end >= 0:
				break
		return total
	# After an empty match, the matcher looks at the same place for one that is not empty.
	again = None
	if tree.getwidth()[0] == 0:
		again = _Simulation(tree, tree.state.flags, text, succeeds=False).run()[0]
	# The time from each place to the end of the text, and the longest from any place after it.
	remaining = array("q", [0])
	longest = 0
	for i, (cost, end) in enumerate(zip(costs, ends, strict=True)):
		place = text.length - i
		if not simulation.exact or end == place:
			rest = longest + (again[i] if again else 0)
		else:
			rest = remaining[text.length + 1 - end if end >= 0 else -1]
		remaining.append(min(cost + rest, _FOREVER))
		longest = max(longest, remaining[-1])
	return remaining[-1]


def _rough_duration(tree, text: _Text) -> int:
	"""A limit that is found at once, for the many expressions that are harmless. It takes a long text at
	least a second to be simulated."""
	flags = tree.state.flags
	start = []
	for item in tree:
		if item[0] not in _CHARACTERS:
			break
		start.append(item)
	# How often there is anything to do.
	places = text.length + 1
	if start:
		places = sum(text.matches((sre.ASSERT, (1, _parser.SubPattern(tree.state, start))), flags)[0])
	attempts = 2 if tree.getwidth()[0] == 0 else 1  # see _duration
	first = _STEP + sum(_STEP + _compare_time(item) for item in start)
	return (text.length + 1) * first + attempts * places * _limit(tree, flags, text, _STEP)


def _limit(items, flags: int, text: _Text, cost: int) -> int:
	"""The longest time the matcher can need for ``items`` at any place in the text, if ``cost`` is that for
	what comes after them. Groups that are repeated often count as endless."""
	for op, value in reversed(list(items)):
		if op in _CHARACTERS or op is sre.AT:
			cost += _STEP + _compare_time((op, value))
		elif op is sre.SUBPATTERN:
			_group, added, removed, inner = value
			cost = _limit(inner, _compiler._combine_flags(flags, added, removed), text, cost)
		elif op is sre.BRANCH:
			cost = sum(_EXIT + _limit(inner, flags, text, cost) for inner in value[1])
		elif op in (sre.ASSERT, sre.ASSERT_NOT):
			cost += _STEP + _limit(value[1], flags, text, _STEP)
		elif (op in _REPEATS or op is sre.POSSESSIVE_REPEAT) and _is_character(value[2]):
			count = min(value[1], text.matches(value[2][0], flags)[1])
			cost = 3 * _STEP + count * _scan_time(value[2][0], flags) + (count + 1) * (_EXIT + cost)
		else:
			return _FOREVER
		if cost > _LONGEST:
			return _FOREVER
	return cost


def _scan_time(item, flags: int) -> int:
	"""How long it takes to match another character with the repeated ``item``."""
	if item[0] is sre.ANY:
		return _SCAN_ANY
	return (_SCAN * 2 if flags & re.IGNORECASE else _SCAN) + _compare_time(item)


def _compare_time(item) -> int:
	"""How much longer than usual it takes to compare one character with ``item``, or to look for the characters in a
	``(?=...)``. The matcher compares what is beyond U+FFFF in a set one by one."""
	op, value = item
	if op is sre.ASSERT:
		return sum(map(_compare_time, value[1]))
	if op is not sre.IN:
		return 0
	last = {sre.LITERAL: lambda code: code, sre.RANGE: lambda codes: codes[1]}
	return _COMPARE * sum(last[kind](code) > 0xFFFF for kind, code in value if kind in last)


def _is_character(items) -> bool:
	"""Whether a part of a pattern is one character, which the matcher repeats in a fast way."""
	return len(items) == 1 and items[0][0] in _CHARACTERS


class _TooLong(Exception):
	"""Ends a simulation because the expression has too many parts, or because the time is over."""


def _time_limit() -> Callable[[], None]:
	end = time.monotonic() + _LONGEST / 1e9

	def check() -> None:
		if time.monotonic() > end:
			raise _TooLong

	return check


# ---------------------------------------------------------------------------
# The text
# ---------------------------------------------------------------------------
class _Text:
	"""The text, and where the single parts of the expression match in it."""

	def __init__(self, text: str, tree, check_cancelled: Callable[[], None]) -> None:
		self.length = len(text)
		self._tree = tree
		self._groups: dict = {}  # number -> how many characters it can match at most
		self.check_cancelled = check_cancelled
		self._text = text
		self._found: dict = {}

	def matches(self, item, flags: int) -> tuple[bytearray, int]:
		"""For a part that matches one character, or a place such as ``^`` or ``(?=...)``: a 1 for every
		position where it matches, and the length of the longest run of characters."""
		key = (repr(item), flags)
		if key not in self._found:
			if self.length * _compare_time(item) > _LONGEST:
				raise _TooLong  # already the look below would keep the lock too long
			state = _parser.State()
			state.flags = flags
			tree = _parser.SubPattern(state, [item])
			if item[0] in _CHARACTERS:
				tree = _parser.SubPattern(state, [(sre.POSSESSIVE_REPEAT, (1, sre.MAXREPEAT, tree))])
			places = bytearray(self.length + 1)
			longest = 0
			for match in _compiler.compile(tree, flags).finditer(self._text):
				start, end = match.span()
				places[start : max(end, start + 1)] = b"\1" * max(end - start, 1)
				longest = max(longest, end - start)
			self._found[key] = places, longest
		return self._found[key]

	def longest_group(self, number: int) -> int:
		"""How many characters a group can match at most."""
		if not self._groups:
			self._longest(self._tree, self._tree.state.flags)
		return self._groups.get(number, self.length)

	def _longest(self, items, flags: int) -> int:
		"""How many characters ``items`` can match at most. Adds what it finds out to _groups."""
		total = 0
		for op, value in items:
			if op in _CHARACTERS:
				total += 1
			elif op is sre.SUBPATTERN:
				group, added, removed, inner = value
				self._groups[group] = self._longest(inner, _compiler._combine_flags(flags, added, removed))
				total += self._groups[group]
			elif op is sre.BRANCH:
				total += max(self._longest(inner, flags) for inner in value[1])
			elif op in _REPEATS or op is sre.POSSESSIVE_REPEAT:
				_least, most, inner = value
				if _is_character(inner):
					total += min(most, self.matches(inner[0], flags)[1])
				else:
					total += most * self._longest(inner, flags)
			elif op in (sre.ASSERT, sre.ASSERT_NOT):
				self._longest(value[1], flags)
			elif op is sre.ATOMIC_GROUP:
				total += self._longest(value, flags)
			elif op is sre.GROUPREF:
				total += self._groups.get(value, self.length)
			elif op is not sre.AT:
				total = self.length
		return min(total, self.length)


# ---------------------------------------------------------------------------
# The parts of an expression
# ---------------------------------------------------------------------------
# Each knows the part that comes after it, ``then``, or the parts. look(place) works out two numbers for
# the place in the text that is being simulated: ``cost``, the time until the matcher has found a match
# from there on or has tried everything, and ``end``, where that match ends, or -1 if there is none or
# if it is not certain. A part is looked at after those that follow it. keep() then remembers what will
# be needed for earlier places.


class _Part:
	def keep(self) -> None:
		pass


class _End(_Part):
	"""The end of the expression."""

	def __init__(self, succeeds: bool) -> None:
		self._succeeds = succeeds
		self.cost, self.end = _STEP, -1

	def look(self, place: int) -> None:
		self.end = place if self._succeeds else -1


class _Character(_Part):
	"""One character."""

	def __init__(self, places: bytearray, then, step: int) -> None:
		self._places, self._then, self._step = places, then, step
		#: The time to find out that the character does not match.
		self.failure = step
		self._next = (0, -1)
		self.cost, self.end = 0, -1

	def look(self, place: int) -> None:
		if self._places[place]:
			cost, self.end = self._next
			self.cost = cost + self._step
		else:
			self.cost, self.end = self.failure, -1

	def keep(self) -> None:
		self._next = self._then.cost, self._then.end


class _Place(_Part):
	"""A condition for the place, such as ``$``."""

	def __init__(self, places: bytearray, then) -> None:
		self._places, self._then = places, then
		self.cost, self.end = _STEP, -1

	def look(self, place: int) -> None:
		if self._places[place]:
			self.cost, self.end = min(_STEP + self._then.cost, _FOREVER), self._then.end
		else:
			self.cost, self.end = _STEP, -1


class _Choice(_Part):
	"""Alternatives, tried in this order. If not ``exact``, some of them may not be allowed."""

	def __init__(self, parts: list, exact: bool = True, cost: int = _EXIT) -> None:
		self._parts, self._exact, self._cost = parts, exact, cost
		self.cost, self.end = 0, -1

	def look(self, place: int) -> None:
		cost, self.end = 0, -1
		for part in self._parts:
			cost += self._cost + part.cost
			if self._exact and part.end >= 0:
				self.end = part.end
				break
		self.cost = min(cost, _FOREVER)


class _Run(_Part):
	"""A repeated character, such as ``\\w+``."""

	def __init__(self, places: bytearray, least: int, most: int, lazy: bool, then, scan: int, exit: int) -> None:
		self._places, self._least, self._most, self._lazy, self._then = places, least, most, lazy, then
		self._scan, self._exit = scan, exit
		self.cost, self.end = 0, -1
		self._run = self._now = 0  # how many characters in a row match, from the last place and this one
		self._last = len(places)
		# The sums of the costs of ``then`` from each place to the end of the text.
		self._sums = array("q", [0])
		# The places where ``then`` leads to a match, from the last one, and where that match ends.
		self._found, self._ends = array("q"), array("q")
		self._index = 0 if not lazy else -1
		self._place = 0

	def look(self, place: int) -> None:
		self._place = place
		self._now = self._run + 1 if self._places[place] else 0
		count = min(self._now, self._most)
		self.end = -1
		if count < self._least:
			self.cost = _STEP + count * self._scan
			return
		first, last = place + self._least, place + count
		found = self._found
		here = self._then.end if self._least == 0 else -1
		i = self._index
		if self._lazy:
			while i + 1 < len(found) and found[i + 1] >= first:
				i += 1
			if here >= 0:
				last, self.end = place, here
			elif i >= 0 and found[i] <= last:
				last, self.end = found[i], self._ends[i]
		else:
			while i < len(found) and found[i] > last:
				i += 1
			if i < len(found) and found[i] >= first:
				first, self.end = found[i], self._ends[i]
			elif here >= 0:
				first, self.end = place, here
		self._index = i
		cost = _STEP + ((last - place) if self._lazy else count) * self._scan + (last - first + 1) * self._exit
		if first == place:
			cost += self._then.cost
			first += 1
		if first <= last:
			cost += self._sums[self._last - first] - self._sums[self._last - last - 1]
		self.cost = min(cost, _FOREVER)

	def keep(self) -> None:
		self._run = self._now
		self._sums.append(self._sums[-1] + self._then.cost)
		if self._then.end >= 0:
			self._found.append(self._place)
			self._ends.append(self._then.end)


class _Loop(_Part):
	"""A group that can be repeated without a limit."""

	def __init__(self, lazy: bool, exact: bool, then) -> None:
		self._lazy, self._exact, self._then = lazy, exact, then
		#: The parts of the group, and the first of them. They lead back to ``again``.
		self.parts: list = []
		self.first = None
		self.again = _End(False)
		self.cost, self.end = 0, -1

	def look(self, place: int) -> None:
		# After a round without a character, the matcher does not try another one.
		self.again.cost, self.again.end = self._then.cost, self._then.end
		self._look_inside(place)
		order = (self._then, self.first) if self._lazy else (self.first, self._then)
		cost, end = _LOOP + order[0].cost, order[0].end
		if end < 0 or not self._exact:
			cost += order[1].cost
			end = order[1].end
		self.cost, self.end = min(cost, _FOREVER), end if self._exact else -1
		# This is what a round leads to that began earlier.
		self.again.cost, self.again.end = self.cost, self.end
		self._look_inside(place)

	def _look_inside(self, place: int) -> None:
		for part in self.parts:
			part.look(place)

	def keep(self) -> None:
		for part in self.parts:
			part.keep()


class _Separate(_Part):
	"""A part that has an end of its own, and that the matcher does not try again once it has matched, such
	as ``(?=...)`` and ``(?>...)``.

	``costs`` and ``ends`` are those of the part, from the last place to the first one, and ``exact`` is as
	in _Simulation."""

	def __init__(self, costs, ends, exact: bool, then, *, moves: bool, negated: bool = False, back: int = 0) -> None:
		self._costs, self._ends, self._exact, self._then = costs, ends, exact, then
		self._moves, self._negated, self._back = moves, negated, back
		self._length = len(costs) - 1
		self._then_costs, self._then_ends = array("q"), array("q")
		self._most = 0
		self.cost, self.end = 0, -1

	def look(self, place: int) -> None:
		index = self._length - place + self._back
		if index > self._length:  # too close to the start of the text to look back
			cost, end, known = _STEP, -1, True
		else:
			cost, end = _STEP + self._costs[index], self._ends[index]
			known = self._exact or end >= 0 and not self._moves
		then = self._then
		if not known:
			cost += max(self._most, then.cost) if self._moves else then.cost
			end = -1
		elif (end >= 0) == self._negated:
			end = -1
		elif not self._moves or end == place:
			cost += then.cost
			end = then.end
		else:
			cost += self._then_costs[self._length - end]
			end = self._then_ends[self._length - end]
		self.cost, self.end = min(cost, _FOREVER), end

	def keep(self) -> None:
		if self._moves:
			self._then_costs.append(self._then.cost)
			self._then_ends.append(self._then.end)
			self._most = max(self._most, self._then.cost)


# ---------------------------------------------------------------------------
# The whole expression
# ---------------------------------------------------------------------------
class _Simulation:
	"""Works out what the matcher does from each place in the text."""

	def __init__(self, items, flags: int, text: _Text, succeeds: bool = True) -> None:
		self._text = text
		self._size, self._weight = 0, 1
		#: Whether the ends are certain. Otherwise there can be a match although none was found, and one that
		#: was found can end elsewhere.
		self.exact = succeeds
		self._parts: list = []
		end = self._add(_End(succeeds))
		self._first = self._build(items, flags, end)

	def run(self) -> tuple[array, array]:
		"""The costs and ends of a match that begins at each place, from the last one to the first."""
		costs, ends = array("q"), array("q")
		first = self._first
		looks = [part.look for part in self._parts]
		keeps = [part.keep for part in self._parts if type(part).keep is not _Part.keep]
		for place in range(self._text.length, -1, -1):
			for look in looks:
				look(place)
			for keep in keeps:
				keep()
			costs.append(first.cost)
			ends.append(first.end)
			if not place % _CHECK_EVERY:
				self._text.check_cancelled()
		return costs, ends

	def _add(self, part):
		self._size += self._weight
		if self._size > _MAX_PARTS:
			raise _TooLong
		self._parts.append(part)
		return part

	def _build(self, items, flags: int, then):
		"""Add ``items``, which lead to the part ``then``, and return the first part."""
		following = None
		for op, value in reversed(list(items)):
			if following is sre.LITERAL and op is sre.MAX_REPEAT and _is_character(value[2]) and not flags & re.IGNORECASE:
				# The matcher quickly skips the places where a certain character has to follow and does not.
				then.failure = _SCAN_ANY
				then = self._build_run(False, *value, flags, then, exit=0)
			else:
				then = self._build_item(op, value, flags, then)
			following = op
		return then

	def _build_item(self, op, value, flags: int, then):
		if op in _CHARACTERS:
			step = _STEP + _compare_time((op, value))
			return self._add(_Character(self._text.matches((op, value), flags)[0], then, step))
		if op is sre.AT:
			return self._add(_Place(self._text.matches((op, value), flags)[0], then))
		if op is sre.SUBPATTERN:
			_group, added, removed, items = value
			return self._build(items, _compiler._combine_flags(flags, added, removed), then)
		if op is sre.BRANCH:
			return self._add(_Choice([self._build(items, flags, then) for items in value[1]]))
		if op in _REPEATS:
			return self._build_repeat(op is sre.MIN_REPEAT, *value, flags, then)
		if op is sre.POSSESSIVE_REPEAT:
			least, most, items = value
			if not _is_character(items):
				# The matcher does not come back to a round either.
				items = _parser.SubPattern(items.state, [(sre.ATOMIC_GROUP, items)])
			op, value = sre.ATOMIC_GROUP, [(sre.MAX_REPEAT, (least, most, items))]
		if op is sre.ATOMIC_GROUP:
			return self._add(_Separate(*self._simulate(value, flags), then, moves=True))
		if op in (sre.ASSERT, sre.ASSERT_NOT):
			direction, items = value
			back = items.getwidth()[0] if direction < 0 else 0
			negated = op is sre.ASSERT_NOT
			return self._add(_Separate(*self._simulate(items, flags), then, moves=False, negated=negated, back=back))
		if op is sre.FAILURE:
			return self._add(_Choice([]))
		self.exact = False
		if op is sre.GROUPREF_EXISTS:
			_group, yes, no = value
			parts = [self._build(items or [], flags, then) for items in (yes, no)]
			return self._add(_Choice(parts, exact=False))
		if op is sre.GROUPREF:
			# The characters are compared one by one, and where that ends is not known.
			unknown = array("q", [-1]) * (self._text.length + 1)
			longest = self._text.longest_group(value)
			costs = array("q", (min(rest, longest) for rest in range(self._text.length + 1)))
			return self._add(_Separate(costs, unknown, False, then, moves=True))
		raise _TooLong  # something that a later version of Python has added

	def _simulate(self, items, flags: int) -> tuple:
		inner = _Simulation(items, flags, self._text)
		self.exact = self.exact and inner.exact
		return *inner.run(), inner.exact

	def _build_repeat(self, lazy: bool, least: int, most, items, flags: int, then):
		if most == 0:
			return then
		if _is_character(items):
			return self._build_run(lazy, least, most, items, flags, then, _EXIT)
		can_be_empty = items.getwidth()[0] == 0
		endless = most is sre.MAXREPEAT
		exact = least <= _MAX_ROUNDS and (endless or most <= _MAX_ROUNDS and not can_be_empty)
		if not exact:
			self.exact = False
		if least > _MAX_ROUNDS:
			if can_be_empty:
				raise _TooLong  # so many rounds without a character are not simulated
			least = 0
		if endless or not exact:
			then = self._build_loop(lazy, exact, items, flags, then)
		else:
			tail = then
			for _round in range(most - least):
				again = self._build(items, flags, then)
				then = self._add(_Choice([tail, again] if lazy else [again, tail], cost=_LOOP))
		for _round in range(least):
			then = self._add(_Choice([self._build(items, flags, then)], cost=_LOOP))
		return then

	def _build_run(self, lazy: bool, least: int, most, items, flags: int, then, exit: int):
		places = self._text.matches(items[0], flags)[0]
		scan = _scan_time(items[0], flags)
		return self._add(_Run(places, least, min(most, self._text.length + 1), lazy, then, scan, exit))

	def _build_loop(self, lazy: bool, exact: bool, items, flags: int, then):
		loop = _Loop(lazy, exact, then)
		outside, self._parts = self._parts, loop.parts
		self._weight *= 2  # it looks at them twice
		loop.first = self._build(items, flags, loop.again)
		self._weight //= 2
		self._parts = outside
		return self._add(loop)
