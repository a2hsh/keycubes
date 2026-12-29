"""API.md and the developer guide describe the real interface, and all of their examples run.

Every Python example is run against the real code of Keycubes, with the stand-ins for NVDA in
conftest.py and a few more here. An example that is the same as a file in ``examples`` is run as
that file, inside its add-on.
"""

import dataclasses
import hashlib
import importlib
import inspect
import json
import re
import subprocess
import sys
import types
from pathlib import Path

import pytest
from conftest import PACKAGE_DIR, _module
from keycubes_helpers import action
from test_guide import _HEADING_RE, _bold, _github_anchor, _program_texts, _split

ROOT = PACKAGE_DIR.parents[2]
EXAMPLES = ROOT / "examples"
API, GUIDE = ROOT / "API.md", ROOT / "docs" / "developer-guide.md"
READMES = sorted(EXAMPLES.glob("*/README.md"))
ADD_ONS = sorted(path.parent.name for path in READMES)

_BLOCK_RE = re.compile(r"^```(\w*)\n(.*?)^```$", re.M | re.S)
_CODE_RE = re.compile(r"`([^`\n]+)`")
_DOTTED_RE = re.compile(r"\b(ctx|keycubes|connection|response|error)\.([A-Za-z_]\w*)")


def _read(path: Path) -> str:
	return path.read_text(encoding="utf-8")


def _prose(text: str) -> str:
	return _BLOCK_RE.sub("", text)


def _headings(text: str) -> list[str]:
	return [heading for _marks, heading in _HEADING_RE.findall(_prose(text))]


class Example:
	def __init__(self, path: Path, chapter: str, line: int, code: str) -> None:
		self.place, self.chapter, self.code = "%s, line %d" % (path.name, line), chapter, code
		#: The file in examples that has the same text.
		self.file = next((file for file in EXAMPLES.rglob("*.py") if _read(file) == code), None)


def _examples(path: Path) -> list[Example]:
	text = _read(path)
	found = []
	for match in _BLOCK_RE.finditer(text):
		if match[1] == "python":
			before = text[: match.start()]
			chapters = re.findall(r"^## (.+)$", _BLOCK_RE.sub("", before), re.M)
			found.append(Example(path, chapters[-1] if chapters else "", before.count("\n") + 1, match[2]))
	return found


# ---------------------------------------------------------------------------
# The world the examples run in
# ---------------------------------------------------------------------------
class _Dialog:
	"""A dialog that the user answers at once with ``world.answers``."""

	def __init__(self, world, *args, **options) -> None:
		self._world, self.args, self.options = world, args, options

	def __enter__(self):
		return self

	def __exit__(self, *_error):
		self.Destroy()

	def ShowModal(self):
		self._world.dialogs.append(self)
		result, self._value = self._world.answers.pop(0)
		return result

	def GetValue(self):
		return self._value

	GetSelection = GetValue

	def IsModal(self):
		return False

	def Destroy(self):
		self.destroyed = True


class _Button(tuple):
	def __new__(cls, name, options=()):
		return super().__new__(cls, (name, dict(options)))

	def _replace(self, **options):
		return _Button(self[0], options)


@pytest.fixture
def world(nvda, engine, server, monkeypatch):
	"""Keycubes under the name it has in NVDA, and what else the examples use of NVDA."""
	import keycubes
	from keycubes import api, config, credential_manager
	from keycubes.model import Store

	before = set(sys.modules)
	vault = {"Keycubes/notes": "NOTES-KEY", "Keycubes/weather": "WEATHER-KEY"}
	world = types.SimpleNamespace(answers=[], dialogs=[], nvda=nvda, api=api, server=server, vault=vault, store=Store())
	config.get_store()
	monkeypatch.setattr(config, "_store", world.store)
	monkeypatch.setattr(credential_manager, "read", vault.get)
	monkeypatch.setattr(
		credential_manager, "list_all", lambda: [credential_manager.CredentialInfo(name, "") for name in vault]
	)

	_module("globalPlugins").__path__ = []
	monkeypatch.setitem(sys.modules, "globalPlugins.keycubes", keycubes)
	monkeypatch.setitem(sys.modules, "globalPlugins.keycubes.api", api)
	handler = type("GlobalPlugin", (), {"terminate": lambda self: None})
	_module("globalPluginHandler", GlobalPlugin=handler)
	_module(
		"characterProcessing",
		getCharacterDescription=lambda language, letter: {"a": ["Alfa"], "b": ["Bravo"]}.get(letter),
	)
	_module("controlTypes", Role=types.SimpleNamespace(BUTTON="button", LINK="link"))
	names = types.SimpleNamespace(YES="yes", NO="no")
	_module(
		"gui.message",
		MessageDialog=lambda *args, **options: _Dialog(world, *args, **options),
		DialogType=types.SimpleNamespace(WARNING="warning"),
		DefaultButton=types.SimpleNamespace(YES=_Button("yes"), NO=types.SimpleNamespace(value=_Button("no"))),
		ReturnCode=names,
	)
	wx = sys.modules["wx"]
	wx.ID_OK, wx.ID_CANCEL = "ok", "cancel"
	wx.TextEntryDialog = wx.SingleChoiceDialog = wx.MessageDialog = lambda *args: _Dialog(world, *args)
	conf = type("Conf", (dict,), {"spec": {}})()
	conf["myAddon"] = {"city": ""}
	monkeypatch.setattr(sys.modules["config"], "conf", conf)
	yield world
	for name in set(sys.modules) - before:
		if not name.startswith("keycubes"):
			del sys.modules[name]


def _import_add_on(name: str):
	"""The package of an example, as NVDA imports it."""
	sys.modules["globalPlugins"].__path__ = [str(EXAMPLES / name / "addon" / "globalPlugins")]
	return importlib.import_module("globalPlugins." + name)


def _run_examples(world, path: Path) -> list[tuple[Example, dict]]:
	"""Run the examples of a document. Those of one chapter of the guide share their names. Returns
	the names that exist after each."""
	import builtins

	spaces: dict = {}
	ran = []
	for example in _examples(path):
		if example.file is not None:
			continue  # see test_the_example_add_ons and test_the_tests_of_the_guide
		key = example.chapter if path == GUIDE else example.place
		space = spaces.setdefault(
			key, {"keycubes": world.api, "_": builtins._, "ngettext": builtins.ngettext, "__name__": "example"}
		)
		exec(compile(example.code, example.place, "exec"), space)
		ran.append((example, dict(space)))
	return ran


def _action_types(world, ran) -> dict:
	"""``{id: class}`` of the actions in the examples."""
	return {
		value.id: value
		for _example, space in ran
		for value in space.values()
		if isinstance(value, type) and issubclass(value, world.api.KeycubesAction) and value.id
	}


@pytest.fixture(params=[API, GUIDE], ids=["reference", "guide"])
def document(request) -> Path:
	return request.param


# ---------------------------------------------------------------------------
# The examples
# ---------------------------------------------------------------------------
def test_examples_have_what_every_action_needs(world, document):
	ids: list = []
	for _example, space in _run_examples(world, document):
		found = _action_types(world, [(None, space)]).values()
		ids += {action_type.id for action_type in found} - set(ids)
		for action_type in found:
			names = [field.name for field in action_type.fields]
			assert action_type.displayName and action_type.id.count(".") == 1, action_type.id
			assert len(set(names)) == len(names) and action_type.mainField in ["", *names], action_type.id
			assert bool(action_type.mainField) <= action_type.consumesInput, action_type.id
			assert action_type.run is not world.api.KeycubesAction.run, action_type.id
			for field in action_type.fields:
				if field.kind == "choice":
					assert field.default in [value for value, _label in field.choices], action_type.id
	assert ids


#: The actions in the examples that a test below runs. Every one of them has to be here.
_TESTED: set = set()


def _tests(*ids):
	_TESTED.update(ids)
	return lambda function: function


@pytest.fixture
def use(world, run):
	"""Run one action of a document as a workflow; returns its result, and lets a test look at it."""
	registered = set()

	def _use(document, id, _before=(), **params):
		if document not in registered:
			registered.add(document)
			for action_type in _action_types(world, _run_examples(world, document)).values():
				world.api.register_action(action_type)
		world.nvda.spoken.clear()
		run([*_before, action(id, **params), action("announce", message="={previous}")])
		error = next((text for text in world.nvda.spoken if text.startswith("Error in")), None)
		if error:
			return error.partition(": ")[2]
		return next((text[1:] for text in world.nvda.spoken if text.startswith("=")), None)

	return _use


def test_every_example_action_is_tested(world):
	ids = {id for path in (API, GUIDE) for id in _action_types(world, _run_examples(world, path))}
	assert ids == _TESTED


def _result(text):
	return action("setVariable", name="text", value=text)


@_tests("myAddon.greet", "myAddon.twice", "myAddon.row", "myAddon.makeTable", "myAddon.case", "myAddon.compare", "myAddon.convert", "myAddon.searchAddress", "myAddon.endIfEmpty")
def test_reference_actions(world, use, nvda):
	assert use(API, "myAddon.greet", who="Sara") == "Hello, Sara"
	assert use(API, "myAddon.greet", [_result("Omar")]) == "Hello, Omar"
	nested = action("myAddon.twice")
	nested.children["body"] = [action("announce", message="inside")]
	use(API, "announce", [nested], message="x")
	assert nvda.spoken.count("inside") == 2
	assert "inside the action" in use(API, "myAddon.row")
	nested.children["body"] += [action("myAddon.endIfEmpty", text="{x}"), action("announce", message="not empty")]
	use(API, "announce", [nested], message="x")
	assert nvda.spoken.count("inside") == 1 and "not empty" not in nvda.spoken and "x" in nvda.spoken
	nested.children["body"][1] = action("stopWorkflow", operation="nextRound")
	use(API, "announce", [nested], message="x")
	assert nvda.spoken.count("inside") == 2 and "not empty" not in nvda.spoken
	assert use(API, "myAddon.endIfEmpty") == "This action is not inside a repetition."
	table = action("myAddon.makeTable")
	table.children["rows"] = [action("myAddon.row", name="a", value="{date}"), action("announce"), action("myAddon.row", name="b")]
	assert re.fullmatch(r"a\t[\d-]{10}\nb\t", use(API, "setVariable", [table], name="t", value="{previous}"))
	compare = action("myAddon.compare", text="2")
	compare.children["cases"] = [action("myAddon.case", value=value) for value in ("1", "2", "2")]
	for number, case in enumerate(compare.children["cases"]):
		case.children["body"] = [action("announce", message="case %d" % number)]
	use(API, "announce", [compare], message="x")
	assert [text for text in nvda.spoken if text.startswith("case")] == ["case 1"]
	assert "inside the action" in use(API, "myAddon.case")
	assert use(API, "myAddon.convert", text="a\nb", separator="ignored") == "A\nB"
	assert use(API, "myAddon.convert", text="a\nb", how="join", separator="+") == "a+b"
	nvda.selection = "a&b c"
	assert use(API, "myAddon.searchAddress") == "https://example.com/?q=a%26b%20c"


@_tests("myAddon.askForNumber", "myAddon.signature", "myAddon.runTwoWorkflows", "myAddon.isPageOnline")
def test_reference_actions_that_need_the_user_or_the_web(world, use, nvda, server):
	from keycubes.model import Category, Workflow

	world.answers[:] = [("ok", "2.50"), ("cancel", ""), ("ok", "many")]
	assert use(API, "myAddon.askForNumber") == "2.5"
	assert world.dialogs[0].args[1:] == ("Number:", "Test") and world.dialogs[0].destroyed
	assert use(API, "myAddon.askForNumber") is None and "Test done" not in nvda.spoken
	assert "could not convert" in use(API, "myAddon.askForNumber")
	nvda.accepts = lambda: True
	world.answers[:] = [("ok", "Sara")]
	assert use(API, "myAddon.signature") == "Sara"
	assert nvda.questions == [("Test", "Do you want to type your name?")]
	one, two = (Workflow(name=name, actions=[action("announce", message=name)]) for name in ("one", "two"))
	world.store.categories.append(Category(workflows=[one, two]))
	use(API, "myAddon.runTwoWorkflows", first=one.id, second=two.id)
	assert nvda.spoken[1:3] == ["one", "two"]
	assert "does not exist" in use(API, "myAddon.runTwoWorkflows", first=one.id, second="gone")
	server.routes["/gone"] = (404, {}, b"")
	assert use(API, "myAddon.isPageOnline", address=server.url) == "The page is there: %s/" % server.url
	assert use(API, "myAddon.isPageOnline", address=server.url + "/gone") == "The page does not exist."


@_tests("myAddon.backup", "myAddon.countWords")
def test_reference_actions_meanwhile(world, use, nvda):
	world.answers[:] = [("ok", None)]
	assert use(API, "myAddon.countWords", text="one two") == "2" and not world.dialogs
	assert use(API, "myAddon.countWords", text="one two", window=True) == "2"
	assert world.dialogs[0].args[1:] == ("2", "Test")
	backup = action("myAddon.backup")
	backup.children = {"steps": [action("announce", message="step")], "report": [action("wait", length=60, unit="minutes")]}
	use(API, "announce", [backup], message="x")
	assert nvda.spoken[1:3] == ["step", "x"]


def test_starting_a_workflow_by_name(world, engine, nvda):
	from keycubes.model import Category, Workflow

	(run_by_name,) = [space["run_by_name"] for _e, space in _run_examples(world, API) if "run_by_name" in space]
	workflow = Workflow(name="Mine", actions=[action("announce", message="hi")])
	world.store.categories.append(Category(workflows=[workflow]))
	assert not run_by_name("Other") and run_by_name("Mine")
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	assert nvda.spoken == ["Running Mine", "hi", "Mine done"]


@_tests("myAddon.shorten", "myAddon.repeatText", "myAddon.dayOfWeek", "myAddon.fillTemplate", "myAddon.spell")
def test_guide_actions(world, use, nvda):
	assert use(GUIDE, "myAddon.shorten", text="abcdefghij", length=6) == "abc..."
	assert use(GUIDE, "myAddon.shorten", text="abcdefghij", length=6, cut="start", mark=False) == "efghij"
	assert use(GUIDE, "myAddon.shorten", text="abcdefghij", length=0, mark=False) == ""
	assert use(GUIDE, "myAddon.shorten", text="abc") == "abc"
	assert use(GUIDE, "myAddon.repeatText", text="a", times=3, separator="-") == "aaa"
	assert use(GUIDE, "myAddon.repeatText", text="a", times=3, separate=True, separator="-") == "a-a-a"
	assert use(GUIDE, "myAddon.dayOfWeek", date="2026-12-31") == "Thursday"
	assert use(GUIDE, "myAddon.dayOfWeek", date="my secret") == "This is not a date in the form 2026-12-31."
	assert "my secret" not in repr(nvda.log.records)
	nvda.selection = 'say "hi"\n'
	assert json.loads(use(GUIDE, "myAddon.fillTemplate", template='{"text": "{selectedText}"}')) == {"text": 'say "hi"\n'}
	assert use(GUIDE, "myAddon.spell", text="Ab1") == "Alfa, Bravo, 1"
	assert "too long" in use(GUIDE, "myAddon.spell", text="a" * 101)


@_tests("myAddon.listButtons")
def test_guide_reads_the_screen(world, use, nvda, monkeypatch):
	import threading

	class Object:
		def __init__(self, role, name, *children, gone=False):
			self.role, self._name, self._gone, self.next = role, name, gone, None
			self.firstChild = children[0] if children else None
			for one, other in zip(children, children[1:], strict=False):
				one.next = other

		@property
		def name(self):
			assert threading.current_thread() is threading.main_thread()
			if self._gone:
				raise RuntimeError
			return self._name

	many = [Object("button", "b%d" % n) for n in range(3000)]
	window = Object("window", "W", Object("button", "gone", gone=True), Object("pane", "", *many), Object("link", "L"))
	window.next = Object("button", "in another window")
	monkeypatch.setattr(sys.modules["api"], "getForegroundObject", lambda: window)
	assert use(GUIDE, "myAddon.listButtons").splitlines() == ["b%d" % n for n in range(3000)]


@_tests("myAddon.pickLine", "myAddon.deleteFile")
def test_guide_asks_the_user(world, use, nvda, tmp_path):
	world.answers[:] = [("ok", 1), ("cancel", 0)]
	assert use(GUIDE, "myAddon.pickLine", text="one\ntwo") == "two"
	assert world.dialogs[0].args[1:] == ("Lines:", "Test", ["one", "two"])
	assert use(GUIDE, "myAddon.pickLine", text="one") is None and nvda.spoken == ["Running Test"]
	victim = tmp_path / "victim.txt"
	victim.write_text("x")
	world.answers[:] = [("no", None), ("yes", None)]
	use(GUIDE, "myAddon.deleteFile", path=str(victim))
	assert victim.exists() and "Test done" not in nvda.spoken
	question, buttons = world.dialogs[-1].args[1], world.dialogs[-1].options["buttons"]
	assert "victim.txt" in question and buttons[1] == ("no", {"defaultFocus": True, "fallbackAction": True})
	use(GUIDE, "myAddon.deleteFile", path=str(victim))
	assert not victim.exists() and nvda.spoken[-1] == "Test done"
	assert use(GUIDE, "myAddon.deleteFile", path=str(victim)) == "There is no such file."


def test_a_dialog_can_end_the_workflow_or_fail(world, run, nvda):
	def action_with(read):
		def run_it(self, ctx, params, input):
			return ctx.show_dialog(lambda parent: _Dialog(world, parent), lambda dialog, result: read(ctx))

		members = {"id": "test.dialog", "displayName": "Dialog", "run": run_it}
		return world.api.register_action(type("Dialog", (world.api.KeycubesAction,), members))

	world.answers[:] = [("ok", ""), ("ok", "")]
	ends = action_with(lambda ctx: ctx.cancel())
	assert run([action("test.dialog")]) == ["Running Test"] and world.dialogs[0].destroyed
	world.api.unregister_action(ends)
	action_with(lambda ctx: {}["x"])
	assert run([action("test.dialog")])[-1] == "Error in Dialog: 'x'"


@_tests("myAddon.convertToUtf8", "myAddon.checksum", "myAddon.copyFolder", "myAddon.useTemplate")
def test_guide_works_with_files(world, use, nvda, tmp_path):
	old = tmp_path / "old.txt"
	old.write_bytes("سلام\r\n".encode("cp1256"))
	copy = use(GUIDE, "myAddon.convertToUtf8", path='"%s"' % old, encoding="cp1256")
	assert Path(copy).read_bytes() == "سلام\r\n".encode() and Path(copy).name == "old (UTF-8).txt"
	assert "already" in use(GUIDE, "myAddon.convertToUtf8", path=str(old))
	assert "full path" in use(GUIDE, "myAddon.convertToUtf8", path="old.txt")
	assert use(GUIDE, "myAddon.checksum", path=copy) == hashlib.sha256(Path(copy).read_bytes()).hexdigest()
	assert use(GUIDE, "myAddon.checksum", path=str(tmp_path / "secret")).startswith("The file cannot be read: ")
	assert "secret" not in repr(nvda.spoken)

	source, target = tmp_path / "a & b", tmp_path / "copy of it"
	(source / "deep").mkdir(parents=True)
	(source / "deep" / "x.txt").write_text("hi")
	use(GUIDE, "myAddon.copyFolder", source=str(source), target=str(target))
	assert (target / "deep" / "x.txt").read_text() == "hi" and nvda.spoken[-1] == "Test done"
	assert "full paths" in use(GUIDE, "myAddon.copyFolder", source="a", target=str(target))

	(tmp_path / "Greeting.txt").write_text("Dear {input}", encoding="utf-8")
	assert use(GUIDE, "myAddon.useTemplate", folder=str(tmp_path), name="Greeting") == "Dear {input}"
	assert "no such template" in use(GUIDE, "myAddon.useTemplate", folder=str(source), name="..\\Greeting")
	templates = world.api.get_action("myAddon.useTemplate")
	assert templates.suggestions("name", {"folder": str(tmp_path)}) == ["Greeting", "old", "old (UTF-8)"]
	assert templates.suggestions("name", {"folder": "{x}"}) == []


def test_replacing_a_file(world, tmp_path, monkeypatch):
	import os

	(replace_file,) = {space["replace_file"] for _e, space in _run_examples(world, GUIDE) if "replace_file" in space}
	path = tmp_path / "x"
	replace_file(str(path), b"one")
	replace_file(str(path), b"two")
	monkeypatch.setattr(os, "replace", lambda *_paths: pytest.fail("no"))
	with pytest.raises(BaseException, match="no"):
		replace_file(str(path), b"three")
	assert path.read_bytes() == b"two" and [p.name for p in tmp_path.iterdir() if p.is_file() and p.suffix != ".json"] == ["x"]


def test_long_work_can_be_stopped(world, engine, nvda, tmp_path, monkeypatch):
	"""Each of the three ways of waiting ends when the user stops the workflow."""
	import socket
	import threading

	from keycubes.model import Workflow

	for action_type in _action_types(world, _run_examples(world, GUIDE)).values():
		world.api.register_action(action_type)
	started, release = threading.Event(), threading.Event()
	monkeypatch.setattr(socket, "gethostbyname", lambda name: (started.set(), release.wait(5)))

	class Endless:
		pid, returncode, killed = 1, None, False

		def __init__(self, *_args, **_options):
			started.set()

		def poll(self):
			return None

		def kill(self):
			Endless.killed = True

	monkeypatch.setattr(subprocess, "Popen", Endless)
	digest = types.SimpleNamespace(update=lambda part: (started.set(), release.wait(0.05)))
	monkeypatch.setattr(hashlib, "sha256", lambda: digest)
	big = tmp_path / "big"
	big.write_bytes(bytes(100 * 1024 * 1024))
	for step in (
		action("myAddon.findAddress", name="x"),
		action("myAddon.copyFolder", source=str(tmp_path), target=str(tmp_path / "t")),
		action("myAddon.checksum", path=str(big)),
	):
		started.clear()
		workflow = Workflow(name="Long", actions=[step])
		engine.run_workflow(workflow)
		nvda.pump_until(started.is_set)
		engine.cancel_all()
		nvda.pump_until(lambda run=workflow.id: not engine.is_running(run), timeout=2)
	release.set()
	assert Endless.killed and set(nvda.spoken) == {"Running Long"}


@_tests("myAddon.findAddress", "myAddon.forEachParagraph", "myAddon.stayAwake", "myAddon.homeCity")
def test_guide_other_actions(world, use, nvda, monkeypatch):
	assert use(GUIDE, "myAddon.findAddress", name="127.0.0.1") == "127.0.0.1"
	assert "no computer" in use(GUIDE, "myAddon.findAddress", name="." * 300)
	each = action("myAddon.forEachParagraph", text="one\n\ntwo\n")
	each.children["body"] = [action("announce", message="{paragraph}")]
	use(GUIDE, "announce", [each], message="x")
	assert nvda.spoken[1:3] == ["one", "two"]
	assert world.api.get_action("myAddon.forEachParagraph").produced_vars({}) == ["paragraph"]

	(space,) = [s for e, s in _run_examples(world, GUIDE) if e.chapter == "Changing something for a while"]
	states = []
	fake = types.SimpleNamespace(SetThreadExecutionState=lambda flags: states.append(flags.value))
	awake = world.api.get_action("myAddon.stayAwake")
	monkeypatch.setitem(type(awake).run.__globals__, "_kernel32", fake)
	assert space["KEEP"] == 0x80000000
	use(GUIDE, "myAddon.stayAwake", [action("myAddon.stayAwake")])
	assert states == [0x80000001, 0x80000001, 0x80000000]

	assert "city" in sys.modules["config"].conf.spec["myAddon"]
	nvda.accepts, world.answers[:] = lambda: True, [("cancel", ""), ("ok", " Jeddah ")]
	assert use(GUIDE, "myAddon.homeCity") is None
	assert use(GUIDE, "myAddon.homeCity") == "Jeddah" == use(GUIDE, "myAddon.homeCity")


@_tests("myAddon.sendNote", "myAddon.translateText")
def test_guide_uses_the_web(world, use, nvda, server, monkeypatch):
	from keycubes.model import Service

	use(GUIDE, "announce", message="")
	send = type(world.api.get_action("myAddon.sendNote")).run.__globals__
	assert send["ADDRESS"].startswith("https://notes.example/")
	monkeypatch.setitem(send, "ADDRESS", server.url + "/notes")
	server.routes["/notes"] = b'{"link": "https://notes.example/1"}'
	note = {"note": "Buy milk", "key": "{secret:notes}"}
	assert use(GUIDE, "myAddon.sendNote", **note) == "https://notes.example/1"
	assert server.requests[-1].headers["Authorization"] == "Bearer NOTES-KEY"
	assert json.loads(server.requests[-1].body) == {"text": "Buy milk"}
	server.routes["/notes"] = (400, {}, b"Not accepted: Buy milk with NOTES-KEY")
	assert use(GUIDE, "myAddon.sendNote", **note) == "The server answered 400 Bad Request: Not accepted: *** with ***"
	server.routes["/notes"] = b"[]"
	assert "could not be read" in use(GUIDE, "myAddon.sendNote", **note)

	spaces = [space for example, space in _run_examples(world, GUIDE) if example.chapter == "A kind of service"]
	world.api.unregister_action(world.api.get_action("myAddon.translateText"))
	spaces[-1]["register"]()
	service = Service("Mine", "myAddon.service", server.url, key="notes", models={"myAddon.translate": "large"})
	world.store.services.append(service)
	server.routes["/translate"] = json.dumps({"translation": "مرحبا"}).encode()
	assert use(GUIDE, "myAddon.translateText", text="Hello", language="ar") == "مرحبا"
	assert json.loads(server.requests[-1].body) == {"model": "large", "text": "Hello", "to": "ar"}
	assert _models(world, nvda, service, "myAddon.translate") == ["b", "a"]
	spaces[-1]["unregister"]()
	assert world.api.get_action("myAddon.translateText") is None


def _models(world, nvda, service, capability):
	"""What ``list_models`` gives, and that ``test`` works."""
	from keycubes import services
	from keycubes.background import Task
	from keycubes.service_models import load_models

	world.server.routes["/models"] = b'[{"name": "b"}, {"name": "a"}]'
	kind, box = services.kind_of(service), []
	to = services.connect(service, capability)

	def work(task):
		services.call_kind(kind.test, task, to)
		return load_models(task, kind, to, capability).suited if kind.list_models else None

	Task(work, lambda *result: box.append(result))
	nvda.pump_until(lambda: box)
	assert box[0][1] is None and world.server.requests[0 if not kind.list_models else -2].path.endswith("/account")
	return box[0][0]


# ---------------------------------------------------------------------------
# The files in examples
# ---------------------------------------------------------------------------
def test_the_documents_have_the_files_of_the_examples():
	shown = {example.file for path in (API, GUIDE) for example in _examples(path) if example.file is not None}
	files = {file for file in EXAMPLES.rglob("*.py")}
	# __init__.py is the same in all of them.
	assert {_read(file) for file in files} == {_read(file) for file in shown}
	(manifest,) = [code for language, code in _BLOCK_RE.findall(_read(GUIDE)) if language == "ini"]
	assert manifest == _read(EXAMPLES / "readingTime" / "addon" / "manifest.ini")
	commands = [code for language, code in _BLOCK_RE.findall(_read(GUIDE)) if language == "bat"]
	readme = _BLOCK_RE.findall(_read(EXAMPLES / "readingTime" / "README.md"))
	assert readme == [("bat", commands[0])]


@pytest.mark.parametrize("name", ADD_ONS)
def test_the_manifests(name):
	text = _read(EXAMPLES / name / "addon" / "manifest.ini")
	values = dict(re.findall(r'^(\w+) = "*(.+?)"*$', text, re.M))
	assert values["name"] == name and values["summary"] and values["description"] and values["author"]
	assert values["minimumNVDAVersion"] == "2026.1" <= values["lastTestedNVDAVersion"]
	assert (EXAMPLES / name / "addon" / "globalPlugins" / name / "__init__.py").exists()


@pytest.mark.parametrize("name", ADD_ONS)
def test_the_example_add_ons_come_and_go(world, name):
	before = world.api.all_actions()
	plugin = _import_add_on(name).GlobalPlugin()
	added = [action_type.id for action_type in world.api.all_actions()[len(before) :]]
	assert added and all(id.startswith(name + ".") for id in added)
	plugin.terminate()
	assert world.api.all_actions() == before


@pytest.mark.parametrize("name", ADD_ONS)
@pytest.mark.parametrize("version", [None, 2])
def test_the_example_add_ons_without_a_fitting_keycubes(world, monkeypatch, name, version):
	before = world.api.all_actions()
	if version is None:
		monkeypatch.setitem(sys.modules, "globalPlugins.keycubes.api", None)
	else:
		monkeypatch.setattr(world.api, "API_VERSION", version)
	_import_add_on(name).GlobalPlugin().terminate()
	assert world.api.all_actions() == before and "globalPlugins.%s.actions" % name not in sys.modules


def test_reading_time(world, run, nvda):
	_import_add_on("readingTime").GlobalPlugin()
	nvda.selection = "one two three"
	steps = [action("readingTime.estimate", speed=2), action("announce")]
	assert run(steps, inputChain=["selection"])[1] == "2 minutes"
	assert "must be 1 or more" in run([action("readingTime.estimate", text="a", speed=0)])[-1]


def test_weatherly(world, run, nvda, server):
	from keycubes.model import Service

	_import_add_on("weatherly").GlobalPlugin()
	service = Service("Mine", "weatherly.service", server.url, key="weather")
	world.store.services.append(service)
	server.routes["/forecast"] = b'{"forecast": "Sunny"}'
	steps = [action("weatherly.getForecast", city="Riyadh"), action("announce", message="{previous}")]
	assert run(steps)[1] == "Sunny"
	assert server.requests[-1].headers["X-Weatherly-Key"] == "WEATHER-KEY"
	server.routes["/forecast"] = b"{}"
	assert "could not be read" in run(steps)[-1]
	server.requests.clear()
	assert _models(world, nvda, service, "weatherly.forecast") is None


def test_the_tests_of_the_example():
	folder = EXAMPLES / "readingTime"
	command = [sys.executable, "-B", "-m", "unittest", "discover", "tests"]
	result = subprocess.run(command, cwd=folder, capture_output=True, text=True, timeout=60)
	assert result.returncode == 0 and "Ran 4 tests" in result.stderr, result.stderr


# ---------------------------------------------------------------------------
# The reference has every name, and no other
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def reference() -> str:
	return _read(API)


def _section(text: str, *path: str) -> str:
	"""What is under a heading, given with the headings around it."""
	for level, heading in enumerate(path, 2):
		text = _split(text, level)[heading]
	return text


def _first_cells(section: str) -> list[str]:
	"""The code in the first cell of each row of the tables in a section."""
	return re.findall(r"^\| `(.+?)` \|", section, re.M)


def _listed(section: str) -> list[str]:
	"""The code at the start of each item of the lists in a section."""
	return re.findall(r"^- `(.+?)`: ", section, re.M)


def _public(cls: type) -> set[str]:
	return {name for name in dir(cls) if not name.startswith("_")}


def _own_part(section: str) -> str:
	"""A section without those inside it."""
	return re.split(r"^#", section, maxsplit=1, flags=re.M)[0]


def test_all_names(world, reference):
	assert _first_cells(_section(reference, "All names")) == world.api.__all__
	assert all(hasattr(world.api, name) for name in world.api.__all__)
	headings = {*_headings(reference), "API_VERSION", "CHAT"}
	assert set(world.api.__all__) <= headings
	defined = {name for name in vars(world.api) if not name.startswith("_")} - set(world.api.__all__)
	assert defined == {"annotations", "Workflow"}, "a name in api.py that is not public needs an underscore"


def test_members_of_actions(world, reference):
	section = _section(reference, "KeycubesAction")
	documented = {*_first_cells(_split(section, 3)["Attributes"]), *_split(section, 3)} - {"Attributes"}
	assert documented == _public(world.api.KeycubesAction)
	for name in _first_cells(_split(section, 3)["Attributes"]):
		(default,) = re.findall(r"^\| `%s` \| `(.+?)` \|" % name, section, re.M)
		assert json.dumps(getattr(world.api.KeycubesAction, name)).capitalize() == default.capitalize(), name


def test_members_of_the_context(world, reference):
	section = _section(reference, "ActionContext")
	documented = [heading for heading in _headings(section) if heading.startswith("ctx.")]
	assert len(set(documented)) == len(documented)
	# inserted_values is set for each instance.
	assert set(documented) == {"ctx." + name for name in _public(world.api.ActionContext) | {"inserted_values"}}


def test_members_of_the_other_classes(world, reference):
	from keycubes.actions.builtins._web import Response
	from keycubes.services import Connection

	api = world.api

	def names(cls):
		return [field.name for field in dataclasses.fields(cls)]

	assert sorted(_listed(_own_part(_section(reference, "Field")))) == sorted(names(api.Field))
	assert _listed(_section(reference, "FormState")) == names(api.FormState)
	assert _listed(_section(reference, "Services", "Capability")) == names(api.Capability)
	kinds = _section(reference, "Services", "ServiceKind")
	assert set(_first_cells(kinds)) == _public(api.ServiceKind)
	for name in _first_cells(kinds):
		(default,) = re.findall(r"^\| `%s` \| `(.+?)` \|" % name, kinds, re.M)
		assert repr(getattr(api.ServiceKind, name)).replace("'", '"') == default
	connection = _section(reference, "Services", "Using a service in an action", "A connection")
	assert sorted(_first_cells(connection)) == sorted(Connection._fields)
	members = [name.removeprefix("response.").removesuffix("()") for name in _first_cells(_section(reference, "Web requests", "fetch"))]
	assert sorted(members) == sorted([*Response._fields, "text"])
	error = api.WebError("x")
	assert _listed(_section(reference, "Web requests", "WebError")) == ["error." + name for name in vars(error)]
	assert _listed(_section(reference, "SetupNeeded")) == ["message", "question", "show(parent)"]


def test_kinds_of_fields(world, reference):
	from keycubes.action_draft import takes_variables

	section = _section(reference, "Field", "Kinds of fields")
	kinds = [kind.strip('"') for kind in _first_cells(section)]
	assert kinds == ["text", "multiline", "path", "choice", "bool", "int", "count", "workflow", "category"]
	taking = [kind for kind in kinds if takes_variables(world.api.Field("x", "X", kind))]
	assert "- The kinds %s and %s take placeholders." % (
		", ".join('`"%s"`' % kind for kind in taking[:-1]), '`"%s"`' % taking[-1]
	) in section  # fmt: skip


def _signature(function) -> str:
	"""The arguments of a function as the reference writes them."""
	texts, only_names = [], False
	for parameter in inspect.signature(function).parameters.values():
		if parameter.kind is parameter.KEYWORD_ONLY and not only_names:
			only_names = True
			texts.append("*")
		text = ("*" if parameter.kind is parameter.VAR_POSITIONAL else "") + parameter.name
		if parameter.default is not parameter.empty:
			# "{}" or "set()" for one that is made for each instance.
			made = "factory" in repr(parameter.default) and function.__dataclass_fields__[parameter.name].default_factory()
			default = repr(parameter.default if made is False else made).replace("'", '"')
			text += "=" + default
		texts.append(text)
	return ", ".join(texts)


def test_signatures(world, reference):
	from keycubes import services

	api = world.api
	kind = type(services.KINDS["openai"])
	parts = re.split(r"^#+ (.+)$", _BLOCK_RE.sub("", reference), flags=re.M)
	checked = set()
	for heading, text in zip(parts[1::2], parts[2::2], strict=True):
		written = re.match(r"\n\n`(?:ctx\.)?%s\((.*)\)`\n" % re.escape(heading.removeprefix("ctx.")), text)
		if heading.startswith("ctx."):
			member = getattr(api.ActionContext, heading[4:], None)
			function, skip = (member if callable(member) else None), "self, "
		elif heading in ("list_models", "test"):
			function, skip = getattr(kind, heading), ""
		elif heading in api.__all__:
			function, skip = getattr(api, heading), ""
		else:
			function, skip = getattr(api.KeycubesAction, heading, None), ""
		if not callable(function):
			assert not written, heading
			continue
		if heading in ("KeycubesAction", "ActionContext", "ServiceKind"):
			assert not written, heading
			continue
		expected = _signature(function)
		assert written and written[1] == expected.removeprefix(skip).removeprefix("self" if skip else ""), heading
		checked.add(heading)
	assert {"fetch", "Field", "run", "ctx.speak", "ctx.sleep", "run_workflow", "SetupNeeded", "test"} <= checked


def _known_names(world) -> dict[str, set]:
	from keycubes.actions.builtins._web import Response
	from keycubes.services import Connection

	return {
		"ctx": _public(world.api.ActionContext) | {"inserted_values", "name"},
		"keycubes": set(world.api.__all__) | {"api"},
		"connection": set(Connection._fields),
		"response": _public(Response),
		"error": {"status", "detail"},
	}


@pytest.mark.parametrize("path", [API, GUIDE, *READMES], ids=lambda path: path.name)
def test_every_name_in_the_text_exists(world, path):
	known = _known_names(world)
	unknown = {
		"%s.%s" % found
		for code in _CODE_RE.findall(_prose(_read(path)))
		for found in _DOTTED_RE.findall(code.replace("globalPlugins.keycubes", "keycubes"))
		if found[1] not in known[found[0]]
	}
	assert not unknown


# ---------------------------------------------------------------------------
# The text
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("path", [API, GUIDE], ids=lambda path: path.name)
def test_what_is_in_bold_is_a_text_of_the_program(engine, path):
	terms = {
		"main thread", "workflow thread", "capability", "kind of service", "action",  # explained there
		"Reading time", "Words per minute", "Weatherly", "Keycubes...", "Browse for", "Service",
	}  # fmt: skip
	text = _prose(_read(path))
	if path == GUIDE:
		text = text.partition("## The mistakes that cost the most")[0]  # where each item begins in bold
	assert sorted(set(_bold(text)) - _program_texts() - terms) == []


#: Where the documents link to. Each has been opened once.
_SITES = (
	"https://github.com/a2hsh/keycubes/",
	"https://github.com/nvaccess/AddonTemplate",
	"https://github.com/nvaccess/addon-datastore/blob/master/docs/submitters/submissionGuide.md",
	"https://github.com/nvdaaddons/DevGuide/wiki/NVDA-Add-on-Development-Guide",
)


@pytest.mark.parametrize("path", [API, GUIDE, *READMES], ids=lambda path: path.parent.name + "/" + path.name)
def test_links(path):
	for address in re.findall(r"\]\((.+?)\)", _prose(_read(path))):
		if "://" in address:
			assert address.startswith(_SITES), address
			continue
		file, _mark, anchor = address.partition("#")
		target = (path.parent / file).resolve() if file else path
		assert target.is_file(), address
		if anchor:
			assert anchor in [_github_anchor(heading) for heading in _headings(_read(target))], address


@pytest.mark.parametrize("path", [API, GUIDE], ids=lambda path: path.name)
def test_structure(path):
	text = _prose(_read(path))
	levels = [len(marks) for marks, _heading in _HEADING_RE.findall(text)]
	assert levels.count(1) == 1 and all(b <= a + 1 for a, b in zip(levels, levels[1:], strict=False))
	anchors = [_github_anchor(heading) for heading in _headings(text)]
	assert len(set(anchors)) == len(anchors)
	chapters = _split(text, 2)
	assert re.findall(r"^- \[(.+?)\]", chapters.pop("Contents"), re.M) == list(chapters)


@pytest.mark.parametrize("path", [API, GUIDE, *READMES], ids=lambda path: path.parent.name + "/" + path.name)
def test_style(path):
	text = _read(path)
	assert not re.search("[—–«»“”’…]", text)
	assert {language for language, _code in _BLOCK_RE.findall(text)} <= {"python", "ini", "bat"}
	assert not re.search(r"\b(?:simply|easily|powerful|new|now)\b", _prose(text).replace("Run now", "").replace("/new/", ""), re.I)
