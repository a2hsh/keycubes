"""Get image, Change image, the folder for its pictures, and recognizing image files.

wx is a stand-in here. tests/dialogs/check_images.py converts and copies with the real one.
"""

import contextlib
import os
import subprocess
import struct
import sys
import tempfile
import threading
import types

import pytest

from keycubes_helpers import RecogImageInfo, action

PNG = b"\x89PNG\r\n\x1a\n" + bytes(30)


class Picture:
	"""A wx.Image."""

	def __init__(self, width=0, height=0, colours=b""):
		self.size, self.colours = (width, height), bytes(colours)

	def SaveFile(self, path, kind):
		assert threading.current_thread() is not threading.main_thread()
		if self.size == (0, 0):
			return False
		with open(path, "wb") as f:
			f.write(PNG + self.colours)
		return True


class Clipboard:
	"""wx.TheClipboard. ``content`` is by format; Open fails ``busy`` times."""

	def __init__(self):
		self.content, self.busy, self.is_open = {}, 0, False

	def Open(self):
		if self.busy:
			self.busy -= 1
			return False
		self.is_open = True
		return True

	def Close(self):
		self.is_open = False

	def IsSupported(self, format_):
		assert self.is_open
		return format_ in self.content

	def GetData(self, data):
		assert self.is_open and threading.current_thread() is threading.main_thread()
		data.content = self.content[data.format]
		return True


class _Data:
	def GetFilenames(self):
		return self.content

	def GetBitmap(self):
		return types.SimpleNamespace(IsOk=lambda: True, ConvertToImage=lambda: self.content)


@pytest.fixture
def temp(tmp_path, monkeypatch):
	"""The folder of Windows for temporary files."""
	folder = tmp_path / "temp"
	folder.mkdir()
	monkeypatch.setattr(tempfile, "tempdir", str(folder))
	return folder


@pytest.fixture
def screen(nvda, temp, monkeypatch):
	import wx
	from keycubes.actions.builtins import _capture, get_image

	state = types.SimpleNamespace(captured=[], clipboard=Clipboard(), objects={}, fails=None)

	def capture(info):
		assert threading.current_thread() is threading.main_thread()
		if state.fails:
			raise state.fails
		state.captured.append((info.screenLeft, info.screenTop, info.screenWidth, info.screenHeight))
		return bytes((1, 2, 3, 0)) * (info.recogWidth * info.recogHeight)

	for name, value in {
		"Image": Picture,
		"BITMAP_TYPE_PNG": 15,
		"LogNull": contextlib.nullcontext,
		"TheClipboard": state.clipboard,
		"DF_FILENAME": "files",
		"DF_BITMAP": "bitmap",
		"DataFormat": lambda format_: format_,
		"FileDataObject": type("FileDataObject", (_Data,), {"format": "files"}),
		"BitmapDataObject": type("BitmapDataObject", (_Data,), {"format": "bitmap"}),
	}.items():
		monkeypatch.setattr(wx, name, value, raising=False)

	content = types.ModuleType("contentRecog")
	content.RecogImageInfo = RecogImageInfo
	exceptions = types.ModuleType("exceptions")
	exceptions.CallCancelled = type("CallCancelled", (Exception,), {})
	monkeypatch.setitem(sys.modules, "contentRecog", content)
	monkeypatch.setitem(sys.modules, "exceptions", exceptions)
	# A second screen to the left of the main one.
	monkeypatch.setattr(_capture, "_all_screens", lambda: (-100, 0, 300, 80))
	monkeypatch.setattr(_capture, "chosen_object", lambda choice: state.objects.get(choice))
	monkeypatch.setattr(get_image, "capture", capture)
	return state


def _object(location, hidden=False):
	"""An NVDA object, whose location is irrelevant if it is hidden or has none."""
	return types.SimpleNamespace(
		location=location, hasIrrelevantLocation=hidden or not location or not any(location)
	)


@pytest.fixture
def get(nvda, run):
	"""Run Get image in a workflow. Returns its output, or raises AssertionError with the error."""

	def _get(source, piped=None, **params):
		nvda.spoken.clear()
		step = action("getImage", source=source, **params)
		first = action("setVariable", name="in", value=piped or "")
		if piped is not None:
			step.inputFrom = "var:in"
		spoken = run([first, step, action("announce", message="={previous}")], onStart=[], onFinish=[])
		assert len(spoken) == 1
		assert spoken[0].startswith("="), spoken[0]
		return spoken[0][1:]

	return _get


def _fails(get, text, *args, **params):
	with pytest.raises(AssertionError, match=text) as error:
		get(*args, **params)
	return str(error.value)


# -- the screen -----------------------------------------------------------------------
@pytest.mark.parametrize(
	("source", "expected"),
	[
		("item", (-100, 10, 60, 20)),  # the part that is on a screen
		("focus", (1, 2, 3, 4)),
		("navigator", (5, 6, 7, 8)),
		("window", (0, 0, 200, 80)),
		("screen", (-100, 0, 300, 80)),
	],
)
def test_pictures_of_the_screen(screen, get, temp, source, expected):
	screen.objects = {
		"item": _object((-150, 10, 110, 20)),
		"focus": _object((1, 2, 3, 4)),
		"navigator": _object((5, 6, 7, 8)),
		"window": _object((0, 0, 200, 5000)),
	}
	path = get(source)
	assert screen.captured == [expected]
	with open(path, "rb") as f:
		assert f.read() == PNG + bytes((3, 2, 1)) * (expected[2] * expected[3])  # red comes first
	assert os.path.dirname(os.path.dirname(path)) == str(temp)
	assert get(source) != path  # an earlier picture stays as it is


@pytest.mark.parametrize(
	"item",
	[None, _object(None), _object((0, 0, 0, 0)), _object((0, 0, 9, 9), hidden=True), _object((500, 0, 9, 9))],
)
def test_an_item_that_is_not_visible(screen, get, temp, item):
	screen.objects["item"] = item
	_fails(get, "not visible on the screen", "item")
	assert not list(temp.iterdir())


def test_problems_with_the_screen(screen, get, nvda):
	screen.fails = RuntimeError("The screen cannot be captured while Screen Curtain is on")
	_fails(get, "Screen Curtain is on", "screen")
	nvda.locked = True
	_fails(get, "computer is locked", "screen")


def test_a_picture_that_cannot_be_saved(screen, get, monkeypatch):
	def refuse(**_options):
		raise PermissionError(13, "Access is denied", "C:\\private")

	with monkeypatch.context() as patch:
		patch.setattr(tempfile, "mkdtemp", refuse)
		assert "private" not in _fails(get, "could not be saved", "screen")
	screen.clipboard.content = {"bitmap": Picture()}  # its SaveFile returns False
	_fails(get, "could not be saved", "clipboard")


# -- the clipboard --------------------------------------------------------------------
def test_a_copied_picture(screen, get):
	screen.clipboard.content = {"bitmap": Picture(1, 1, b"abc")}
	screen.clipboard.busy = 2
	with open(get("clipboard"), "rb") as f:
		assert f.read() == PNG + b"abc"
	assert not screen.clipboard.is_open


def test_a_copied_file_keeps_its_path(screen, get, tmp_path, temp):
	image, text = tmp_path / "صورة.png", tmp_path / "a.txt"
	image.write_bytes(PNG)
	text.write_text("text")
	# Some programs add a picture of the file. The file itself is better.
	screen.clipboard.content = {"files": [str(image)], "bitmap": Picture(1, 1)}
	assert get("clipboard") == str(image)
	screen.clipboard.content = {"files": [str(text)]}
	assert "a.txt" not in _fails(get, "not an image", "clipboard")
	screen.clipboard.content = {"files": [str(image), str(image)]}
	_fails(get, "several files", "clipboard")
	assert not list(temp.iterdir())


def test_a_clipboard_without_an_image(screen, get, monkeypatch, engine):
	_fails(get, "no image on the clipboard", "clipboard")
	monkeypatch.setattr(engine, "_CLIPBOARD_RETRIES_S", (0, 0))
	screen.clipboard.busy = 10
	_fails(get, "in use by another program", "clipboard")


# -- files ----------------------------------------------------------------------------
def test_the_focused_file(screen, get, tmp_path, monkeypatch):
	from keycubes.actions.builtins import get_image

	path = tmp_path / "a.png"
	path.write_bytes(PNG)
	monkeypatch.setattr(get_image, "focused_file", lambda ctx: str(path))
	assert get("focusedFile", piped="ignored") == str(path)
	monkeypatch.setattr(get_image, "focused_file", lambda ctx: "")
	_fails(get, "Go to an image file first", "focusedFile")


def test_a_path(screen, get, tmp_path):
	path = tmp_path / "a.png"
	path.write_bytes(PNG)
	assert get("path", path='"%s"' % path) == str(path)
	assert get("path", piped=" %s\n" % path, path="other") == str(path)
	_fails(get, '"Path of the image file" is empty', "path", path="{missing}")
	for bad, message in (("\\missing.png", "does not exist"), ("\0", "does not exist"), ("", "could not be opened")):
		assert str(tmp_path) not in _fails(get, message, "path", path=str(tmp_path) + bad)


@pytest.mark.parametrize(
	("start", "expected"),
	[
		(PNG, "image/png"),
		(b"\xff\xd8\xff\xe0", "image/jpeg"),
		(b"GIF89a", "image/gif"),
		(b"BM", "image/bmp"),
		(b"II*\0", "image/tiff"),
		(b"RIFF\1\2\3\4WEBPVP8 ", "image/webp"),
		(b"\0\0\0\x18ftypheic\0\0\0\0", "image/heic"),
		(b"\0\0\0\x18ftypavif\0\0\0\0", "image/avif"),
		(b"\0\0\0\x18ftypisom\0\0\0\0", ""),  # a video
		(b"RIFF\1\2\3\4WAVE", ""),
		(b"<svg>", ""),
		(b"", ""),
	],
)
def test_the_content_decides_what_is_an_image(nvda, tmp_path, start, expected):
	from keycubes.actions.builtins._images import image_type

	path = tmp_path / "file.txt"
	path.write_bytes(start)
	if expected:
		assert image_type(str(path)) == expected
	else:
		with pytest.raises(RuntimeError, match="not an image"):
			image_type(str(path))


def test_the_form(nvda):
	from keycubes.actions import registry
	from keycubes.actions.base import effective_state

	image = registry.get("getImage")
	assert image.form_state({"source": "item"}).disabled == {"path", "inputFrom"}
	assert image.form_state({"source": "path", "inputFrom": "none"}).disabled == set()
	assert effective_state(image, {"source": "path", "inputFrom": "previous"}).disabled == {"path"}
	assert image.summarize({"source": "item"}) == "Get image: item"
	for type_ in ("getImage", "changeImage", "aiRequest"):
		labels = [field.label for field in registry.get(type_).fields]
		keys = [label[label.index("&") + 1].lower() for label in labels]
		assert len(set(keys)) == len(keys)


# -- Change image ---------------------------------------------------------------------
@pytest.fixture
def change(act, nvda, temp, tmp_path, monkeypatch):
	"""Run Change image on files with these names. Returns the names of the results, and has the calls
	of the converter in ``calls``."""
	from keycubes.actions.builtins import change_image

	calls = []

	def changed(path, longest_side, as_png):
		calls.append((os.path.basename(path), longest_side, as_png))
		if "bad" in path:
			raise RuntimeError("damaged")
		return path.encode()

	def _change(*names, **params):
		paths = [tmp_path / name for name in names]
		for path in paths:
			path.touch()
		output = act("changeImage", input="\n".join('"%s"' % path for path in paths), **params)
		results = output.split("\n")
		assert [open(result, "rb").read() for result in results] == [str(path).encode() for path in paths]
		return [os.path.splitext(result)[1] for result in results]

	monkeypatch.setattr(change_image, "changed", changed)
	_change.calls = calls
	return _change


def test_change_image_gives_a_new_file_for_each_picture(change):
	assert change("a.png", "صورة.bmp") == [".jpg", ".jpg"]
	assert change("a.png", longestSide="200", format="png") == [".png"]
	assert change.calls == [("a.png", 1600, False), ("صورة.bmp", 1600, False), ("a.png", 200, True)]


def test_change_image_says_what_is_wrong(change, act):
	with pytest.raises(RuntimeError, match="^damaged$"):
		change("bad.png")
	with pytest.raises(RuntimeError, match="^Image 2: damaged$"):
		change("a.png", "bad.png", "c.png")
	with pytest.raises(RuntimeError, match="more than 100"):
		change(*map(str, range(101)))
	with pytest.raises(ValueError, match="at least 1"):
		change("a.png", longestSide=0)
	with pytest.raises(ValueError, match="unknown option"):
		change("a.png", format="webp")
	with pytest.raises(ValueError, match="Line 1"):
		act("changeImage", files="gone.png")
	with pytest.raises(ValueError, match="empty"):
		act("changeImage", files=" ")


def test_change_image_stops_between_two_pictures(change, engine, act, tmp_path):
	run = engine._Run("")
	run.cancelled.set()
	(tmp_path / "a.png").touch()
	with pytest.raises(engine.WorkflowCancelled):
		act("changeImage", input=str(tmp_path / "a.png"), run=run)
	assert not change.calls


# -- the folder -----------------------------------------------------------------------
_OTHER_NVDA = """
import os, sys, tempfile
folder = tempfile.mkdtemp(prefix="keycubes-files-", dir=sys.argv[1])
marker = open(os.path.join(folder, "in-use"), "wb")
open(os.path.join(folder, "image-1.png"), "wb").close()
print(folder, flush=True)
sys.stdin.read()
"""


def test_only_the_latest_pictures_are_kept(nvda, temp, monkeypatch):
	from keycubes import temp_files

	monkeypatch.setattr(temp_files, "_KEPT", {"image": 2, "recording": 1})
	paths = []
	for _number in range(4):
		paths.append(temp_files.new_path(".png"))
		with open(paths[-1], "wb"):
			pass
	recordings = [temp_files.new_path(".wav", temp_files.RECORDING)]
	open(recordings[0], "wb").close()
	assert [os.path.exists(path) for path in paths + recordings] == [False, False, True, True, True]
	temp_files.new_path(".wav", temp_files.RECORDING)
	assert not os.path.exists(recordings[0])


def test_the_folder_ends_with_the_plugin(nvda, temp):
	from keycubes import temp_files

	assert not list(temp.iterdir())  # nothing before the first picture
	paths = [temp_files.new_path(".png") for _number in range(2)]
	folder = os.path.dirname(paths[0])
	assert len(set(paths)) == 2 and {os.path.dirname(path) for path in paths} == {folder}
	open(paths[0], "wb").close()
	temp_files.end()
	assert not list(temp.iterdir())
	with pytest.raises(RuntimeError, match="closing"):
		temp_files.new_path(".png")
	temp_files.end()
	assert not [record for record in nvda.log.records if record[0] == "error"]


def test_only_abandoned_folders_are_deleted(nvda, temp):
	from keycubes import temp_files

	own = os.path.dirname(temp_files.new_path(".png"))
	other = subprocess.Popen(
		[sys.executable, "-c", _OTHER_NVDA, str(temp)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
	)
	try:
		used = other.stdout.readline().strip()
		new, old = temp / "keycubes-files-new", temp / "keycubes-files-old"
		for folder in (new, old, temp / "somebody-else"):
			folder.mkdir()
		os.utime(old, (1, 1))
		temp_files._delete_leftovers()
		names = {str(entry) for entry in temp.iterdir()}
		assert names == {own, used, str(new), str(temp / "somebody-else")}
		assert os.path.exists(os.path.join(used, "image-1.png"))
	finally:
		other.kill()  # as in a crash: nothing is cleaned up
		other.communicate()
	temp_files._delete_leftovers()
	assert not os.path.exists(used) and os.path.exists(own)
	temp_files.end()


def test_cleaning_never_raises(nvda, monkeypatch):
	from keycubes import temp_files

	def fail(*_args, **_options):
		raise OSError

	monkeypatch.setattr(tempfile, "gettempdir", fail)
	temp_files._delete_leftovers()
	monkeypatch.setattr(threading, "Thread", fail)
	temp_files.start()
	monkeypatch.setattr(temp_files, "_folder", "x")  # without a marker, which cannot happen
	temp_files.end()
	assert len([record for record in nvda.log.records if record[0] == "error"]) == 3


# -- how large a picture is ------------------------------------------------------------
def _tiff(width_type, *more, order="<"):
	"""The start of a TIFF file with 12,800 x 12,800 pixels."""
	tags = [(256, width_type, 1, 12800), (257, width_type, 1, 12800), *more]
	entries = b"".join(struct.pack(order + "HHLL", *tag) for tag in tags)
	return (b"II*\0" if order == "<" else b"MM\0*") + struct.pack(order + "LH", 8, len(tags)) + entries + bytes(4)


_SIZE_IN_JPEG = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, 12000, 16000, 1) + bytes(3)
_SMALL_IN_JPEG = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, 10, 10, 1) + bytes(3)


def _gif(*frames):
	start = b"GIF89a" + struct.pack("<HH", 1, 1) + b"\x80\0\0" + bytes(6) + b"!\xf9\4" + bytes(5)
	return start + b"".join(b"," + struct.pack("<HHHHB", 0, 0, *frame, 0) + b"\2\2\x44\1\0" for frame in frames) + b";"


def _icon(*headers):
	start = struct.pack("<HHH", 0, 1, len(headers))
	places = [6 + 16 * len(headers) + sum(map(len, headers[:n])) for n in range(len(headers))]
	entries = b"".join(struct.pack("<BBBBHHLL", 16, 16, 0, 0, 1, 1, 40, place) for place in places)
	return start + entries + b"".join(headers)


def _bitmap(width, height):
	return struct.pack("<LllHH", 40, width, 2 * height, 1, 1) + bytes(24)


@pytest.mark.parametrize(
	("kind", "data", "size"),
	[
		("tiff", _tiff(4), (12800, 12800)),
		("tiff", _tiff(4, order=">"), (12800, 12800)),
		("tiff", _tiff(9), (0, 0)),  # signed: it was 0 x 0 for the limit, but not for wx
		("tiff", _tiff(9, (256, 4, 1, 5), (257, 4, 1, 5)), (0, 0)),  # the second ones do not count
		("tiff", _tiff(4, (322, 4, 1, 90000), (323, 4, 1, 16)), (90000, 12800)),
		("jpeg", b"\xff\xd8" + _SIZE_IN_JPEG, (16000, 12000)),
		("jpeg", b"\xff\xd8" + b"\xff" * 5 + _SIZE_IN_JPEG, (16000, 12000)),  # with fill bytes it was 0 x 0 as well
		("jpeg", b"\xff\xd8xyz" + _SIZE_IN_JPEG, (16000, 12000)),
		("jpeg", b"\xff\xd8\xff\xd0\xff\x01" + _SIZE_IN_JPEG + _SMALL_IN_JPEG, (16000, 12000)),
		("jpeg", b"\xff\xd8\xff\xe0\0\4ab" + _SIZE_IN_JPEG, (16000, 12000)),
		("jpeg", b"\xff\xd8\xff\xda" + _SIZE_IN_JPEG, (0, 0)),
		("jpeg", b"\xff\xd8", (0, 0)),
		("gif", _gif((20000, 20000)), (20000, 20000)),
		("gif", _gif(*[(100, 100)] * 10), (100, 250)),  # wx keeps every picture of an animation
		("gif", _gif(), (1, 1)),
		("x-icon", _icon(_bitmap(16, 16), _bitmap(16000, 16000), b""), (16000, 16000)),
		("x-icon", _icon(b"\x89PNG" + bytes(12) + struct.pack(">LL", 256, 256)), (256, 256)),
		("x-icon", b"\0\0\1\0", (0, 0)),
	],
)
def test_the_size_that_counts_for_the_limit(engine, kind, data, size):
	from keycubes.actions.builtins import _images

	assert _images._dimensions(data, "image/" + kind) == size


@pytest.mark.parametrize("kind", ["tiff", "jpeg", "png", "gif", "bmp"])
def test_a_picture_of_unknown_size_is_refused(engine, kind):
	from keycubes.actions.builtins import _images

	with pytest.raises(RuntimeError, match="could not be read"):
		_images.converted(b"\0" * 5, "image/" + kind, 100)
