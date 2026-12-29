"""Copy to, Move to and Rename to of the File operation action."""

import ctypes
import os
import stat
import subprocess

import pytest


@pytest.fixture
def folder(tmp_path):
	for name in ("from", "to"):
		(tmp_path / name).mkdir()
	return tmp_path


@pytest.fixture
def file(folder):
	path = folder / "from" / "صورة.txt"
	path.write_text("content")
	os.utime(path, (1_000_000, 1_000_000))
	return path


@pytest.fixture
def do(act):
	def _do(operation, path, target, if_exists="number", **options):
		return act(
			"fileOperation", operation=operation, path=str(path), target=str(target), ifExists=if_exists, **options
		)

	return _do


@pytest.fixture
def fails(do):
	"""Run something that must fail; returns nothing. The message must not name a path."""

	def _fails(text, operation, path, target, *args):
		with pytest.raises(RuntimeError, match=text) as error:
			do(operation, path, target, *args)
		assert "from" not in str(error.value) and "صورة" not in str(error.value)

	return _fails


@pytest.fixture
def two_drives(folder, monkeypatch):
	"""Windows refuses to rename between "from" and "to", as between two drives."""
	from keycubes.actions.builtins import _file_transfer

	def refusing(rename):
		def _rename(old, new):
			if os.path.dirname(old).endswith("from") != os.path.dirname(new).endswith("from"):
				# As os.rename and os.replace report it.
				raise OSError(18, "The system cannot move the file to a different disk drive", old, 17, new)
			rename(old, new)

		return _rename

	monkeypatch.setattr(os, "rename", refusing(os.rename))
	monkeypatch.setattr(os, "replace", refusing(os.replace))
	return _file_transfer


def _files(folder):
	return {
		str(path.relative_to(folder)).replace("\\", "/"): path.read_text() for path in folder.rglob("*") if path.is_file()
	}


# -- where to ------------------------------------------------------------------------
@pytest.mark.parametrize("operation", ["copy", "move"])
@pytest.mark.parametrize("target", ["to", "to\\", "to/", "to\\صورة.txt", "from\\..\\to"])
def test_a_folder_or_a_path(do, folder, file, operation, target):
	result = do(operation, '"%s"' % file, ' "%s\\%s" ' % (folder, target))
	assert os.path.normpath(result) == str(folder / "to" / "صورة.txt")
	assert os.path.getmtime(result) == 1_000_000
	expected = {"to/صورة.txt": "content"}
	assert _files(folder) == (expected | {"from/صورة.txt": "content"} if operation == "copy" else expected)


def test_another_name(do, folder, file):
	assert do("copy", file, folder / "to" / "b.md") == str(folder / "to" / "b.md")
	assert do("rename", file, "c.md") == str(folder / "from" / "c.md")
	assert _files(folder) == {"to/b.md": "content", "from/c.md": "content"}


def test_across_drives(do, folder, file, two_drives):
	assert do("move", file, folder / "to") == str(folder / "to" / "صورة.txt")
	assert _files(folder) == {"to/صورة.txt": "content"}


@pytest.mark.parametrize("operation", ["copy", "move"])
def test_targets_that_cannot_be_meant(fails, folder, file, operation):
	for target, text in (
		("", "Say where to put the file"),
		("b.txt", "full path of the destination"),
		("\\b.txt", "full path of the destination"),
		("C:b.txt", "full path of the destination"),
		(folder / "missing" / "b.txt", "destination folder does not exist"),
		(str(folder / "missing") + "\\", "destination folder does not exist"),
		(folder / "missing", "no such folder"),
	):
		fails(text, operation, file, target)
	assert _files(folder) == {"from/صورة.txt": "content"}


@pytest.mark.parametrize(
	"name", ["CON", "con.txt", "COM1.txt", "LPT¹", "NUL", "a.txt.", "a?.txt", "a:b", "a\tb.txt", "a<b.txt", "a\0b.txt"]
)
def test_names_that_windows_does_not_allow(fails, folder, file, name):
	fails("does not allow this name", "rename", file, name)
	fails("does not allow this name", "copy", file, "%s\\to\\%s" % (folder, name))
	fails("does not allow this name", "move", file, "%s\\%s\\b.txt" % (folder, name))
	assert _files(folder) == {"from/صورة.txt": "content"}


def test_rename_takes_only_a_name(fails, folder, file):
	fails("Give only the new name", "rename", file, folder / "to" / "b.txt")
	fails("Give only the new name", "rename", file, "x/b.txt")
	fails("Say where to put the file", "rename", file, " ")


# -- the original --------------------------------------------------------------------
def test_an_original_that_is_no_file(fails, act, folder, file):
	for operation in ("copy", "move"):
		fails("Only files can be", operation, folder / "from", folder / "to")
		fails("does not exist", operation, folder / "from" / "missing.txt", folder / "to")
		fails("invalid characters", operation, "a\0b", folder / "to")
	fails("Only files can be", "rename", folder / "from", "b")
	with pytest.raises(ValueError, match='"Path" is empty'):
		act("fileOperation", operation="copy", path='""', target=str(folder))


# -- a name that is taken ------------------------------------------------------------
@pytest.mark.parametrize("operation", ["copy", "move"])
@pytest.mark.parametrize("drives", [1, 2])
def test_a_name_that_is_taken(do, fails, folder, file, operation, drives, request):
	if drives == 2:
		request.getfixturevalue("two_drives")
	taken = folder / "to" / "صورة.txt"
	taken.write_text("old")
	fails("already a file or folder", operation, file, folder / "to", "fail")
	assert _files(folder) == {"from/صورة.txt": "content", "to/صورة.txt": "old"}
	assert do(operation, file, folder / "to") == str(folder / "to" / "صورة (2).txt")
	file.write_text("content")
	assert do(operation, file, folder / "to", "unknown value") == str(folder / "to" / "صورة (3).txt")
	assert taken.read_text() == "old"
	file.write_text("newer")
	assert do(operation, file, folder / "to", "replace") == str(taken)
	assert taken.read_text() == "newer" and file.exists() == (operation == "copy")
	assert len(os.listdir(folder / "to")) == 3


def test_a_folder_that_has_the_name(do, fails, folder, file):
	(folder / "to" / "صورة.txt").mkdir()
	fails("folder with this name", "copy", file, folder / "to", "replace")
	fails("already a file or folder", "copy", file, folder / "to", "fail")
	assert do("copy", file, folder / "to") == str(folder / "to" / "صورة (2).txt")


@pytest.mark.parametrize("policy", ["number", "fail"])
def test_a_file_that_appears_at_the_last_moment(do, folder, file, monkeypatch, policy):
	rename = os.rename

	def late(old, new):
		monkeypatch.setattr(os, "rename", rename)
		(folder / "to" / "صورة.txt").write_text("of another program")
		rename(old, new)

	monkeypatch.setattr(os, "rename", late)
	if policy == "fail":
		with pytest.raises(RuntimeError, match="already a file or folder"):
			do("copy", file, folder / "to", policy)
	else:
		assert do("copy", file, folder / "to", policy).endswith("صورة (2).txt")
	assert (folder / "to" / "صورة.txt").read_text() == "of another program"
	assert not [name for name in os.listdir(folder / "to") if "keycubes" in name]


def test_the_same_place(do, fails, folder, file):
	for target in (file.parent, file, str(file).upper()):
		for policy in ("number", "replace", "fail"):
			assert os.path.samefile(do("move", file, target, policy), file)
		assert os.path.samefile(do("copy", file, target, "replace"), file)
		fails("already a file or folder", "copy", file, target, "fail")
	do("move", file, file)  # back to the name as it was
	assert do("rename", file, file.name) == str(file)
	assert _files(folder) == {"from/صورة.txt": "content"}
	assert do("copy", file, file.parent) == str(file.parent / "صورة (2).txt")


def test_the_same_place_through_a_link(do, folder, file):
	link = folder / "link"
	subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(file.parent)], check=True, capture_output=True)
	for operation in ("copy", "move"):
		do(operation, file, link, "replace")
		assert file.read_text() == "content" and os.listdir(file.parent) == [file.name]


def test_only_the_case_of_the_name(do, folder):
	path = folder / "from" / "report.txt"
	path.write_text("x")
	for policy, name in (("number", "Report.TXT"), ("fail", "REPORT.txt"), ("replace", "report.txt")):
		assert do("rename", path, name, policy) == str(folder / "from" / name)
		assert os.listdir(folder / "from") == [name]
	# The path may be typed in another case than the name has.
	do("rename", folder / "from" / "REPORT.TXT", "REPORT.TXT")
	assert os.listdir(folder / "from") == ["REPORT.TXT"]


# -- problems ------------------------------------------------------------------------
def test_a_file_that_is_open(do, fails, folder, file):
	with open(file):  # others may read it, but not rename or delete it
		for operation, target in (("move", folder / "to"), ("rename", "b.txt")):
			fails("open in another program", operation, file, target)
		do("copy", file, folder / "to")
	with open(folder / "to" / file.name):
		fails("denied access|open in another program", "copy", file, folder / "to", "replace")
	assert _files(folder) == {"from/صورة.txt": "content", "to/صورة.txt": "content"}


def test_an_original_that_cannot_be_deleted(do, fails, folder, file, two_drives):
	with open(file):
		fails("copied, but the original could not be deleted", "move", file, folder / "to")
	assert _files(folder) == {"from/صورة.txt": "content", "to/صورة.txt": "content"}


@pytest.mark.parametrize("drives", [1, 2])
def test_read_only_files(do, fails, folder, file, drives, request):
	if drives == 2:
		request.getfixturevalue("two_drives")
	os.chmod(file, stat.S_IREAD)
	copy = do("copy", file, folder / "to")
	assert not os.stat(copy).st_mode & stat.S_IWRITE
	fails("denied access", "copy", file, folder / "to", "replace")  # it is protected
	fails("already a file or folder", "move", file, folder / "to", "fail")
	assert sorted(_files(folder)) == ["from/صورة.txt", "to/صورة.txt"]  # and no temporary file stays
	assert not os.stat(file).st_mode & stat.S_IWRITE
	moved = do("move", file, folder / "to")
	assert moved.endswith("(2).txt") and not file.exists()
	for path in (copy, moved):
		os.chmod(path, stat.S_IWRITE)


def _can_write(folder):
	"""Whether Windows lets this process create a file in the folder or move one there."""
	outside = folder.parent / "probe"
	outside.write_text("x")
	for attempt in (lambda: (folder / "probe").write_text("x"), lambda: outside.rename(folder / "moved")):
		try:
			attempt()
		except PermissionError:
			continue
		return True
	outside.unlink()
	return False


def test_no_rights_to_the_folder(fails, folder, file):
	user = "%s\\%s" % (os.environ["USERDOMAIN"], os.environ["USERNAME"])
	target = folder / "to"
	subprocess.run(["icacls", str(target), "/deny", user + ":(WD)"], check=True, capture_output=True)
	try:
		if _can_write(target):
			pytest.skip("this account can write to the folder anyway, as an administrator with the right to restore files can")
		for operation in ("copy", "move"):
			fails("denied access", operation, file, target)
	finally:
		subprocess.run(["icacls", str(target), "/remove:d", user], check=True, capture_output=True)
	assert _files(folder) == {"from/صورة.txt": "content"}


@pytest.mark.parametrize("code", [39, 112])
def test_a_full_drive(fails, folder, file, two_drives, monkeypatch, code):
	def fail(ctx, source, target):
		with open(target, "w") as f:
			f.write("con")
		raise ctypes.WinError(code)

	monkeypatch.setattr(two_drives, "_copy_content", fail)
	for operation in ("copy", "move"):
		fails("not enough space", operation, file, folder / "to")
	assert _files(folder) == {"from/صورة.txt": "content"}


@pytest.mark.parametrize("operation", ["copy", "move"])
def test_stopping_in_the_middle_of_a_large_file(act, engine, folder, two_drives, operation):
	source = folder / "from" / "large.bin"
	with open(source, "wb") as f:
		f.write(os.urandom(1 << 20) * 64)
	(folder / "to" / "large.bin").write_text("old")
	run = engine._Run("")
	seen = []

	class Context(engine.ActionContext):
		@property
		def cancelled(self):
			seen.extend(name for name in os.listdir(folder / "to") if name.endswith(".tmp"))
			if len(seen) == 3:
				run.cancelled.set()
			return run.cancelled.is_set()

	engine.ActionContext = Context
	with pytest.raises(engine.WorkflowCancelled):
		act(
			"fileOperation", operation=operation, path=str(source), target=str(folder / "to"), ifExists="replace", run=run
		)
	assert len(set(seen)) == 1  # it was under way
	assert source.stat().st_size == 64 << 20
	assert _files(folder / "to") == {"large.bin": "old"}


def test_long_paths(do, act, folder, file):
	deep = str(folder / "to")
	while len(deep) < 300:
		deep += "\\" + "folder " * 5 + "x"
	os.makedirs("\\\\?\\" + deep)
	copied = do("copy", file, deep)
	assert copied == "%s\\%s" % (deep, file.name)
	assert act("fileOperation", operation="read", path=copied) == "content"
	assert act("fileOperation", operation="exists", path=copied) == "true"
	act("fileOperation", operation="append", path=copied, content="more")
	act("fileOperation", operation="write", path=copied, content="new")
	assert do("copy", file, deep) == "%s\\صورة (2).txt" % deep
	renamed = do("rename", copied, "ب.txt")
	assert do("move", renamed, folder / "to") == str(folder / "to" / "ب.txt")
	assert (folder / "to" / "ب.txt").read_text() == "new"
	act("fileOperation", operation="delete", path="%s\\صورة (2).txt" % deep)
	assert os.listdir("\\\\?\\" + deep) == []


def test_long_network_paths(nvda):
	from keycubes.actions.builtins._file_transfer import extended_path, plain_path

	long = "\\\\server\\share\\" + "a" * 230
	assert extended_path(long) == "\\\\?\\UNC\\" + long[2:]
	for path in (long, "C:\\" + "a" * 230, "C:\\a"):
		assert plain_path(extended_path(path)) == path
	assert extended_path("C:\\a") == "C:\\a" and extended_path(extended_path(long)) == extended_path(long)


def test_streams_are_copied(do, folder, file):
	"""Windows notes there that a file comes from the internet."""
	with open(str(file) + ":Zone.Identifier", "w") as f:
		f.write("[ZoneTransfer]")
	with open(do("copy", file, folder / "to") + ":Zone.Identifier") as f:
		assert f.read() == "[ZoneTransfer]"


def test_the_new_path_goes_to_the_next_action(run, folder, file):
	from keycubes_helpers import action

	steps = [
		action("fileOperation", operation="copy", path=str(file), target=str(folder / "to")),
		action("fileOperation", operation="rename", path="{previous}", target="b.txt"),
		action("announce", message="{previous}"),
	]
	assert str(folder / "to" / "b.txt") in run(steps)


def test_the_form(nvda):
	from keycubes.actions import registry
	from keycubes.actions.base import effective_state

	files = registry.get("fileOperation")
	assert files.form_state({"operation": "copy"}).disabled == {"content", "inputFrom"}
	assert files.form_state({"operation": "write"}).disabled == {"target", "ifExists", "outputTo"}
	assert effective_state(files, {"operation": "write", "inputFrom": "previous"}).disabled == {"content", "target", "ifExists", "outputTo"}
	assert files.form_state({"operation": "delete"}).disabled == {"content", "inputFrom", "target", "ifExists", "outputTo"}
	assert files.form_state({"operation": "compress"}).disabled == {"target"}
	assert files.form_state({"operation": "extract"}).disabled == {"content", "inputFrom"}
	keys = [field.label[field.label.index("&") + 1].lower() for field in files.fields]
	assert len(set(keys)) == len(keys)
