"""Open: apps, files, folders and web pages, and their windows."""

import os
import types

import pytest
from keycubes_helpers import action


@pytest.fixture
def world(engine, monkeypatch):
	"""The windows and apps of a computer. ``opened`` has the calls of os.startfile, and ``front`` the windows
	that the action has switched to."""
	from keycubes.actions.builtins import open_item
	from keycubes.actions.builtins._apps import App
	from keycubes.actions.builtins._windows import Window

	names = {"notepad": None}  # what Windows knows by name
	world = types.SimpleNamespace(opened=[], front=[], windows=[], names=names, refuses=False, folders={})
	world.apps = {
		"teams": App("Microsoft Teams", "shell:AppsFolder\\MSTeams!App", "MSTeams!App", ""),
		"word": App("Word", "shell:AppsFolder\\Word", "Word", "C:\\Office\\WINWORD.EXE"),
		"calculator": App("Calculator", "shell:AppsFolder\\Calc!App", "Calc!App", ""),
	}

	def start(path, *rest):
		if "\\" not in path and ":" not in path and path not in names:
			raise FileNotFoundError(2, "The system cannot find the file specified", path)
		world.opened.append((path, *rest))

	def add(title, program="", appId=""):
		world.windows.append(Window(len(world.windows) + 1, title, program, appId))

	def switch(ctx, handle):
		world.front.append(next(w.title for w in world.windows if w.handle == handle))
		return not world.refuses

	world.add = add
	monkeypatch.setattr(os, "startfile", start)
	monkeypatch.setattr(open_item, "_look", lambda ctx, fn, *args: fn(*args))
	monkeypatch.setattr(open_item, "find_app", lambda name: world.apps.get(name.lower()))
	monkeypatch.setattr(open_item, "folder_windows", lambda path: world.folders.get(path, []))
	monkeypatch.setattr(
		open_item, "find_windows", lambda matches: [w.handle for w in world.windows if matches(w)]
	)
	monkeypatch.setattr(open_item, "switch_to", switch)
	monkeypatch.setattr(
		open_item, "find_window", lambda matches: next((w.handle for w in world.windows if matches(w)), 0)
	)
	return world


def test_arguments_stay_unchanged(act, world):
	act("open", target='"C:\\My Docs\\app.exe"', args='"C:\\My Docs\\a.txt" -x')
	act("open", target="notepad", args="a.txt")
	act("open", target="https://example.com/?a=1", args="ignored")
	assert world.opened == [
		("C:\\My Docs\\app.exe", "open", '"C:\\My Docs\\a.txt" -x'),
		("notepad", "open", "a.txt"),
		("https://example.com/?a=1",),
	]


def test_an_address_with_a_line_break_is_not_opened(act, world):
	"""The tree shows only the first line, and a browser joins them."""
	with pytest.raises(RuntimeError, match="invalid characters"):
		act("open", target="https://good.example\n.evil.example/x")
	assert world.opened == []


def test_names_of_the_start_menu(act, world):
	act("open", target="Teams")
	act("open", target="Word", args="a.docx")
	assert world.opened == [("shell:AppsFolder\\MSTeams!App",), ("shell:AppsFolder\\Word", "open", "a.docx")]


def test_a_failure_does_not_repeat_what_was_typed(act, monkeypatch):
	from keycubes.actions.builtins import open_item

	with pytest.raises(RuntimeError, match="could not be opened: The system cannot find") as error:
		act("open", target="C:\\no\\such\\{v}.exe", args="-x", variables={"v": "SECRET123"})
	assert "SECRET123" not in str(error.value) and error.value.__suppress_context__
	monkeypatch.setattr(open_item, "_look", lambda *args: None)
	monkeypatch.setattr(open_item, "find_window", lambda matches: 0)
	for switch in (False, True):
		with pytest.raises(RuntimeError, match="nothing with this name") as error:
			act("open", target="{v}", switch=switch, variables={"v": "SECRET123"})
		assert "SECRET123" not in str(error.value) and error.value.__suppress_context__


def test_nothing_to_open(act, world):
	with pytest.raises(ValueError, match="is empty"):
		act("open", target="{nothing}", switch=True)


@pytest.mark.parametrize(
	("target", "title", "window"),
	[
		("notepad", "", ("a.txt - Notepad", "notepad.exe")),
		("Notepad.exe", "", ("a.txt - Notepad", "notepad.exe")),
		("C:\\Tools\\App.EXE", "", ("My tool", "app.exe")),
		("C:\\Start\\App.lnk", "", ("My tool", "app.exe")),
		("Word", "", ("Document1 - Word", "winword.exe")),
		("teams", "", ("Chat | Someone", "ms-teams.exe", "MSTEAMS!App")),
		("calculator", "", ("Calculator", "applicationframehost.exe")),
		("C:\\x\\Report.docx", "", ("Report - Word", "winword.exe")),
		("C:\\x\\Report.docx", "", ("*Report.docx - Editor", "editor.exe")),
		("C:\\x\\Report.docx", "", ("D:\\y\\report.docx - Editor", "editor.exe")),
		("https://mail.example.com", "inbox", ("Inbox (3) - Browser", "browser.exe")),
		("", "inbox", ("Inbox (3) - Browser", "browser.exe")),
	],
)
def test_switching(act, world, target, title, window):
	world.add("Annual report.docx - Word - and a calculator, by Teams", "other.exe")
	world.add(*window)
	world.add(*window)  # the one behind it
	act("open", target=target, title=title, switch=True)
	assert world.front == [window[0]] and world.opened == []


def test_opening_what_is_not_open(act, world):
	world.add("Annual port.docx - Reader", "reader.exe")
	world.add("port.docx.pdf - Reader", "reader.exe")
	for target, title in (("Teams", ""), ("C:\\x\\port.docx", ""), ("https://a.b", "Inbox"), ("notepad", "other")):
		act("open", target=target, title=title, switch=True)
	assert world.front == [] and [call[0] for call in world.opened] == [
		"shell:AppsFolder\\MSTeams!App", "C:\\x\\port.docx", "https://a.b", "notepad",
	]  # fmt: skip


def test_a_folder_that_is_open(act, world, tmp_path):
	world.add("Photos", "explorer.exe")
	world.folders[str(tmp_path)] = [1, 2]
	act("open", target=str(tmp_path), switch=True)
	assert world.front == ["Photos"]


def test_a_window_that_cannot_be_reached(act, world):
	world.add("Inbox", "mail.exe")
	world.refuses = True
	with pytest.raises(RuntimeError, match=r"could not switch to \{x\}"):
		act("open", target="mail", title="{x}", switch=True, variables={"x": "Inbox"})
	assert world.opened == []


def test_switching_to_a_web_page_needs_its_title(act, world):
	with pytest.raises(ValueError, match="part of its window title"):
		act("open", target="https://mail.example.com", switch=True)


# -- until it is closed ---------------------------------------------------------------
@pytest.fixture
def desk(world, engine, monkeypatch):
	"""Windows that come and go. ``desk.script`` has what happens, one step each time the action waits, and
	``desk.time`` the time that has passed."""
	from keycubes.actions.builtins import _windows
	from keycubes.model import Action

	desk = types.SimpleNamespace(script=[], time=0.0, front=0, world=world)

	def sleep(ctx, seconds):
		desk.time += seconds
		if desk.script:
			step = desk.script.pop(0)
			if step is not None:
				step()

	def close(title):
		return lambda: world.windows.remove(next(w for w in world.windows if w.title == title))

	def show(title, program=""):
		def step():
			world.windows.insert(0, _windows.Window(100 + len(desk.script), title, program, ""))
			desk.front = world.windows[0].handle

		return step

	def run(**params):
		saved = Action(type="open", params=params, waitUntilFinished=True)
		from keycubes.actions import registry

		ctx = engine.ActionContext(engine._RunState({}), saved, "", 0)
		registry.get("open").run(ctx, params, "")
		assert not desk.script
		return ctx._step.status[0]

	monkeypatch.setattr(engine.ActionContext, "sleep", sleep)
	monkeypatch.setattr(_windows, "time", types.SimpleNamespace(monotonic=lambda: desk.time))
	monkeypatch.setattr(_windows, "foreground_window", lambda: desk.front)
	monkeypatch.setattr(_windows, "is_open", lambda handle: any(w.handle == handle for w in world.windows))
	desk.run, desk.close, desk.show = run, close, show
	return desk


def _long(seconds):
	return [None] * int(seconds * 4)


def test_until_a_new_window_is_closed(desk, world):
	world.add("Old - Notepad", "notepad.exe")
	desk.script = [None, desk.show("New - Notepad", "notepad.exe"), *_long(40), desk.close("New - Notepad")]
	assert desk.run(target="notepad") == "waiting until the window is closed"
	assert [w.title for w in world.windows] == ["Old - Notepad"] and [call[0] for call in world.opened] == ["notepad"]


def test_a_document_in_a_window_from_before(desk, world):
	"""A program that has one window for everything changes its title."""
	world.add("Other - Word", "winword.exe")

	def change():
		world.windows[0] = world.windows[0]._replace(title="Report - Word")
		desk.front = 1

	desk.script = [change, *_long(40), desk.close("Report - Word")]
	desk.run(target="C:\\x\\Report.docx")


def test_a_program_that_starts_with_another_window(desk, world):
	desk.script = [desk.show("Word", "winword.exe"), None, desk.close("Word"), None, desk.show("Document1 - Word", "winword.exe"), *_long(60), desk.close("Document1 - Word")]
	desk.run(target="Word")
	assert not world.windows


def test_a_window_that_it_only_switched_to(desk, world):
	world.add("Inbox", "mail.exe")
	desk.script = [None, desk.close("Inbox")]
	desk.run(target="mail", switch=True)
	assert world.front == ["Inbox"] and not world.opened


def test_a_folder(desk, world, tmp_path):
	world.folders[str(tmp_path)] = [1]
	world.add("Photos", "explorer.exe")

	def open_it():
		desk.show("Photos 2")()
		world.folders[str(tmp_path)] = [1, desk.front]

	desk.script = [open_it, *_long(40), desk.close("Photos 2")]
	desk.run(target=str(tmp_path))
	assert [w.title for w in world.windows] == ["Photos"]


def test_what_nobody_can_tell(desk, world):
	for address in ("https://example.com", "ms-settings:display"):
		with pytest.raises(ValueError, match="when a web page is closed"):
			desk.run(target=address)
		assert not world.opened  # it says so before it opens anything
	with pytest.raises(RuntimeError, match="does not recognize its window"):
		desk.run(target="C:\\x\\song.mp3")
	assert 20 <= desk.time < 21 and len(world.opened) == 1
	with pytest.raises(ValueError, match="is empty"):
		desk.run(target="", title="x")
	desk.script = [desk.show("Example - Browser"), *_long(40), desk.close("Example - Browser")]
	desk.run(target="https://example.com", title="example")


def test_the_stop_command_ends_the_wait(world, engine, nvda, monkeypatch):
	from keycubes.actions.builtins import _windows
	from keycubes.model import Workflow

	monkeypatch.setattr(_windows, "is_open", lambda handle: True)
	world.add("Inbox", "mail.exe")
	step = action("open", target="mail", switch=True)
	step.waitUntilFinished = True
	workflow = Workflow(name="W", actions=[step, action("announce", message="never")], onStart=[])
	engine.run_workflow(workflow)
	nvda.pump_until(lambda: world.front)
	engine.cancel_all()
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	assert nvda.spoken == []


def test_the_title_is_for_switching_and_waiting(engine):
	from keycubes.actions.registry import get

	form_state = get("open").form_state
	assert form_state({"switch": False, "waitUntilFinished": False}).disabled == {"title"}
	assert not form_state({"switch": True}).disabled and not form_state({"waitUntilFinished": True}).disabled


def test_what_the_tree_says(engine):
	from keycubes import outline
	from keycubes.model import Store

	def label(**params):
		return outline.action_label(action("open", **params), Store())

	assert label(target="notepad", title="unused") == "Open: notepad"
	assert label(target="notepad", switch=True) == "Open: notepad, or switch to it"
	assert label(target="outlook", switch=True, title="Inbox") == "Open: outlook, or switch to Inbox"
	assert label(switch=True, title="Inbox") == "Open: only switch to Inbox"
	assert label() == label(switch=True) == "Open"


def test_the_windows_of_this_computer_can_be_listed(engine):
	"""Only looks at them."""
	from keycubes.actions.builtins._windows import find_window, find_windows, foreground_window, is_open

	seen = []
	assert find_window(seen.append) == 0
	assert set(find_windows(lambda window: window in seen)) <= {window.handle for window in seen}
	assert foreground_window() >= 0 and not is_open(0)
	assert all(window.title and window.program == window.program.lower() for window in seen)
	assert not {"Program Manager"} & {window.title for window in seen}
