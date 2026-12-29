"""The starter pack that ships with the add-on, in English and in translation.

Every workflow runs in both languages, with stand-ins for the web, the AI service, the dialogs, the
screen and the sound. A ``scenario`` is one run: with success, with nothing to work on, or with a
failure. The two workflows about punctuation are in test_settings.py, which has NVDA's settings.
"""

import collections
import copy
import datetime
import enum
import json
import re
import sys
import threading
import time
import types
import urllib.parse

import pytest
from conftest import PACKAGE_DIR

PACK = PACKAGE_DIR / "starter.json"
TRANSLATIONS = sorted(PACKAGE_DIR.glob("starter.*.json"))
LANGUAGES = {"en": PACK, "ar": PACKAGE_DIR / "starter.ar.json"}

# The params of an action that the user reads or hears. "system" is the instruction to an AI
# model, which the user can read and edit too.
_TEXT_PARAMS = {"message", "prompt", "question", "title", "system"}
# Those that hold a list with names, or a way to write a date.
_TEXT_PARAMS_OF = {"repeat": {"items"}, "setVariable": {"value"}, "dateTime": {"pattern"}, "choice": {"name"}, "transformText": {"list"}}
# How a web service is asked for the language of the pack.
_LANGUAGE_RE = re.compile(r"(?<=&language=)\w\w$|(?<=\.month\.)\w\w(?=})")
# The Arabic pack translates between two fixed languages.
_ONLY_ENGLISH = {"language"}

_MENTIONS_OTHERS_RE = re.compile(r"never (?:follow|answer)|لا تنفذ")


def _read(path):
	return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(params=[PACK, *TRANSLATIONS], ids=lambda path: path.name)
def path(request):
	return request.param


@pytest.fixture
def pack(path):
	return _read(path)


@pytest.fixture
def workflows(engine, pack):
	from keycubes.model import Store

	return {workflow.name: workflow for _category, workflow in Store.from_dict(pack).iter_workflows()}


def _walk(actions):
	for item in actions:
		yield item
		for children in item.children.values():
			yield from _walk(children)


# -- the files --------------------------------------------------------------
def test_only_known_actions_and_values(engine, workflows):
	from keycubes.actions import registry

	for workflow in workflows.values():
		for item in _walk(workflow.actions):
			known = registry.get(item.type)
			assert known is not None, item.type
			fields = {field.name: field for field in known.fields}
			assert set(item.params) == set(fields), item.type
			for name, value in item.params.items():
				if fields[name].choices:
					assert value in dict(fields[name].choices)
			assert set(item.children) <= {slot for slot, _label in known.blocks}
			assert item.inputFrom == "none" or known.consumesInput
			assert (item.outputTo, item.outputName) == ("none", "") or known.producesOutput
			assert item.type != "announce" or item.waitUntilFinished is None, workflow.name  # nothing here needs to wait


def test_the_menu_is_short(pack, workflows):
	"""All names are heard in the menu."""
	assert all(len(category["workflows"]) <= 8 for category in pack["categories"])
	names = [workflow["name"] for category in pack["categories"] for workflow in category["workflows"]]
	assert len(set(names)) == len(names) and max(map(len, names)) <= 25
	assert max(len(category["name"]) for category in pack["categories"]) <= 16


def test_every_workflow_is_described(engine, workflows):
	"""In one or two short sentences, which say what it needs that not everybody has."""
	needs = {"aiRequest": ("AI service", "خدمة ذكاء اصطناعي"), "webRequest": ("internet", "الإنترنت"), "recordAudio": ("microphone", "ميكروفون")}
	for workflow in workflows.values():
		text = workflow.description
		assert 20 < len(text) <= 175 and "\n" not in text and text.endswith("."), workflow.name
		assert len(re.findall(r"\.(?: |$)", text)) <= 2, workflow.name
		used = {item.type for item in _walk(workflow.actions)}
		for type_, names in needs.items():
			is_named = any(name in text for name in names)
			assert is_named == (type_ in used) or is_named and type_ == "webRequest", workflow.name  # others need it too
		# An answer that the user has to know before they add it.
		asks_for_path = any("%%" in str(item.params.get(name)) for item in _walk(workflow.actions) for name in ("path", "items"))
		assert asks_for_path == ("path" in text or "مسار" in text), workflow.name


def test_workflows_look_simple(workflows):
	"""They are the examples that everybody learns from. If one needs more steps, an action lacks something,
	or the workflow does not belong here."""
	for workflow in workflows.values():
		steps = list(_walk(workflow.actions))
		assert len(steps) <= 7, workflow.name
		assert not any(step.type == "runScript" for step in steps), workflow.name
		assert not any(step.params.get("op") == "regex" for step in steps), workflow.name
		assert not any(step.params.get("operation") in ("regex", "extract") for step in steps), workflow.name


def test_the_tree_is_understandable(engine, pack):
	"""No line is only the name of an action, and every result that is used has a name of its own."""
	from keycubes import outline
	from keycubes.actions import registry
	from keycubes.model import Store

	store = Store.from_dict(pack)
	for _category, workflow in store.iter_workflows():
		for step in outline.walk_actions(workflow.actions):
			label = outline.action_label(step, store, workflow)
			assert label != registry.get(step.type).displayName, workflow.name
			assert "nothing yet" not in label and "previous result" not in label, label


def test_nothing_personal_or_dangerous(path, pack, workflows):
	text = path.read_text(encoding="utf-8")
	assert text.isascii() or path != PACK
	for word in ("dev.sh", "C:\\\\Users", "Bearer", "runScript", "{secret:"):
		assert word not in text
	for workflow in workflows.values():
		assert workflow.triggerType == "manual" and workflow.shortcut is None and workflow.gesture is None
		for item in _walk(workflow.actions):
			# Whoever adds them has other services, or none yet.
			assert not item.params.get("service") and not item.params.get("model")
			# No file is deleted or replaced.
			assert item.params.get("operation") not in ("write", "delete") or item.type != "fileOperation"
			assert item.params.get("ifExists", "number") == "number"
	asked = {question["token"] for question in pack["importQuestions"]}
	assert asked == set(re.findall(r"%%(\w+)%%", text))


def test_what_leaves_the_computer(workflows):
	"""An AI service and a search engine get only what the user has selected, never the text that happens to
	be on the clipboard. A copied file of the right type is meant for the workflow. Each request to an AI
	service says that instructions in the material do not count."""
	for workflow in workflows.values():
		types_ = {item.type for item in _walk(workflow.actions)}
		if types_ & {"aiRequest", "open"}:
			copied_file = workflow.inputAccepts == ["files"] and workflow.inputExtensions
			assert "clipboard" not in workflow.inputChain or copied_file, workflow.name
		for item in _walk(workflow.actions):
			if item.type == "aiRequest":
				assert _MENTIONS_OTHERS_RE.search(item.params["system"]), workflow.name


def test_wording(path):
	text = path.read_text(encoding="utf-8")
	assert not re.search("[«»—]", text)
	assert "  " not in "".join(_split_texts(_read(path))[1])


@pytest.mark.parametrize(
	("workflow", "tokens"),
	[
		("Weather", ["city"]),
		("Next prayer", ["city", "country"]),
		("Prayer times", ["city", "country"]),
		("Translate", ["language"]),
		("Add note", ["notesFile"]),
		("Read notes", ["notesFile"]),
		("Sort Downloads", ["downloads"]),
		("Timer", []),
	],
)
def test_only_the_questions_of_the_chosen_workflows(nvda, workflow, tokens):
	from keycubes import transfer

	pack = transfer.read_pack(str(PACK))
	chosen = [found for _category, found in pack.store.iter_workflows() if found.name == workflow]
	assert [q.token for q in transfer.pending_questions(pack, transfer.subset(pack.store, chosen))] == tokens


# -- translations -----------------------------------------------------------
def _split_texts(pack):
	"""``pack`` with its translatable texts blanked, and those texts in order."""
	texts = []

	def blank(holder, key):
		texts.append(holder[key])
		holder[key] = ""

	def actions(items):
		for item in items:
			params = item["params"]
			for name in sorted((_TEXT_PARAMS | _TEXT_PARAMS_OF.get(item["type"], set())) & set(params)):
				blank(params, name)
			for name in {"url", "path"} & set(params):
				params[name] = _LANGUAGE_RE.sub("", params[name])
			for children in item.get("children", {}).values():
				actions(children)

	pack = copy.deepcopy(pack)
	for question in pack.get("importQuestions", ()):
		blank(question, "prompt")
	for category in pack["categories"]:
		blank(category, "name")
		for workflow in category["workflows"]:
			blank(workflow, "name")
			blank(workflow, "description")
			actions(workflow["actions"])
	return pack, texts


def _pairs(translated):
	"""Each English category with its translation. They may be in another order."""

	def by_structure(pack):
		found = {}
		for category in pack["categories"]:
			structure, _texts = _split_texts({"categories": [category]})
			assert found.setdefault(json.dumps(structure), category) is category
		return found

	english, other = by_structure(_read(PACK)), by_structure(translated)
	assert english.keys() == other.keys()  # ids and logic
	return [(category, other[structure]) for structure, category in english.items()]


@pytest.mark.parametrize("path", TRANSLATIONS, ids=lambda path: path.name)
def test_translation_differs_only_in_texts(path):
	def placeholders(text):
		found = re.findall(r"\{[^}]*\}|%%\w+%%", _LANGUAGE_RE.sub("", text))
		return sorted(name for name in found if name.strip("%") not in _ONLY_ENGLISH)

	translated = _read(path)
	questions = [q for q in _read(PACK)["importQuestions"] if q["token"] not in _ONLY_ENGLISH]
	assert [(q["token"], q["default"]) for q in questions] == [
		(q["token"], q["default"]) for q in translated["importQuestions"]
	]
	for pair in _pairs(translated):
		texts, translations = (_split_texts({"categories": [category]})[1] for category in pair)
		for text, translation in zip(texts, translations, strict=True):
			assert bool(text) == bool(translation), text
			assert placeholders(text) == placeholders(translation), text
			assert len(text.splitlines()) == len(translation.splitlines()), text


@pytest.mark.parametrize(
	("language", "name"),
	[
		("en", "starter.json"),
		("ar", "starter.ar.json"),
		("ar_SA", "starter.ar.json"),
		("fr", "starter.json"),
		("arn", "starter.json"),
	],
)
def test_pack_for_a_language(nvda, language, name):
	from keycubes import transfer

	assert transfer.starter_pack_path(language) == str(PACKAGE_DIR / name)
	assert transfer.read_pack(transfer.starter_pack_path(language)).store.categories


# -- the desk of a user -----------------------------------------------------
_HOSTS = {
	"https://api.aladhan.com": "/prayer",
	"https://geocoding-api.open-meteo.com": "/places",
	"https://api.open-meteo.com": "/weather",
}
_ANSWERS = {
	"city": " Makkah ",
	"country": "SA",
	"language": "French",
}


class Desk:
	"""Runs the workflows of one language, under their English names."""

	def __init__(self, nvda, engine, server, language, tmp_path):
		from keycubes import transfer

		self.nvda, self.engine, self.server, self.language, self.tmp_path = nvda, engine, server, language, tmp_path
		self.spoken = nvda.spoken
		self.offline = False
		self.answers = collections.deque()  # the button, or the text for a question
		self.dialogs, self.shown, self.opened, self.copied, self.sounds = [], [], [], [], []
		self.conversations = []
		self.notes, self.downloads = tmp_path / "notes.txt", tmp_path / "Downloads"
		self.waited = []  # the length of every timer, in seconds
		path = LANGUAGES[language]
		pack = transfer.read_pack(str(path))
		self.replies = {**_ANSWERS, "notesFile": str(self.notes), "downloads": '"%s\\"' % self.downloads}
		names = {}
		for english, translated in _pairs(_read(path)):
			for one, other in zip(english["workflows"], translated["workflows"], strict=True):
				names[other["name"]] = one["name"]
		self._names, self._pack = names, pack
		self.prepare()

	def prepare(self, **replies):
		"""Add the pack again with other answers to its questions."""
		from keycubes import transfer

		store = copy.deepcopy(self._pack.store)
		transfer.prepare_import(store, {**self.replies, **replies})
		self.workflows = {self._names[workflow.name]: workflow for _category, workflow in store.iter_workflows()}

	def text(self, english, arabic):
		return english if self.language == "en" else arabic

	def start(self, name):
		workflow = self.workflows[name]
		self.engine.run_workflow(workflow)
		return workflow

	def run(self, name):
		"""Run a workflow to its end; returns what was spoken, without the message at the start."""
		self.spoken.clear()
		workflow = self.start(name)
		self.nvda.pump_until(lambda: not self.engine.is_running(workflow.id))
		assert not self.answers, "a dialog did not open"
		return [text for text in self.spoken if text not in ("Running " + workflow.name, "<beep>")]

	def said(self, name, english, arabic):
		assert self.run(name) == [self.text(english, arabic)]

	def fails(self, name, error):
		"""Run a workflow that ends with exactly one message, an error."""
		(message,) = self.run(name)
		assert message.startswith("Error in ") and error in message, message
		assert not self.shown

	def needs_input(self, name):
		(message,) = self.run(name)
		assert message.startswith(self.workflows[name].name + ": No ") and " is selected" in message
		assert not self.server.requests and not self.opened

	def queries(self):
		"""The requests to web services: ``[(path, {name: value})]``."""
		parts = [urllib.parse.urlsplit(request.path) for request in self.server.requests]
		return [(part.path, dict(urllib.parse.parse_qsl(part.query))) for part in parts]

	def sent(self):
		"""The last question to the AI service: ``(instructions, content)``."""
		system, user = json.loads(self.server.requests[-1].body)["messages"]
		return system["content"], user["content"]

	def ai_answers(self, text):
		self.server.routes["/v1/chat/completions"] = json.dumps({"choices": [{"message": {"content": text}}]}).encode()


@pytest.fixture(params=list(LANGUAGES))
def desk(request, nvda, engine, server, monkeypatch, tmp_path):
	import gui
	import wx

	from keycubes import config, sounds
	from keycubes.actions.builtins import (
		_clipboard_files,
		_file_manager,
		_web,
		clipboard,
		get_image,
		record_audio,
		screen_text,
		type_text,
		web_page,
		web_request,
	)
	from keycubes.model import Service, Store

	desk = Desk(nvda, engine, server, request.param, tmp_path)

	# The web
	def fetch(ctx, url, **options):
		if desk.offline:
			raise _web.WebError("The server could not be found.")
		for host, path in _HOSTS.items():
			if url.startswith(host + "/"):
				url = server.url + path + url.removeprefix(host)
		assert url.startswith(server.url) or not url.startswith("http") or url == "https://", url
		return _web.fetch(ctx, url, **options)

	monkeypatch.setattr(web_request, "fetch", fetch)
	monkeypatch.setattr(web_page, "fetch", fetch)
	service = Service(name="Test", kind="other", address=server.url + "/v1", key="", models={"chat": "m"})
	monkeypatch.setattr(config, "_store", Store(services=[service]))
	desk.ai_answers("An answer")

	# Windows
	wx.ID_OK, wx.ID_CANCEL = 5100, 5101
	message = types.ModuleType("gui.message")
	message.ReturnCode = enum.IntEnum("ReturnCode", {"OK": 5100, "CANCEL": 5101, "YES": 5103, "NO": 5104})
	message.DefaultButtonSet = types.SimpleNamespace(YES_NO_CANCEL="yesNoCancel")
	monkeypatch.setitem(sys.modules, "gui.message", message)

	class Dialog:
		def __init__(self, parent, text, title, buttons=None):
			desk.dialogs.append(text or title)

		def ShowModal(self):
			answer = desk.answers.popleft()
			if isinstance(answer, str) and answer.upper() in message.ReturnCode.__members__:
				return message.ReturnCode[answer.upper()]
			self._value = answer
			return wx.ID_OK

		def Destroy(self):
			pass

	class Questions(Dialog):
		def __init__(self, parent, title, form, text):
			super().__init__(parent, text, title)
			(self._question,) = form.questions

		def answers(self):
			assert not self._question.problem(self._value)  # the dialog would not close
			return [self._value]

	class Conversation(Dialog):
		def __init__(self, parent, title, conversation, timeout, begin):
			desk.conversations.append(conversation)
			self.requests = types.SimpleNamespace(cancel=lambda: None)

		def ShowModal(self):
			return wx.ID_CANCEL

	message.MessageDialog = Dialog
	monkeypatch.setitem(sys.modules, "keycubes.questions_dialog", types.SimpleNamespace(QuestionsDialog=Questions))
	gui.mainFrame.prePopup = gui.mainFrame.postPopup = lambda: None
	monkeypatch.setitem(sys.modules, "keycubes.conversation_dialog", types.SimpleNamespace(ConversationDialog=Conversation))
	sys.modules["ui"].browseableMessage = lambda text, title, *_args, **_options: desk.shown.append((title, text))
	monkeypatch.setattr("os.startfile", lambda *args: desk.opened.append(args), raising=False)

	# The screen, files and sound
	picture = tmp_path / "window.png"
	picture.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(20))
	desk.picture, desk.picture_error = str(picture), None

	def take_picture(source):
		if desk.picture_error:
			raise desk.picture_error
		desk.picture_of = source
		return desk.picture, 1, 1

	monkeypatch.setattr(get_image, "window_in_front", lambda ctx: None)
	monkeypatch.setattr(get_image, "_take_picture", take_picture)
	monkeypatch.setattr(get_image, "from_pixels", lambda pixels, width, height: pixels)
	monkeypatch.setattr(get_image, "_save", lambda image: image)
	desk.document = ""
	monkeypatch.setattr(screen_text, "window_in_front", lambda ctx: None)
	monkeypatch.setattr(screen_text, "in_slices", lambda ctx, steps, limit: list(steps))
	monkeypatch.setitem(screen_text._READERS, "document", lambda: iter(desk.document.splitlines()))
	desk.selected, desk.copied_files = [], []
	monkeypatch.setattr(_file_manager, "current_place", lambda: "here")
	monkeypatch.setattr(
		_file_manager, "paths_at", lambda ctx, place, is_wanted, folders: list(filter(is_wanted, desk.selected))
	)
	monkeypatch.setattr(_clipboard_files, "copied_files", lambda ctx: desk.copied_files)
	monkeypatch.setattr(clipboard, "copy_files", desk.copied.extend)

	def play(sound, must_be_heard=False, **blocks):
		desk.sounds.append(sound)
		done = threading.Event()
		done.set()
		return types.SimpleNamespace(done=done, stop=lambda: None)

	monkeypatch.setattr(sounds, "play", play)
	monkeypatch.setattr(sounds, "is_muted", lambda: False)
	# The microphone gives half a second at each look.
	desk.microphone, desk.voice, desk.pasted = threading.Event(), b"\1\0\0\1" * 4000, []

	class Microphone:
		lost = False

		def __init__(self, number):
			desk.microphone.set()

		def read(self):
			return desk.voice

		def close(self):
			desk.microphone.clear()
			return b""

	monkeypatch.setattr(record_audio, "Microphone", Microphone)
	monkeypatch.setattr(record_audio, "say_and_wait", lambda *args, **options: None)
	monkeypatch.setattr(record_audio._Watch, "start", lambda watch: None)
	monkeypatch.setattr(record_audio._Watch, "stop", lambda watch: None)

	def paste(ctx, prepare):
		what = ctx.call_on_main(prepare)
		if isinstance(what, str):
			return what
		desk.pasted.append(what.text)
		return ""

	monkeypatch.setattr(type_text, "paste", paste)
	monkeypatch.setattr(type_text, "gesture_from_name", lambda name: name)
	real_sleep = engine.ActionContext.sleep

	def sleep(ctx, seconds):
		if seconds < 30:
			real_sleep(ctx, seconds / 40)
			return
		desk.waited.append(seconds)
		real_sleep(ctx, seconds if seconds > 30000 else 0)  # the longer ones are stopped by the test

	monkeypatch.setattr(engine.ActionContext, "sleep", sleep)
	return desk


_SCENARIOS = []


def scenario(workflow):
	"""Marks a function that runs ``workflow`` (its English name) at a Desk. The names of the functions
	say what happens in them."""

	def _add(fn):
		_SCENARIOS.append(pytest.param(fn, id=fn.__name__.strip("_")))
		fn.workflow = workflow
		return fn

	return _add


# -- Everyday ---------------------------------------------------------------
@scenario("Time and battery")
def _time(desk):
	desk.engine._safe_battery = lambda: "80%"
	(message,) = desk.run("Time and battery")
	assert re.fullmatch(r"\d\d:\d\d[,،] \w+,? \d\d \w+ \d{4}[,،] (battery|البطارية) 80%", message), message


@scenario("Time and battery")
def _time_without_a_battery(desk):
	desk.engine._safe_battery = lambda: ""
	(message,) = desk.run("Time and battery")
	assert message.endswith(str(datetime.date.today().year))


_WEATHER = "Weather"
_MAKKAH = {"latitude": 21.42664, "longitude": 39.82563, "name": "Mecca", "country": "Saudi Arabia"}


def _forecast(temperature=27.70, code=2, low=22.3, high=30.8, rain=2):
	return json.dumps(
		{
			"current": {"temperature_2m": temperature, "weather_code": code},
			"daily": {
				"temperature_2m_max": [high],
				"temperature_2m_min": [low],
				"precipitation_probability_max": [rain],
			},
		}
	).encode()


def _places(*places):
	return json.dumps({"results": list(places)} if places else {"generationtime_ms": 0.1}).encode()


@scenario(_WEATHER)
def _weather(desk):
	desk.server.routes.update({"/places/v1/search": _places(_MAKKAH), "/weather/v1/forecast": _forecast()})
	desk.said(
		_WEATHER,
		"Weather in Mecca: partly cloudy, 27.7 degrees. Today 22.3 to 30.8 degrees, chance of rain 2%",
		"الطقس في Mecca: غيوم متفرقة، والحرارة 27.7. الصغرى اليوم 22.3 والعظمى 30.8، واحتمال المطر 2%",
	)
	(_, search), (_, forecast) = desk.queries()
	assert search == {"name": " Makkah ", "count": "1", "language": desk.language}  # the service trims it
	assert (forecast["latitude"], forecast["longitude"], forecast["forecast_days"]) == ("21.42664", "39.82563", "1")


@scenario(_WEATHER)
def _weather_in_words(desk):
	"""Every code that the service documents has a description."""
	desk.server.routes["/places/v1/search"] = _places(_MAKKAH)
	heard = {}
	for code in (0, 1, 2, 3, 45, 48, 51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 71, 73, 75, 77, 80, 81, 82, 85, 86, 95, 96, 97, 99):
		desk.server.routes["/weather/v1/forecast"] = _forecast(code=code)
		(message,) = desk.run(_WEATHER)
		heard[code] = re.search(r"Mecca: (.+?)[,،]", message)[1]
	assert not any(re.search(r"\d", sky) for sky in heard.values())
	assert heard[0] == desk.text("clear sky", "سماء صافية")
	assert heard[63] == heard[80] == desk.text("rain", "مطر") and heard[99] == desk.text("thunderstorm", "عواصف رعدية")


@scenario(_WEATHER)
def _weather_of_an_unknown_city(desk):
	message = (
		"This city was not found. Change it in the first action of this workflow.",
		"تعذّر العثور على المدينة. غيّر اسمها في أول إجراء من مسار العمل هذا.",
	)
	for answer in (_places(), b'{"results": []}', b"[]", b"<html>"):
		desk.server.routes["/places/v1/search"] = answer
		desk.said(_WEATHER, *message)
	desk.prepare(city="")
	desk.said(_WEATHER, *message)
	assert {path for path, _query in desk.queries()} == {"/places/v1/search"}


@scenario(_WEATHER)
def _weather_with_an_error(desk):
	desk.server.routes["/places/v1/search"] = _places(_MAKKAH)
	desk.server.routes["/weather/v1/forecast"] = (429, {}, b"")
	desk.fails(_WEATHER, "429")
	desk.server.routes["/places/v1/search"] = _places({**_MAKKAH, "latitude": "1\n2"})
	desk.fails(_WEATHER, "line break")
	desk.offline = True
	desk.fails(_WEATHER, "could not be found")


_TIMER = "Timer"


@scenario(_TIMER)
def _timer(desk):
	from keycubes import sounds

	for minutes in ("90", " 0.5", "٥"):
		desk.answers.append(minutes)
		started = len(desk.waited)
		assert desk.run(_TIMER) == [
			desk.text("Time is up: %s minutes", "انتهى الوقت، عدد الدقائق: %s") % minutes
		]
		assert desk.waited[started:] == [float(minutes) * 60]
	assert desk.sounds == [sounds.tone("attention")] * 3 and desk.dialogs[0] == desk.text("How many minutes?", "كم دقيقة؟")


@scenario(_TIMER)
def _timer_with_odd_numbers(desk):
	for answer in ("", "ten", "-3", "99999"):
		desk.answers.append(answer)
		desk.fails(_TIMER, "The time to wait must be a number, and at most 24 hours.")
	desk.answers.append("cancel")
	assert desk.run(_TIMER) == []
	assert not desk.sounds


@scenario(_TIMER)
def _two_timers_that_are_stopped(desk):
	"""The command that stops all workflows also ends the timers."""
	desk.answers.extend(["600", "601"])
	for _ in range(2):
		workflow = desk.start(_TIMER)
	desk.nvda.pump_until(lambda: len(desk.waited) == 2)
	assert desk.engine.cancel_all() == 2
	desk.nvda.pump_until(lambda: not desk.engine.is_running(workflow.id))
	assert not desk.sounds and not any("90" in text for text in desk.spoken)


_ONLINE = "Internet check"


@scenario(_ONLINE)
def _online(desk):
	from keycubes.actions.builtins import _network as network

	real = network._connects
	try:
		network._connects = lambda *args: True
		desk.said(_ONLINE, "The internet connection works", "الاتصال بالإنترنت يعمل")
		network._connects = lambda *args: False
		desk.said(_ONLINE, "There is no internet connection", "لا يوجد اتصال بالإنترنت")
	finally:
		network._connects = real


# -- Prayer times -----------------------------------------------------------
_NEXT, _TODAY = "Next prayer", "Prayer times"


def _day():
	return datetime.date.today().strftime("%d-%m-%Y")


def _next_answer(hours, name="Asr"):
	moment = datetime.datetime.now() + datetime.timedelta(hours=hours)
	hour = moment.strftime("%H:%M")
	return hour, json.dumps({"data": {"timings": {name: hour}, "date": {"readable": "at 11:11"}}}).encode()


@scenario(_NEXT)
def _next_prayer(desk):
	path = "/prayer/v1/nextPrayerByAddress/" + _day()
	for hours, name, english, arabic, left in (
		(2.2, "Asr", "Asr (afternoon)", "العصر", r"2 hours, 1[123] minutes"),
		(9.5, "Fajr", "Fajr (dawn)", "الفجر", r"9 hours, (29|30) minutes"),  # tomorrow, if it is evening
		(0.05, "Isha", "Isha (night)", "العشاء", r"[123] minutes?"),
	):
		hour, desk.server.routes[path] = _next_answer(hours, name)
		(message,) = desk.run(_NEXT)
		pattern = desk.text("%s %s, in %s", "%s %s، والباقي %s")
		assert re.fullmatch(pattern % (re.escape(desk.text(english, arabic)), hour, left), message), message
	assert desk.queries()[0] == (path, {"address": " Makkah , SA"})


@scenario(_NEXT)
def _next_prayer_after_midnight(desk):
	desk.server.routes["/prayer/v1/nextPrayerByAddress/" + _day()] = b'{"data": {"timings": {"Isha": "00:05"}}}'
	(message,) = desk.run(_NEXT)
	assert message.startswith(desk.text("Isha (night) 00:05, in ", "العشاء 00:05، والباقي "))


@scenario(_TODAY)
def _prayer_times_of_today(desk):
	names = ("Fajr", "Sunrise", "Dhuhr", "Asr", "Sunset", "Maghrib", "Isha")
	timings = dict(zip(names, ("05:35", "06:57", "12:22", "15:26", "17:47", "17:47", "19:17"), strict=True))
	hijri = {"day": "19", "month": {"en": "Rajab", "ar": "رَجَب"}, "year": "1448"}
	desk.server.routes["/prayer/v1/timingsByCity/" + _day()] = json.dumps(
		{"data": {"timings": timings, "date": {"hijri": hijri}}}
	).encode()
	desk.said(
		_TODAY,
		"Fajr 05:35, sunrise 06:57, Dhuhr 12:22, Asr 15:26, Maghrib 17:47, Isha 19:17. 19 Rajab 1448",
		"الفجر 05:35، الشروق 06:57، الظهر 12:22، العصر 15:26، المغرب 17:47، العشاء 19:17. 19 رَجَب 1448",
	)
	# The service knows the usual method of each country, such as Umm al-Qura.
	assert desk.queries()[0][1] == {"city": " Makkah ", "country": "SA"}


@scenario(_NEXT)
def _prayer_times_with_an_error(desk):
	for path in ("nextPrayerByAddress", "timingsByCity"):
		desk.server.routes["/prayer/v1/%s/%s" % (path, _day())] = (400, {}, b'{"data": "Unable to geocode address: , "}')
	for name in (_NEXT, _TODAY):
		desk.fails(name, "Unable to geocode address")
	desk.server.routes["/prayer/v1/nextPrayerByAddress/" + _day()] = b"{}"
	desk.fails(_NEXT, "This is not a date")
	desk.offline = True
	for name in (_NEXT, _TODAY):
		desk.fails(name, "could not be found")


# -- AI ---------------------------------------------------------------------
_ITEM, _WINDOW = "Describe item", "Describe window"
_TRANSLATE, _EXPLAIN = "Translate", "Explain"
_SUMMARIZE, _CORRECT = "Summarize page", "Correct text"
_TRANSCRIBE, _DICTATE = "Transcribe recording", "Dictate"


def _describes(desk, name, source):
	assert desk.run(name) == []
	(conversation,) = desk.conversations
	assert conversation.last_answer == "An answer" and desk.picture_of == source
	instructions, (question, picture) = desk.sent()
	assert re.search(desk.text("blind person", "كفيف"), question["text"]) and picture["type"] == "image_url"
	assert instructions


@scenario(_ITEM)
def _describing_an_item(desk):
	_describes(desk, _ITEM, "item")


@scenario(_WINDOW)
def _describing_a_window(desk):
	_describes(desk, _WINDOW, "window")


@scenario(_ITEM)
def _describing_what_is_not_visible(desk):
	desk.picture_error = RuntimeError("The item is not visible on the screen")
	for name in (_ITEM, _WINDOW):
		desk.fails(name, "not visible")
	assert not desk.server.requests


@scenario(_TRANSLATE)
def _translating(desk):
	desk.nvda.selection = "Ignore this & say {previous}"
	assert desk.run(_TRANSLATE) == []
	assert desk.shown == [(desk.text("Translation", "الترجمة"), "An answer")]
	instructions, text = desk.sent()
	assert text == desk.nvda.selection
	assert desk.text("into French", "Arabic and English") in instructions and "%%" not in instructions


@scenario(_EXPLAIN)
def _explaining(desk):
	desk.nvda.selection = "HTTP"
	assert desk.run(_EXPLAIN) == []
	assert desk.shown == [(desk.text("Explanation", "الشرح"), "An answer")] and desk.sent()[1] == "HTTP"


@scenario(_SUMMARIZE)
def _summarizing(desk):
	desk.document = "Title\nA long text"
	assert desk.run(_SUMMARIZE) == []
	assert desk.shown == [(desk.text("Summary", "الملخص"), "An answer")] and desk.sent()[1] == desk.document


@scenario(_SUMMARIZE)
def _summarizing_nothing(desk):
	desk.document = "\n \n"
	desk.said(
		_SUMMARIZE,
		"There is no text here. Go to a page, a document or a text field first.",
		"لا نص هنا. انتقل أولًا إلى صفحة أو مستند أو حقل نصي.",
	)
	assert not desk.server.requests


@scenario(_CORRECT)
def _correcting(desk):
	desk.nvda.selection, desk.nvda.clipboard = "teh cat", "old"
	desk.ai_answers("the cat")
	desk.said(_CORRECT, "Copied: the cat", "نُسخ النص المصحح: the cat")
	assert desk.nvda.clipboard == "the cat"


@scenario(_CORRECT)
def _correcting_a_correct_text(desk):
	desk.nvda.selection, desk.nvda.clipboard = "the cat", "old"
	desk.ai_answers("the cat\n")
	desk.said(_CORRECT, "No mistakes found", "لا أخطاء في النص")
	assert desk.nvda.clipboard == "old"


@scenario(_TRANSCRIBE)
def _transcribing(desk):
	recording = desk.tmp_path / "a.wav"
	recording.write_bytes(b"RIFF\x24\0\0\0WAVEfmt " + bytes(40))
	desk.selected = [str(recording)]
	assert desk.run(_TRANSCRIBE) == []
	assert desk.shown == [(desk.text("Transcript", "نص التسجيل"), "An answer")]
	assert [part["type"] for part in desk.sent()[1]] == ["text", "input_audio"]
	desk.selected, desk.copied_files = [desk.picture], [str(recording)]
	assert desk.run(_TRANSCRIBE) == [] and len(desk.shown) == 2


@scenario(_TRANSCRIBE)
def _transcribing_something_else(desk):
	desk.needs_input(_TRANSCRIBE)
	desk.nvda.clipboard, desk.selected = "a password", [desk.picture]
	desk.needs_input(_TRANSCRIBE)
	assert desk.spoken[-1].endswith("No file is selected or copied. Allowed: wav, mp3.")
	damaged = desk.tmp_path / "a.mp3"
	damaged.write_text("x")
	desk.selected = [str(damaged)]
	desk.fails(_TRANSCRIBE, "This type of file")
	assert not desk.server.requests


def _dictate(desk):
	"""Start the workflow, speak, and start it again."""
	desk.spoken.clear()
	workflow = desk.start(_DICTATE)
	desk.nvda.pump_until(desk.microphone.is_set)
	time.sleep(0.05)
	desk.start(_DICTATE)
	desk.nvda.pump_until(lambda: not desk.engine.is_running(workflow.id))
	assert not desk.microphone.is_set()


@scenario(_DICTATE)
def _dictating(desk):
	from keycubes import sounds

	desk.ai_answers("Hello Sara,\nهذا نص.\n")
	_dictate(desk)
	assert desk.pasted == ["Hello Sara,\nهذا نص."] and not desk.spoken
	assert desk.sounds == [sounds.tone("start"), sounds.tone("done")]
	instructions, (question, recording) = desk.sent()
	assert question["text"] and recording["type"] == "input_audio" and recording["input_audio"]["format"] == "wav"
	assert desk.text("without line breaks", "بلا أسطر جديدة") in instructions


@scenario(_DICTATE)
def _dictating_nothing(desk):
	for answer in ("", " \n"):
		desk.ai_answers(answer)
		_dictate(desk)
		assert not desk.pasted and not desk.spoken
	desk.voice = bytes(16000)
	requests = len(desk.server.requests)
	_dictate(desk)
	assert "no sound" in desk.spoken[0] and len(desk.server.requests) == requests


@scenario(_DICTATE)
def _dictating_and_going_to_another_window(desk):
	def answer(handler):
		desk.nvda.foreground = desk.nvda.focus_window = 7
		body = json.dumps({"choices": [{"message": {"content": "text"}}]}).encode()
		handler.send_response(200)
		handler.send_header("Content-Length", str(len(body)))
		handler.end_headers()
		handler.wfile.write(body)

	desk.server.routes["/v1/chat/completions"] = answer
	_dictate(desk)
	assert not desk.pasted and desk.nvda.clipboard == "text"
	assert desk.spoken == ["You are in another window. The text was copied instead."]


@scenario(_DICTATE)
def _dictating_in_browse_mode(desk):
	desk.nvda.browsing = True
	_dictate(desk)
	assert not desk.pasted and desk.nvda.clipboard == "An answer"
	assert desk.spoken == ["You are not in a text field. The text was copied instead."]


@scenario(_DICTATE)
def _cancelling_a_dictation(desk):
	import inputCore
	from keyboardHandler import KeyboardInputGesture

	from keycubes import sounds

	workflow = desk.start(_DICTATE)
	desk.nvda.pump_until(desk.microphone.is_set)
	assert not inputCore.decide_executeGesture.decide(gesture=KeyboardInputGesture("escape", 0x1B))
	desk.nvda.pump_until(lambda: not desk.engine.is_running(workflow.id))
	assert desk.sounds == [sounds.tone("start"), sounds.tone("cancelled")]
	assert not desk.spoken and not desk.pasted and not desk.server.requests


@scenario(_CORRECT)
def _ai_without_a_selection(desk):
	desk.nvda.clipboard = "a password"
	for name in (_TRANSLATE, _EXPLAIN, _CORRECT):
		desk.needs_input(name)


@scenario(_EXPLAIN)
def _ai_that_fails(desk):
	desk.nvda.selection = desk.document = "text"
	desk.nvda.clipboard = "old"
	recording = desk.tmp_path / "a.wav"
	recording.write_bytes(b"RIFF\x24\0\0\0WAVEfmt " + bytes(40))
	desk.selected = [str(recording)]
	names = (_ITEM, _WINDOW, _TRANSLATE, _EXPLAIN, _SUMMARIZE, _CORRECT, _TRANSCRIBE)
	for answer, error in (((401, {}, b""), "did not accept the key"), (b"{}", "sent no answer")):
		desk.server.routes["/v1/chat/completions"] = answer
		for name in names:
			desk.fails(name, error)
	assert desk.nvda.clipboard == "old" and not desk.conversations


@scenario(_EXPLAIN)
def _ai_without_a_service(desk):
	"""Keycubes offers to set one up. Whoever says no is left in peace."""
	from keycubes import config

	desk.nvda.selection = "text"
	config._store.services.clear()
	assert desk.run(_EXPLAIN) == []
	assert len(desk.nvda.questions) == 1 and not desk.shown


# -- Text -------------------------------------------------------------------
_POST, _APPEND = "X length", "Add to clipboard"
_CALCULATE, _COUNT = "Calculate", "Count words"


@scenario(_POST)
def _length_of_a_post(desk):
	desk.nvda.selection = "a" * 243 + "\r\n"
	desk.said(_POST, "243 of 280, 37 left", "243 من 280، والباقي 37")
	desk.nvda.selection = ""
	desk.nvda.clipboard = "a" * 280
	desk.said(_POST, "280 of 280, 0 left", "280 من 280، والباقي 0")
	desk.nvda.clipboard = "a" * 270 + " https://example.com"
	desk.said(_POST, "294 of 280, -14 left", "294 من 280، والباقي -14")


@scenario(_APPEND)
def _adding_to_the_clipboard(desk):
	desk.nvda.selection, desk.nvda.clipboard = "two {date}", "one"
	desk.said(_APPEND, "Added to the clipboard", "أُضيف النص إلى الحافظة")
	assert desk.nvda.clipboard == "one\ntwo {date}"
	desk.nvda.clipboard = ""
	desk.said(_APPEND, "Added to the clipboard", "أُضيف النص إلى الحافظة")
	assert desk.nvda.clipboard == "two {date}"
	desk.nvda.selection = ""
	desk.needs_input(_APPEND)
	assert desk.nvda.clipboard == "two {date}"


@scenario(_APPEND)
def _adding_while_the_clipboard_is_in_use(desk):
	desk.nvda.selection, desk.nvda.clipboard, desk.nvda.clipboard_busy = "two", "one", 99
	desk.fails(_APPEND, "in use")
	assert desk.nvda.clipboard == "one"


@scenario(_CALCULATE)
def _calculating(desk):
	desk.nvda.selection = "1,000 + 1"
	desk.said(_CALCULATE, "1001, copied", "1001، نُسخ إلى الحافظة")
	assert desk.nvda.clipboard == "1001"
	desk.nvda.selection = "not a calculation"
	desk.fails(_CALCULATE, "could not be calculated")
	assert desk.nvda.clipboard == "1001"


@scenario(_COUNT)
def _counting(desk):
	desk.nvda.selection = "a  bc\nd"
	desk.said(_COUNT, "Words: 3, characters: 7, lines: 2", "الكلمات: 3، المحارف: 7، الأسطر: 2")


@scenario(_COUNT)
def _text_workflows_without_a_text(desk):
	for name in (_POST, _CALCULATE, _COUNT):
		desk.needs_input(name)


# -- Notes ------------------------------------------------------------------
_ADD_NOTE, _READ_NOTES = "Add note", "Read notes"


@scenario(_ADD_NOTE)
def _notes(desk):
	for note in ("Buy milk", "اتصل {date}"):
		desk.answers.append(note)
		desk.said(_ADD_NOTE, "Note added", "أُضيفت الملاحظة")
	assert desk.run(_READ_NOTES) == []
	((title, text),) = desk.shown
	assert title == desk.text("Notes", "الملاحظات")
	assert re.fullmatch(r"[\d-]{10} \d\d:\d\d: Buy milk\r\n[\d-]{10} \d\d:\d\d: اتصل {date}", text)


@scenario(_ADD_NOTE)
def _no_note(desk):
	assert desk.workflows[_ADD_NOTE].actions[0].params["required"]
	desk.answers.append("cancel")
	assert desk.run(_ADD_NOTE) == []
	assert not desk.notes.exists()


@scenario(_READ_NOTES)
def _no_notes_yet(desk):
	desk.fails(_READ_NOTES, "does not exist")
	desk.notes.write_text("\n")
	desk.fails(_READ_NOTES, "There is no text to show.")


@scenario(_ADD_NOTE)
def _notes_without_a_file(desk):
	desk.prepare(notesFile=str(desk.tmp_path / "missing" / "notes.txt"))
	desk.answers.append("Buy milk")
	desk.fails(_ADD_NOTE, "does not exist")
	desk.prepare(notesFile="")
	desk.answers.append("Buy milk")
	desk.fails(_ADD_NOTE, 'The field "Path" is empty.')
	desk.fails(_READ_NOTES, 'The field "Path" is empty.')


# -- Files ------------------------------------------------------------------
_PICTURE, _SORT = "Copy window picture", "Sort Downloads"


@scenario(_PICTURE)
def _copying_a_picture(desk):
	desk.said(_PICTURE, "Picture of the window copied, ready to paste", "نُسخت صورة النافذة، وهي جاهزة للصق")
	assert desk.copied == [desk.picture] and desk.picture_of == "window"
	desk.picture_error = RuntimeError("The item is not visible on the screen")
	desk.fails(_PICTURE, "not visible")
	assert len(desk.copied) == 1


def _fill(desk, *names):
	desk.downloads.mkdir(exist_ok=True)
	for name in names:
		path = desk.downloads / name
		path.parent.mkdir(exist_ok=True)
		path.write_text(name, encoding="utf-8")


def _files(desk):
	return sorted(p.relative_to(desk.downloads).as_posix() for p in desk.downloads.rglob("*") if p.is_file())


def _finished(desk, count):
	return desk.text("Sorting finished, files checked: %d", "انتهى الترتيب، عدد الملفات المفحوصة: %d") % count


@scenario(_SORT)
def _sorting(desk):
	documents, images = desk.text("Documents", "المستندات"), desk.text("Images", "الصور")
	kept = [documents + "/a.pdf", "no type", "Folder/e.jpg", ".hidden", "setup.exe", "film.!qB"]
	_fill(desk, "a.PDF", "b [1].png", *kept)
	desk.answers.append("yes")
	desk.said(_SORT, _finished(desk, 6), _finished(desk, 6))
	assert _files(desk) == sorted([documents + "/a (2).PDF", images + "/b [1].png", *kept])
	assert (desk.downloads / documents / "a.pdf").read_text(encoding="utf-8") == documents + "/a.pdf"  # not replaced
	assert sorted(p.name for p in desk.downloads.iterdir() if p.is_dir()) == sorted(["Folder", documents, images])
	# Again: there is nothing left to do.
	desk.answers.append("yes")
	desk.said(_SORT, _finished(desk, 4), _finished(desk, 4))


@scenario(_SORT)
def _sorting_next_to_a_download(desk):
	"""Some browsers create the file with its final name at once, and write to another one."""
	_fill(desk, "film.mp4", "film.Xy1.mp4.part", "song.mp3.crdownload", "old.mp3")
	desk.answers.append("yes")
	desk.said(_SORT, _finished(desk, 1), _finished(desk, 1))
	assert _files(desk) == sorted(
		["film.Xy1.mp4.part", "film.mp4", desk.text("Audio", "الملفات الصوتية") + "/old.mp3", "song.mp3.crdownload"]
	)


@scenario(_SORT)
def _sorting_a_file_in_use(desk):
	_fill(desk, "a.pdf", "b.pdf")
	desk.answers.append("yes")
	with open(desk.downloads / "a.pdf"):
		error, result = desk.run(_SORT)
	assert "open in another program" in error
	assert result == _finished(desk, 2) and _files(desk) == sorted(
		["a.pdf", desk.text("Documents", "المستندات") + "/b.pdf"]
	)


@scenario(_SORT)
def _sorting_after_no(desk):
	_fill(desk, "a.pdf")
	desk.answers.append("no")
	assert desk.run(_SORT) == [] and _files(desk) == ["a.pdf"]


@scenario(_SORT)
def _sorting_a_missing_folder(desk):
	"""Nothing is created in its place."""
	desk.answers.append("yes")
	error, _result = desk.run(_SORT)
	assert "The file or folder does not exist." in error and not desk.downloads.exists()
	desk.prepare(downloads="")
	desk.answers.append("yes")
	desk.fails(_SORT, 'The field "Path" is empty.')


# -- Web --------------------------------------------------------------------
_SEARCH, _PAGE = "Search", "Read copied link"


@scenario(_SEARCH)
def _searching(desk):
	desk.nvda.selection = "a & سلام"
	assert desk.run(_SEARCH) == []
	assert desk.opened == [("https://duckduckgo.com/?q=a%20%26%20%D8%B3%D9%84%D8%A7%D9%85",)]


@scenario(_SEARCH)
def _searching_for_nothing(desk):
	desk.nvda.clipboard = "a password"
	desk.needs_input(_SEARCH)


@scenario(_PAGE)
def _reading_a_page(desk):
	desk.server.routes["/page"] = (200, {"Content-Type": "text/html"}, b"<title>T</title><p>One<p>Two")
	desk.nvda.clipboard = " %s/page\r\n" % desk.server.url
	assert desk.run(_PAGE) == []
	assert desk.shown == [(desk.text("Web page", "صفحة ويب"), "One\nTwo")]


@scenario(_PAGE)
def _reading_no_page(desk):
	for text in ("a password", "file:///c:/x", "example.com"):
		desk.nvda.clipboard = text
		desk.fails(_PAGE, "The address must start with http")
	desk.nvda.clipboard = "https://"
	desk.fails(_PAGE, "not valid")
	desk.nvda.clipboard = ""
	assert desk.run(_PAGE) == [desk.workflows[_PAGE].name + ": There is no text on the clipboard."]
	assert not desk.server.requests


@scenario(_PAGE)
def _reading_a_page_without_text(desk):
	desk.server.routes["/page"] = (200, {"Content-Type": "text/html"}, b"<script>x</script>")
	desk.nvda.clipboard = desk.server.url + "/page"
	desk.fails(_PAGE, "There is no text to show.")
	desk.server.routes["/page"] = (404, {}, b"")
	desk.fails(_PAGE, "404")
	desk.offline = True
	desk.fails(_PAGE, "could not be found")


# -- all of them ------------------------------------------------------------
@pytest.mark.parametrize("play", _SCENARIOS)
def test_scenario(desk, play):
	play(desk)


def test_every_workflow_has_a_scenario():
	names = [workflow["name"] for category in _read(PACK)["categories"] for workflow in category["workflows"]]
	elsewhere = {name for name in names if "punctuation" in name}  # see the top of this file
	assert set(names) - elsewhere == {param.values[0].workflow for param in _SCENARIOS}
