"""Files on the clipboard, and the action Clipboard.

The clipboard of Windows is a stand-in here. tests/dialogs/check_clipboard.py uses a real one, and
real pictures.
"""

import contextlib
import ctypes
import struct
import sys
import threading
import types

import pytest
from keycubes_helpers import action


@pytest.fixture
def windows(nvda, monkeypatch):
	"""The clipboard as formats and data. Opening it fails ``busy`` times, and it refuses the format
	``refused``."""
	import keycubes.actions  # noqa: F401 - loads the built-in actions
	from keycubes.actions.builtins import _clipboard_files

	kernel = _clipboard_files._kernel32
	kernel.GlobalSize.argtypes, kernel.GlobalSize.restype = [ctypes.c_void_p], ctypes.c_size_t
	state = types.SimpleNamespace(content={13: b"old"}, busy=0, refused=None, is_open=False, module=_clipboard_files)
	state.registered = {"Preferred DropEffect": 0xC001, "PNG": 0xC002}
	state.allocated, state.freed = [], []

	@contextlib.contextmanager
	def open_clipboard(window):
		assert threading.current_thread() is threading.main_thread() and window == 1
		if state.busy:
			state.busy -= 1
			raise ctypes.WinError(5)
		state.is_open = True
		try:
			yield
		finally:
			state.is_open = False

	def set_data(format_, handle):
		assert state.is_open
		if format_ == state.refused:
			return None
		state.content[format_] = ctypes.string_at(kernel.GlobalLock(handle), kernel.GlobalSize(handle))
		kernel.GlobalUnlock(handle)
		state.allocated.remove(handle)
		kernel.GlobalFree(handle)
		return handle

	def allocate(flags, size):
		handle = kernel.GlobalAlloc(flags, size) if size < 10_000 else None
		if handle:
			state.allocated.append(handle)
		return handle

	def free(handle):
		state.allocated.remove(handle)
		kernel.GlobalFree(handle)

	winuser = sys.modules["winUser"]
	winuser.openClipboard = open_clipboard
	winuser.emptyClipboard = lambda: state.content.clear()
	monkeypatch.setattr(
		_clipboard_files,
		"_user32",
		types.SimpleNamespace(
			IsClipboardFormatAvailable=lambda format_: format_ in state.content,
			RegisterClipboardFormatW=state.registered.get,
			SetClipboardData=set_data,
			GetClipboardData=lambda format_: 7 if state.is_open else None,
		),
	)
	monkeypatch.setattr(
		_clipboard_files,
		"_kernel32",
		types.SimpleNamespace(
			GlobalAlloc=allocate, GlobalFree=free, GlobalLock=kernel.GlobalLock, GlobalUnlock=kernel.GlobalUnlock
		),
	)
	yield state
	assert not state.allocated and not state.is_open  # no memory is lost


@pytest.fixture
def files(tmp_path):
	paths = [tmp_path / name for name in ("ملف 😀.txt", "b.txt")]
	for path in paths:
		path.write_text("x")
	return [str(path) for path in paths]


def _names(windows):
	header = struct.unpack("<LllLL", windows.content[15][:20])
	assert header == (20, 0, 0, 0, 1)
	names = windows.content[15][20:].decode("utf-16-le")
	return names[: names.index("\0\0")].split("\0")


# -- copying --------------------------------------------------------------------------
def test_copying_files(windows, act, files):
	windows.busy = 2
	assert act("clipboard", mode="setFiles", text='"%s"\r\n\n %s \n' % tuple(files)) is None
	assert _names(windows) == files
	assert set(windows.content) == {15, 0xC001} and windows.content[0xC001][:4] == b"\1\0\0\0"  # copy, not move


def test_the_input_replaces_the_field(windows, act, files):
	act("clipboard", input=files[1].replace("\\", "/"), mode="setFiles", text="ignored")
	assert _names(windows) == [files[1]]  # with the separators of Windows


@pytest.mark.parametrize(("width", "height", "loaded"), [(20000, 20000, False), (0, 5, False), (7000, 7000, True)])
def test_a_large_picture_is_not_even_loaded(windows, tmp_path, monkeypatch, width, height, loaded):
	"""A file of 48 kilobytes took 650 megabytes, although only the file was copied in the end."""
	import wx

	asked = []

	class Image:
		def LoadFile(self, stream):
			asked.append(stream.read())
			return False

	monkeypatch.setattr(wx, "LogNull", contextlib.nullcontext, raising=False)
	monkeypatch.setattr(wx, "Image", Image, raising=False)
	path = tmp_path / "a.png"
	path.write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">L4sLL", 13, b"IHDR", width, height))
	assert windows.module._picture(str(path)) == []
	assert bool(asked) == loaded


def test_a_picture_comes_with_its_pixels(windows, act, files, monkeypatch):
	asked = []
	monkeypatch.setattr(windows.module, "_picture", lambda path: asked.append(path) or [(0xC002, b"png"), (8, b"dib")])
	act("clipboard", mode="setFiles", text="\n".join(files))
	assert not asked  # with several files, one picture would be misleading
	act("clipboard", mode="setFiles", text=files[0])
	assert asked == [files[0]] and list(windows.content) == [15, 0xC001, 0xC002, 8]


@pytest.mark.parametrize("text", ["b.txt", "{folder}", "{folder}\\missing.txt", "{folder}\\a?.txt", "a\0b"])
def test_what_is_no_file(windows, act, files, tmp_path, text):
	text = text.replace("{folder}", str(tmp_path))
	with pytest.raises(ValueError, match="There is no such file") as error:
		act("clipboard", mode="setFiles", text=text, variables={})
	assert str(tmp_path) not in str(error.value)
	with pytest.raises(ValueError, match="Line 2"):
		act("clipboard", mode="setFiles", text=files[0] + "\n" + text)
	assert windows.content == {13: b"old"}


@pytest.mark.parametrize("text", ["", " \n ", '""'])
def test_no_file(windows, act, text):
	with pytest.raises(ValueError, match='"Text, or paths of files" is empty'):
		act("clipboard", mode="setFiles", text=text)
	assert windows.content == {13: b"old"}


def test_a_busy_clipboard(windows, act, engine, files, monkeypatch):
	monkeypatch.setattr(engine, "_CLIPBOARD_RETRIES_S", (0, 0))
	windows.busy = 5
	with pytest.raises(RuntimeError, match="in use by another program"):
		act("clipboard", mode="setFiles", text=files[0])
	assert windows.content == {13: b"old"}


def test_nothing_half_written_stays(windows, act, files, monkeypatch):
	for windows.refused in (15, 0xC001):
		windows.content = {13: b"old"}
		with pytest.raises(RuntimeError, match="could not copy"):
			act("clipboard", mode="setFiles", text=files[0])
		assert windows.content == {}
	windows.content = {13: b"old"}
	monkeypatch.setattr(windows.module, "_picture", lambda path: [(8, bytes(20_000))])
	with pytest.raises(RuntimeError, match="not enough memory"):
		act("clipboard", mode="setFiles", text=files[0])
	assert windows.content == {13: b"old"}  # nothing was deleted yet


# -- reading --------------------------------------------------------------------------
def test_get_gives_the_paths_of_copied_files(windows, nvda, run, files, monkeypatch):
	def query(drop, number, name, size):
		if number == 0xFFFFFFFF:
			return len(files)
		if name:
			name.value = files[number][: size - 1]
		return len(files[number])

	monkeypatch.setattr(windows.module, "_shell32", types.SimpleNamespace(DragQueryFileW=query))
	nvda.clipboard = "text"
	steps = [action("clipboard", mode="get"), action("announce", message="={previous}")]
	assert "=text" in run(steps)
	windows.content[15] = b""
	windows.busy = 2
	assert "=" + "\n".join(files) in run(steps)
	assert "text" in run([action("clipboard", mode="read")])
	nvda.clipboard_is_private = True
	assert "=" + "\n".join(files) in run(steps)
	nvda.spoken.clear()
	assert "clipboard is private" in run(steps, automatic=True)[1]


def test_a_blank_field_means_the_previous_result(windows, run, files):
	run([action("setVariable", name="x", value=files[0]), action("clipboard", mode="setFiles")])
	assert _names(windows) == [files[0]]


def test_the_form(nvda):
	from keycubes.actions import registry
	from keycubes.actions.base import effective_state

	clipboard = registry.get("clipboard")
	assert effective_state(clipboard, {"mode": "setFiles"}).disabled == {"outputTo"}
	assert effective_state(clipboard, {"mode": "setFiles", "inputFrom": "previous"}).disabled == {"text", "outputTo"}
	assert clipboard.form_state({"mode": "get"}).disabled == {"text", "inputFrom"}
