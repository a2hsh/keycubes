"""Type text: where it may insert a text, typing, and pasting with what comes back on the clipboard.

The clipboard, the keyboard and the control with the focus are stand-ins. No test touches those of the user.
"""

import contextlib
import ctypes
import sys
import threading
import time
import types

import pytest
from keycubes_helpers import action

TEXT, DIB, FILES, LOCALE, DIBV5, BITMAP = 13, 8, 15, 16, 17, 2
NAMES = [
	"ExcludeClipboardContentFromMonitorProcessing",
	"CanIncludeInClipboardHistory",
	"CanUploadToCloudClipboard",
	"KeycubesPastedText",
	"DataObject",
	"Ole Private Data",
	"FileGroupDescriptorW",
	"HTML Format",
]
KEEP_OUT, HISTORY, CLOUD, OURS, LINK, _OLE, VIRTUAL, HTML = range(0xC001, 0xC001 + len(NAMES))
NO = b"\0" * 4
#: What comes back is in the history already.
MARKS = {HISTORY: NO, CLOUD: NO}


def _text(text):
	return (text + "\0").encode("utf-16-le")


class Clipboard:
	"""The clipboard of Windows as ``{format: data}``. ``None`` is data that the program does not give."""

	def __init__(self):
		self.content = {TEXT: _text("old")}
		self.number = 1
		self.open_in = None  # a thread
		self.busy = 0  # so many attempts to open it fail
		self.refused = ()  # formats that Windows does not take
		self.reads = 0
		self.hangs = None  # an event for which a program lets everybody wait who asks for its data

	@contextlib.contextmanager
	def open(self, window):
		on_main = threading.current_thread() is threading.main_thread()
		assert window == (1 if on_main else None)
		if self.busy or self.open_in:
			self.busy = max(0, self.busy - 1)
			raise PermissionError("in use")
		self.open_in = threading.current_thread()
		try:
			yield
		finally:
			self.open_in = None

	def _check(self):
		assert self.open_in is threading.current_thread()

	def empty(self):
		self._check()
		self.content.clear()
		self.number += 1

	def set(self, format_, memory):
		self._check()
		if format_ in self.refused:
			return None
		self.content[format_] = memory.data
		self.number += 1
		return memory

	def next(self, format_):
		self._check()
		self.reads += not format_
		formats = [0, *self.content, 0]
		return formats[formats.index(format_) + 1]

	def get(self, format_):
		self._check()
		if self.hangs:
			self.hangs.wait(5)
		assert format_ != BITMAP and format_ != LINK, "this is no memory"
		data = self.content[format_]
		return None if data is None else types.SimpleNamespace(data=data)

	def copy(self, content):
		"""Somebody copies something."""
		self.content = dict(content)
		self.number += 1


@pytest.fixture
def board(nvda, monkeypatch):
	import keycubes.actions  # noqa: F401 - loads the built-in actions
	from keycubes import clipboard_watch
	from keycubes.actions.builtins import _clipboard_files, _pasting

	board = Clipboard()
	board.pasting = _pasting
	winuser = sys.modules["winUser"]
	winuser.openClipboard, winuser.emptyClipboard = board.open, board.empty
	user32 = types.SimpleNamespace(
		IsClipboardFormatAvailable=lambda format_: format_ in board.content,
		RegisterClipboardFormatW=lambda name: 0xC001 + NAMES.index(name),
		EnumClipboardFormats=board.next,
		GetClipboardData=board.get,
		SetClipboardData=board.set,
	)
	monkeypatch.setattr(_clipboard_files, "_user32", user32)
	monkeypatch.setattr(_clipboard_files, "_global_memory", lambda data: types.SimpleNamespace(data=data))
	monkeypatch.setattr(
		_clipboard_files,
		"_kernel32",
		types.SimpleNamespace(
			GlobalSize=lambda memory: len(memory.data),
			GlobalLock=lambda memory: memory.data and ctypes.addressof(_kept(memory)),
			GlobalUnlock=lambda memory: None,
			GlobalFree=lambda memory: None,
		),
	)
	monkeypatch.setattr(clipboard_watch, "actual_number", lambda: board.number)
	monkeypatch.setattr(_pasting, "_TAKEN_S", 0.05)
	yield board
	assert not _pasting._one_at_a_time.locked() and clipboard_watch._before_loan is None


def _kept(memory):
	memory.buffer = ctypes.create_string_buffer(memory.data, len(memory.data))
	return memory.buffer


@pytest.fixture
def app(nvda, board, monkeypatch):
	"""The app in front. ``got`` has what was typed, and what was pasted with which keys."""
	from keycubes.actions.builtins import type_text

	app = types.SimpleNamespace(got=[], on_paste=lambda: None)

	def gesture(name):
		def send():
			assert threading.current_thread() is threading.main_thread()
			app.got.append((name, board.content[TEXT].decode("utf-16-le").rstrip("\0")))
			app.while_pasting = dict(board.content)
			app.on_paste()

		return types.SimpleNamespace(send=send)

	monkeypatch.setattr(type_text, "gesture_from_name", gesture)
	module = types.ModuleType("brailleInput")  # as in NVDA 2026.1, where the module has another name
	module.handler = types.SimpleNamespace(sendChars=app.got.append)
	monkeypatch.setitem(sys.modules, "brailleInput", module)
	monkeypatch.setitem(sys.modules, "braille", types.ModuleType("braille"))
	monkeypatch.setitem(sys.modules, "braille.input", None)
	return app


@pytest.fixture
def start(engine):
	"""Start a workflow with Type text."""
	from keycubes.model import Workflow

	def _start(text="new", before=(), **params):
		steps = [*before, action("typeText", text=text, **params)]
		workflow = Workflow(name="W", enabled=True, actions=steps, onStart=[], onFinish=[])
		engine.run_workflow(workflow)
		return workflow

	return _start


@pytest.fixture
def insert(nvda, engine, start):
	"""Run it to its end. Returns what NVDA says."""

	def _insert(*args, **params):
		nvda.spoken.clear()
		workflow = start(*args, **params)
		nvda.pump_until(lambda: not engine.is_running(workflow.id))
		return list(nvda.spoken)

	return _insert


# -- typing ---------------------------------------------------------------------------
def test_typed_line_breaks_are_not_doubled(insert, app, board):
	insert("a\r\nb\nc", how="type")
	insert(" a  b \r\n\n c\n", how="type", lineBreaks="space")
	insert("\n \n", how="type", lineBreaks="space")
	insert("a\n", how="type", lineBreaks="enter")
	assert app.got == ["a\rb\rc", "a  b c", "a\r"]
	assert board.reads == 0


def test_typing_in_the_versions_that_have_the_other_module(insert, app, monkeypatch):
	typed = []
	module = types.ModuleType("braille.input")
	module.handler = types.SimpleNamespace(sendChars=typed.append)
	monkeypatch.setitem(sys.modules, "braille.input", module)
	insert("a", how="type")
	assert typed == ["a"]


# -- where ----------------------------------------------------------------------------
@pytest.mark.parametrize("how", ["paste", "type"])
@pytest.mark.parametrize(("choice", "window", "inserted"), [("copy", 100, True), ("copy", 7, False), ("type", 7, True)])
def test_another_window_than_at_the_start(start, app, nvda, engine, how, choice, window, inserted):
	workflow = start(how=how, otherWindow=choice)
	nvda.foreground = nvda.focus_window = window
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	assert bool(app.got) == inserted
	if not inserted:
		assert nvda.clipboard == "new" and nvda.spoken == ["You are in another window. The text was copied instead."]


_FIELDS = [
	("EDITABLETEXT", ()),
	("EDITABLETEXT", ("EDITABLE", "MULTILINE", "FOCUSED")),
	("DOCUMENT", ("EDITABLE",)),  # an editor in a page
	("DOCUMENT", ()),  # Word
	("COMBOBOX", ("EDITABLE",)),  # a search field of a page
	("PASSWORDEDIT", ("PROTECTED",)),
	("TERMINAL", ("READONLY",)),
	("TABLECELL", ()),  # Excel
	("UNKNOWN", ()),
	("PANE", ()),  # a program with controls of its own
	("", ()),
]
_ELSEWHERE = [
	("BUTTON", ()),
	("LISTITEM", ("SELECTED",)),
	("LIST", ()),  # an empty folder, or the desktop
	("TREEVIEWITEM", ()),
	("LINK", ()),
	("MENUITEM", ()),
	("COMBOBOX", ()),
	("EDITABLETEXT", ("READONLY",)),
	("DOCUMENT", ("READONLY",)),  # a page in focus mode
	("EDITABLETEXT", ("UNAVAILABLE",)),
]


@pytest.mark.parametrize("how", ["paste", "type"])
@pytest.mark.parametrize(("place", "takes"), [(x, True) for x in _FIELDS] + [(x, False) for x in _ELSEWHERE])
def test_what_is_a_text_field(insert, app, nvda, how, place, takes):
	nvda.role, nvda.states = place
	spoken = insert(how=how)
	assert bool(app.got) == takes
	assert spoken == ([] if takes else ["You are not in a text field. The text was copied instead."])
	assert nvda.clipboard == ("" if takes else "new")
	app.got.clear()
	assert insert(how=how, noField="insert") == [] and app.got


def test_browse_mode_is_no_text_field(insert, app, nvda):
	"""Also with the cursor on a field of the page: each letter would still be a command."""
	nvda.browsing, nvda.role, nvda.states = True, "EDITABLETEXT", ("EDITABLE",)
	assert insert(how="type") == ["You are not in a text field. The text was copied instead."] and not app.got


def test_a_control_of_another_window_says_nothing(insert, app, nvda, monkeypatch):
	from keycubes.actions.builtins import _screen

	monkeypatch.setattr(_screen, "_FOCUS_TIMEOUT_S", 0.05)
	sys.modules["winUser"].getWindowThreadProcessID = lambda window: (window, 0)
	nvda.focus_window, nvda.role = 55, "BUTTON"
	insert()
	assert app.got


def test_an_app_that_does_not_respond(insert, app, nvda, monkeypatch):
	from keycubes.actions.builtins import _screen

	monkeypatch.setattr(_screen, "is_hung", lambda window: True)
	assert insert() == ["The app is not responding. The text was copied instead."]
	assert not app.got and nvda.clipboard == "new"


# -- pasting --------------------------------------------------------------------------
@pytest.mark.parametrize(
	("before", "after"),
	[
		({TEXT: _text("old"), LOCALE: b"\1\4\0\0"}, {TEXT: _text("old"), LOCALE: b"\1\4\0\0", **MARKS}),
		# A web page or a document: Windows makes the older kinds of text again.
		({HTML: b"<b>", TEXT: _text("x"), 1: b"x\0", 7: b"x\0"}, {HTML: b"<b>", TEXT: _text("x"), **MARKS}),
		({FILES: b"files", LINK: b"", _OLE: b"1"}, {FILES: b"files", **MARKS}),
		({BITMAP: b"", DIB: b"dib", DIBV5: b"dib5"}, {DIB: b"dib", **MARKS}),
		({DIBV5: b"dib5", DIB: b"dib"}, {DIBV5: b"dib5", **MARKS}),
		# A password manager: the mark stays, also if it has no data.
		({TEXT: _text("p"), KEEP_OUT: None}, {TEXT: _text("p"), KEEP_OUT: NO, **MARKS}),
		({TEXT: _text("p"), HISTORY: NO}, {TEXT: _text("p"), **MARKS}),
		({TEXT: _text("p"), HTML: None}, {TEXT: _text("p"), **MARKS}),
		({}, {}),
	],
)
def test_what_was_there_comes_back(insert, app, board, before, after):
	board.content = dict(before)
	assert insert() == []
	assert app.got == [("control+v", "new")] and board.content == after
	assert app.while_pasting == {TEXT: _text("new"), OURS: NO, KEEP_OUT: NO, HISTORY: NO, CLOUD: NO}


@pytest.mark.parametrize("before", [{BITMAP: b""}, {VIRTUAL: b"names", HTML: b"x"}, {TEXT: bytes(200)}, {TEXT: None}])
def test_what_cannot_come_back_is_said(insert, app, board, before, monkeypatch):
	monkeypatch.setattr(board.pasting, "_MOST_BYTES", 100)
	board.content = dict(before)
	assert insert() == ["What you had copied before could not be put back on the clipboard."]
	assert app.got and OURS not in board.content


def test_line_breaks(insert, app, nvda, board):
	insert("a\nb\r\nc\rd\n")
	insert(" \n")
	insert("", before=[action("setVariable", name="x", value="a\nb\n\n")])
	nvda.role = "TERMINAL"  # where a line break would run what is before it
	insert("dir\nrm x\n")
	assert app.got == [
		("control+v", "a\r\nb\r\nc\r\nd\r\n"), ("control+v", "a\r\nb"), ("shift+insert", "dir rm x")
	]  # fmt: skip


def test_a_copy_of_the_user_in_the_meantime_stays(insert, app, board):
	from keycubes import clipboard_watch

	app.on_paste = lambda: board.copy({TEXT: _text("theirs")})
	before = clipboard_watch.sequence_number()
	assert insert() == [] and board.content == {TEXT: _text("theirs")}
	assert clipboard_watch.sequence_number() == before + 1  # the trigger sees this one


def test_a_copy_right_before_is_not_lost(insert, app, board, monkeypatch):
	from keycubes.actions.builtins import type_text

	real, copies = type_text._problem, [{TEXT: _text("theirs")}]

	def problem(*args):
		if copies:
			board.copy(copies.pop())
		return real(*args)

	monkeypatch.setattr(type_text, "_problem", problem)
	insert()
	assert app.got == [("control+v", "new")] and board.content == {TEXT: _text("theirs"), **MARKS}


def test_the_clipboard_trigger_notices_nothing(insert, app, board, nvda, monkeypatch):
	from keycubes import clipboard_watch

	monkeypatch.setattr(
		clipboard_watch, "_read_copied", lambda: (board.content[TEXT].decode("utf-16-le"), clipboard_watch.sequence_number())
	)
	nvda.clipboard = "x"  # there is a text
	watch = clipboard_watch.ClipboardWatch()
	seen = []
	app.on_paste = lambda: seen.append(watch.poll(False))
	insert()
	insert()
	assert seen == [None, None] and not watch.poll(False)
	board.copy({TEXT: _text("x")})
	assert watch.poll(False)
	nvda.role = "BUTTON"
	insert()
	board.copy({TEXT: _text("y")})
	assert watch.poll(False)


@pytest.mark.parametrize("end", ["stop", "exit", "error"])
def test_it_comes_back_whatever_happens(start, app, board, engine, nvda, end):
	def on_paste():
		if end == "stop":
			engine.cancel_all()
		elif end == "exit":
			engine.shut_down(True)
			assert OURS not in board.content  # before NVDA ends
		else:
			raise OSError

	app.on_paste = on_paste
	workflow = start()
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	assert app.got and board.content == {TEXT: _text("old"), **MARKS}


def test_a_busy_clipboard(insert, app, board, engine, nvda, monkeypatch):
	monkeypatch.setattr(engine, "_CLIPBOARD_RETRIES_S", (0, 0, 0))
	board.busy = 2
	app.on_paste = lambda: setattr(board, "busy", 2)
	assert insert() == [] and board.content == {TEXT: _text("old"), **MARKS}
	board.copy({TEXT: _text("old")})
	board.busy = 9
	app.got.clear()
	# It is typed then, because it may be something that the user has just dictated.
	assert insert("a\nb") == [] and app.got == ["a b"] and board.content == {TEXT: _text("old")}
	# Only afterwards: it is tried once more at the end of the workflow, and then said.
	for busy, spoken in ((3, 0), (9, 1)):
		board.busy, board.content = 0, {TEXT: _text("old")}
		app.on_paste = lambda busy=busy: setattr(board, "busy", busy)
		assert len(insert()) == spoken and (OURS in board.content) == bool(spoken)


def test_a_program_that_does_not_give_what_it_copied(insert, app, board, monkeypatch):
	monkeypatch.setattr(board.pasting, "_LONGEST_READ_S", 0.2)
	board.hangs = threading.Event()
	assert insert("a") == [] and app.got == ["a"]
	board.hangs.set()


def test_a_slow_main_thread_does_not_paste_twice(insert, app, board, engine, monkeypatch):
	monkeypatch.setattr(engine, "_MAIN_THREAD_TIMEOUT_S", 0.2)
	app.on_paste = lambda: time.sleep(0.5)
	assert insert() == [] and len(app.got) == 1 and board.content == {TEXT: _text("old"), **MARKS}


# -- secrets --------------------------------------------------------------------------
SECRET = "p&ss w0rd"


@pytest.fixture
def secret(monkeypatch):
	from keycubes import secret_store

	stored = {"key": SECRET, "short": "abc", "lines": "first line\nsecond line"}
	monkeypatch.setattr(secret_store, "get_secret", stored.__getitem__)
	return stored


def _read(name="key", **attributes):
	step = action("secret", name=name, mode="get")
	for attribute, value in attributes.items():
		setattr(step, attribute, value)
	return step


def _block(type_, slot, *steps, **params):
	block = action(type_, **params)
	block.children = {slot: list(steps)}
	return block


_WAYS = {
	"previous": ("", [_read]),
	"output": ("{x}!", [lambda: _read(outputName="x")]),
	"variable": ("a {x}", [lambda: _read(outputTo="var:x"), lambda: action("announce", message="")]),
	"placeholder": ("", [lambda: action("setVariable", name="x", value="user {secret:key}")]),
	"address": ("", [_read, lambda: action("encode", mode="urlenc")]),
	"Base64": ("{previous}", [_read, lambda: action("encode", mode="b64enc")]),
	"loop": ("", [lambda: _block("repeat", "body", _read(), count=1)]),
}


@pytest.mark.parametrize("way", _WAYS)
def test_a_secret_of_an_earlier_action_never_reaches_the_clipboard(insert, app, board, nvda, secret, way):
	text, before = _WAYS[way]
	insert(text, before=[step() for step in before])
	assert len(app.got) == 1 and isinstance(app.got[0], str), "it is typed"
	nvda.role = "BUTTON"
	app.got.clear()
	spoken = insert(text, before=[step() for step in before])
	assert spoken[-1].endswith("You are not in a text field. The text contains a secret, so it was not copied.")
	assert nvda.clipboard == "" and board.number == 1 and board.reads == 0 and not app.got


def test_a_secret_in_the_input_of_the_action(start, app, board, nvda, engine, secret):
	from keycubes.model import Workflow

	last = action("typeText", text="ignored")
	last.inputFrom = "var:x"
	workflow = Workflow(name="W", actions=[_read(outputTo="var:x"), last], onStart=[], onFinish=[])
	engine.run_workflow(workflow)
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	assert app.got == [SECRET] and board.number == 1


def test_a_secret_of_another_workflow(insert, app, board, secret):
	from keycubes import config
	from keycubes.model import Category, Store, Workflow

	inner = Workflow(name="Inner", actions=[_read()])
	config._store = Store(categories=[Category(name="C", workflows=[inner])])
	insert("", before=[action("runSubWorkflow", workflowId=inner.id)])
	assert app.got == [SECRET] and board.number == 1


def test_a_secret_does_not_press_enter(insert, app, secret):
	"""Pasting never does, and that is what the user has chosen."""
	insert("", before=[_read("lines")])
	insert("", before=[_read("lines")], how="type")
	insert("second line", before=[_read("lines")])
	assert app.got == ["first line second line", "first line\rsecond line", "second line"]


def test_the_user_hears_why_a_text_has_no_line_breaks(insert, app, secret):
	"""The secret can be there by chance, as this PIN in a year."""
	secret["pin"] = "2026"
	told = ["The text contains a secret, so it was typed, with spaces instead of line breaks."]
	assert insert("Report 2026\r\nAll is well", before=[_read("pin")]) == told
	assert app.got == ["Report 2026 All is well"]
	# Nothing has changed, or the user has decided it.
	for text, params in (("Report 2026\n", {}), ("2026\n1", dict(how="type")), ("2026\n1", dict(how="type", lineBreaks="space")), ("{secret:pin}\n1", {})):
		assert insert(text, before=[_read("pin")], **params) == []
	assert insert("Report\nAll is well", before=[_read("pin")]) == []


def test_other_texts_of_a_workflow_with_secrets(insert, app, nvda, secret):
	"""Also those with a value that is too short to be recognized."""
	insert("abc def", before=[_read("short"), _read()])
	assert app.got == [("control+v", "abc def")]
	nvda.role = "BUTTON"
	assert insert("abc def", before=[_read("short"), _read()])[-1].endswith("The text was copied instead.")
	assert "secret" in insert("{secret:short}")[-1]  # here the text itself says so


def test_not_enough_memory(insert, app, board):
	board.refused = (OURS,)
	(error,) = insert()
	assert "could not copy" in error and not app.got and board.content == {TEXT: _text("old"), **MARKS}


def test_two_workflows_paste_one_after_the_other(start, app, board, nvda, engine):
	workflows = [start("one"), start("two")]
	nvda.pump_until(lambda: not any(engine.is_running(workflow.id) for workflow in workflows))
	assert sorted(text for _keys, text in app.got) == ["one", "two"] and board.content == {TEXT: _text("old"), **MARKS}


def test_keys_that_are_still_down(start, app, nvda, engine):
	nvda.held_keys = {0x12}
	workflow = start()
	for _round in range(50):
		nvda.pump()
		threading.Event().wait(0.002)
	assert not app.got
	nvda.held_keys = set()
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	assert app.got


# -- secrets --------------------------------------------------------------------------
def test_a_secret_never_gets_on_the_clipboard(insert, app, board, nvda, monkeypatch):
	from keycubes import secret_store
	from keycubes.actions import registry

	monkeypatch.setattr(secret_store, "get_secret", lambda name: "pass\nword")
	insert("{secret:x}", how="paste", lineBreaks="enter")
	assert app.got == ["pass\rword"] and board.reads == 0
	nvda.role = "BUTTON"
	(error,) = insert("{secret:x}")
	assert error.endswith("You are not in a text field. The text contains a secret, so it was not copied.")
	assert nvda.clipboard == "" and len(app.got) == 1
	known = registry.get("typeText")
	assert known.form_state({"text": "{secret:x}", "how": "paste"}).choices == {"how": ["type"]}
	assert not known.form_state({"text": "{{secret:x}}", "how": "paste"}).choices
	assert not known.form_state({"text": "{secret:x}", "how": "paste", "inputFrom": "previous"}).choices


def test_the_form(nvda):
	from keycubes.actions import registry

	import keycubes.actions  # noqa: F401 - loads the built-in actions

	known = registry.get("typeText")
	assert known.form_state({"text": "x", "how": "paste"}).disabled == {"lineBreaks"}
	assert known.form_state({"text": "x", "how": "type"}).disabled == set()


# -- setting up a key, which the user copies ------------------------------------------
@pytest.fixture
def set_up(nvda, board, run, monkeypatch):
	"""Run an action that lacks something, for which the user copies ``content``. Returns what NVDA says."""
	from keycubes import setup_needed
	from keycubes.actions import registry
	from keycubes.actions.base import KeycubesAction

	monkeypatch.setattr(setup_needed, "_remember_clipboard", board.pasting.remember)
	monkeypatch.setattr(setup_needed, "_bring_back_clipboard", board.pasting.bring_back)
	nvda.accepts = lambda: True

	def _set_up(content):
		done = []

		def show(parent):
			if content is not None:
				board.copy(content)
			done.append(1)
			return True

		class Needy(KeycubesAction):
			id = "test.needy"

			def run(self, ctx, params, input):
				if not done:
					raise setup_needed.SetupNeeded("Missing.", "Set it up?", show)

		registry.register(Needy)
		return run([action("test.needy")], onStart=[], onFinish=[])

	return _set_up


@pytest.mark.parametrize("before", [{FILES: b"files", HTML: b"x"}, {DIB: b"pixels"}, {TEXT: _text("old")}])
def test_a_copied_key_gives_way_to_what_was_there(set_up, board, before):
	board.content = dict(before)
	assert set_up({TEXT: _text("KEY")}) == []
	assert board.content == {**before, **MARKS}


def test_a_copied_key_does_not_stay_on_an_empty_clipboard(set_up, board):
	board.content = {}
	assert set_up({TEXT: _text("KEY")}) == [] and board.content == {}


CLEARED = [{}, {TEXT: _text("")}, {TEXT: _text(""), LOCALE: b"1"}]


@pytest.mark.parametrize("cleared", CLEARED)
def test_a_password_that_was_cleared_does_not_come_back(set_up, board, cleared):
	"""The password manager has deleted it, while the user has set up something."""
	board.content = {TEXT: _text("password"), KEEP_OUT: None}
	assert set_up(cleared) == [] and board.content == cleared


@pytest.mark.parametrize(("before", "after"), [
	*(({TEXT: _text("old")}, cleared) for cleared in CLEARED),
	# Not cleared: the key must not stay, and the user may still need the password.
	({TEXT: _text("password"), KEEP_OUT: None}, {TEXT: _text("KEY")}), ({TEXT: _text("password"), KEEP_OUT: None}, {FILES: b"files"}),
])  # fmt: skip
def test_what_else_comes_back(set_up, board, before, after):
	board.content = dict(before)
	assert set_up(after) == [] and board.content[TEXT] == before[TEXT] and FILES not in board.content


def test_a_clipboard_that_nobody_has_changed_is_left_alone(set_up, board):
	board.content = {FILES: b"files", LINK: b""}
	assert set_up(None) == [] and board.number == 1 and LINK in board.content


def test_what_cannot_come_back_after_setting_up_is_said(set_up, board):
	board.content = {BITMAP: b""}
	assert set_up({TEXT: _text("KEY")}) == ["What you had copied before could not be put back on the clipboard."]
	assert TEXT not in board.content
