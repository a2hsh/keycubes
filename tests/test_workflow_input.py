"""What a workflow starts with: the selected or copied text, files and folders."""

import threading
import time
import types

import pytest
from keycubes_helpers import Explorer, action, at_most

SELECTION, CLIPBOARD = "selection", "clipboard"
BOTH = [SELECTION, CLIPBOARD]


@pytest.fixture
def desk(manager, nvda, run, monkeypatch, tmp_path):
	"""File Explorer with a folder of files. ``start(...)`` runs a workflow that says what it started
	with, and returns that, or what NVDA says instead."""
	from keycubes.actions.builtins import _clipboard_files, get_image

	for name in ("a.pdf", "b.JPG", "c.png", "notes.txt", "archive.tar.gz"):
		(tmp_path / name).write_text("x")
	for name in ("sub", "folder.pdf"):
		(tmp_path / name).mkdir()
	desk = types.SimpleNamespace(copied=[], picture=False, on_main=[])

	def path(name):
		return str(tmp_path / name)

	def select(*names, focused=None):
		manager.name = focused or (names[0] if names else "elsewhere")
		manager.windows = [Explorer("files", path(manager.name), [path(name) for name in names])]

	def copied_files(ctx):
		desk.on_main.append(threading.current_thread() is threading.main_thread())
		return [name if ":" in name else path(name) for name in desk.copied]

	def start(chain, accepts=("text",), extensions=(), actions=None, **settings):
		nvda.spoken.clear()
		said = run(
			actions or [action("announce", message="[{shortcutInput}]")],
			onStart=[],
			onFinish=[],
			inputChain=list(chain),
			inputAccepts=list(accepts),
			inputExtensions=list(extensions),
			**settings,
		)
		assert len(said) == 1, said
		return said[0].replace(str(tmp_path) + "\\", "").removeprefix("[").removesuffix("]").split("\n")

	monkeypatch.setattr(_clipboard_files, "copied_files", copied_files)
	monkeypatch.setattr(get_image, "_read_clipboard", lambda public_only: ([], "pixels" if desk.picture else None))
	monkeypatch.setattr(get_image, "_save", lambda image: path("image-1.png"))
	desk.select, desk.start, desk.path = select, start, path
	yield desk
	assert not any(desk.on_main)


# -- which source, and what from it ---------------------------------------------------
def test_a_selected_file_does_not_hide_the_copied_text(desk, nvda):
	"""The example of the author."""
	desk.select("a.pdf")
	nvda.clipboard = "copied text"
	assert desk.start(BOTH) == ["copied text"]
	assert desk.start(BOTH, ["files"]) == ["a.pdf"]
	assert desk.start(BOTH, ["text", "files"]) == ["a.pdf"]
	assert desk.start([CLIPBOARD, SELECTION], ["text", "files"]) == ["copied text"]
	assert desk.start([CLIPBOARD, SELECTION], ["files"]) == ["a.pdf"]


def test_files_by_their_extensions(desk):
	desk.select("a.pdf", "b.JPG", "sub", "folder.pdf", "notes.txt", "archive.tar.gz")
	assert desk.start(BOTH, ["files"]) == ["a.pdf", "b.JPG", "notes.txt", "archive.tar.gz"]
	assert desk.start(BOTH, ["files"], ["jpg", "pdf"]) == ["a.pdf", "b.JPG"]
	assert desk.start(BOTH, ["files"], ["tar.gz"]) == ["archive.tar.gz"]
	assert desk.start(BOTH, ["files"], ["df"], inputRequired=True) == [
		"Test: No file is selected or copied. Allowed: df."
	]


def test_a_source_without_an_accepted_file_is_skipped(desk):
	desk.select("notes.txt")
	desk.copied = ["c.png", "sub"]
	assert desk.start(BOTH, ["files"], ["png"]) == ["c.png"]
	assert desk.start(BOTH, ["files"]) == ["notes.txt"]
	assert desk.start(BOTH, ["folders"]) == ["sub"]


def test_folders(desk):
	"""In the order of the file manager. The extensions are only for files."""
	desk.select("sub", "a.pdf", "folder.pdf", "notes.txt")
	assert desk.start(BOTH, ["folders"]) == ["sub", "folder.pdf"]
	assert desk.start(BOTH, ["folders"], ["txt"]) == ["sub", "folder.pdf"]
	assert desk.start(BOTH, ["files", "folders"], ["txt"]) == ["sub", "folder.pdf", "notes.txt"]
	assert desk.start(BOTH, ["files"], ["pdf"]) == ["a.pdf"]


def test_the_form_of_a_folder(engine, tmp_path):
	from keycubes.actions.builtins._file_list import existing

	drive = tmp_path.drive + "\\"
	places = [str(tmp_path) + "\\", drive, "::{645FF040-5081-101B-9F08-00AA002F954E}", "sub", str(tmp_path / "gone")]
	assert existing(places, lambda path: True, folders=True) == [str(tmp_path), drive]
	assert existing(places, lambda path: True, folders=False) == []


def test_the_focused_item_counts_if_nothing_is_selected(desk):
	desk.select(focused="a.pdf")
	assert desk.start([SELECTION], ["files"]) == ["a.pdf"]
	desk.select(focused="sub")
	assert desk.start([SELECTION], ["files", "folders"]) == ["sub"]
	desk.select("notes.txt", focused="a.pdf")
	assert desk.start([SELECTION], ["files"], ["pdf"]) == [""]  # something else is selected


def test_text_that_is_selected_in_a_file_manager(desk, nvda):
	"""While a file is renamed, or in the address."""
	desk.select("a.pdf")
	nvda.selection = "a"
	assert desk.start([SELECTION], ["text", "files"]) == ["a"]
	assert desk.start([SELECTION], ["text"]) == ["a"]
	assert desk.start([SELECTION], ["files"]) == ["a.pdf"]


def test_other_programs_have_no_selected_files(desk, nvda, manager):
	desk.select("a.pdf")
	nvda.app, nvda.selection = "notepad", "some text"
	assert desk.start([SELECTION], ["files"], inputRequired=True) == ["Test: No file is selected."]
	assert desk.start([SELECTION], ["text", "files"]) == ["some text"]
	assert not manager.com


def test_a_copied_picture_is_a_png_file(desk, nvda):
	desk.picture = True
	assert desk.start([CLIPBOARD], ["files"]) == ["image-1.png"]
	assert desk.start([CLIPBOARD], ["files"], ["pdf", "png"]) == ["image-1.png"]
	assert desk.start([CLIPBOARD], ["files"], ["jpg"]) == [""]
	assert desk.start([CLIPBOARD], ["folders"]) == [""]
	assert desk.start([CLIPBOARD], ["text"]) == [""]
	nvda.clipboard = "cells of a table, which Excel copies as a picture too"
	assert desk.start([CLIPBOARD], ["text", "files"]) == [nvda.clipboard]
	desk.copied = ["a.pdf"]
	assert desk.start([CLIPBOARD], ["text", "files"]) == ["a.pdf"]


# -- what goes on with it ---------------------------------------------------------------
def test_the_input_is_the_first_result(desk):
	desk.select("a.pdf", "b.JPG")
	assert desk.start([SELECTION], ["files"], actions=[action("announce", message="")]) == ["a.pdf", "b.JPG"]


def test_a_workflow_that_another_one_runs_starts_with_what_that_one_hands_on(desk, nvda):
	from keycubes import config
	from keycubes.model import Category, Store, Workflow

	desk.select("a.pdf")
	say = action("announce", message="[{shortcutInput}] {previous}")
	inner = Workflow(name="Inner", actions=[say], inputChain=[CLIPBOARD], inputAccepts=["folders"], inputRequired=True)
	config._store = Store(categories=[Category(name="C", workflows=[inner])])
	outer = [action("setVariable", name="x", value="handed on"), action("runSubWorkflow", workflowId=inner.id)]
	assert desk.start([SELECTION], ["files"], actions=outer) == ["a.pdf] handed on"]


def test_the_trigger_for_copied_text(desk, nvda):
	desk.select("a.pdf")
	nvda.clipboard = "copied"
	assert desk.start([CLIPBOARD], automatic=True) == ["copied"]
	assert desk.start([SELECTION], ["files"], automatic=True) == ["a.pdf"]
	nvda.app, nvda.selection = "notepad", "chosen"
	assert desk.start([SELECTION], automatic=True) == ["chosen"]


def test_nothing_is_read_without_need(desk, nvda, manager, engine, monkeypatch):
	desk.select("a.pdf")
	nvda.clipboard = "copied"
	monkeypatch.setattr(engine, "_read_clipboard", lambda state: pytest.fail("the clipboard is not needed"))
	assert desk.start(BOTH, ["files"]) == ["a.pdf"]
	assert not desk.on_main
	manager.com.clear()
	monkeypatch.undo()
	assert desk.start([SELECTION]) == [""]
	assert desk.start([]) == [""]
	assert not manager.com


def test_a_folder_window_that_is_slow_does_not_hold_up_nvda(desk, nvda, manager, engine, monkeypatch):
	from keycubes.model import Workflow

	desk.select("a.pdf")
	real = manager.module._explorer_paths
	monkeypatch.setattr(manager.module, "_explorer_paths", lambda *args: time.sleep(0.4) or real(*args))
	say = action("announce", message="{shortcutInput}")
	workflow = Workflow(name="W", actions=[say], onStart=[], onFinish=[], inputChain=[SELECTION], inputAccepts=["files"])
	began = time.monotonic()
	engine.run_workflow(workflow)
	assert time.monotonic() - began < at_most(0.3)
	manager.name, nvda.app = "other", "notepad"  # the user goes on; the selection is the one from before
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	assert nvda.spoken == [desk.path("a.pdf")]


def test_the_user_can_stop_a_workflow_that_waits_for_its_input(desk, nvda, manager, engine, monkeypatch):
	from keycubes import history
	from keycubes.model import Workflow

	desk.select("a.pdf")
	release = threading.Event()
	monkeypatch.setattr(manager.module, "_explorer_paths", lambda *args: release.wait(5) and [])
	workflow = Workflow(name="W", inputChain=[SELECTION], inputAccepts=["files"])
	engine.run_workflow(workflow)
	assert engine.cancel_all() == 1
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	assert nvda.spoken == [] and [entry.result for entry in history.entries()] == ["stopped"]
	release.set()
	nvda.pump_until(lambda: manager.com.count("out") == 1)


# -- nothing suitable, or no answer -----------------------------------------------------
@pytest.mark.parametrize(
	("accepts", "selected", "copied", "either"),
	[
		("text", "No text is selected.", "There is no text on the clipboard.", "No text is selected or copied."),
		("files", "No file is selected.", "There is no file on the clipboard.", "No file is selected or copied."),
		("folders", "No folder is selected.", "There is no folder on the clipboard.", "No folder is selected or copied."),
		(
			"files folders",
			"No file or folder is selected.",
			"There is no file or folder on the clipboard.",
			"No file or folder is selected or copied.",
		),
		(
			"text files",
			"No text or file is selected.",
			"There is no text or file on the clipboard.",
			"No text or file is selected or copied.",
		),
		(
			"text folders",
			"No text or folder is selected.",
			"There is no text or folder on the clipboard.",
			"No text or folder is selected or copied.",
		),
		(
			"text files folders",
			"No text, file or folder is selected.",
			"There is no text, file or folder on the clipboard.",
			"No text, file or folder is selected or copied.",
		),
	],
)
def test_the_message_says_what_is_missing(desk, accepts, selected, copied, either):
	desk.select()
	accepts = accepts.split()
	allowed = " Allowed: pdf, jpg." if "files" in accepts else ""
	for chain, sentence in (([SELECTION], selected), ([CLIPBOARD], copied), (BOTH, either), (BOTH[::-1], either)):
		assert desk.start(chain, accepts, inputRequired=True) == ["Test: " + sentence]
		assert desk.start(chain, accepts, ["pdf", "jpg"], inputRequired=True) == ["Test: " + sentence + allowed]
		assert desk.start(chain, accepts) == [""]


def test_a_workflow_that_starts_with_nothing_always_runs(desk):
	assert desk.start([], inputRequired=True) == [""]


def test_a_file_manager_that_does_not_answer(desk, nvda, manager, monkeypatch):
	"""Going on with the clipboard could mean the wrong files."""
	from keycubes import history

	def fail(place, selected):
		raise OSError("C:\\private")

	desk.select("a.pdf")
	desk.copied = ["c.png"]
	monkeypatch.setattr(manager.module, "_explorer_paths", fail)
	assert desk.start(BOTH, ["files"]) == ["Workflow error: The file manager did not answer. Try again."]
	assert [entry.result for entry in history.entries()] == ["failed"]


def test_a_clipboard_that_is_in_use(desk, nvda):
	nvda.clipboard, nvda.clipboard_busy = "copied", 99
	assert desk.start([CLIPBOARD]) == ["Workflow error: The clipboard is in use by another program."]


def test_the_text_that_has_started_a_workflow(nvda, engine):
	"""Whatever is on the clipboard when the workflow gets to it."""
	from keycubes.model import Workflow

	nvda.clipboard, nvda.clipboard_is_private = "a password", True
	steps = [action("announce", message="[{shortcutInput}|{previous}]"), action("announce", message="{clipboard}")]
	for accepts in (["text"], ["text", "files"]):
		workflow = Workflow(name="W", actions=steps, inputChain=[CLIPBOARD], inputAccepts=accepts, onStart=[])
		engine.run_workflow(workflow, automatic=True, copied_text="checked")
		nvda.pump_until(lambda workflow=workflow: not engine.is_running(workflow.id))
		assert nvda.spoken[0] == "[checked|checked]" and "clipboard is private" in nvda.spoken[1]
		assert "a password" not in str(nvda.spoken)
		nvda.spoken.clear()


def test_private_clipboard_contents(desk, nvda):
	nvda.clipboard, nvda.clipboard_is_private = "a password", True
	assert desk.start([CLIPBOARD]) == ["a password"]  # the user has started it
	refused = "Workflow error: What is on the clipboard is private, so a workflow that starts automatically does not get it."
	assert desk.start([CLIPBOARD], automatic=True) == [refused]


def test_copied_files_that_cannot_be_reached(desk, monkeypatch):
	from keycubes.actions import workflow_input
	from keycubes.actions.builtins import _file_list

	desk.copied = ["a.pdf"]
	monkeypatch.setattr(workflow_input, "_TIMEOUT_S", 0.1)
	monkeypatch.setattr(_file_list, "existing", lambda *args: time.sleep(0.5))
	assert desk.start([CLIPBOARD], ["files"]) == ["Workflow error: The copied files could not be reached. Try again."]


# -- what is stored -----------------------------------------------------------------------
def _loaded(**saved):
	from keycubes.model import Store

	store = Store.from_dict({"categories": [{"name": "C", "workflows": [{"name": "W", **saved}]}]})
	(workflow,) = store.categories[0].workflows
	again = Store.from_dict(store.to_dict()).categories[0].workflows[0]
	assert again == workflow
	return workflow.inputChain, workflow.inputAccepts, workflow.inputExtensions


@pytest.mark.parametrize(
	("saved", "loaded"),
	[
		({}, ([], ["text"], [])),
		(
			{"inputChain": BOTH, "inputAccepts": ["files", "folders"], "inputExtensions": ["pdf", "tar.gz"]},
			(BOTH, ["files", "folders"], ["pdf", "tar.gz"]),
		),
		({"inputChain": ["clipboard", "clipboard", "telepathy", {}]}, (["clipboard"], ["text"], [])),
		({"inputAccepts": ["video", {}, 5]}, ([], ["text"], [])),
		({"inputAccepts": "files", "inputExtensions": "pdf"}, ([], ["text"], [])),
		({"inputAccepts": ["files", "video"], "inputExtensions": [".PDF", "*.jpg", "pdf", 5, "a b", "?"]}, ([], ["files"], ["pdf", "jpg"])),
	],
)  # fmt: skip
def test_odd_values_do_not_keep_a_workflow_from_loading(engine, saved, loaded):
	assert _loaded(**saved) == loaded


def test_export_and_duplicate_keep_it(engine, tmp_path):
	from keycubes import outline, transfer
	from keycubes.model import Category, Store, Workflow

	workflow = Workflow(name="W", inputChain=BOTH, inputAccepts=["files"], inputExtensions=["pdf"], inputRequired=True)
	category = Category(name="C", workflows=[workflow])
	path = str(tmp_path / "pack.json")
	transfer.write_pack(path, transfer.Pack(Store(categories=[category])))
	(read,) = transfer.read_pack(path).store.categories[0].workflows
	copy, _cleared = transfer.duplicate(outline.Node(outline.WORKFLOW, workflow), Store(categories=[category]))
	for other in (read, copy):
		assert (other.inputChain, other.inputAccepts, other.inputExtensions) == (BOTH, ["files"], ["pdf"])


# -- what the user types ------------------------------------------------------------------
@pytest.mark.parametrize(
	("text", "extensions"),
	[
		("", []),
		(" , ", []),
		("pdf, jpg, png", ["pdf", "jpg", "png"]),
		(".PDF;*.Jpg  png،docx؛ mp3", ["pdf", "jpg", "png", "docx", "mp3"]),
		("pdf .pdf PDF", ["pdf"]),
		("tar.gz\t7z", ["tar.gz", "7z"]),
	],
)
def test_extensions(engine, text, extensions):
	from keycubes.form_checks import check_extensions

	assert check_extensions(text) == extensions
	assert check_extensions(", ".join(extensions)) == extensions


@pytest.mark.parametrize("text", ["*", "*.*", "pdf, *", "a/b", "C:\\x.pdf", "pdf.", "..pdf", ".", '"pdf"', "p?f", "pdf\u200f"])
def test_what_cannot_be_an_extension(engine, text):
	from keycubes.form_checks import FormError, check_extensions

	with pytest.raises(FormError, match="Type file extensions"):
		check_extensions(text)
