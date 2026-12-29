"""Expressions that would make NVDA stand still are refused, together with the text on which they would."""

import random
import re
import threading
import time

import pytest
from keycubes_helpers import at_most

#: A set with 4,000 rare characters.
MANY_EMOJI = "[%s]" % "".join(chr(0x10000 + 2 * n) for n in range(4000))
REFUSED = "would take too long"
#: Longer than the add-on allows, because the computer may be busy with other tests.
SLOW_S = 2.0


def nothing():
	pass


@pytest.fixture
def regex(nvda, engine):
	from keycubes.actions.builtins import _regex

	return _regex


@pytest.fixture
def predict(regex):
	"""What the simulation says for a pattern and a text: the simulation, the time for each place in the
	text and the end of the match there. Both start with the last place."""
	from re import _parser

	def _predict(pattern, text):
		tree = _parser.parse(pattern)
		simulation = regex._Simulation(tree, tree.state.flags, regex._Text(text, tree, nothing))
		costs, ends = simulation.run()
		return simulation, list(costs), list(ends)

	return _predict


def longest_standstill(work) -> float:
	"""How long no other thread could go on while ``work`` ran in a thread."""
	thread = threading.Thread(target=work, daemon=True)
	longest, last = 0.0, time.monotonic()
	thread.start()
	while thread.is_alive():
		time.sleep(0.005)
		now = time.monotonic()
		longest, last = max(longest, now - last), now
	return longest


@pytest.mark.parametrize(
	("pattern", "text"),
	[
		(r"\s+$", " " * 40000 + "x"),
		(r".*?,.*?;", "," * 2000),
		(r"(.*)(.*)(.*)x", "a" * 1000),
		(r"\w+@\w+\.com", "a" * 40000),
		(r"^(\w+\s?)*$", "a" * 60 + "!"),
		(r"(a+)+$", "a" * 60 + "!"),
		(r"(a|aa)+$", "a" * 80 + "!"),
		(r"(\w|\w)*$", "a" * 60 + "!"),
		(r"(a|a?)+$", "a" * 60 + "!"),
		(r"(.*,)*x", "," * 60),
		(r"(a,?|,)+$", "a," * 40 + "!"),
		(r"((\w+)\s*)+$", "a" * 60 + "!"),
		(r"(?=(a+)+$)", "a" * 60 + "!"),
		# A comma marks every round, but each of them can be divided in several ways.
		(r"^(\w+\w+,)*$", "aaaa," * 30 + "!"),
		(r"\w?" * 40 + "!", "a" * 40),
		("(?:|x|)" * 40 + "y", "a"),
		("(a?){40}b", "a" * 40),
		(r"(\w+) (\1)*(\1)*!", "ab " * 3000),
		# What is beyond U+FFFF in a set is compared one by one: these took 7 seconds.
		(MANY_EMOJI, "a" * 3_000_000),
		("x?" + MANY_EMOJI, "a" * 300_000),
		(MANY_EMOJI + "+b", "\U00011f3e" * 1000),
		("(?i)" + MANY_EMOJI.replace("[", "[^") + "+!", "a" * 1000),
		(f"(?={MANY_EMOJI})a", "a" * 300_000),
	],
)
def test_nothing_keeps_other_threads_waiting(regex, pattern, text):
	def attempt():
		for use in (regex.search, lambda *args: regex.replace(args[0], "", *args[1:])):
			with pytest.raises(ValueError, match=REFUSED):
				use(pattern, text, nothing)
			done.append(True)

	done = []
	assert longest_standstill(attempt) < SLOW_S
	assert len(done) == 2


def test_the_actions_refuse_too(act):
	for operation in ("regex", "extract"):
		with pytest.raises(ValueError, match=REFUSED):
			act("transformText", input="," * 2000, operation=operation, find=r".*?,.*?;")


def test_conditions_refuse_too(nvda, engine):
	from keycubes.actions.builtins._condition import compare

	# Without a way to stop it, as in the dialog of Ask questions, this has to end soon by itself.
	started = time.monotonic()
	with pytest.raises(ValueError, match=REFUSED):
		compare(" " * 1_500_000 + "x", "regex", r"\s+$")
	assert time.monotonic() - started < at_most(10)
	assert compare("Total: 5 ", "regex", r"\s+$")


PROSE = "The quick brown fox, aged 7, jumps over the lazy dog; mail bob@site.example.com or call 555-1234.\n"
PAGE = '<li class="x"><a href="https://x.example/p?q=1" class="b">Some text</a>, and "more"</li>'


@pytest.mark.parametrize(
	("pattern", "text"),
	[
		(r".*foo.*", PROSE * 1000),
		(r".*foo.*", "a" * 10000),
		(r"\s+$", PROSE * 10000),
		(r"\d+", PROSE * 10000),
		(r"\w+", "a" * 100_000),
		(r".*", "a" * 100_000),
		(r"\w+@([\w-]+\.)+\w+", PROSE * 500),
		(r"^(.*?),(.*?),(.*?)$", "a,b,c\n" * 5000),
		(r"(?m)^(.*?),(.*?),(.*?)$", "one,two,three\n" * 2000),
		(r"\b(\w+) \1\b", PROSE * 500),
		(r'<a href="(.*?)".*?>(.*?)</a>', PAGE * 300),
		(r"(?s)<li.*?</li>", PAGE * 300),
		(r"<[^>]+>", PAGE * 5000),
		(r'"(?:[^"\\]|\\.)*"', PAGE * 300),
		(r"(\d+,)*\d+", PROSE * 300),
		(r"(?:\d{1,3}\.){3}\d{1,3}", PROSE * 300),
		(r"(foo|bar)+", PROSE * 300),
		(r"(\w++\s?)*", PROSE * 20),
		(r"[\u0600-\u06ff]+", "مرحبا بكم " * 1000),
		(r"[\U0001f300-\U0001f64f\U0001f680-\U0001f6ff\U0001f900-\U0001f9ff\u2600-\u27bf]+\s*", (PROSE + "👍 ok 🎉🎉\n") * 2000),
		(MANY_EMOJI, PROSE * 100),
		(r"(?=.*\d)(?=.*[a-z]).{8,}", PROSE * 300),
		(r"(?i)TOTAL:\s*([\d.,]+)", PROSE * 5000 + "Total: 1,250.00"),
		(r"(?P<y>\d{4})-(?P<m>\d\d)", PROSE * 5000),
		(r"(a+)+$", "aaa!"),  # harmless on a short text
		("", "abc"),
	],
)
def test_ordinary_expressions_work_on_ordinary_texts(regex, pattern, text):
	expected = re.search(pattern, text)
	found = regex.search(pattern, text, nothing)
	assert (found and found.span()) == (expected and expected.span())
	assert regex.replace(pattern, "-", text, nothing) == re.sub(pattern, "-", text)


@pytest.mark.parametrize("pattern", ["(", "[", "*", "a{3,1}", r"(?P<n>a)(?P<n>b)"])
def test_invalid_patterns_are_explained(regex, pattern):
	with pytest.raises(ValueError, match="not valid"):
		regex.search(pattern, "text", nothing)


@pytest.mark.parametrize("text", ["a", "b"])
def test_invalid_replacements_are_explained(regex, text):
	with pytest.raises(ValueError, match="replacement is not valid"):
		regex.replace("a", r"\2", text, nothing)


def test_the_replacement_can_use_groups(regex):
	assert regex.replace(r"(\w+) (?P<b>\w+)", r"\g<b>-\1\n", "one two", nothing) == "two-one\n"


def test_working_out_the_time_can_be_stopped(regex):
	class Stopped(Exception):
		pass

	def stop():
		raise Stopped

	with pytest.raises(Stopped):
		regex.search(r"(\w+\s)*!", PROSE * 100, stop)


# ---------------------------------------------------------------------------
# The simulation against the real matcher
# ---------------------------------------------------------------------------
_CHARACTERS = ["a", "b", ".", r"\w", r"\s", "[ab]", "[^a]", "B", " ", "\n"]
_PLACES = ["^", "$", r"\b", r"\B", "(?<=a)", "(?<!b)", r"\Z", "(?<=a|b)", r"\1"]
_GROUPS = ["(%s)", "(?:%s)", "(?>%s)", "(?=%s)", "(?!%s)", "(?i:%s)"]
_COUNTS = ["*", "+", "?", "{2}", "{1,3}", "{2,}", "{0,20}"]


def _random_pattern(rnd, depth=0) -> str:
	pattern = ""
	for _part in range(rnd.choice([0, 1, 1, 2, 2, 3, 4])):
		kind = rnd.random()
		if depth < 3 and kind < 0.35:
			inside = "|".join(_random_pattern(rnd, depth + 1) for _ in range(rnd.choice([1, 1, 2, 3])))
			pattern += rnd.choice(_GROUPS) % inside
		else:
			pattern += rnd.choice(_PLACES if kind < 0.45 else _CHARACTERS)
		if rnd.random() < 0.5:
			pattern += rnd.choice(_COUNTS) + rnd.choice(["", "", "?", "+"])
	return pattern


def test_the_simulation_finds_what_the_matcher_finds(regex, predict):
	"""If it did not take the same way through the text, its times would mean nothing."""
	rnd = random.Random(20)
	compared = 0
	end = time.monotonic() + 60
	while compared < 4000 and time.monotonic() < end:
		pattern = rnd.choice(["", "(?m)", "(?s)", "(?i)"]) + _random_pattern(rnd)
		text = "".join(rnd.choice(rnd.choice(["a", "ab", "ab ", "aB \n"])) for _ in range(rnd.randint(0, 12)))
		try:
			compiled = re.compile(pattern)
			simulation, costs, ends = predict(pattern, text)
		except (re.error, regex._TooLong):
			continue
		if max(costs) > regex._LONGEST:
			continue
		compared += 1
		for place, simulated in zip(range(len(text), -1, -1), ends, strict=True):
			match = compiled.match(text, place)
			real = match.end() if match else -1
			if simulation.exact:
				assert simulated == real, (pattern, text, place)
			else:
				assert simulated < 0 or match, (pattern, text, place)
	assert compared > 500


@pytest.mark.parametrize(
	("pattern", "unit"),
	[(r"\s+$", " "), (r".*?,.*?;", ","), (r"(.*)(.*)(.*)x", "a"), (r"(a+)+$", "a"), (r"(\w+\s?)*!", "a"), (r".*foo", "fo")],
)
def test_the_longest_accepted_text_is_fast(regex, pattern, unit):
	from re import _parser

	tree = _parser.parse(pattern)
	accepted, refused = 1, 100_000
	while refused - accepted > max(1, accepted // 20):
		middle = (accepted + refused) // 2
		if regex.duration(tree, unit * middle + "!", nothing, False) > regex._LONGEST:
			refused = middle
		else:
			accepted = middle
	started = time.perf_counter()
	re.search(pattern, unit * accepted + "!")
	assert time.perf_counter() - started < SLOW_S
