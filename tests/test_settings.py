"""The NVDA setting action: reading, changing, and above all putting back.

The stand-ins follow config/__init__.py, synthDriverHandler.py and autoSettings.py of NVDA 2026.1
to 2026.3.3. tests/dialogs/check_settings.py repeats the essentials with NVDA's own classes.
"""

import enum
import sys
import threading
import types

import pytest
from conftest import _module
from keycubes_helpers import action

BASE = {
	"speech": {
		"synth": "espeak",
		"symbolLevel": 100,
		"autoLanguageSwitching": True,
		"espeak": {
			"voice": "en",
			"variant": "max",
			"rate": 40,
			"rateBoost": False,
			"pitch": 50,
			"inflection": 75,
			"volume": 90,
			"_private": 1,
		},
	},
	"keyboard": {"speakTypedCharacters": 1, "speakTypedWords": 0, "speakCommandKeys": False},
	"mouse": {"enableMouseTracking": True},
	"reviewCursor": {"followFocus": True, "followCaret": True, "followMouse": False, "simpleReviewMode": True},
	"presentation": {"reportTooltips": False, "progressBarUpdates": {"progressBarOutputMode": "beep"}},
	"virtualBuffers": {"autoPassThroughOnFocusChange": True},
	"documentFormatting": {
		"reportSpellingErrors2": 1,
		"reportLineNumber": False,
		"reportLineIndentation": 0,
		"reportTables": True,
		"reportHeadings": True,
		"reportLinks": True,
	},
}


class _Section:
	"""config.AggregatedSection: looks in its cache, then in the profiles from the top; writes
	into the top profile, unless the text of the value stays the same."""

	def __init__(self, conf, path, profiles):
		self.conf, self.path, self.profiles, self._cache = conf, path, profiles, {}

	def __getitem__(self, key):
		if key not in self._cache:
			found = [profile.get(key) if profile else None for profile in self.profiles]
			values = [value for value in found if value is not None]
			if not values:
				raise KeyError(key)
			if isinstance(values[-1], dict):
				self._cache[key] = _Section(self.conf, (*self.path, key), found)
			else:
				self._cache[key] = values[-1]
		return self._cache[key]

	def get(self, key, default=None):
		try:
			return self[key]
		except KeyError:
			return default

	def __setitem__(self, key, value):
		if str(self[key]) == str(value):
			return
		profile = self.conf.profiles[-1]
		for part in self.path:
			profile = profile.setdefault(part, {})
		profile[key] = value
		self.profiles[-1] = profile
		self._cache[key] = value


class _Conf:
	"""config.ConfigManager"""

	def __init__(self, action):
		import copy

		self.switched = action
		self.profiles = [copy.deepcopy(BASE)]
		self.root = _Section(self, (), self.profiles)

	def __getitem__(self, key):
		return self.root[key]

	def switch(self, *profiles, notify=True):
		"""Activate ``profiles`` on top of the base configuration."""
		self.profiles = [self.profiles[0], *profiles]
		self.root = _Section(self, (), self.profiles)
		if notify:
			self.switched.notify()


class _Action:
	"""extensionPoints.Action: handlers run in order. Up to NVDA 2026.2, none of them may
	unregister a handler while they run."""

	def __init__(self):
		self.handlers = []

	def register(self, handler):
		if handler not in self.handlers:
			self.handlers.append(handler)

	def moveToEnd(self, handler, last=False):
		self.handlers.remove(handler)
		self.handlers.insert(len(self.handlers) if last else 0, handler)

	def unregister(self, handler):
		self.handlers.remove(handler)

	def notify(self):
		before = list(self.handlers)
		for handler in before:
			handler()
		assert self.handlers == before, "mutated during iteration"


class DriverSetting:
	"""autoSettingsUtils.driverSetting.DriverSetting"""

	def __init__(self, id, name, useConfig=True):
		self.id, self.displayName, self.useConfig = id, name, useConfig


class NumericDriverSetting(DriverSetting):
	def __init__(self, id, name, minVal=0, maxVal=100, defaultVal=50, **kwargs):
		super().__init__(id, name, **kwargs)
		self.minVal, self.maxVal, self.defaultVal = minVal, maxVal, defaultVal


class BooleanDriverSetting(DriverSetting):
	defaultVal = False


DECLARED = {
	"voice": DriverSetting("voice", "Voice"),
	"variant": DriverSetting("variant", "Variant"),
	"rate": NumericDriverSetting("rate", "Rate"),
	"rateBoost": BooleanDriverSetting("rateBoost", "Rate boost"),
	"pitch": NumericDriverSetting("pitch", "Pitch"),
	"inflection": NumericDriverSetting("inflection", "Inflection"),
	"volume": NumericDriverSetting("volume", "Volume"),
	"_private": NumericDriverSetting("_private", "Private"),
	"volumeBoost": NumericDriverSetting("volumeBoost", "Volume boost", maxVal=20),
	"own": NumericDriverSetting("own", "Saved by the synthesizer", useConfig=False),
}


class _Infos(dict):
	"""An OrderedDict of StringParameterInfo"""

	def __init__(self, **names):
		super().__init__((id, types.SimpleNamespace(id=id, displayName=name)) for id, name in names.items())


class _Synth:
	"""A synthesizer, as autoSettings.py, synthDriverHandler.py and eSpeak make it."""

	name, description = "espeak", "eSpeak NG"
	supported = ("voice", "variant", "rate", "rateBoost", "pitch", "inflection", "volume", "_private")
	#: Stands for the rounding of numbers that many do.
	step = 1
	#: Whether numbers change only when it speaks again: OneCore, and eSpeak while it speaks.
	late = False
	#: What a voice brings with it.
	brings = {}
	#: Settings that raise an exception when they are read or changed.
	broken = ()

	def __init__(self, conf):
		vars(self).update(_conf=conf, _told={}, _queue=[], listed=0, switched=[], loaded=[])
		self.loadSettings()

	def __setattr__(self, name, value):
		if name in self.broken:
			raise OSError(name)
		if name not in DECLARED:
			object.__setattr__(self, name, value)
		elif name in ("rate", "pitch", "volume", "inflection"):
			self._queue.append((name, value // self.step * self.step))
			if not self.late:
				self.catch_up()
		else:
			if name == "voice":
				if value not in self.availableVoices:
					raise LookupError(value)
				self.switched.append(value)
				self._told.update(self.brings.get(value, {}))
			self._told[name] = value

	def __getattr__(self, name):
		if name not in DECLARED:
			raise AttributeError(name)
		if name in self.broken:
			raise OSError(name)
		return self._told.get(name)

	def catch_up(self):
		self._told.update(self._queue)
		self._queue.clear()

	@property
	def supportedSettings(self):
		return [DECLARED[name] for name in self.supported]

	def isSupported(self, name):
		return name in self.supported

	@property
	def availableVoices(self):
		vars(self)["listed"] += 1
		return _Infos(en="English (Great Britain)", ar="Arabic", ann="Ann", ann2="Ann", max="MAX", low="Max")

	availableVariants = _Infos(max="Max", none="none", f1="Female 1")

	def _saved(self):
		return [setting.id for setting in self.supportedSettings if setting.useConfig]

	def loadSettings(self, onlyChanged=False):
		section = self._conf["speech"][self.name]
		if "voice" in self.supported and not (onlyChanged and self.voice == section["voice"]):
			sys.modules["synthDriverHandler"].changeVoice(self, section["voice"])
		for name in self._saved():
			if name != "voice" and not (onlyChanged and getattr(self, name) == section[name]):
				setattr(self, name, section[name])

	def saveSettings(self):
		"""Runs before each save, and when the synthesizer is replaced"""
		for name in self._saved():
			self._conf["speech"][self.name][name] = getattr(self, name)

	save = saveSettings


def _change_voice(synth, voice):
	synth.voice = voice
	synth.loaded.append(voice)  # the speech dictionary


class _Browse:
	"""browseMode.BrowseModeTreeInterceptor"""

	passThrough = False
	disableAutoPassThrough = False


SpeechMode = enum.IntEnum("SpeechMode", {"off": 0, "beeps": 1, "talk": 2, "onDemand": 3})


@pytest.fixture
def world(nvda, monkeypatch):
	config = sys.modules["config"]
	switched = config.post_configProfileSwitch = _Action()
	config.pre_configSave, config.post_configSave = _Action(), _Action()
	conf = config.conf = _Conf(switched)
	state = types.SimpleNamespace(conf=conf, mode=SpeechMode.talk, events=[], document=_Browse(), switched=switched)
	_module("synthDriverHandler", getSynth=lambda: state.synth, changeVoice=_change_voice)
	_module("autoSettingsUtils")
	_module(
		"autoSettingsUtils.driverSetting",
		BooleanDriverSetting=BooleanDriverSetting,
		NumericDriverSetting=NumericDriverSetting,
	)
	state.synth = _Synth(conf)
	state.app = types.SimpleNamespace(sleepMode=False, processID=-1, appName="notepad")

	def set_mode(mode):
		state.mode = mode

	def react():
		"""synthDriverHandler.handlePostConfigProfileSwitch"""
		if state.next_synth:
			state.synth.save()
			state.synth, state.next_synth = state.next_synth(conf), None
		else:
			state.synth.loadSettings(onlyChanged=True)

	def save():
		"""config.conf.save(). Returns what is written."""
		import copy

		config.pre_configSave.notify()
		state.synth.saveSettings()
		written = copy.deepcopy(conf.profiles)
		config.post_configSave.notify()
		return written

	state.save, state.dialog = save, False
	state.next_synth = None
	state.react = react
	switched.register(react)
	speech = sys.modules["speech"]
	speech.SpeechMode, speech.setSpeechMode = SpeechMode, set_mode
	speech.getState = lambda: types.SimpleNamespace(speechMode=state.mode)
	state.focus = types.SimpleNamespace(appModule=state.app, treeInterceptor=state.document, windowHandle=1)
	monkeypatch.setattr(sys.modules["api"], "getFocusObject", lambda: state.focus)
	sys.modules["eventHandler"].executeEvent = lambda name, obj: state.events.append((name, state.app.sleepMode))
	sys.modules["treeInterceptorHandler"].runningTable = {state.document}
	sys.modules["core"]._hasShutdownBeenTriggered = False
	reported = types.SimpleNamespace(last=False)
	_module("browseMode", BrowseModeTreeInterceptor=_Browse, reportPassThrough=reported)
	state.reported = reported
	from keycubes.actions.builtins import _synthesizer

	monkeypatch.setattr(_synthesizer, "_settings_dialog_is_open", lambda: state.dialog)
	yield state
	for name in ("synthDriverHandler", "browseMode", "autoSettingsUtils.driverSetting", "autoSettingsUtils"):
		del sys.modules[name]


def step(setting, operation="set", value="", **params):
	return action("changeSetting", setting=setting, operation=operation, value=value, **params)


def lend(setting, value, operation="set"):
	return step(setting, operation, value, putBack=True)


@pytest.fixture
def do(world, engine):
	"""Run one action on the main thread, outside a run; returns its output."""
	from keycubes.actions import registry

	def _do(*args, **params):
		item = step(*args, **params)
		ctx = engine.ActionContext(engine._RunState({}), item, "", 0)
		return registry.get("changeSetting").run(ctx, item.params, "")

	return _do


@pytest.fixture
def temporary(world, engine):
	from keycubes.actions.builtins import _temporary

	return _temporary


@pytest.fixture
def during(nvda, engine, world):
	"""Run actions, and call a function on the main thread before the workflow ends."""
	from keycubes.actions import registry
	from keycubes.actions.base import KeycubesAction
	from keycubes.model import Workflow

	class Call(KeycubesAction):
		id = "test.call"

		def run(self, ctx, params, input):
			ctx.call_on_main(params["fn"])

	registry.register(Call)

	def _during(actions, *functions):
		calls = [action("test.call", fn=fn) for fn in functions]
		workflow = Workflow(name="Test", actions=[*actions, *calls])
		engine.run_workflow(workflow)
		nvda.pump_until(lambda: not engine.is_running(workflow.id))
		return nvda.spoken

	yield _during
	registry.unregister(Call)


def _snapshot(world):
	import copy

	world.synth.save()  # what NVDA does before it saves
	return copy.deepcopy(world.conf.profiles)


# -- the table --------------------------------------------------------------------------
def test_ids_are_stable(world, engine):
	from keycubes.actions.builtins._settings import SETTINGS

	assert list(SETTINGS) == [
		"speech.symbolLevel",
		"speech.rate",
		"speech.pitch",
		"speech.volume",
		"speechMode",
		"speech.autoLanguageSwitching",
		"keyboard.speakTypedCharacters",
		"keyboard.speakTypedWords",
		"keyboard.speakCommandKeys",
		"mouse.enableMouseTracking",
		"reviewCursor.followFocus",
		"reviewCursor.followCaret",
		"reviewCursor.followMouse",
		"reviewCursor.simpleReviewMode",
		"presentation.reportTooltips",
		"presentation.progressBarOutput",
		"documentMode",
		"virtualBuffers.autoPassThroughOnFocusChange",
		"documentFormatting.reportSpellingErrors",
		"documentFormatting.reportLineNumber",
		"documentFormatting.reportLineIndentation",
		"documentFormatting.reportTables",
		"documentFormatting.reportHeadings",
		"documentFormatting.reportLinks",
		"sleepMode",
	]


def test_every_value_reads_back_and_toggles(do):
	from keycubes.actions.builtins._setting_base import _SPOKEN_VALUES
	from keycubes.actions.builtins._settings import SETTINGS

	for setting in SETTINGS.values():
		if isinstance(setting.values, range):
			continue
		assert setting.has_two_values or setting.usual in setting.values.values()
		for name in reversed(setting.values):
			assert name in _SPOKEN_VALUES
			assert do(setting.id, "set", name.upper()) == name
			assert do(setting.id, "get") == name
		first, second, *_rest = setting.values
		assert do(setting.id, "toggle", second) == second
		assert do(setting.id, "toggle", second) == first
		assert do(setting.id, "toggle", second) == second


@pytest.mark.parametrize("name", ["rate", "pitch", "volume"])
def test_synthesizer_settings(do, world, name):
	before = do("speech." + name, "get")
	assert do("speech." + name, "set", "٧٠") == "70"  # digits of any script
	assert getattr(world.synth, name) == world.conf.profiles[0]["speech"]["espeak"][name] == 70
	assert do("speech." + name, "toggle", "30") == "30"
	assert do("speech." + name, "toggle", "30") == "70"
	assert before != "70"


def test_toggle_with_a_synthesizer_that_rounds(do, world):
	world.synth.step = 5
	assert do("speech.rate", "toggle", "72") == "70"
	assert do("speech.rate", "toggle", "72") == "40"
	assert do("speech.rate", "toggle", "72") == "70"


def test_toggle_without_an_earlier_value(do):
	do("speech.symbolLevel", "set", "all")
	assert do("speech.symbolLevel", "toggle", "all") == "some"


@pytest.mark.parametrize(
	("setting", "value", "expected"),
	[
		("speech.symbolLevel", "loud", "none, some, most, all"),
		("speech.symbolLevel", "char", "none, some, most, all"),  # NVDA's settings dialog fails with it
		("speech.symbolLevel", "", "none, some, most, all"),
		("speech.rate", "fast", "from 0 to 100"),
		("speech.rate", "101", "from 0 to 100"),
		("speech.volume", "0", "from 10 to 100"),
		("reviewCursor.followCaret", "true", "on, off"),
	],
)
@pytest.mark.parametrize("operation", ["set", "toggle"])
def test_wrong_values(do, world, setting, value, expected, operation):
	if setting == "reviewCursor.followCaret" and operation == "toggle":
		return  # needs no value
	before = _snapshot(world)
	with pytest.raises(ValueError, match=expected):
		do(setting, operation, value)
	assert _snapshot(world) == before


def test_unknown_names(do):
	with pytest.raises(ValueError, match="unknown option"):
		do("general.language", "get")
	with pytest.raises(ValueError, match="unknown option"):
		do("speech.rate", "reset")


def test_a_missing_place_is_an_error(do, world):
	world.synth.supported = ("rate",)
	with pytest.raises(RuntimeError, match='is eSpeak NG. It does not have the setting "Pitch"'):
		do("speech.pitch", "get")
	world.synth = None
	with pytest.raises(RuntimeError, match="synthesizer"):
		do("speech.rate", "set", "5")
	world.focus.treeInterceptor = None
	with pytest.raises(RuntimeError, match="no browse mode"):
		do("documentMode", "toggle")


def test_document_mode_works_like_the_command(do, world):
	do("documentMode", "set", "focus")
	assert (world.document.passThrough, world.document.disableAutoPassThrough, world.reported.last) == (True,) * 3
	do("documentMode", "toggle")
	assert (world.document.passThrough, world.document.disableAutoPassThrough, world.reported.last) == (False,) * 3


def test_sleep_mode_works_like_the_command(do, world, nvda):
	import os

	do("sleepMode", "set", "on")
	do("sleepMode", "set", "on")
	do("sleepMode", "set", "off")
	assert world.events == [("loseFocus", False), ("gainFocus", False)]
	nvda.locked = True
	with pytest.raises(RuntimeError, match="lock screen"):
		do("sleepMode", "toggle")
	nvda.locked = False
	world.app.processID = os.getpid()
	with pytest.raises(RuntimeError, match="NVDA itself"):
		do("sleepMode", "set", "on")
	assert world.app.sleepMode is False


# -- the action --------------------------------------------------------------------------
def test_announcing_is_a_choice(run, world, nvda):
	run([step("speech.symbolLevel", value="all"), step("speech.rate", value="60")], onStart=[], onFinish=[])
	assert nvda.spoken == []
	run([step("speech.symbolLevel", value="most", announce=True)], onStart=[], onFinish=[])
	run([step("speech.rate", "toggle", "20", announce=True)], onStart=[], onFinish=[])
	run([step("sleepMode", "toggle", announce=True)], onStart=[], onFinish=[])
	run([step("sleepMode", "get", announce=True)], onStart=[], onFinish=[])
	assert nvda.spoken == ["Symbol level most", "Rate 20", "Sleep mode on"]


def test_value_with_a_placeholder_and_the_output(run, world):
	later = action("announce")
	later.inputFrom = "previous"
	steps = [
		step("speech.symbolLevel", "get"),
		action("setVariable", name="old", value="{previous}"),
		step("speech.symbolLevel", value="all"),
		step("speech.symbolLevel", value="{old}"),
		later,
	]
	assert "some" in run(steps)
	assert world.conf["speech"]["symbolLevel"] == 100


def test_form_and_label(engine, world):
	from keycubes import outline
	from keycubes.actions import registry
	from keycubes.model import Store

	form = registry.get("changeSetting").form_state
	assert form({"operation": "get"}).disabled == {"value", "putBack", "announce"}
	assert form({"operation": "toggle", "setting": "sleepMode"}).disabled == {"value"}
	assert form({"operation": "toggle", "setting": "speech.rate"}).disabled == set()
	assert form({"operation": "set", "setting": "sleepMode"}).disabled == set()
	label = lambda *args: outline.action_label(step(*args), Store())  # noqa: E731
	assert label("speech.rate", "set", "60") == "NVDA setting: Rate (Speech): Set to: 60"
	assert label("speech.rate", "get", "60") == "NVDA setting: Rate (Speech): Get the value"
	assert label("gone", "set", "1") == "NVDA setting: gone: Set to: 1"


@pytest.fixture(params=["starter.json", "starter.ar.json"])
def starters(request, nvda, engine, world):
	"""Runs the starter workflow whose first action changes a setting in the given way."""
	import json

	from conftest import PACKAGE_DIR
	from keycubes.model import Store

	pack = json.loads((PACKAGE_DIR / request.param).read_text(encoding="utf-8"))

	def run(operation):
		(workflow,) = [
			workflow
			for _category, workflow in Store.from_dict(pack).iter_workflows()
			if workflow.actions[0].type == "changeSetting" and workflow.actions[0].params["operation"] == operation
		]
		nvda.spoken.clear()
		engine.run_workflow(workflow)
		nvda.pump_until(lambda: not engine.is_running(workflow.id))
		return nvda.spoken

	return run


def test_the_starter_workflow_that_toggles_punctuation(starters):
	for expected in ("all", "some", "all"):
		assert starters("toggle") == ["Symbol level " + expected]


def test_the_starter_workflow_that_reads_with_all_punctuation(starters, nvda, world, do, monkeypatch):
	levels, before = [], _snapshot(world)

	def message(text, **_options):
		levels.append(do("speech.symbolLevel", "get"))
		nvda.spoken.append(text)

	monkeypatch.setattr(sys.modules["ui"], "message", message)
	monkeypatch.setattr(sys.modules["keycubes.actions.engine"], "_read_selection", lambda: nvda.selection)
	nvda.selection = "a, b!"
	assert starters("set") == ["a, b!"] and levels == ["all"]
	assert do("speech.symbolLevel", "get") == "some" and _snapshot(world) == before
	nvda.selection = ""
	(refused,) = starters("set")
	assert refused.endswith(": No text is selected or copied.") and levels == ["all", "some"]


# -- putting back ---------------------------------------------------------------------------
CHANGES = [
	("speech.symbolLevel", "all", "some"),
	("speech.rate", "80", "40"),
	("speechMode", "beeps", "talk"),
	("presentation.progressBarOutput", "off", "beep"),
	("documentFormatting.reportLinks", "off", "on"),
	("documentMode", "focus", "browse"),
	("sleepMode", "on", "off"),
]


@pytest.mark.parametrize(("setting", "value", "original"), CHANGES)
@pytest.mark.parametrize("operation", ["set", "toggle"])
def test_put_back_after_success(during, do, world, setting, value, original, operation):
	seen, before = [], _snapshot(world)
	during([lend(setting, value, operation)], lambda: seen.append((do(setting, "get"), _snapshot(world))))
	assert seen == [(value, before)]  # in effect, and nothing of it would be saved
	assert do(setting, "get") == original
	assert _snapshot(world) == before
	assert len(world.switched.handlers) == 1


def test_put_back_before_the_end_is_announced(run, nvda, world, monkeypatch):
	modes = []
	monkeypatch.setattr(sys.modules["ui"], "message", lambda text, **kw: modes.append((text, world.mode.name)))
	run([lend("speechMode", "beeps"), action("announce", message="inside")])
	assert modes[1:] == [("inside", "beeps"), ("Test done", "talk")]


def test_put_back_before_the_failure_workflow(run, nvda, world, monkeypatch):
	from keycubes import config
	from keycubes.model import Category, Store, Workflow

	modes = []
	monkeypatch.setattr(sys.modules["ui"], "message", lambda text, **kw: modes.append((text, world.mode.name)))
	handler = Workflow(name="H", actions=[action("announce", message="failed"), lend("speech.symbolLevel", "all")])
	config._store = Store(categories=[Category(name="C", workflows=[handler])])
	run([lend("speechMode", "off"), action("runSubWorkflow", workflowId="missing")], onFailure=handler.id)
	assert ("failed", "talk") in modes
	assert world.conf["speech"]["symbolLevel"] == 100


@pytest.mark.parametrize("ending", ["missing", "stop", "cancel"])
def test_put_back_after_failure_and_stop(nvda, engine, world, do, ending):
	from keycubes.model import Workflow

	last = {
		"missing": action("runSubWorkflow", workflowId="missing"),
		"stop": action("stopWorkflow"),
		"cancel": action("wait", length="60"),
	}[ending]
	workflow = Workflow(name="W", actions=[*(lend(name, value) for name, value, _original in CHANGES), last])
	engine.run_workflow(workflow)
	if ending == "cancel":
		nvda.pump_until(lambda: world.app.sleepMode)
		engine.cancel_all()
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	assert [do(name, "get") for name, _value, _original in CHANGES] == [original for _n, _v, original in CHANGES]


def test_a_sub_workflow_ends_with_the_one_the_user_started(during, do, world):
	from keycubes import config
	from keycubes.model import Category, Store, Workflow

	inner = Workflow(name="Inner", actions=[lend("speech.symbolLevel", "all")])
	config._store = Store(categories=[Category(name="C", workflows=[inner])])
	seen = []
	during([action("runSubWorkflow", workflowId=inner.id)], lambda: seen.append(do("speech.symbolLevel", "get")))
	assert seen == ["all"] and do("speech.symbolLevel", "get") == "some"


@pytest.mark.parametrize("exiting", [True, False])
def test_reload_and_exit_put_back_at_once(nvda, engine, world, do, exiting):
	from keycubes.model import Workflow

	before = _snapshot(world)
	steps = [lend(name, value) for name, value, _original in CHANGES]
	workflow = Workflow(name="W", actions=[*steps, action("wait", length="0.2"), lend("speech.pitch", "99")])
	engine.run_workflow(workflow)
	nvda.pump_until(lambda: world.app.sleepMode)
	sys.modules["core"]._hasShutdownBeenTriggered = exiting
	engine.shut_down(nvda_exiting=exiting)
	# Nothing was pumped: NVDA saves right after this when it exits.
	assert _snapshot(world) == before
	assert world.synth.rate == 40 and world.conf["speech"]["symbolLevel"] == 100
	if not exiting:
		assert [do(name, "get") for name, _v, _o in CHANGES] == [original for _n, _v, original in CHANGES]
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	assert world.synth.pitch == 50  # the running workflow could not change anything more
	assert _snapshot(world) == before


def test_exit_between_the_end_of_a_run_and_its_cleaning_up(nvda, engine, world):
	"""The worker is over, but the main thread has not got to its call yet."""
	import time

	from keycubes.model import Workflow

	workflow = Workflow(name="W", onStart=[], onFinish=[], actions=[lend("speech.rate", "80")])
	engine.run_workflow(workflow)
	while nvda.queue.empty():
		time.sleep(0.002)
	fn, args, kwargs = nvda.queue.get_nowait()
	fn(*args, **kwargs)
	while engine.is_running(workflow.id):
		time.sleep(0.002)
	assert world.synth.rate == 80
	engine.shut_down(nvda_exiting=True)
	assert world.synth.rate == 40


def test_a_busy_main_thread(nvda, engine, world, monkeypatch):
	"""A slow change is waited for, and undone at the end."""
	import time

	from keycubes.actions.builtins import _settings
	from keycubes.model import Workflow

	monkeypatch.setattr(engine, "_MAIN_THREAD_TIMEOUT_S", 0.05)
	write = _settings._SpeechMode.write

	def slow(self, place, raw):
		write(self, place, raw)
		if raw == "off":
			time.sleep(0.2)

	monkeypatch.setattr(_settings._SpeechMode, "write", slow)
	workflow = Workflow(name="W", actions=[lend("speechMode", "off")])
	engine.run_workflow(workflow)
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	assert not any("Error" in text for text in nvda.spoken)
	assert world.mode is SpeechMode.talk
	# If it does not get to it in time at all, it never happens.
	engine.run_workflow(workflow)
	while engine.is_running(workflow.id):
		time.sleep(0.01)
	nvda.pump()
	assert world.mode is SpeechMode.talk


def test_a_change_that_fails_half_way(do, world, temporary, during, monkeypatch):
	from keycubes.actions.builtins import _settings

	def broken(self, place, raw):
		self.write(place, raw)
		raise OSError("speech is gone")

	monkeypatch.setattr(_settings._SpeechMode, "lend", broken)
	assert any("speech is gone" in text for text in during([lend("speechMode", "beeps")]))
	assert world.mode is SpeechMode.talk and not temporary._loans and len(world.switched.handlers) == 1


def test_one_failure_does_not_keep_the_others_from_returning(during, world, monkeypatch):
	from keycubes.actions.builtins import _settings

	def broken(self, *args):
		raise OSError

	monkeypatch.setattr(_settings._SpeechMode, "give_back", broken)
	during([lend("speech.rate", "80"), lend("speechMode", "beeps"), lend("speech.symbolLevel", "all")])
	assert world.synth.rate == 40 and world.conf["speech"]["symbolLevel"] == 100


def test_the_same_setting_twice_in_a_run(during, do, world):
	seen = []
	steps = [lend("speech.symbolLevel", "all"), lend("speech.symbolLevel", "none")]
	during(steps, lambda: seen.append(do("speech.symbolLevel", "get")))
	assert seen == ["none"] and do("speech.symbolLevel", "get") == "some"


@pytest.fixture
def beside_do(engine):
	"""Makes Do something meanwhile with the given actions in Meanwhile, where Do lasts until they are done."""
	from keycubes.actions import registry
	from keycubes.actions.base import KeycubesAction

	class UntilDone(KeycubesAction):
		id = "test.untilDone"

		def run(self, ctx, params, input):
			while any(thread.name == "Keycubes-meanwhile" for thread in threading.enumerate()):
				ctx.sleep(0.001)

	def _beside_do(*actions, main=()):
		result = action("doMeanwhile")
		result.children = {"do": [action("test.untilDone"), *main], "meanwhile": list(actions)}
		return result

	registry.register(UntilDone)
	yield _beside_do
	registry.unregister(UntilDone)


@pytest.mark.parametrize("setting, value", [("speech.rate", "60"), ("synth.voice", "Arabic"), ("speech.symbolLevel", "all")])
def test_a_loop_around_meanwhile_leaves_nothing_more_to_put_back(during, do, world, beside_do, engine, monkeypatch, setting, value):
	"""Every round is another part of the run. What there is to do at its end must not depend on their number."""
	from keycubes.actions.builtins import _synthesizer

	writes = []
	assign = _synthesizer._assign
	monkeypatch.setattr(_synthesizer, "_assign", lambda *args: (writes.append(args), assign(*args)))
	before = do(setting, "get")

	def writes_at_the_end(rounds):
		loop = action("repeat", count=rounds)
		loop.children = {"body": [beside_do(lend(setting, value))]}
		seen = []
		during([loop], lambda: seen.extend((do(setting, "get"), sum(map(len, engine._at_end.values())))), writes.clear)
		assert seen == [value, 1] and do(setting, "get") == before
		return len(writes)

	assert writes_at_the_end(1) == writes_at_the_end(12)


@pytest.mark.parametrize("setting, first, second", [("speech.rate", "60", "70"), ("speech.symbolLevel", "all", "none")])
def test_both_blocks_change_the_same_setting(during, do, world, beside_do, setting, first, second):
	"""The latest change counts, also after Meanwhile, and the original value comes back once."""
	seen = []
	before = do(setting, "get")
	during([beside_do(lend(setting, first), main=[lend(setting, second)])], lambda: seen.append(do(setting, "get")))
	during([lend(setting, first), beside_do(lend(setting, second))], lambda: seen.append(do(setting, "get")))
	assert seen == [second, second] and do(setting, "get") == before


def test_a_block_that_has_been_stopped_changes_nothing_any_more(engine, world, temporary, do):
	"""Its action may not have noticed yet, and the run already has a wish for the setting."""
	from keycubes.actions import registry

	run = engine._Run("w")
	changes = registry.get("changeSetting")

	def change(run, value):
		item = lend("speech.rate", value)
		changes.run(engine.ActionContext(engine._RunState({}, run=run), item, "", 0), item.params, "")

	change(run, "60")
	part = run.begin_part()
	run.end_part(part)
	with pytest.raises(engine.WorkflowCancelled):
		change(part, "70")
	assert do("speech.rate", "get") == "60"
	engine._clean_up(run)
	assert do("speech.rate", "get") == "40" and not temporary._loans

# -- the user, too ----------------------------------------------------------------------------
def test_a_change_by_the_user_wins(during, do, world):
	def user():
		world.conf["speech"]["symbolLevel"] = 200
		world.conf["documentFormatting"]["reportLinks"] = True
		world.synth.rate = 85  # synthSettingsRing
		world.conf["speech"]["espeak"]["rate"] = 85
		world.synth.pitch, world.dialog = 60, True  # a slider in the settings dialog; not stored yet
		world.mode = SpeechMode.onDemand
		world.document.passThrough = False
		world.app.sleepMode = False

	during([*(lend(name, value) for name, value, _o in CHANGES), lend("speech.pitch", "70")], user)
	assert do("speech.symbolLevel", "get") == "most"
	assert do("speech.rate", "get") == "85" and world.conf["speech"]["espeak"]["rate"] == 85
	assert do("speech.pitch", "get") == "60" and world.conf["speech"]["espeak"]["pitch"] == 50
	assert do("speechMode", "get") == "on-demand"
	assert do("documentMode", "get") == "browse" and do("sleepMode", "get") == "off"
	assert do("documentFormatting.reportLinks", "get") == "on"
	assert world.conf.profiles[0]["speech"]["symbolLevel"] == 200


def test_the_ok_button_of_the_settings_dialog(during, world):
	"""It writes every value it shows, changed or not."""
	before = _snapshot(world)

	def ok():
		world.conf["speech"]["symbolLevel"] = 300
		world.synth.save()

	during([lend("speech.symbolLevel", "all"), lend("speech.rate", "80")], ok)
	assert _snapshot(world) == before


def test_a_value_that_nvda_writes_back_is_not_kept(during, world):
	"""appModules.calc, for each typed character."""

	def typed():
		section = world.conf["keyboard"]
		mode = section["speakTypedCharacters"]
		section["speakTypedCharacters"] = 2
		section["speakTypedCharacters"] = mode

	world.conf["keyboard"]["speakTypedCharacters"] = 0
	during([lend("keyboard.speakTypedCharacters", "edit controls")], typed)
	assert world.conf.profiles[0]["keyboard"]["speakTypedCharacters"] == 0


def test_a_change_for_good_ends_the_temporary_one(during, do, world):
	during([lend("speech.symbolLevel", "all"), lend("speech.rate", "80")],
		lambda: do("speech.symbolLevel", "set", "all"), lambda: do("speech.rate", "set", "80"))  # fmt: skip
	assert world.conf.profiles[0]["speech"]["symbolLevel"] == 300
	assert world.synth.rate == world.conf.profiles[0]["speech"]["espeak"]["rate"] == 80


# -- profiles and synthesizers ------------------------------------------------------------------
@pytest.mark.parametrize("notify", [True, False])
def test_a_profile_switch_ends_the_change(during, do, world, notify):
	profile = {"speech": {"symbolLevel": 200, "espeak": {"rate": 80}}}
	seen = []

	def switch():
		world.conf.switch(profile, notify=notify)
		if not notify:
			world.react()  # as speech.manager does it for a profile within speech, such as Say All
		seen.append((do("speech.symbolLevel", "get"), do("speech.rate", "get"), do("speech.pitch", "get")))

	during([lend("speech.symbolLevel", "all"), lend("speech.rate", "80"), lend("speech.pitch", "70")], switch)
	assert seen == [("most", "80", "50")]
	assert do("speech.rate", "get") == "80"  # the value of the profile, though it equals the lent one
	world.synth.save()
	assert profile == {"speech": {"symbolLevel": 200, "espeak": {"rate": 80}}}
	assert world.conf.profiles[0]["speech"]["espeak"] == BASE["speech"]["espeak"]
	world.conf.switch()
	assert do("speech.symbolLevel", "get") == "some" and do("speech.rate", "get") == "40"


def test_a_profile_with_another_synthesizer(during, world):
	"""NVDA saves the values of the old synthesizer when the new profile is active already."""

	class Other(_Synth):
		name = "oneCore"
		supported = ("rate", "pitch", "volume")

	profile = {"speech": {"synth": "oneCore", "oneCore": {"rate": 10, "pitch": 10, "volume": 100}}}

	def switch():
		world.next_synth = Other
		world.conf.switch(profile)

	during([lend("speech.rate", "80")], switch)
	assert profile == {"speech": {"synth": "oneCore", "oneCore": {"rate": 10, "pitch": 10, "volume": 100}}}
	assert world.conf.profiles[0]["speech"]["espeak"] == BASE["speech"]["espeak"]
	assert world.synth.rate == 10


def test_a_change_in_a_profile_stays_out_of_it(during, do, world):
	profile = {}
	world.conf.switch(profile)
	during([lend("speech.symbolLevel", "all"), lend("speech.rate", "80")], world.synth.save)
	assert profile == {} and world.conf.profiles[0]["speech"] == BASE["speech"]
	assert do("speech.symbolLevel", "get") == "some"


def test_another_synthesizer_meanwhile(during, world):
	class Other(_Synth):
		name = "oneCore"
		supported = ("rate", "pitch", "volume")

	world.conf.profiles[0]["speech"]["oneCore"] = {"rate": 10, "pitch": 10, "volume": 100}

	def there():
		world.synth.save()
		world.synth = Other(world.conf)

	def back():
		world.synth.save()
		world.synth = _Synth(world.conf)

	during([lend("speech.rate", "80")], there)
	assert world.synth.rate == 10
	world.synth = _Synth(world.conf)
	assert world.synth.rate == 40
	during([lend("speech.rate", "80")], there, back)
	assert world.synth.rate == 40 and world.conf.profiles[0]["speech"]["espeak"]["rate"] == 40


def test_a_synthesizer_that_rounds_is_not_saved_differently(during, do, world):
	world.synth.step = 5
	before = _snapshot(world)
	seen = []
	during([lend("speech.rate", "72")], lambda: seen.append((do("speech.rate", "get"), _snapshot(world))))
	assert seen == [("70", before)] and _snapshot(world) == before


# -- places that go away ---------------------------------------------------------------------------
def test_a_closed_document_and_another_program(during, world):
	other = types.SimpleNamespace(sleepMode=False, processID=-2, appName="word")

	def leave():
		sys.modules["treeInterceptorHandler"].runningTable.clear()
		world.focus.appModule = other

	during([lend("documentMode", "focus"), lend("sleepMode", "on")], leave)
	assert world.document.passThrough is True  # it is gone: hands off
	assert world.app.sleepMode is False and other.sleepMode is False
	assert world.events == [("loseFocus", False)]  # the focus is elsewhere now


def test_document_mode_returns_with_automatic_switching(during, world):
	world.document.passThrough = True  # focus mode by itself
	during([lend("documentMode", "browse")])
	assert (world.document.passThrough, world.document.disableAutoPassThrough) == (True, False)


# -- two workflows ----------------------------------------------------------------------------------
@pytest.mark.parametrize(("setting", "first", "second", "original"), [
	("speech.symbolLevel", "all", "none", "some"),
	("speech.rate", "80", "20", "40"),
	("speechMode", "beeps", "off", "talk"),
])  # fmt: skip
@pytest.mark.parametrize("ends_first", [0, 1])
def test_two_workflows(temporary, do, world, setting, first, second, original, ends_first):
	from keycubes.actions.builtins._settings import SETTINGS

	before = _snapshot(world)
	chosen, runs, ends = SETTINGS[setting], [object(), object()], [[], []]
	for index, value in enumerate((first, second)):
		at_end = lambda fn, *args, index=index: ends[index].append((fn, args))  # noqa: E731
		temporary.change(chosen, chosen.place(), chosen.parse(value), runs[index], at_end)
	assert do(setting, "get") == second

	def end(index):
		for fn, args in ends[index]:
			fn(*args)

	end(ends_first)
	assert do(setting, "get") == (second if ends_first == 0 else first)
	assert _snapshot(world) == before
	end(1 - ends_first)
	assert do(setting, "get") == original
	assert not temporary._loans and _snapshot(world) == before


def test_two_real_workflows_and_the_user(nvda, engine, do, world):
	from keycubes.model import Workflow

	workflows = [
		Workflow(name=name, actions=[lend("speech.symbolLevel", value), action("wait", length=seconds)])
		for name, value, seconds in (("A", "all", "0.1"), ("B", "none", "0.3"))
	]
	for workflow in workflows:
		engine.run_workflow(workflow)
	nvda.pump_until(lambda: not engine.is_running(workflows[0].id))
	world.conf["speech"]["symbolLevel"] = 200
	nvda.pump_until(lambda: not engine.is_running(workflows[1].id))
	assert do("speech.symbolLevel", "get") == "most"


# -- the settings of the synthesizer -------------------------------------------------------------------
ESPEAK = BASE["speech"]["espeak"]


def _suggest(name, setting="speech.symbolLevel", operation="set"):
	from keycubes.actions import registry

	return registry.get("changeSetting").suggestions(name, {"setting": setting, "operation": operation})


def test_settings_on_offer(engine, world):
	names = dict(_suggest("setting"))
	assert list(names)[1:8] == [
		"speech.rate", "speech.pitch", "speech.volume", "synth.voice", "synth.variant", "synth.rateBoost", "synth.inflection",
	]  # fmt: skip
	assert names["synth.rateBoost"] == "Rate boost (Speech)"
	assert not any("rivate" in name or name == "synth.rate" for name in names)
	world.synth.supported = ("rate", "own")
	names = dict(_suggest("setting"))
	assert names["speech.pitch"] == "Pitch (Speech) (not available)" and names["speech.rate"] == "Rate (Speech)"
	assert not any(name.startswith("synth.") for name in names)


def test_a_stored_setting_that_is_not_available(engine, world):
	from keycubes import outline
	from keycubes.model import Store

	_suggest("setting")  # with the synthesizer that has it
	world.synth.supported = ("rate",)
	assert _suggest("setting", "synth.variant")[0] == ("synth.variant", "Variant (Speech) (not available)")
	assert _suggest("setting", "synth.gone")[0] == ("synth.gone", "gone (not available)")
	assert _suggest("value", "synth.variant") == _suggest("value", "gone") == []
	label = outline.action_label(step("synth.variant", "set", "Max"), Store())
	assert label == "NVDA setting: Variant (Speech): Set to: Max"


def test_suggested_values(engine, world):
	assert _suggest("value") == ["none", "some", "most", "all"]
	assert _suggest("value", "synth.rateBoost") == ["on", "off"]
	assert _suggest("value", "speech.rate") == [str(number) for number in range(0, 101, 10)]
	assert _suggest("value", "speech.volume")[0] == "10"
	assert _suggest("value", "synth.voice") == [
		"English (Great Britain)", "Arabic", "Ann (ann)", "Ann (ann2)", "MAX", "Max",
	]  # fmt: skip


def test_every_suggested_value_can_be_set_and_reads_back(do, world):
	for setting, _label in _suggest("setting"):
		for value in reversed(_suggest("value", setting)):
			assert do(setting, "set", value) == value
			assert do(setting, "get") == value


@pytest.mark.parametrize(
	("value", "voice"),
	[("arabic", "ar"), (" ARABIC ", "ar"), ("AR", "ar"), ("max", "max"), ("MAX", "max"), ("Max", "low"), ("ann2", "ann2")],
)
def test_a_voice_by_name_and_by_id(do, world, value, voice):
	do("synth.voice", "set", value)
	assert world.synth.voice == voice == world.conf["speech"]["espeak"]["voice"]
	assert world.synth.loaded[-1] == voice


@pytest.mark.parametrize(
	("value", "message"),
	[
		("Ann", "several values have this name"),
		("mAx", None),
		("Zoe", "is eSpeak NG. It does not have this voice"),
		("", "needs a value"),
	],
)
@pytest.mark.parametrize("operation", ["set", "toggle"])
def test_never_another_voice(do, world, value, message, operation):
	if message is None:
		message = "several values have this name"
	with pytest.raises(Exception, match=message):  # for a voice, one that offers to choose another
		do("synth.voice", operation, value, putBack=True)
	assert world.synth.switched == ["en"] and _snapshot(world)[0]["speech"]["espeak"] == ESPEAK


def test_voices_are_listed_once_for_a_run(during, world):
	world.synth.listed = 0
	during([lend("synth.voice", "Arabic")])
	assert vars(world.synth)["listed"] <= 3  # one is the action, the others are the check of the stand-in


def test_other_settings_of_the_synthesizer(do, world, nvda, run):
	assert do("synth.variant", "set", "female 1") == "Female 1" and world.synth.variant == "f1"
	with pytest.raises(ValueError, match='this value for "Variant"'):
		do("synth.variant", "set", "male")
	assert do("synth.rateBoost", "toggle", "ignored") == "on" and do("synth.rateBoost", "toggle") == "off"
	assert do("synth.inflection", "set", "20") == "20" and world.conf["speech"]["espeak"]["inflection"] == 20
	run([step("synth.voice", value="ar", announce=True)], onStart=[], onFinish=[])
	assert nvda.spoken == ["Voice Arabic"]


def test_toggle_between_voices(do, world):
	assert do("synth.voice", "toggle", "English (Great Britain)") == "English (Great Britain)"  # nothing to go back to
	assert [do("synth.voice", "toggle", "Arabic") for _i in range(3)] == ["Arabic", "English (Great Britain)", "Arabic"]


def test_a_synthesizer_cannot_become_silent(do, world):
	world.conf.profiles[0]["speech"]["espeak"]["volumeBoost"] = 10
	world.synth.supported += ("volumeBoost",)
	with pytest.raises(ValueError, match="from 2 to 20"):
		do("synth.volumeBoost", "set", "0")


def test_form_of_an_on_off_setting(engine, world):
	from keycubes.actions import registry
	from keycubes.actions.builtins import _synthesizer

	form = registry.get("changeSetting").form_state
	_synthesizer.seen.clear()
	assert form({"operation": "toggle", "setting": "synth.rateBoost"}).disabled == set()
	_suggest("setting")
	assert form({"operation": "toggle", "setting": "synth.rateBoost"}).disabled == {"value"}
	assert form({"operation": "toggle", "setting": "synth.voice"}).disabled == set()


def test_without_the_setting(do, world):
	world.synth.supported = ("rate",)
	with pytest.raises(RuntimeError, match='is eSpeak NG. It does not have the setting "'):
		do("synth.voice", "set", "Arabic")
	world.synth = None
	with pytest.raises(RuntimeError, match="no synthesizer"):
		do("synth.voice", "get")
	assert len(_suggest("setting")) == 25


def test_a_synthesizer_that_raises(do, during, world, temporary):
	world.synth.broken = ("variant",)
	assert "synth.voice" in dict(_suggest("setting"))
	with pytest.raises(RuntimeError, match='reports an error for the setting "Variant"'):
		do("synth.variant", "get")
	seen = []
	during([lend("synth.voice", "Arabic")], lambda: seen.append(world.synth.voice))
	assert seen == ["ar"] and world.synth.voice == "en" and not temporary._loans


def test_a_synthesizer_that_cannot_list_its_settings(do, world, monkeypatch):
	monkeypatch.setattr(_Synth, "supportedSettings", property(lambda self: 1 / 0))
	assert len(_suggest("setting")) == 25
	with pytest.raises(RuntimeError, match="does not have the setting"):
		do("synth.voice", "set", "Arabic")


# -- putting back the voice ------------------------------------------------------------------------------
BRINGS = {"ar": {"rate": 70, "pitch": 20, "variant": "none"}, "en": {"rate": 33, "pitch": 33}}


def _told(world):
	return {name: getattr(world.synth, name) for name in world.synth.supported}


@pytest.mark.parametrize("late", [False, True])
@pytest.mark.parametrize("brings", [{}, BRINGS])
def test_put_back_a_voice_and_what_it_brings(during, world, late, brings):
	world.synth.brings, world.synth.late = brings, late
	before, seen = _snapshot(world), []
	during([lend("synth.voice", "Arabic")], lambda: seen.append((_told(world), world.save())))
	assert seen[0][0]["voice"] == "ar" and seen[0][0]["rate"] == brings.get("ar", {}).get("rate", 40)
	assert seen[0][1] == before
	assert world.save() == before  # also before the synthesizer has caught up
	world.synth.catch_up()
	assert _told(world) == ESPEAK and world.save() == before
	assert world.synth.loaded[-1] == "en" and world.conf["speech"]["espeak"]["rate"] == 40


def test_a_voice_and_numbers_in_one_workflow(during, world):
	world.synth.brings = BRINGS
	before, seen = _snapshot(world), []
	steps = [lend("speech.rate", "90"), lend("synth.voice", "ar"), lend("speech.pitch", "5"), lend("synth.rateBoost", "on")]
	during(steps, lambda: seen.append(_told(world)), lambda: seen.append(world.save()))
	assert seen[0] == {**ESPEAK, "voice": "ar", "variant": "none", "rate": 90, "pitch": 5, "rateBoost": True}
	assert seen[1] == before and _told(world) == ESPEAK and world.save() == before


@pytest.mark.parametrize("brings", [{}, BRINGS])
@pytest.mark.parametrize("ends_first", [0, 1])
@pytest.mark.parametrize("order", [1, -1])
def test_a_voice_and_a_rate_in_two_workflows(temporary, do, world, ends_first, order, brings):
	"""The temporary rate must not be what the voice puts back."""
	from keycubes.actions.builtins._settings import find

	world.synth.brings, before = brings, _snapshot(world)
	runs, ends = [object(), object()], [[], []]
	for index, (id, value) in list(enumerate((("speech.rate", "90"), ("synth.voice", "Arabic"))))[::order]:
		at_end = lambda fn, *args, index=index: ends[index].append((fn, args))  # noqa: E731
		setting = find(id)
		temporary.change(setting, setting.place(), setting.parse(value), runs[index], at_end)
	assert (world.synth.voice, world.synth.rate) == ("ar", 90)
	for fn, args in ends[ends_first]:
		fn(*args)
	assert world.synth.voice == ("ar" if ends_first == 0 else "en")
	assert world.synth.rate == (90 if ends_first else 40)
	assert world.save() == before
	for fn, args in ends[1 - ends_first]:
		fn(*args)
	assert _told(world) == ESPEAK and world.save() == before and not temporary._loans


@pytest.mark.parametrize("value", ["80", "57"])
def test_a_late_number(during, do, world, value):
	"""OneCore tells the old number until it speaks again. It must return all the same."""
	world.synth.late, before, seen = True, _snapshot(world), []

	def look():
		seen.append((do("speech.volume", "get"), world.save()))
		if value == "57":
			world.synth._queue[:] = [("volume", 56)]  # int(57 / 100 * 100)
		world.synth.catch_up()
		seen.append((world.synth.volume, world.save()))

	during([lend("speech.volume", value)], look)
	assert seen == [(value, before), (80 if value == "80" else 56, before)]
	assert world.save() == before  # it still tells the temporary number
	world.synth.catch_up()
	assert world.synth.volume == 90 and world.save() == before


def test_a_late_number_twice_without_speech_between(during, world):
	world.synth.late = True
	before = _snapshot(world)
	during([lend("speech.rate", "80")], world.synth.catch_up)
	during([lend("speech.rate", "80")])
	during([lend("synth.voice", "Arabic")])
	world.synth.catch_up()
	assert _told(world) == ESPEAK and world.save() == before


def test_a_voice_for_good_does_not_store_late_numbers(do, world):
	world.synth.late = True
	do("speech.rate", "set", "80")
	assert do("speech.rate", "get") == "80"
	do("synth.voice", "set", "Arabic")
	assert world.conf["speech"]["espeak"]["rate"] == world.conf.profiles[0]["speech"]["espeak"]["rate"] == 80


def test_a_number_that_the_synthesizer_does_not_tell_yet(during, world):
	"""OneCore after rate boost was turned on, until it speaks again."""
	world.synth._told["rate"] = 9
	during([lend("synth.voice", "Arabic")])
	assert _told(world) == ESPEAK


def test_a_setting_that_only_the_temporary_voice_has(during, world):
	class Styles(_Synth):
		@property
		def supportedSettings(self):
			style = [DECLARED["volumeBoost"]] if self.voice == "ar" else []
			return [DECLARED[name] for name in self.supported] + style

	world.synth = Styles(world.conf)
	world.synth._told["volumeBoost"] = 5
	before, seen = _snapshot(world), []
	during([lend("synth.voice", "Arabic")], lambda: seen.append(world.save()))
	assert seen == [before] and world.save() == before


def test_a_voice_that_cannot_return_is_not_saved(during, world, monkeypatch):
	before = _snapshot(world)

	def there_is_no_way_back(synth, voice):
		if voice == "en":
			raise OSError
		_change_voice(synth, voice)

	monkeypatch.setattr(sys.modules["synthDriverHandler"], "changeVoice", there_is_no_way_back)
	during([lend("synth.voice", "Arabic"), lend("speech.rate", "80")])
	assert world.synth.rate == 40 and world.synth.voice == "ar"
	assert world.save() == before and world.conf["speech"]["espeak"]["voice"] == "en"


def test_a_voice_that_fails_half_way(during, world, temporary, monkeypatch):
	def half(synth, voice):
		_change_voice(synth, voice)
		if voice == "ar":
			raise KeyError("dictionary")

	monkeypatch.setattr(sys.modules["synthDriverHandler"], "changeVoice", half)
	world.synth.brings, before = BRINGS, _snapshot(world)
	assert any('error for the setting "Voice"' in text for text in during([lend("synth.voice", "Arabic")]))
	assert _told(world) == ESPEAK and world.save() == before and not temporary._loans


@pytest.mark.parametrize("exiting", [True, False])
@pytest.mark.parametrize("late", [True, False])
def test_reload_and_exit_put_back_the_voice(nvda, engine, world, exiting, late):
	from keycubes.model import Workflow

	world.synth.brings, world.synth.late, before = BRINGS, late, _snapshot(world)
	steps = [lend("synth.voice", "Arabic"), lend("speech.rate", "80"), action("wait", length="60")]
	workflow = Workflow(name="W", actions=steps)
	engine.run_workflow(workflow)
	nvda.pump_until(lambda: world.synth.voice == "ar" and "speech.rate" not in nvda.spoken)
	world.synth.catch_up()
	sys.modules["core"]._hasShutdownBeenTriggered = exiting
	engine.shut_down(nvda_exiting=exiting)
	assert world.synth.voice == "en" and world.save() == before
	engine.cancel_all()
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	world.synth.catch_up()
	assert _told(world) == ESPEAK and world.save() == before


def test_the_user_chooses_another_voice_meanwhile(during, world):
	world.synth.brings = BRINGS

	def user():
		"""StringSynthSetting._set_value of the synth settings ring"""
		sys.modules["synthDriverHandler"].changeVoice(world.synth, "low")
		world.synth.saveSettings()

	during([lend("synth.voice", "Arabic"), lend("synth.inflection", "10")], user)
	assert _told(world) == {**ESPEAK, "voice": "low"}
	assert world.save()[0]["speech"]["espeak"] == {**ESPEAK, "voice": "low"}


def test_the_user_changes_the_rate_of_the_temporary_voice(during, world):
	def user():
		world.synth.rate = 85
		world.conf["speech"]["espeak"]["rate"] = 85

	during([lend("synth.voice", "Arabic")], user)
	assert _told(world) == {**ESPEAK, "rate": 85} == world.save()[0]["speech"]["espeak"]


def test_a_voice_for_good_during_a_temporary_one(during, do, world):
	during([lend("synth.voice", "Arabic"), lend("speech.rate", "80")], lambda: do("synth.voice", "set", "Max"))
	assert _told(world) == {**ESPEAK, "voice": "low"} == world.save()[0]["speech"]["espeak"]


@pytest.mark.parametrize("late", [True, False])
@pytest.mark.parametrize("espeak", [{}, {"voice": "ar", "rate": 80}, {"voice": "low", "rate": 60}])
def test_a_profile_during_a_temporary_voice(during, world, espeak, late):
	profile = {"speech": {"espeak": dict(espeak)}}
	world.synth.late = late

	def switch():
		world.conf.switch(profile)
		world.synth.catch_up()

	during([lend("synth.voice", "Arabic"), lend("speech.rate", "80")], switch)
	assert _told(world) == {**ESPEAK, **espeak}
	world.save()
	assert profile == {"speech": {"espeak": espeak}} and world.conf.profiles[0]["speech"]["espeak"] == ESPEAK
	world.conf.switch()
	world.synth.catch_up()
	assert _told(world) == ESPEAK


@pytest.mark.parametrize("late", [True, False])
def test_a_profile_with_another_synthesizer_during_a_temporary_voice(during, world, late):
	class Other(_Synth):
		name, supported = "oneCore", ("rate",)

	settings = {"synth": "oneCore", "oneCore": {"rate": 10}}
	profile = {"speech": {**settings, "oneCore": {"rate": 10}}}
	world.synth.late, world.next_synth = late, Other

	def switch():
		world.synth.catch_up()
		world.conf.switch(profile)

	during([lend("synth.voice", "Arabic"), lend("speech.rate", "80")], switch)
	assert profile == {"speech": settings} and world.conf.profiles[0]["speech"]["espeak"] == ESPEAK
	assert world.synth.name == "oneCore" and world.synth.rate == 10


def test_another_synthesizer_during_a_temporary_voice(during, world):
	class Other(_Synth):
		name, supported = "oneCore", ("rate",)

	world.conf.profiles[0]["speech"]["oneCore"] = {"rate": 10}

	def there():
		world.synth.saveSettings()
		world.synth = Other(world.conf)

	during([lend("synth.voice", "Arabic"), lend("speech.rate", "80")], there)
	assert world.synth.rate == 10 and world.conf.profiles[0]["speech"]["espeak"] == ESPEAK
	assert {key: world.conf["speech"]["espeak"][key] for key in ESPEAK} == ESPEAK


# -- at_end ------------------------------------------------------------------------------------------
def test_at_end_order_and_errors(nvda, engine):
	run = engine._Run("id")
	ctx = engine.ActionContext(engine._RunState({}, run), action("announce"), "", 0)
	calls = []
	ctx.at_end(calls.append, 1)
	ctx.at_end(lambda: 1 / 0)
	ctx.at_end(calls.append, 2)
	engine._clean_up(run)
	engine._clean_up(run)
	assert calls == [2, 1] and not engine._at_end
	engine.shut_down(nvda_exiting=True)
	with pytest.raises(engine.WorkflowCancelled):
		ctx.at_end(calls.append, 3)


def test_a_clean_up_that_ends_the_workflow_does_not_skip_the_others(nvda, engine):
	run = engine._Run("id")
	ctx = engine.ActionContext(engine._RunState({}, run), action("announce"), "", 0)
	calls = []
	ctx.at_end(calls.append, 1)
	ctx.at_end(ctx.check_cancelled)
	run.cancelled.set()
	engine._clean_up(run)
	assert calls == [1]
