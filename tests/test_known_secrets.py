"""Secrets are recognized by their value: in errors, the log, the history and what a workflow says it is doing.
What Type text does with them is in test_type_text.py."""

import base64
import gc
import json
import urllib.parse
import weakref

import pytest
from keycubes_helpers import action, at_most

SECRET = "tok/en & 1234"


@pytest.fixture
def secret(monkeypatch, nvda):
	from keycubes import secret_store

	stored = {"key": SECRET, "json": json.dumps({"user": "me", "password": "hunter-22"})}
	monkeypatch.setattr(secret_store, "get_secret", stored.__getitem__)
	return stored


def _fail(text):
	def fail(ctx):
		raise RuntimeError(text)

	return fail


def _nowhere(nvda, *texts):
	from keycubes import history

	everything = "%s %s %s" % (nvda.spoken, nvda.log.records, history.to_html())
	assert not any(text in everything for text in texts)


def _read():
	return action("secret", name="key", mode="get")



@pytest.mark.parametrize(
	"spelling",
	[
		SECRET,
		urllib.parse.quote_plus(SECRET),
		base64.b64encode(SECRET.encode()).decode(),
		json.dumps({"a": SECRET}),
		urllib.parse.quote(base64.b64encode(("user:" + SECRET).encode()).decode()),  # it can only be left out as a whole
	],
)
def test_an_error_does_not_repeat_it(run, step, nvda, secret, spelling):
	from keycubes import history

	spoken = run([_read(), step(_fail("Bad value: " + spelling))])
	assert spoken[-1].startswith("Error in test.step: ") and "Test done" not in spoken
	assert history.entries()[0].error in ("Bad value: ***", 'Bad value: {"a": "***"}') or "contains a secret" in spoken[-1]
	assert any(level == "error" and "'test.step' failed" in text for level, text in nvda.log.records)
	_nowhere(nvda, spelling, SECRET)


def test_nor_does_the_failure_workflow_get_it(run, step, nvda, secret):
	from keycubes import config
	from keycubes.model import Category, Store, Workflow

	handler = Workflow(
		name="H",
		actions=[action("announce", message="{errorMessage}|{shortcutInput}"), step(_fail(SECRET))],
		onStart=[],
	)
	config._store = Store(categories=[Category(name="C", workflows=[handler])])
	spoken = run([_read(), step(_fail("No " + SECRET))], onFailure=handler.id)
	assert "No ***|No ***" in spoken
	_nowhere(nvda, SECRET)


def test_what_an_action_is_doing(run, step, nvda, secret, engine):
	seen = []

	def work(ctx):
		ctx.set_status("sending " + SECRET, percent=5)
		seen.append(ctx._step.status[0])

	run([_read(), step(work)])
	assert seen == ["sending ***"]


@pytest.mark.parametrize("where", ["do", "meanwhile"])
def test_the_blocks_of_a_workflow_know_the_same_secrets(run, step, nvda, secret, where):
	"""What one block has read, the other recognizes."""
	import threading

	was_read, was_asked, seen = threading.Event(), threading.Event(), []

	def ask(ctx):
		assert ctx.wait_for(was_read, 5)
		seen.append(ctx.contains_secret(SECRET))
		was_asked.set()

	other = "meanwhile" if where == "do" else "do"
	both = action("doMeanwhile")
	both.children = {
		where: [_read(), step(lambda ctx: was_read.set()), step(lambda ctx: ctx.wait_for(was_asked, 5) and None)],
		other: [step(ask), step(lambda ctx: ctx.wait_for(was_asked, 5) and None)],
	}
	run([both, step(lambda ctx: seen.append(ctx.contains_secret(SECRET)))])
	assert seen == [True, True]


def test_a_part_of_a_secret(run, step, nvda, secret):
	"""The password in the credentials of a web service."""
	seen = []
	read = action("secret", name="json", mode="get")
	read.outputName = "login"
	run([
		read,
		action("setVariable", name="p", value="{login.password}"),
		step(lambda ctx: seen.extend(map(ctx.contains_secret, ("hunter-22", "me", "hunter")))),
	])  # fmt: skip
	assert seen == [True, False, False]


def test_a_value_that_is_stored(run, step, nvda, monkeypatch):
	from keycubes import secret_store

	stored, seen = {}, []
	monkeypatch.setattr(secret_store, "set_secret", stored.__setitem__)
	run([action("secret", name="x", mode="set", value="4711"), step(lambda ctx: seen.append(ctx.contains_secret("PIN 4711")))])
	assert stored == {"x": "4711"} and seen == [True]


def test_a_hidden_answer(engine):
	from keycubes.actions.builtins._questions import Form, Question
	from keycubes.model import Action

	ctx = engine.ActionContext(engine._RunState(), Action(type=""), "", 0)
	questions = [Question({"question": "?", "kind": kind, "varName": kind}, str) for kind in ("text", "password")]
	Form(ctx, questions).submit(["visible", "hidden"])
	assert ctx.contains_secret("is hidden") and not ctx.contains_secret("is visible")


@pytest.mark.parametrize("value", ["", "  ", "abc", " 12 \n"])
def test_values_that_are_too_short(engine, value):
	from keycubes.model import Action

	ctx = engine.ActionContext(engine._RunState(), Action(type=""), "", 0)
	ctx.mark_secret(value)
	assert not ctx.contains_secret("abc 12") and ctx._state.secrets.hide("abc 12") == "abc 12"


def test_a_key_of_several_lines(nvda):
	from keycubes.actions.known_secrets import KnownSecrets

	secrets = KnownSecrets()
	secrets.add("{\n  one-long-line\n}\nshort\n")
	assert secrets.hide("at one-long-line: }") == "at ***: }" and not secrets.are_in("{ short }")
	assert secrets.is_one("{\n  one-long-line\n}\nshort") and not secrets.is_one("one-long-line")


def test_a_very_long_text(engine):
	import time

	from keycubes.actions.known_secrets import KnownSecrets

	secrets = KnownSecrets()
	secrets.add(SECRET)
	text = "\\\\%25&amp;+^\n" * 500_000
	started = time.monotonic()
	assert not secrets.are_in(text) and secrets.are_in(text + urllib.parse.quote(SECRET))
	assert time.monotonic() - started < at_most(10)


def test_the_values_are_gone_after_the_run(run, step, nvda, secret):
	from keycubes import history

	kept = []
	run([_read(), step(lambda ctx: kept.append(weakref.ref(ctx._state.secrets))), step(_fail(SECRET))])
	gc.collect()
	assert kept[0]() is None and history.entries()


def test_the_next_run_does_not_know_them(run, step, nvda, secret):
	seen = []
	run([_read()])
	run([step(lambda ctx: seen.append(ctx.contains_secret(SECRET)))])
	assert seen == [False]
