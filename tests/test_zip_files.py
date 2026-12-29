"""Compress and Extract of the File operation action, also with files that somebody made to do harm."""

import io
import os
import shutil
import stat
import struct
import subprocess
import zipfile

import pytest


@pytest.fixture
def folder(tmp_path):
	for name in ("from", "to"):
		(tmp_path / name).mkdir()
	return tmp_path


@pytest.fixture
def compress(act, folder):
	def _compress(*paths, to=None, if_exists="number", **options):
		return act(
			"fileOperation",
			operation="compress",
			content="\n".join(map(str, paths)),
			path=str(to or folder / "to"),
			ifExists=if_exists,
			**options,
		)

	return _compress


@pytest.fixture
def extract(act, folder):
	def _extract(path, to=None, if_exists="number", **options):
		target = str(folder / "to") if to is None else str(to)
		return act("fileOperation", operation="extract", path=str(path), target=target, ifExists=if_exists, **options)

	return _extract


@pytest.fixture
def make(folder):
	"""Write a zip file with ``{name or ZipInfo: content}``, and return its path."""

	def _make(files, name="a.zip"):
		path = folder / "from" / name
		with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
			for file, content in files.items():
				archive.writestr(file, content)
		return path

	return _make


def _tree(folder):
	"""Everything in a folder, as {path with slashes: content}. Folders have None."""
	return {
		path.relative_to(folder).as_posix(): None if path.is_dir() else path.read_bytes() for path in folder.rglob("*")
	}


def _names(path):
	with zipfile.ZipFile(path) as archive:
		assert archive.testzip() is None
		return sorted(archive.namelist())


# -- compressing ----------------------------------------------------------------------
@pytest.fixture
def files(folder):
	"""A file, and a folder with a file, an empty folder and a link."""
	root = folder / "from"
	(root / "تقرير.txt").write_text("report")
	(root / "Photos" / "2026" / "empty").mkdir(parents=True)
	(root / "Photos" / "2026" / "a.jpg").write_bytes(b"x" * 3_000_000)
	subprocess.run(["cmd", "/c", "mklink", "/J", str(root / "Photos" / "link"), str(root)], check=True, capture_output=True)
	return root


def test_files_and_folders_come_out_as_they_went_in(compress, extract, files, folder):
	path = compress(files / "تقرير.txt", '"%s"' % (files / "Photos"), to=folder / "to" / "all")
	assert path == str(folder / "to" / "all.zip")
	assert _names(path) == ["Photos/2026/a.jpg", "Photos/2026/empty/", "تقرير.txt"]
	assert os.path.getsize(path) < 100_000
	assert extract(path) == str(folder / "to" / "all")
	assert _tree(folder / "to" / "all") == {
		"Photos": None,
		"Photos/2026": None,
		"Photos/2026/a.jpg": b"x" * 3_000_000,
		"Photos/2026/empty": None,
		"تقرير.txt": b"report",
	}
	assert sorted(os.listdir(folder / "to")) == ["all", "all.zip"]


def test_the_time_of_a_file_is_kept(compress, extract, folder, files):
	os.utime(files / "تقرير.txt", (1_500_000_000, 1_500_000_000))
	result = extract(compress(files / "تقرير.txt"))
	assert os.path.getmtime(os.path.join(result, "تقرير.txt")) == 1_500_000_000
	os.utime(files / "تقرير.txt", (0, 0))  # zip files know no year before 1980
	compress(files / "تقرير.txt")


def test_the_name_of_the_zip_file(compress, files, folder):
	to = folder / "to"
	(to / "v1.0").mkdir()
	assert compress(files / "Photos") == str(to / "Photos.zip")
	assert compress(files / "Photos") == str(to / "Photos (2).zip")
	assert compress(files / "تقرير.txt", files / "Photos", to=to / "v1.0") == str(to / "v1.0" / "تقرير.zip")
	assert compress(files / "Photos", to=to / "backup 2026.12") == str(to / "backup 2026.12.zip")


def test_if_the_zip_file_exists(compress, files, folder):
	first = folder / "to" / "a.zip"
	compress(files / "Photos", to=first)
	with pytest.raises(RuntimeError, match="already a file"):
		compress(files / "تقرير.txt", to=first, if_exists="fail")
	assert compress(files / "تقرير.txt", to=first, if_exists="replace") == str(first)
	assert _names(first) == ["تقرير.txt"]
	# The old zip file is in the folder that is compressed.
	inside = files / "Photos" / "Photos.zip"
	for _round in range(2):
		assert compress(files / "Photos", to=inside, if_exists="replace") == str(inside)
	assert _names(inside) == ["Photos/2026/a.jpg", "Photos/2026/empty/"]


def test_the_same_name_from_two_folders(compress, files, folder):
	(folder / "to" / "تقرير.txt").touch()
	path = compress(files / "تقرير.txt", folder / "to" / "تقرير.txt", files / "تقرير.txt")
	assert _names(path) == ["تقرير (2).txt", "تقرير.txt"]


def test_what_cannot_be_compressed(compress, files, folder, monkeypatch):
	from keycubes.actions.builtins import _zip_files

	with pytest.raises(ValueError, match="Line 2 is not the full path of an existing file or folder"):
		compress(files / "تقرير.txt", files / "gone.txt")
	with pytest.raises(ValueError, match="empty"):
		compress()
	with pytest.raises(RuntimeError, match="destination folder does not exist"):
		compress(files / "تقرير.txt", to=folder / "gone" / "a.zip")
	with pytest.raises(RuntimeError, match="full path of the destination"):
		compress(files / "تقرير.txt", to="a.zip")
	monkeypatch.setattr(_zip_files, "MAX_FILES", 2)
	with pytest.raises(RuntimeError, match="too many files.* 2"):
		compress(files / "Photos", files / "تقرير.txt")
	monkeypatch.setattr(_zip_files, "MAX_BYTES", 2 * 1024 * 1024)
	with pytest.raises(RuntimeError, match="too large.* 2 megabytes"):
		compress(files / "Photos")
	assert not os.listdir(folder / "to")


class _StopsAfter:
	"""The event of a run that the user stops at its nth look."""

	def __init__(self, looks):
		self.looks = looks

	def is_set(self):
		self.looks -= 1
		return self.looks < 0


def _run_that_stops(engine, looks):
	run = engine._Run("")
	run._cancelled = _StopsAfter(looks)
	return run


def test_a_stop_leaves_nothing(compress, extract, engine, files, folder):
	path = compress(files / "Photos", to=files / "a.zip")
	for work, what in ((compress, files / "Photos"), (extract, path)):
		for looks in range(100):
			try:
				work(what, run=_run_that_stops(engine, looks))
			except engine.WorkflowCancelled:
				assert not os.listdir(folder / "to")
			else:
				break  # it was over before the stop
		assert looks > 5
		for name in os.listdir(folder / "to"):
			(shutil.rmtree if work is extract else os.remove)(folder / "to" / name)


# -- extracting -----------------------------------------------------------------------
def test_if_the_folder_exists(extract, make, folder):
	path = make({"a.txt": "new", "sub/b.txt": "new"}, "my.files.zip")
	to = folder / "to"
	(to / "my.files" / "sub").mkdir(parents=True)
	for name in ("a.txt", "c.txt", "sub/d.txt"):
		(to / "my.files" / name).write_text("old")
	assert extract(path) == str(to / "my.files (2)")
	with pytest.raises(RuntimeError, match="already a file"):
		extract(path, if_exists="fail")
	assert (to / "my.files" / "a.txt").read_text() == "old"
	assert extract(path, if_exists="replace") == str(to / "my.files")
	assert _tree(to / "my.files") == {
		"a.txt": b"new", "c.txt": b"old", "sub": None, "sub/b.txt": b"new", "sub/d.txt": b"old",
	}  # fmt: skip
	assert sorted(os.listdir(to)) == ["my.files", "my.files (2)"]


def test_replacing_changes_nothing_if_something_is_in_the_way(extract, make, folder):
	to = folder / "to"
	(to / "a").mkdir()
	(to / "a" / "1.txt").write_text("old")
	(to / "a" / "z.txt").mkdir()
	with pytest.raises(RuntimeError, match="already a file or folder"):
		extract(make({"1.txt": "new", "z.txt": "new"}), if_exists="replace")
	with pytest.raises(RuntimeError, match="already a file or folder"):
		extract(make({"1.txt/x": "new"}), if_exists="replace")
	# A folder that leads to another place.
	other = folder / "other"
	other.mkdir()
	subprocess.run(["cmd", "/c", "mklink", "/J", str(to / "a" / "sub"), str(other)], check=True, capture_output=True)
	with pytest.raises(RuntimeError, match="link to another place"):
		extract(make({"1.txt": "new", "sub/x": "new"}), if_exists="replace")
	assert (to / "a" / "1.txt").read_text() == "old" and not os.listdir(other)
	(to / "b").write_text("a file")
	with pytest.raises(RuntimeError, match="already a file or folder"):
		extract(make({"x": ""}, "b.zip"), if_exists="replace")
	assert sorted(os.listdir(to)) == ["a", "b"]


def test_beside_the_zip_file(extract, make, folder):
	assert extract(make({"a.txt": "x"}), to="") == str(folder / "from" / "a")
	assert extract(make({"a.txt": "x"}, "without extension"), to="") == str(folder / "from" / "without extension (2)")


def test_the_destination_has_to_be_a_folder(extract, make, folder):
	for target in (folder / "gone", folder / "to" / "a.txt"):
		with pytest.raises(RuntimeError, match="destination folder does not exist"):
			extract(make({"a.txt": "x"}), to=target)
	with pytest.raises(RuntimeError, match="full path of the destination"):
		extract(make({"a.txt": "x"}), to="to")
	with pytest.raises(RuntimeError, match="does not exist"):
		extract(folder / "gone.zip")


def _link(name):
	info = zipfile.ZipInfo(name)
	info.create_system = 3
	info.external_attr = (stat.S_IFLNK | 0o777) << 16
	return info


def _raw_name(name):
	"""A name that Python would tidy up."""
	info = zipfile.ZipInfo("x")
	info.filename = name
	return info


@pytest.mark.parametrize(
	"name",
	[
		"../a.txt", "a/../../b.txt", "a/..", "..\\a.txt", "/a.txt", "\\a.txt", "//server/share/a.txt", "\\\\?\\C:\\a.txt",
		"C:/a.txt", "C:a.txt", "a.txt:hidden", "a.txt::$DATA", "con", "a/NUL.txt", "com1", "a.txt.", "a.txt ", "dir /a.txt",
		"what?.txt", "a\tb", "CONIN$",
	],
)  # fmt: skip
def test_names_that_lead_elsewhere_are_refused(extract, make, folder, name):
	before = _tree(folder)
	path = make({"good.txt": "x", _raw_name(name): "bad"})
	with pytest.raises(RuntimeError, match="not extracted. It has links, or names"):
		extract(path)
	after = _tree(folder)
	del after["from/a.zip"]
	assert after == before


def test_links_are_refused(extract, make, folder):
	with pytest.raises(RuntimeError, match="It has links"):
		extract(make({_link("a"): "C:\\Windows", "a/b.txt": "x"}))
	assert not os.listdir(folder / "to")


@pytest.mark.parametrize("names", [("a.txt", "A.TXT"), ("a", "a/b"), ("a/b", "a")])
def test_files_that_would_replace_each_other(extract, make, folder, names):
	with pytest.raises(RuntimeError, match="several files with the same name"):
		extract(make(dict.fromkeys(names, "x")))
	assert not os.listdir(folder / "to")


def test_harmless_oddities_in_names(extract, make, folder):
	path = make({_raw_name("./a//b.txt"): "x", _raw_name("folder\\c.txt"): "y", "empty/": ""})
	assert _tree(folder / "to" / os.path.basename(extract(path))) == {
		"a": None, "a/b.txt": b"x", "empty": None, "folder": None, "folder/c.txt": b"y",
	}  # fmt: skip


@pytest.mark.parametrize(
	("name", "encoding"), [("صورة.txt", "utf-8"), ("ملف/ب.txt", "cp720"), ("Übung.txt", "cp850"), ("a.txt", "cp437")]
)
def test_names_without_a_note_about_their_encoding(extract, make, folder, monkeypatch, name, encoding):
	"""As macOS writes them, and old programs on a computer with the same code page."""
	from keycubes.actions.builtins import _zip_files

	monkeypatch.setattr(_zip_files, "_OLD_ENCODING", encoding if encoding != "utf-8" else "ascii")
	raw = name.encode(encoding)
	path = make({"x" * len(raw): "content"})
	path.write_bytes(path.read_bytes().replace(b"x" * len(raw), raw))
	assert (folder / "to" / os.path.basename(extract(path)) / name).read_text() == "content"


def _patched(path, mark, offset, value):
	"""Change ``value`` in every record of a zip file that begins with ``mark``."""
	data = bytearray(path.read_bytes())
	start = data.find(mark)
	while start >= 0:
		data[start + offset : start + offset + len(value)] = value
		start = data.find(mark, start + 4)
	path.write_bytes(data)


_LOCAL, _CENTRAL = b"PK\3\4", b"PK\1\2"


def test_what_cannot_be_extracted(extract, make, folder):
	path = make({"a.txt": "x" * 1000})
	_patched(path, _CENTRAL, 8, b"\1\0")
	with pytest.raises(RuntimeError, match="protected with a password"):
		extract(path)
	path = make({"a.txt": "x" * 1000})
	_patched(path, _CENTRAL, 10, b"\x09\0")
	_patched(path, _LOCAL, 8, b"\x09\0")
	with pytest.raises(RuntimeError, match="compression that is not supported"):
		extract(path)
	for spoil in (lambda data: data[:-30], lambda data: b"text", lambda data: b"", lambda data: data[:40] + b"\xff" * 5 + data[45:]):
		path = make({"a.txt": os.urandom(1000).hex()})
		path.write_bytes(spoil(path.read_bytes()))
		with pytest.raises(RuntimeError, match="not a zip file, or it is damaged"):
			extract(path)
	assert not os.listdir(folder / "to")


@pytest.mark.parametrize("compression", [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_unusual_compression_is_not_even_begun(extract, folder, compression, monkeypatch):
	"""1.5 gigabytes in a zip file of some kilobytes took all memory in older versions of Python, whatever size it claimed."""
	path = folder / "from" / "a.zip"
	with zipfile.ZipFile(path, "w", compression) as archive:
		archive.writestr("a.txt", bytes(1_000_000))
	_patched(path, _CENTRAL, 24, struct.pack("<L", 10))
	monkeypatch.setattr(zipfile.ZipFile, "open", lambda *_args: pytest.fail("it was opened"))
	with pytest.raises(RuntimeError, match="compression that is not supported"):
		extract(path)
	assert not os.listdir(folder / "to")


def test_the_bytes_are_counted(extract, make, folder, monkeypatch):
	"""If Python gives more of a file than the zip file claims."""

	class Endless(io.RawIOBase):
		written = 0

		def read(self, size=-1):
			Endless.written += size
			assert Endless.written < 100_000_000
			return bytes(size)

	path = make({"a.txt": "x" * 10})
	monkeypatch.setattr(zipfile.ZipFile, "open", lambda *_args: Endless())
	with pytest.raises(RuntimeError, match="meant to do harm"):
		extract(path)
	assert not os.listdir(folder / "to")


def test_names_get_no_direction_marks(extract, make, folder):
	path = make({"a\u202egpj.exe": "x", "\u2067ملف\u2069\u200f/\u061cb.txt": "y"})
	assert set(_tree(folder / "to" / os.path.basename(extract(path)))) == {"agpj.exe", "ملف", "ملف/b.txt"}
	for name in (".\u202e./a.txt", "\u200e/a.txt", "co\u2066n"):
		with pytest.raises(RuntimeError, match="names that are not safe"):
			extract(make({name: "x"}))


def test_limits(extract, make, folder, monkeypatch):
	from keycubes.actions.builtins import _zip_files

	bomb = make({"zeros": bytes(110 * 1024 * 1024)})
	assert os.path.getsize(bomb) < 200_000
	with pytest.raises(RuntimeError, match="meant to do harm"):
		extract(bomb)
	# It lies about the size: no more than that is written.
	liar = make({"zeros": bytes(10_000_000)}, "liar.zip")
	_patched(liar, _CENTRAL, 24, struct.pack("<L", 10))
	with pytest.raises(RuntimeError, match="damaged"):
		extract(liar)
	monkeypatch.setattr(_zip_files, "MAX_BYTES", 1024 * 1024)
	with pytest.raises(RuntimeError, match="too large.* 1 megabytes"):
		extract(bomb)
	monkeypatch.setattr(_zip_files, "MAX_FILES", 3)
	many = make(dict.fromkeys("abcd", ""), "many.zip")
	with pytest.raises(RuntimeError, match="too many files"):
		extract(many)
	monkeypatch.setattr(_zip_files, "_MAX_LIST_BYTES", 100)
	with pytest.raises(RuntimeError, match="too many files"):
		extract(many)
	assert not os.listdir(folder / "to")


def test_files_from_the_internet_stay_marked(extract, make):
	path = make({"setup.exe": "x"})
	with open(str(path) + ":Zone.Identifier", "w") as f:
		f.write("[ZoneTransfer]\nZoneId=3")
	with open(os.path.join(extract(path), "setup.exe:Zone.Identifier")) as f:
		assert "ZoneId=3" in f.read()


def test_long_paths(compress, extract, folder):
	deep = "\\\\?\\" + str(folder / "from" / "deep")
	while len(deep) < 400:
		deep += "\\" + "folder" * 6
	os.makedirs(deep)
	with open(deep + "\\a.txt", "w") as f:
		f.write("x")
	result = extract(compress(folder / "from" / "deep"))
	again = extract(os.path.join(folder, "to", "deep.zip"), if_exists="replace")
	assert again == result
	inside = "\\\\?\\" + result + "\\deep" + deep.partition("\\deep")[2] + "\\a.txt"
	with open(inside) as f:
		assert f.read() == "x"
	assert sorted(os.listdir(folder / "to")) == ["deep", "deep.zip"]


def test_the_selected_files_are_the_content(run, compress, files, folder):
	from keycubes_helpers import action

	steps = [
		action("setVariable", name="x", value="%s\n%s" % (files / "تقرير.txt", files / "Photos")),
		action("fileOperation", operation="compress", path=str(folder / "to" / "a.zip"), content=""),
		action("fileOperation", operation="extract", path="{previous}"),
		action("announce", message="{previous}"),
	]
	assert str(folder / "to" / "a") in run(steps)
	assert sorted(os.listdir(folder / "to" / "a")) == ["Photos", "تقرير.txt"]
