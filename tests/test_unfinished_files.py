"""Files and folders that are not complete yet, and what is left of them if NVDA ends meanwhile."""

import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
import zipfile

import pytest

#: Another NVDA that writes a file, until it is ended.
_OTHER_NVDA = """
import os, sys, tempfile
folder = tempfile.mkdtemp(prefix="keycubes-files-", dir=sys.argv[1])
marker = open(os.path.join(folder, "in-use"), "wb")
with open(os.path.join(folder, "unfinished-1.txt"), "w", encoding="utf-8") as note:
	note.write(sys.argv[2])
print(folder, flush=True)
sys.stdin.read()
"""


@pytest.fixture
def temp(tmp_path, monkeypatch):
	"""The folder of Windows for temporary files."""
	folder = tmp_path / "temp"
	folder.mkdir()
	monkeypatch.setattr(tempfile, "tempdir", str(folder))
	return folder


@pytest.fixture
def files(temp, nvda):
	from keycubes import temp_files

	return temp_files


@pytest.fixture
def place(tmp_path):
	"""Where the user wants to have the files."""
	folder = tmp_path / "الملفات"
	folder.mkdir()
	return folder


@pytest.fixture
def leftover(temp):
	"""``leftover(path)``: the note of a session that has crashed. Returns the folder of that session."""

	def _leftover(path, age=3600):
		folder = temp / ("keycubes-files-%d" % len(list(temp.iterdir())))
		folder.mkdir()
		note = folder / "unfinished-1.txt"
		note.write_bytes(str(path).encode("utf-8"))
		(folder / "image-1.png").touch()
		for changed in (note, folder):
			os.utime(changed, (time.time() - age,) * 2)
		return folder

	return _leftover


def _notes(temp):
	return [note.read_text(encoding="utf-8") for note in temp.glob("keycubes-files-*/unfinished-*")]


# -- what the actions note ---------------------------------------------------------------
@pytest.fixture
def seen(files, temp, monkeypatch):
	"""The names of what is noted and what is there, whenever something gets its final name."""
	seen = []

	def spying(rename):
		def _rename(old, new):
			seen.append((_notes(temp), os.path.lexists(old), str(old)))
			return rename(old, new)

		return _rename

	monkeypatch.setattr(os, "rename", spying(os.rename))
	monkeypatch.setattr(os, "replace", spying(os.replace))
	return seen


def _check(seen, temp, place):
	((notes, was_there, path),) = seen
	assert notes == [path] and was_there and os.path.dirname(path) == str(place)
	assert _notes(temp) == [] and not list(place.glob(".keycubes-*"))


def test_a_download_is_noted(act, seen, temp, place, server):
	server.routes["/f"] = b"content"
	act("download", url=server.url + "/f", path=str(place / "f"))
	_check(seen, temp, place)


@pytest.mark.parametrize("operation", ["copy", "write", "compress"])
def test_a_file_that_is_written_is_noted(act, seen, temp, place, tmp_path, operation):
	source = tmp_path / "a.txt"
	source.write_text("content")
	params = {"path": str(source), "target": str(place)}
	if operation != "copy":
		params = {"path": str(place / "a.zip"), "content": str(source)}
	act("fileOperation", operation=operation, ifExists="number", **params)
	_check(seen, temp, place)


def test_extracting_is_noted(act, seen, temp, place, tmp_path):
	with zipfile.ZipFile(tmp_path / "a.zip", "w") as archive:
		archive.writestr("b.txt", "content")
	act("fileOperation", operation="extract", path=str(tmp_path / "a.zip"), target=str(place), ifExists="number")
	((notes, was_there, path),) = seen
	assert notes == [path] and was_there and path.startswith("\\\\?\\")  # what is in it can have long paths
	assert _notes(temp) == [] and [entry.name for entry in place.iterdir()] == ["a"]


def test_a_failure_leaves_no_note(act, temp, place, server):
	server.routes["/missing"] = (404, {}, b"")
	with pytest.raises(RuntimeError):
		act("download", url=server.url + "/missing", path=str(place / "f"))
	with pytest.raises(RuntimeError):
		act("fileOperation", operation="copy", path=str(place / "x.txt"), target=str(place), ifExists="number")
	assert _notes(temp) == [] and not list(place.iterdir())


def test_an_action_does_not_fail_because_nothing_can_be_noted(act, files, place, monkeypatch, nvda):
	def fail(*_args, **_options):
		raise OSError("full")

	monkeypatch.setattr(tempfile, "mkdtemp", fail)
	act("fileOperation", operation="write", path=str(place / "a.txt"), content="x")
	assert (place / "a.txt").read_text() == "x"


# -- the end of the plugin ---------------------------------------------------------------
def test_what_is_being_written_when_the_plugin_ends(files, temp, place):
	"""When NVDA exits, the workflows go on until its process is gone."""
	path = place / files.unfinished_name()
	path.touch()
	picture = files.new_path(".png")
	open(picture, "wb").close()
	files.note_unfinished(str(path))
	files.end()
	assert not os.path.exists(picture) and _notes(temp) == [str(path)]
	files._delete_leftovers()  # the plugin starts again in the same NVDA
	assert path.exists() and _notes(temp) == [str(path)]
	path.unlink()
	files.note_finished(str(path))
	assert not list(temp.iterdir())


def test_what_begins_after_the_end_is_noted_too(files, temp, place):
	files.end()
	path = place / files.unfinished_name()
	files.note_unfinished(str(path))
	assert _notes(temp) == [str(path)]
	files.note_finished(str(path))
	assert not list(temp.iterdir())


def test_what_could_not_be_deleted_stays_noted(files, temp, place):
	path = place / files.unfinished_name()
	path.touch()
	files.note_unfinished(str(path))
	files.note_finished(str(path))
	assert _notes(temp) == [str(path)]
	path.unlink()
	files.note_finished(str(path))
	assert _notes(temp) == []
	files.end()
	assert not list(temp.iterdir())


# -- the next start ----------------------------------------------------------------------
def test_leftovers_of_a_crash_are_deleted(files, leftover, temp, place):
	file, folder = place / files.unfinished_name(), place / files.unfinished_name()
	file.touch()
	os.chmod(file, stat.S_IREAD)  # as the copy of a read-only file
	(folder / "inside").mkdir(parents=True)
	(folder / "inside" / "a.txt").touch()
	other = place / files.unfinished_name()  # of somebody who has left no note
	other.touch()
	leftover(file), leftover("\\\\?\\" + str(folder)), leftover(place / files.unfinished_name())
	files._delete_leftovers()
	assert list(place.iterdir()) == [other] and not list(temp.iterdir())


def test_one_odd_entry_does_not_end_the_cleaning(files, leftover, temp, place, monkeypatch, nvda):
	odd = temp / "keycubes-files-0"
	odd.write_text("a file")
	os.utime(odd, (1, 1))
	leftover("C:\\a\0b\\.keycubes-0123456789ab.tmp")
	refused = leftover(place / "x")
	rest = leftover(place / "x")
	delete = files._delete_leftover

	def failing(folder):
		if folder == str(refused):
			raise ValueError("odd")
		delete(folder)

	monkeypatch.setattr(files, "_delete_leftover", failing)
	files._delete_leftovers()
	assert odd.exists() and refused.exists() and not rest.exists()
	assert [text for level, text in nvda.log.records if level == "error"] == ["Keycubes: could not delete old files"]


@pytest.mark.parametrize("name", ["report.txt", ".keycubes-1.tmp", ".keycubes-0123456789ab.tmp.txt", ""])
def test_a_note_about_anything_else_is_ignored(files, leftover, temp, place, name):
	path = place / (name or "x")
	path.touch()
	leftover(path if name else "")
	files._delete_leftovers()
	assert path.exists() and not list(temp.iterdir())


def test_a_link_is_not_followed(files, leftover, temp, place, tmp_path):
	target = tmp_path / "important"
	target.mkdir()
	(target / "a.txt").touch()
	link = place / files.unfinished_name()
	subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
	leftover(link)
	files._delete_leftovers()
	assert (target / "a.txt").exists()


@pytest.mark.parametrize("why", ["open in another program", "drive is not there"])
def test_another_attempt_at_the_next_start(files, leftover, temp, place, why):
	name = files.unfinished_name()
	path = place / name
	path.touch()
	opened = None
	if why.startswith("open"):
		opened = open(path, "rb")
	else:
		place.rename(place.with_name("away"))
	session = leftover(path)
	files._delete_leftovers()
	assert [entry.name for entry in session.iterdir()] == ["unfinished-1.txt"]
	if opened:
		opened.close()
	else:
		place.with_name("away").rename(place)
	os.utime(session, (1, 1))
	files._delete_leftovers()
	assert not path.exists() and not list(temp.iterdir())


def test_no_attempt_for_ever(files, leftover, temp, place):
	leftover(place / "gone" / files.unfinished_name(), age=40 * 24 * 3600)
	files._delete_leftovers()
	assert not list(temp.iterdir())


def test_what_another_nvda_writes_is_left_alone(files, temp, place):
	path = place / files.unfinished_name()
	path.touch()
	other = subprocess.Popen(
		[sys.executable, "-c", _OTHER_NVDA, str(temp), str(path)],
		stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
	)  # fmt: skip
	try:
		other.stdout.readline()
		files._delete_leftovers()
		assert path.exists()
	finally:
		other.kill()  # as in a crash: nothing is cleaned up
		other.communicate()
	files._delete_leftovers()
	assert not path.exists() and not list(temp.iterdir())


def test_several_threads(files, temp, place):
	def work():
		for _number in range(20):
			path = str(place / files.unfinished_name())
			files.note_unfinished(path)
			files.note_finished(path)

	threads = [threading.Thread(target=work) for _number in range(4)]
	for thread in threads:
		thread.start()
	for thread in threads:
		thread.join()
	assert _notes(temp) == []
	files.end()
	assert not list(temp.iterdir())
