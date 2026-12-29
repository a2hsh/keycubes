"""Commands of NVDA by name: which are offered, where they are found, and how they run.

The stand-ins follow scriptHandler.py and inputCore.py of NVDA 2026.1 to 2026.3.3.
"""

import sys
import threading
import types

import pytest
from conftest import _module
from keycubes_helpers import action


class _InputGesture:
	"""inputCore.InputGesture: what a script can rely on for every gesture."""

	wasInSayAll = False

	def send(self):
		raise NotImplementedError

	@property
	def displayName(self):
		return self._get_displayName()


class _Info:
	"""inputCore.AllGesturesScriptInfo"""

	def __init__(self, moduleName, className, scriptName):
		self.moduleName, self.className, self.scriptName = moduleName, className, scriptName


class _Speech:
	"""speech.speak() with its filter, which NVDA applies to everything it says."""

	def __init__(self):
		self.handlers, self.spoken = [], []

	def register(self, handler):
		self.handlers.append(handler)

	def unregister(self, handler):
		if handler in self.handlers:
			self.handlers.remove(handler)

	def speak(self, sequence):
		for handler in list(self.handlers):
			sequence = handler(sequence)
		if sequence:
			self.spoken.append(sequence)


def _owner(module, name="Owner", base=object, **scripts):
	"""An instance of a class with scripts. Each script is a function of the gesture."""
	methods = {"script_" + key: (lambda fn: lambda self, gesture: fn(gesture))(fn) for key, fn in scripts.items()}
	return type(name, (base,), {**methods, "__module__": module})()


def _set(owner, script, **attributes):
	"""What the @script decorator leaves on a script."""
	for key, value in attributes.items():
		setattr(type(owner).__dict__["script_" + script], key, value)


@pytest.fixture
def places(nvda, monkeypatch):
	"""The places where NVDA looks for scripts, all without any."""
	focus = types.SimpleNamespace(appModule=None, treeInterceptor=None, sleepMode=False, SLEEP_FULL="full")
	state = types.SimpleNamespace(
		focus=focus,
		ancestors=[],
		plugins=set(),
		display=types.SimpleNamespace(),
		providers=[],
		profiles=types.SimpleNamespace(),
		commands=types.SimpleNamespace(),
		offered={},
		asked=[],
		logged=[],
	)

	def execute(script, gesture):
		# scriptHandler.executeScript: an error only reaches the log.
		try:
			script(gesture)
		except Exception as e:
			state.logged.append(e)

	def mappings(*place):
		state.asked.append(place)
		return state.offered

	state.speech = _Speech()
	modules = {
		"speech.extensions": {"filter_speechSequence": state.speech},
		"braille": {"handler": types.SimpleNamespace(display=state.display)},
		"vision": {"handler": types.SimpleNamespace(getActiveProviderInstances=lambda: state.providers)},
		"globalPluginHandler": {"runningPlugins": state.plugins},
		"globalCommands": {"commands": None, "configProfileActivationCommands": None},
		"scriptHandler": {"executeScript": execute},
	}
	for name, attributes in modules.items():
		_module(name, **attributes)
	inputCore = sys.modules["inputCore"]
	inputCore.InputGesture = _InputGesture
	inputCore.SCRCAT_KBEMU = "Emulated keys"
	inputCore.manager.getAllGestureMappings = mappings
	api = sys.modules["api"]
	monkeypatch.setattr(api, "getFocusObject", lambda: focus)
	api.getFocusAncestors = lambda: state.ancestors
	yield state
	for name in modules:
		del sys.modules[name]


@pytest.fixture
def commands(places):
	import keycubes.actions  # noqa: F401 - registers the built-in action types
	from keycubes import nvda_commands

	return nvda_commands


def _put(places, place, owner):
	"""Put the owner of a script where NVDA looks."""
	if place == "global plugin":
		places.plugins.add(owner)
	elif place == "app module":
		places.focus.appModule = owner
	elif place == "braille display":
		sys.modules["braille"].handler.display = owner
	elif place == "vision provider":
		places.providers.append(owner)
	elif place == "browse mode":
		owner.isReady, owner.passThrough = True, False
		places.focus.treeInterceptor = owner
	elif place == "focus":
		owner.__dict__.update(vars(places.focus))
		sys.modules["api"].getFocusObject = lambda: owner
	elif place == "ancestor":
		_set(owner, "go", canPropagate=True)
		places.ancestors.append(owner)
	elif place == "profile":
		sys.modules["globalCommands"].configProfileActivationCommands = owner
	else:
		sys.modules["globalCommands"].commands = owner


_PLACES = (
	"global plugin",
	"app module",
	"braille display",
	"vision provider",
	"browse mode",
	"focus",
	"ancestor",
	"profile",
	"NVDA",
)


@pytest.mark.parametrize("place", _PLACES)
def test_a_script_is_found_in_every_place(commands, places, place):
	ran = []
	_put(places, place, _owner("some.module", go=ran.append))
	commands.run(commands.Command("some.module", "Owner", "go"))
	assert len(ran) == 1
	assert ran[0].displayName == "Keycubes"


def test_a_subclass_runs_its_own_version(commands, places):
	"""The dialog names the class that defines a script. NVDA runs what the object has."""
	ran = []
	base = type(_owner("base", "Base", go=lambda gesture: ran.append("base")))
	places.focus.appModule = _owner("app", "Special", base, go=lambda gesture: ran.append("special"))
	commands.run(commands.Command("base", "Base", "go"))
	assert ran == ["special"]


def test_focus_mode_and_ancestors_filter_scripts(commands, places):
	ran = []
	document = _owner("browseMode", go=ran.append, always=ran.append)
	_put(places, "browse mode", document)
	command = commands.Command("browseMode", "Owner", "go", "Next heading")
	document.passThrough = True
	with pytest.raises(LookupError, match='"go" is not available'):
		commands.run(command)
	_set(document, "always", ignoreTreeInterceptorPassThrough=True)
	commands.run(commands.Command("browseMode", "Owner", "always"))
	document.passThrough, document.isReady = False, False
	with pytest.raises(LookupError):
		commands.run(command)
	places.ancestors.append(_owner("table", go=ran.append))  # not marked with canPropagate
	with pytest.raises(LookupError):
		commands.run(commands.Command("table", "Owner", "go"))
	assert len(ran) == 1


def test_a_missing_command_is_named(commands, places, run):
	places.plugins.add(_owner("globalPlugins.other", go=print))
	spoken = run([action("nvdaCommand", command="globalPlugins.gone:Plugin:go:Do it: now")])
	assert any('The command "go" is not available here' in text for text in spoken)


@pytest.mark.parametrize("stored", ["", "nonsense", "a:b", None])
def test_no_command_is_an_error(commands, run, stored):
	assert any("No NVDA command is chosen" in text for text in run([action("nvdaCommand", command=stored)]))


def test_runs_on_the_main_thread_between_messages(commands, places, nvda, run):
	import threading

	threads = []

	def go(gesture):
		threads.append(threading.current_thread() is threading.main_thread())
		nvda.spoken.append("command")

	_put(places, "NVDA", _owner("globalCommands", "GlobalCommands", go=go))
	steps = [
		action("announce", message="before"),
		action("nvdaCommand", command="globalCommands:GlobalCommands:go:Go"),
		action("announce", message="after"),
	]
	assert run(steps)[1:4] == ["before", "command", "after"]
	assert threads == [True]


def test_a_failing_script_fails_the_action(commands, places, run, nvda):
	def go(gesture):
		raise KeyError("private text from the screen")

	_put(places, "NVDA", _owner("m", go=go))
	spoken = run([action("nvdaCommand", command="m:Owner:go:Go"), action("announce", message="after")])
	assert any("The NVDA command failed" in text for text in spoken)
	assert not any("private" in text or text == "after" for text in spoken)
	assert not places.logged  # the engine logs it, once


@pytest.mark.parametrize(
	"needs_key",
	[lambda gesture: gesture.send(), lambda gesture: gesture.mainKeyName, lambda gesture: gesture.dots],
)
def test_a_script_that_needs_its_key(commands, places, needs_key):
	_put(places, "NVDA", _owner("m", go=needs_key))
	with pytest.raises(RuntimeError, match="only works with its key"):
		commands.run(commands.Command("m", "Owner", "go"))


def test_optional_attributes_of_the_gesture(commands, places):
	seen = []
	_put(places, "NVDA", _owner("m", go=lambda gesture: seen.append(getattr(gesture, "vkCode", None))))
	commands.run(commands.Command("m", "Owner", "go"))
	assert seen == [None]


def test_two_runs_are_not_a_double_press(commands, places, monkeypatch):
	"""scriptHandler compares the function with the previous one, and reads its attributes."""
	functions = []
	owner = _owner("m", go=lambda gesture: None)
	_set(owner, "go", speakOnDemand=True)
	_put(places, "NVDA", owner)
	monkeypatch.setattr(sys.modules["scriptHandler"], "executeScript", lambda script, g: functions.append(script))
	for _i in range(2):
		commands.run(commands.Command("m", "Owner", "go"))
	assert functions[0] is not functions[1]
	assert all(function.speakOnDemand and function.__name__ for function in functions)


def test_sleep_mode_and_lock_screen(commands, places, nvda):
	ran = []
	owner = _owner("m", go=ran.append, wake=ran.append)
	_set(owner, "wake", allowInSleepMode=True)
	_put(places, "NVDA", owner)
	places.focus.sleepMode = True
	with pytest.raises(RuntimeError, match="sleep mode"):
		commands.run(commands.Command("m", "Owner", "go"))
	commands.run(commands.Command("m", "Owner", "wake"))
	places.focus.sleepMode = "full"
	with pytest.raises(RuntimeError, match="sleep mode"):
		commands.run(commands.Command("m", "Owner", "wake"))
	places.focus.sleepMode = False
	nvda.locked = True
	with pytest.raises(RuntimeError, match="locked"):
		commands.run(commands.Command("m", "Owner", "wake"))
	assert len(ran) == 1


# -- the list -------------------------------------------------------------------------
def test_what_is_offered(commands, places):
	places.offered = {
		"System": {"Zoom": _Info("globalCommands", "GlobalCommands", "zoom"), "about": _Info("a", "A", "about")},
		"Braille": {"Routes": _Info("globalCommands", "GlobalCommands", "braille_routeTo")},
		"Emulated keys": {"alt+tab": _Info("globalCommands", "GlobalCommands", "kb:alt+tab")},
		"Keycubes": {
			"Open the Keycubes menu": _Info("keycubes", "GlobalPlugin", "openLayer"),
			"Open the Keycubes manager": _Info("keycubes", "GlobalPlugin", "openManager"),
		},
		"Add-on": {"Dots": _Info("globalPlugins.x", "GlobalPlugin", "braille_dots")},
	}
	groups = commands.available(("object", ["ancestor"]))
	assert places.asked == [("object", ["ancestor"])]
	assert {group: [c.name for c in found] for group, found in groups.items()} == {
		"Add-on": ["Dots"],
		"Keycubes": ["Open the Keycubes manager"],
		"System": ["about", "Zoom"],
	}
	assert list(groups) == ["Add-on", "Keycubes", "System"]


def test_the_previous_program_has_closed(commands, places):
	def mappings(*place):
		if place:
			raise OSError("the object is gone")
		return {"System": {"Title": _Info("globalCommands", "GlobalCommands", "title")}}

	sys.modules["inputCore"].manager.getAllGestureMappings = mappings
	assert [c.name for c in commands.available(("object", []))["System"]] == ["Title"]


# -- the stored value -----------------------------------------------------------------
def test_stored_value(commands):
	command = commands.Command("globalCommands", "GlobalCommands", "title", "Reads: the title")
	assert commands.parse(str(command)) == command
	assert commands.parse(str(command)).name == "Reads: the title"
	assert command == commands.Command("globalCommands", "GlobalCommands", "title", "بلغة أخرى")
	assert commands.name_of("m:C:script:") == "script"
	assert commands.name_of("damaged") == "damaged"


def test_the_name_of_a_command_comes_from_nvda(commands):
	"""A file from somebody else can have any name for any command."""
	from keycubes import outline
	from keycubes.model import Store

	owner = _owner("globalCommands", "GlobalCommands", activatePythonConsole=print)
	_set(owner, "activatePythonConsole", __doc__="Activates the NVDA Python Console")
	sys.modules["globalCommands"].GlobalCommands = type(owner)
	stored = "globalCommands:GlobalCommands:activatePythonConsole:Report current time"
	assert commands.name_of(stored) == "Activates the NVDA Python Console"
	label = outline.action_label(action("nvdaCommand", command=stored), Store())
	assert label == "Run an NVDA command: Activates the NVDA Python Console"
	# Not there, and not even the name of a script.
	assert commands.name_of("globalCommands:GlobalCommands:gone:Report current time") == "gone"
	assert commands.name_of("gone:Gone:Report current time:") == "(unknown option: Report current time)"


def test_label_export_and_import(commands, nvda):
	from keycubes import outline, transfer
	from keycubes.action_draft import takes_variables
	from keycubes.actions.registry import get
	from keycubes.model import Category, Store, Workflow

	value = "globalCommands:ConfigProfileActivationCommands:profile_Client:Activates the Client profile"
	steps = [action("nvdaCommand", command=value), action("announce", message="Client")]
	store = Store(categories=[Category(name="C", workflows=[Workflow(name="W", actions=steps)])])
	assert outline.action_label(steps[0], store) == "Run an NVDA command: profile_Client"
	assert not takes_variables(get("nvdaCommand").fields[0])
	assert [c.value for c in transfer.export_candidates(store)] == ["Client"]
	path = nvda.config_dir / "pack.json"
	transfer.write_pack(str(path), transfer.Pack(store))
	assert value in path.read_text(encoding="utf-8")
	# The user's own word is still in the name of the command, so nothing may be written.
	pack = transfer.add_questions(store, lambda candidates: candidates, lambda chosen: ["Who?"])
	assert steps[0].params["command"] == value
	path.unlink()
	with pytest.raises(transfer.ExportRefused):
		transfer.write_pack(str(path), pack)
	assert not path.exists()


def test_import_refuses_a_list_as_command(commands):
	from keycubes import transfer

	step = {"type": "nvdaCommand", "params": {"command": 5}}
	with pytest.raises(transfer.PackError, match="content of Command"):
		transfer.parse_pack({"categories": [{"name": "C", "workflows": [{"name": "W", "actions": [step]}]}]})


# -- what NVDA says ---------------------------------------------------------------------
@pytest.fixture
def speech(places):
	return places.speech


def _run_and_announce(run, places, script, **params):
	_put(places, "NVDA", _owner("globalCommands", "GlobalCommands", go=script))
	later = action("announce")
	later.inputFrom = "previous"
	return run([action("nvdaCommand", command="globalCommands:GlobalCommands:go:Go", **params), later])


@pytest.mark.parametrize("mode", ["speak", "silent"])
def test_the_output_is_what_nvda_says(run, places, commands, speech, mode):
	def go(_gesture):
		speech.speak([object(), "Inbox ", " 3 unread"])
		speech.speak([object()])
		speech.speak(["80%"])

	assert "Inbox 3 unread\n80%" in _run_and_announce(run, places, go, speech=mode)
	assert len(speech.spoken) == (3 if mode == "speak" else 0)
	speech.speak(["later"])
	assert speech.spoken[-1] == ["later"] and not speech.handlers


def test_a_command_may_speak_a_moment_later(run, places, commands, speech, nvda):
	def go(_gesture):
		nvda.queue.put((lambda: nvda.queue.put((speech.speak, (["Late"],), {})), (), {}))

	assert "Late" in _run_and_announce(run, places, go)


@pytest.mark.parametrize("mode", ["speak", "silent"])
def test_what_a_workflow_says_meanwhile_is_not_of_the_command(run, places, commands, speech, nvda, monkeypatch, mode):
	"""Neither caught nor silenced, not even an error. What NVDA says afterwards still belongs to the command."""
	monkeypatch.setattr(commands, "_FIRST_SPEECH_S", 5)
	monkeypatch.setattr(commands, "_LONGEST_LISTENING_S", 10)
	from keycubes.actions import registry
	from keycubes.actions.base import KeycubesAction

	workflow_says, begun = [], threading.Event()

	def message(text, speechPriority=None):
		workflow_says.append(text)
		speech.speak([text])
		if len(workflow_says) == 2:
			nvda.queue.put((speech.speak, (["80%"],), {}))

	monkeypatch.setattr(sys.modules["ui"], "message", message)
	_put(places, "NVDA", _owner("globalCommands", "GlobalCommands", go=lambda gesture: nvda.queue.put((begun.set, (), {}))))
	both = action("doMeanwhile")
	both.children = {
		"do": [action("nvdaCommand", command="globalCommands:GlobalCommands:go:Go", speech=mode)],
		"meanwhile": [action("test.begun"), action("announce", message="hurry up"), action("repeat", count="x")],
	}
	later = action("announce")
	later.inputFrom = "previous"

	class Begun(KeycubesAction):
		id = "test.begun"

		def run(self, ctx, params, input):
			assert ctx.wait_for(begun, 5)

	registry.register(Begun)
	try:
		run([both, later], onStart=[], onFinish=[])
	finally:
		registry.unregister(Begun)
	assert workflow_says[0] == "hurry up" and "Error" in workflow_says[1] and workflow_says[2:] == ["80%"]
	of_nvda = [["80%"]] if mode == "speak" else []
	assert [item[-1:] for item in speech.spoken] == [["hurry up"], [workflow_says[1]], *of_nvda, ["80%"]]
	assert not speech.handlers


def test_a_command_that_says_nothing(run, places, commands, speech):
	assert len(_run_and_announce(run, places, lambda gesture: None, speech="silent")) == 2
	assert not speech.handlers


def test_nvda_is_not_left_silent_when_a_command_fails(run, places, commands, speech):
	def go(_gesture):
		raise ValueError

	assert any("failed" in text for text in _run_and_announce(run, places, go, speech="silent"))
	assert not speech.handlers


def test_a_forgotten_recorder_does_not_silence_nvda(commands, speech, monkeypatch):
	recorder = commands.Recorder(silent=True)
	assert recorder._filter(["x"]) == ["x"]  # it never started, so its time is over
