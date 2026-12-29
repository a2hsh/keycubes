"""Repeat for each item, with files and folders among the items, and the files selected in a file manager."""

import ctypes
import os
import subprocess
import sys
import types

import pytest
from keycubes_helpers import Explorer, action


@pytest.fixture
def folder(tmp_path):
	folder = tmp_path / "files"
	folder.mkdir()
	return folder


def _make(folder, *names, start=1_000_000):
	"""Create files, each newer than the one before."""
	for number, name in enumerate(names):
		path = folder / name
		path.parent.mkdir(parents=True, exist_ok=True)
		path.write_text(name, encoding="utf-8")
		os.utime(path, (start + number, start + number))


def _loop(*steps, piped=None, **params):
	"""A Repeat over the files of ``folder``, or for each line of ``piped``."""
	params = {"mode": "items", "inFolders": True, **params}
	if "folder" in params:
		params["items"] = params.pop("folder")
	loop = action("repeat", **params)
	loop.children = {"body": list(steps)}
	if piped is None:
		return [loop]
	return [action("setVariable", name="list", value=piped), loop]


def _say(text="{fileName}"):
	return action("announce", message=text)


def _said(spoken):
	return [text for text in spoken if not text.startswith("Running ") and not text.endswith(" done")]


# -- which files, and in which order --------------------------------------------------
def test_names_in_natural_order(run, folder):
	_make(folder, "10.txt", "b.TXT", "2.txt", "A.txt", "ب.txt")
	assert _said(run(_loop(_say(), folder=str(folder)))) == ["2.txt", "10.txt", "A.txt", "b.TXT", "ب.txt"]


def test_order_by_time(run, folder, nvda):
	_make(folder, "b", "a", "c")
	assert _said(run(_loop(_say(), folder=str(folder), order="newest"))) == ["c", "a", "b"]
	nvda.spoken.clear()
	assert _said(run(_loop(_say(), folder=str(folder), order="oldest"))) == ["b", "a", "c"]


@pytest.mark.parametrize(
	("names", "expected"),
	[
		("", ["a.jpg", "b.PNG", "c[1].txt", "readme"]),
		("*.*", ["a.jpg", "b.PNG", "c[1].txt", "readme"]),
		("*.jpg; *.png;", ["a.jpg", "b.PNG"]),
		("?.*", ["a.jpg", "b.PNG"]),
		("c[1].txt", ["c[1].txt"]),
		("*.gif", []),
	],
)
def test_patterns(run, folder, names, expected):
	_make(folder, "a.jpg", "b.PNG", "c[1].txt", "readme")
	assert _said(run(_loop(_say(), folder=str(folder), names=names))) == expected


def test_subfolders_come_after_the_files_beside_them(run, folder, nvda):
	_make(folder, "z.txt", "10/a.txt", "2/b.txt", "2/deep/c.txt")
	assert _said(run(_loop(_say(), folder=str(folder)))) == ["z.txt"]
	nvda.spoken.clear()
	assert _said(run(_loop(_say(), folder=str(folder), subfolders=True))) == ["z.txt", "b.txt", "c.txt", "a.txt"]


def test_hidden_and_system_files_are_left_out(run, folder):
	_make(folder, "a.txt", "hidden.txt", "system.txt", "secret/b.txt")
	set_attributes = ctypes.WinDLL("kernel32").SetFileAttributesW
	for name, attribute in (("hidden.txt", 2), ("system.txt", 4), ("secret", 2)):
		assert set_attributes(str(folder / name), attribute)
	assert _said(run(_loop(_say(), folder=str(folder), subfolders=True))) == ["a.txt"]


def test_links_to_folders_are_not_followed(run, folder, tmp_path):
	_make(folder, "a.txt")
	_make(tmp_path / "elsewhere", "b.txt")
	# A junction needs no special rights. This one also leads back to where it is.
	for name, target in (("link", tmp_path / "elsewhere"), ("loop", folder)):
		subprocess.run(["cmd", "/c", "mklink", "/J", str(folder / name), str(target)], check=True, capture_output=True)
	assert _said(run(_loop(_say(), folder=str(folder), subfolders=True))) == ["a.txt"]


def test_files_made_by_the_block_are_not_picked_up(run, folder):
	_make(folder, "a.txt", "b.txt")
	copy = action("fileOperation", operation="write", path="{fileFolder}\\copy of {fileName}", content="x")
	assert _said(run(_loop(copy, _say(), folder=str(folder)))) == ["a.txt", "b.txt"]
	assert (folder / "copy of a.txt").exists()


def test_variables(run, folder):
	_make(folder, "a.txt", "b.txt")
	text = "{number}/{count} {fileName} {fileFolder} {item}"
	expected = ["%d/2 %s %s %s" % (n, f, folder, folder / f) for n, f in ((1, "a.txt"), (2, "b.txt"))]
	assert _said(run(_loop(_say(text), folder=str(folder)))) == expected


def test_variables_with_another_name(run, folder):
	_make(folder, "a.txt")
	text = "{photoNumber}/{photoCount} {photoName} {photoFolder} {photo} [{item}{number}{count}{fileName}{fileFolder}]"
	expected = ["1/1 a.txt %s %s []" % (folder, folder / "a.txt")]
	assert _said(run(_loop(_say(text), folder=str(folder), variable=" {photo} "))) == expected


def test_a_loop_in_a_loop_gives_the_variables_back(run, folder):
	_make(folder, "a.txt", "in/x.txt", "in/y.txt")
	inner = _loop(_say(), folder=str(folder / "in"))
	assert _said(run(_loop(*inner, _say("{fileName} {count}"), folder=str(folder)))) == ["x.txt", "y.txt", "a.txt 1"]


def test_the_extension_of_a_file(run, folder):
	_make(folder, "a.TAR.GZ", ".hidden", "none", "end.")
	said = _said(run(_loop(_say("{fileName}={fileExtension}"), folder=str(folder))))
	assert sorted(said) == [".hidden=", "a.TAR.GZ=gz", "end=", "none="]


def test_unfinished_downloads_are_left_out(run, folder, nvda):
	"""Some browsers create the file with its final name at once, and write to another one."""
	_make(folder, "film.mp4", "film.Xy1.mp4.PART", "song.mp3.crdownload", "Song.MP3", "old.mp3", "part.txt")
	assert _said(run(_loop(_say(), folder=str(folder)))) == ["old.mp3", "part.txt"]
	nvda.spoken.clear()
	assert _said(run(_loop(_say(), folder=str(folder), names="*.txt; *.part"))) == ["film.Xy1.mp4.PART", "part.txt"]


# -- the items ------------------------------------------------------------------------
_WHOLE = "[{item}|{fileName}|{fileFolder}]"


def test_paths_and_other_lines(run, monkeypatch):
	"""Nothing here is looked up, although some of it looks like the address of a computer."""
	from keycubes.actions.builtins import _file_list

	path = types.SimpleNamespace(split=os.path.split)  # which only works with the text
	monkeypatch.setattr(_file_list, "os", types.SimpleNamespace(path=path))
	lines = {
		'  "C:\\a b\\c.txt" ': ("C:\\a b\\c.txt", "c.txt", "C:\\a b"),
		"C:\\a\\b\\": ("C:\\a\\b\\", "b", "C:\\a"),
		"D:\\": ("D:\\", "", "D:\\"),
		"\\\\server\\share\\x.txt": ("\\\\server\\share\\x.txt", "x.txt", "\\\\server\\share\\"),
		"  indented text ": ("  indented text ", "", ""),
		"// server/share/a comment": ("// server/share/a comment", "", ""),
		"//server/share/x": ("//server/share/x", "", ""),
		"C:\\a: a drive": ("C:\\a: a drive", "", ""),
		"a.txt": ("a.txt", "", ""),
		"https://example.com/a.txt": ("https://example.com/a.txt", "", ""),
		'"quoted"': ('"quoted"', "", ""),
	}
	piped = "\r\n\n \n".join(lines)
	assert _said(run(_loop(_say(_WHOLE), piped=piped, inFolders=False))) == ["[%s|%s|%s]" % x for x in lines.values()]


def test_only_full_paths_are_looked_up(run, monkeypatch, folder):
	from keycubes.actions.builtins import _file_list

	_make(folder, "a.txt", "b.txt")
	looked, real = [], os.path.isdir
	path = types.SimpleNamespace(isdir=lambda path: looked.append(path) or real(path), split=os.path.split, abspath=os.path.abspath)
	monkeypatch.setattr(_file_list, "os", types.SimpleNamespace(path=path, scandir=os.scandir))
	missing = str(folder / "missing")
	piped = "text\n//server/share\nfiles\n%s\n%s\n%s" % (missing, folder / "b.txt", folder)
	loop = _loop(_say("{item}"), piped=piped, names="a*")
	files = [str(folder / "b.txt"), str(folder / "a.txt")]  # the names are only for the files in folders
	assert _said(run(loop)) == ["text", "//server/share", "files", missing, *files]
	assert looked == [missing, str(folder / "b.txt"), str(folder)]


def test_a_folder_is_an_item_itself(run, folder):
	_make(folder, "a.txt")
	assert _said(run(_loop(_say(), folder=str(folder), inFolders=False))) == [folder.name]


def test_a_folder_that_cannot_be_read(run, folder, monkeypatch):
	from keycubes.actions.builtins import _file_list

	def refuse(path):
		raise PermissionError(13, "Access is denied.", path)

	monkeypatch.setattr(_file_list, "os", types.SimpleNamespace(path=os.path, scandir=refuse))
	spoken = run(_loop(_say(), folder=str(folder)))
	assert spoken[-1] == "Error in Repeat: The folder cannot be read: Access is denied."


def test_limit(run, folder, monkeypatch, nvda):
	from keycubes.actions.builtins import _file_list, repeat

	monkeypatch.setattr(_file_list, "MAX_FILES", 2)
	monkeypatch.setattr(repeat, "MAX_ROUNDS", 2)
	_make(folder, "a", "b")
	assert _said(run(_loop(_say(), folder=str(folder)))) == ["a", "b"]
	_make(folder, "c")
	nvda.spoken.clear()
	assert any("more than 2 files" in text for text in run(_loop(_say(), folder=str(folder))))
	assert any("more than 2 items" in text for text in run(_loop(_say(), piped="a\nb\nc", inFolders=False)))
	assert "a" not in nvda.spoken


def test_stopping_an_empty_loop_and_a_slow_folder(engine, nvda, folder, monkeypatch):
	import threading

	from keycubes.actions.builtins import _file_list
	from keycubes.model import Workflow

	started = threading.Event()
	stopped = threading.Event()

	def slow(folder, patterns, subfolders, order, stop):
		started.set()
		assert stop.wait(5)
		stopped.set()
		return []

	monkeypatch.setattr(_file_list, "files_in_folder", slow)
	workflow = Workflow(name="T", enabled=True, actions=_loop(_say(), folder=str(folder)))
	engine.run_workflow(workflow)
	assert started.wait(5)
	engine.cancel_all()
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	assert stopped.wait(5)
	assert not any("Error" in text or "done" in text for text in nvda.spoken)

	def cancelling(*args):
		engine.cancel_all()
		return ["C:\\a"] * 3

	monkeypatch.setattr(_file_list, "files_in_folder", cancelling)
	workflow = Workflow(name="T", enabled=True, actions=_loop(folder=str(folder)))
	engine.run_workflow(workflow)
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	assert "T done" not in nvda.spoken


# -- the file manager -----------------------------------------------------------------
class _Closing:
	@property
	def HWND(self):
		raise OSError("the window is closing")


def _selected(run, nvda):
	nvda.spoken.clear()
	return _said(run([action("selectedFiles"), action("announce", message="{previous}")]))


def test_explorer_selection(manager, nvda, run, folder):
	_make(folder, "a.txt", "b.txt", "sub/c.txt")
	nvda.title, manager.name = "files - File Explorer", "a.txt"
	a, b = str(folder / "a.txt"), str(folder / "b.txt")
	manager.windows = [
		Explorer("files", a, [b], window=7),
		_Closing(),
		Explorer("files", a, [a, b, str(folder / "sub"), "::{645FF040-5081-101B-9F08-00AA002F954E}"]),
	]
	assert _selected(run, nvda) == [a + "\n" + b]
	manager.windows = [Explorer("files", a)]
	assert _selected(run, nvda) == [a]  # nothing is selected
	manager.name = "Downloads"  # the focus is in the tree of folders
	assert "No file is selected" in _selected(run, nvda)[0]
	manager.name, manager.windows = "a.txt", [Explorer("files", a, [str(folder / "sub")])]
	assert "No file is selected" in _selected(run, nvda)[0]  # only a folder
	manager.windows = []
	assert "No file is selected" in _selected(run, nvda)[0]


def test_explorer_tabs(manager, nvda, run, folder):
	"""All tabs have the same window handle."""
	_make(folder, "one/a.txt", "two/a.txt", "three/b.txt")
	paths = {name: str(folder / name / file) for name, file in (("one", "a.txt"), ("two", "a.txt"), ("three", "b.txt"))}
	manager.windows = [Explorer(name, path, [path]) for name, path in paths.items()]
	manager.name, nvda.title = "a.txt", "two and 2 more tabs - File Explorer"
	assert _selected(run, nvda) == [paths["two"]]
	manager.windows[0].LocationName = "two"
	manager.name = "b.txt"
	manager.windows[2].LocationName = "two"
	assert _selected(run, nvda) == [paths["three"]]


def test_desktop(manager, nvda, run, folder):
	_make(folder, "a.txt", "b.txt")
	a, b = str(folder / "a.txt"), str(folder / "b.txt")
	manager.classes[100], manager.name = "Progman", "a.txt"
	manager.windows = [Explorer("files", b, [b])]
	manager.desktop = Explorer("Desktop", a, [a, b])
	assert _selected(run, nvda) == [a + "\n" + b]
	manager.desktop = Explorer("Desktop", a)
	assert _selected(run, nvda) == [a]


def test_xplorer2(manager, nvda, run, folder, monkeypatch):
	_make(folder, "a.txt", "b.txt", "same.jpg", "same.xmp", "sub/c.txt")
	items = ["sub", "a.txt", "b.txt", "same"]
	selection = [0, 1, 2]
	nvda.app, manager.classes[100] = "xplorer2_64", "ATL:BrowserListView"

	def send(window, message, wParam=0, lParam=0):
		assert (window, message, lParam) == (100, 0x100C, 2)
		start = ctypes.c_ssize_t(wParam).value
		return next((index for index in selection if index > start), -1)

	accessible = types.SimpleNamespace(accName=lambda child: items[child - 1])
	monkeypatch.setitem(
		sys.modules, "oleacc", types.SimpleNamespace(AccessibleObjectFromWindow=lambda window, kind: accessible)
	)
	monkeypatch.setattr(manager.module, "_child_window", lambda window, control: control)
	monkeypatch.setattr(manager.module, "_window_text", lambda window: str(folder) if window == 1502 else "")
	monkeypatch.setattr(manager.module, "_send", send)
	assert _selected(run, nvda) == ["%s\n%s" % (folder / "a.txt", folder / "b.txt")]
	selection.clear()
	for name, expected in (("b.txt", "b.txt"), ("b", "b.txt"), ("b.txt  1 KB  01/02/2026", "b.txt")):
		manager.name = name
		assert _selected(run, nvda) == [str(folder / expected)], name
	nvda.pump()
	ctx = types.SimpleNamespace(wait_for=lambda event, timeout: event.wait(timeout))
	for name, found in (("sub", ["sub"]), ("b", ["b.txt"]), ("other", [])):
		manager.name = name
		place = manager.module.current_place()
		assert manager.module.paths_at(ctx, place, folders=True) == [str(folder / path) for path in found]
	for name in ("same", "sub", "other"):  # two files could be meant, a folder, not there
		manager.name = name
		assert "No file is selected" in _selected(run, nvda)[0], name
	selection.append(1)
	manager.classes[100] = "SysTreeView32"  # the focus is in the tree of folders
	manager.name = "sub"
	assert "No file is selected" in _selected(run, nvda)[0]


def test_the_results_of_a_search_in_xplorer2(manager, nvda, run, folder, monkeypatch):
	"""They come from many folders, so the window has no address, and each row has its own path."""
	_make(folder, "one/same.txt", "two/same.txt", "two/b, c.txt")
	columns = ["Name", "Size", "Path", "Modified"]
	rows = [("same.txt", "one"), ("same.txt", "two"), ("b, c", "two")]
	selection, focused = [1, 2], 0
	nvda.app, manager.classes[100] = "xplorer2_64", "ATL:BrowserListView"

	def send(window, message, wParam=0, lParam=0):
		start = ctypes.c_ssize_t(wParam).value
		return next((index for index in (selection if lParam == 2 else [focused]) if index > start), -1)

	def describe(child):
		values = {"Size": "1,234", "Path": str(folder / rows[child - 1][1]) + "\\", "Modified": "1/13/2026 12:03"}
		return ", ".join("%s: %s" % (name, values[name]) for name in columns if name != "Name")

	windows = {
		100: types.SimpleNamespace(accName=lambda child: rows[child - 1][0], accDescription=describe),
		7: types.SimpleNamespace(accName=lambda child: columns[child - 1], accChildCount=4),
	}
	oleacc = types.SimpleNamespace(AccessibleObjectFromWindow=lambda window, kind: windows[window])
	monkeypatch.setitem(sys.modules, "oleacc", oleacc)
	monkeypatch.setattr(manager.module, "_child_window", lambda window, control: 0)
	monkeypatch.setattr(manager.module, "_child_of_class", lambda window, name: 7)
	monkeypatch.setattr(manager.module, "_send", send)
	two = folder / "two"
	assert _selected(run, nvda) == ["%s\n%s" % (two / "same.txt", two / "b, c.txt")]
	selection.clear()
	assert _selected(run, nvda) == [str(folder / "one" / "same.txt")]
	columns.remove("Path")
	windows[7].accChildCount = 3
	assert "Add the column Path" in _selected(run, nvda)[0]


def test_file_names_that_begin_alike(manager):
	find = manager.module._name_finder(["a", "a.b.txt", "report.txt", "report.txt.bak"])
	assert find("a.b") == "a.b.txt"
	assert find("report.txt 3 KB") == "report.txt"
	assert find("report.txt.bak 3 KB") == "report.txt.bak"


def test_outside_a_file_manager(manager, nvda, run):
	nvda.app = "notepad"
	assert "Go to a file in File Explorer" in _selected(run, nvda)[0]
	assert not manager.com


def test_a_file_manager_that_fails_or_hangs(manager, nvda, run, monkeypatch):
	import time

	def fail(place, selected):
		raise OSError("C:\\private")

	monkeypatch.setattr(manager.module, "_explorer_paths", fail)
	spoken = _selected(run, nvda)
	assert "did not answer" in spoken[0] and "private" not in spoken[0]
	monkeypatch.setattr(manager.module, "TIMEOUT_S", 0.2)
	monkeypatch.setattr(manager.module, "_explorer_paths", lambda place, selected: time.sleep(0.6) or [])
	assert "did not answer" in _selected(run, nvda)[0]
	time.sleep(0.6)  # let the helper thread end


def test_focused_file_for_other_actions(manager, nvda, engine, folder):
	_make(folder, "a.txt", "b.txt")
	manager.name, manager.windows = "a.txt", [Explorer("x", str(folder / "a.txt"), [str(folder / "b.txt")])]
	ctx = engine.ActionContext(engine._RunState(), action("selectedFiles"), "", 0)
	assert manager.module.focused_file(ctx) == str(folder / "a.txt")
	manager.name = "other"
	assert manager.module.focused_file(ctx) == ""
