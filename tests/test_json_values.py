"""Values inside a JSON text: {name.path} in placeholders, and how they are read."""

import json
import time

import pytest

from keycubes_helpers import action, at_most

_FORECAST = '{"current": {"temperature_2m": 27.70, "sky": null, "day": true}, "daily": {"max": [30.8, 31]}}'


@pytest.fixture
def fill(engine):
	"""``fill(template, name=text, ...)`` with variables, in one run."""

	def _fill(template, **variables):
		state = engine._RunState({"selectedText": '{"a": "selected"}', "shortcutInput": '{"a": "started"}'})
		state.previous = '{"a": "before"}'
		state.variables.update(variables)
		return engine._interpolate(template, state, '{"a": "piped"}')

	return _fill


@pytest.mark.parametrize(
	("template", "expected"),
	[
		("{f.current.temperature_2m} degrees, {f.daily.max.1}", "27.70 degrees, 31"),
		("[{f.current.sky}] {f.current.day}", "[] true"),
		("[{f.current.wind}] [{f.daily.max.7}] [{f.daily.max.first}] [{f.current.day.x}]", "[] [] [] []"),
		("{previous.a} {shortcutInput.a} {selectedText.a}", "before started selected"),
		("{{f.current.day}}", "{f.current.day}"),
		('{"t": "{f.daily.max.0}"}', '{"t": "30.8"}'),
		("{ f.current.day }", "{ f.current.day }"),
		("{f.} {f..} {.f} {f. }", "{f.} {f..} {.f} {f. }"),
	],
)
def test_values(fill, template, expected):
	assert fill(template, f=_FORECAST) == expected


def test_what_is_no_variable_stays(fill):
	"""It can be code, and nothing in it is evaluated."""
	for text in ("{input.value}", "{window.title}", "{e.__class__}", "{date.year}"):
		assert fill(text, f=_FORECAST) == text
	assert fill("[{f.__class__}]", f=_FORECAST) == "[]"


@pytest.mark.parametrize("text", ["", "no JSON", "2026", '"text"', '{"a": ', "[" * 100_000])
def test_a_variable_that_is_not_json_gives_nothing(fill, text):
	assert fill("[{f.a}] [{f.0}]", f=text) == "[] []"


def test_names_with_dots(fill):
	"""The longest variable wins, and a variable with the whole name before all others."""
	variables = {"a": '{"b": {"c": 1}}', "a.b": '{"c": 2}'}
	assert fill("{a.b.c}", **variables) == "2"
	assert fill("{a.b.c}", **variables, **{"a.b.c": "3"}) == "3"
	assert fill("{a.b.c}", a=variables["a"]) == "1"


def test_keys_with_dots_spaces_and_other_letters(fill):
	data = {"example.com": {"open hours": "9"}, "المدينة": {"الاسم": "مكة"}, "x": {"y": 1}, "x.y": {"z": 2}, " s ": 3}
	text = json.dumps(data)
	assert fill("{d.example.com.open hours} {d.المدينة.الاسم}", d=text) == "9 مكة"
	assert fill("{d.x.y} {d.x.y.z} {d. s }", d=text) == "1 2 3"


@pytest.mark.parametrize(
	("number", "expected"),
	[
		("1", "1"),
		("1.10", "1.10"),
		("-0.0", "-0.0"),
		("0.00000012", "0.00000012"),
		("12345678901234567890.123456789012345678901", "12345678901234567890.123456789012345678901"),
		("9" * 5000, "9" * 5000),
		("1.5e3", "1500"),
		("2E-7", "0.0000002"),
		("1e999999999", "1e999999999"),
	],
)
def test_numbers_are_as_in_the_text(fill, number, expected):
	text = '{"n": %s, "all": {"n": [%s]}}' % (number, number)
	assert fill("{d.n}", d=text) == expected
	assert fill("{d.all}", d=text) == '{"n": [%s]}' % number


def test_lists_have_one_item_per_line(fill):
	data = {
		"tags": ["one", "two\nlines", 3, None, True],
		"places": [{"name": "Makkah", "at": [21, 39]}, {"name": "جدة"}],
		"rows": [[1, 2], [3]],
		"none": [],
	}
	text = json.dumps(data)
	assert fill("{d.tags}", d=text) == "one\ntwo lines\n3\n\ntrue"
	assert fill("{d.places}", d=text) == '{"name": "Makkah", "at": [21, 39]}\n{"name": "جدة"}'
	assert fill("{d.rows}|{d.none}", d=text) == "[1, 2]\n[3]|"
	assert fill("{d.places.0}", d=text) == '{"name": "Makkah", "at": [21, 39]}'


def test_a_loop_goes_through_a_list(run):
	say = action("announce", message="{item.name} {number}")
	loop = action("repeat", mode="items", items="{places.results}")
	loop.children = {"body": [say]}
	places = action("setVariable", name="places", value='{"results": [{"name": "Makkah"}, {"name": "Jeddah"}]}')
	assert run([places, loop])[1:-1] == ["Makkah 1", "Jeddah 2"]


def test_lists_in_a_json_text_are_json(engine):
	"""So that a part of one answer can be sent on in the next request."""
	from keycubes.actions.builtins._util import interpolate_json
	from keycubes.model import Action

	state = engine._RunState()
	state.variables["d"] = '{"ids": [1, "a"], "one": {"b": 2}, "text": "say \\"hi\\""}'
	ctx = engine.ActionContext(state, Action(type=""), "", 0)
	filled = interpolate_json(ctx, '{"ids": {d.ids}, "one": {d.one}, "text": "{d.text}", "lines": "{d.ids}"}')
	assert json.loads(filled) == {"ids": [1, "a"], "one": {"b": 2}, "text": 'say "hi"', "lines": "1\na"}
	with pytest.raises(ValueError, match="quotation marks"):
		interpolate_json(ctx, '{"text": {d.text}}')


def test_every_value_is_escaped_and_private(engine):
	"""A password in a JSON text is as private as the whole text."""
	from keycubes.model import Action

	state = engine._RunState()
	state.variables["login"] = '{"password": "a\\"b", "all": ["x", "y"]}'
	ctx = engine.ActionContext(state, Action(type=""), "", 0)
	assert ctx.interpolate("{login.password}-{login.password}", transform=repr) == "'a\"b'-'a\"b'"
	assert ctx.inserted_values == ['a"b'] * 2
	ctx.interpolate("{login.all}")
	assert ctx.inserted_values[2:] == ["x\ny", '["x", "y"]']


def test_a_server_that_repeats_a_value_does_not_make_it_public(run, server):
	server.routes["/x"] = (400, {}, b'{"error": "The key k-123456 is wrong"}')
	spoken = run(
		[
			action("setVariable", name="login", value='{"key": "k-123456"}'),
			action("webRequest", url=server.url + "/x?key={login.key}"),
		]
	)
	assert "400" in spoken[-1] and "k-123456" not in spoken[-1]


def test_inserted_values_are_not_expanded(fill):
	assert fill("{d.a}", d='{"a": "{previous} {d.b}", "b": 1}') == "{previous} {d.b}"


def _if_empty(expression):
	check = action("conditional", subject="custom", expr=expression, op="isEmpty")
	check.children = {"then": [action("announce", message="nothing")], "else": [action("announce", message="something")]}
	return check


def test_conditions_see_missing_values(run):
	values = action("setVariable", name="d", value='{"results": [], "no": null, "zero": 0}')
	checks = [_if_empty("{d.%s}" % path) for path in ("results", "no", "other.0", "zero")]
	assert run([values, *checks])[1:-1] == ["nothing", "nothing", "nothing", "something"]


def test_conditions_see_a_value_that_an_action_did_not_give(run):
	"""The braces must not count as a text, neither after a failure nor before the action runs."""
	failing = action("transformText", text="{", operation="formatJson")
	failing.outputName, failing.onError = "answer", "continue"
	spoken = run([_if_empty("{answer.a}"), failing, _if_empty("{answer.a}"), _if_empty("{other.a}")])
	assert [text for text in spoken if "thing" in text] == ["nothing", "nothing", "something"]


def test_a_text_is_parsed_once_until_it_changes(engine, monkeypatch):
	from keycubes.actions import json_values

	parsed = []
	real = json_values.parse
	monkeypatch.setattr(json_values, "parse", lambda text: parsed.append(text) or real(text))
	state = engine._RunState()
	state.variables.update(a='{"x": 1}', b="no JSON")
	for _ in range(3):
		assert engine._interpolate("{a.x}{a.x}{b.x}", state, "") == "11"
	assert parsed == ['{"x": 1}', "no JSON"]
	state.variables["a"] = '{"x": 2}'
	assert engine._interpolate("{a.x}", state, "") == "2"
	for n in range(50):
		state.variables["v%d" % n] = "[]"
		engine._interpolate("{v%d.0}" % n, state, "")
	assert len(state.documents._parsed) <= json_values._MAX_DOCUMENTS


def test_a_large_text_is_fast(fill):
	text = json.dumps({"rows": [{"id": n, "name": "x" * 60, "value": n / 7} for n in range(90_000)]})
	assert len(text) > 9_000_000
	started = time.perf_counter()
	assert fill("{d.rows.0.id}" * 20 + "{d.rows.89999.id}", d=text).endswith("89999")
	assert time.perf_counter() - started < at_most(5)


def test_names_in_the_text_can_have_dots(fill):
	text = '{"a.b": [1.0, {"c": [2, "x"]}]}'
	found = [fill("{d.%s}" % path, d=text) for path in ("a.b.0", "a.b.1.c", "a.b.1", "a.c")]
	assert found == ["1.0", "2\nx", '{"c": [2, "x"]}', ""]


# -- the tree and copies ----------------------------------------------------
def _reader(message, name=""):
	reads = action("announce", message=message)
	reads.outputName = name
	return reads


def test_the_manager_knows_who_reads_a_part(engine):
	from keycubes import outline
	from keycubes.model import Workflow

	source, dotted = action("webRequest"), action("webRequest")
	source.outputName, dotted.outputName = "a", "a.b"
	part, other, no_reader = _reader("{a.x.0}"), _reader("{a.b.c}"), _reader("{ab.x} {{x}}")
	workflow = Workflow(actions=[source, dotted, part, other, no_reader])
	assert outline.dependents(workflow, source) == [part]
	assert outline.dependents(workflow, dotted) == [other]


def test_a_copy_reads_its_own_values(engine):
	from keycubes import transfer
	from keycubes.model import Category, Store, Workflow
	from keycubes.outline import ACTION, Node

	source, inner = action("webRequest"), _reader("{answer.a.0} {answer} {answers.b} {answer.x.c} {{answer}}")
	source.outputName = "answer"
	dotted = action("webRequest")
	dotted.outputName = "answer.x"
	loop = action("repeat")
	loop.children = {"body": [source, dotted, inner]}
	store = Store(categories=[Category(workflows=[Workflow(actions=[loop])])])
	copied, _cleared = transfer.duplicate(Node(ACTION, loop), store)
	names = [item.outputName for item in copied.children["body"][:2]]
	assert copied.children["body"][2].params["message"].startswith("{%s.a.0} {%s} {answers.b} {%s.c}" % (names[0], *names))
