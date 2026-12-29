"""Capturing a shortcut or gesture: what is accepted, and that the keyboard is released."""

import sys
import types

import pytest

OWN = "keycubes"


def _script(name, doc="", module="globalCommands"):
	def run(gesture):
		pass

	run.__name__ = "script_" + name
	run.__doc__ = doc
	run.__module__ = module
	return run


@pytest.fixture
def plugin():
	"""Stands in for the running GlobalPlugin, which holds the default menu gesture."""
	menu = _script("openLayer", "Open the Keycubes menu", OWN)
	cls = type("GlobalPlugin", (), {"__module__": OWN})
	instance = cls()
	instance._gestureMap = {"kb:k+nvda+shift": menu}
	return instance


@pytest.fixture
def capture(nvda, monkeypatch, plugin):
	handler = types.ModuleType("globalPluginHandler")
	handler.runningPlugins = {plugin}
	scripts = types.ModuleType("scriptHandler")
	scripts.getScriptName = lambda script: script.__name__[len("script_") :]
	monkeypatch.setitem(sys.modules, "globalPluginHandler", handler)
	monkeypatch.setitem(sys.modules, "scriptHandler", scripts)
	from keycubes import key_capture

	return key_capture


def _key(main, vk=0, *modifiers, script=None, isModifier=False):
	from keyboardHandler import KeyboardInputGesture

	gesture = KeyboardInputGesture(main, vk, modifiers, isModifier)
	name = "+".join(sorted([m.lower() for m in modifiers] + [main.lower()]))
	gesture.normalizedIdentifiers = ["kb(desktop):" + name, "kb:" + name]
	gesture.script = script
	return gesture


# -- shortcuts ----------------------------------------------------------------------
@pytest.mark.parametrize(
	("gesture", "value"),
	[(("a", 0x41), "a"), (("a", 0x41, "shift"), "shift+a"), (("f2", 0x71), "f2"), (("ظ", 0xBF), "/")],
)
def test_usable_shortcuts(capture, gesture, value):
	assert capture.read_shortcut(_key(*gesture)).value == value


@pytest.mark.parametrize(
	"key",
	[
		("enter", 0x0D),
		("numpadEnter", 0x0D),
		("space", 0x20),
		("pageUp", 0x21),
		("pageDown", 0x22),
		("end", 0x23),
		("home", 0x24),
		("leftArrow", 0x25),
		("upArrow", 0x26),
		("numpad8", 0x26),
		("rightArrow", 0x27),
		("downArrow", 0x28),
		("f1", 0x70),
		("/", 0xBF, "shift"),
	],
	ids=lambda key: key[0],
)
def test_keys_the_menu_uses_are_refused(capture, nvda, monkeypatch, key):
	result = capture.read_shortcut(_key(*key))
	assert result.value is None
	assert result.refusal

	# The list must match the menu: a workflow with this shortcut could never be run by it.
	import inputCore
	from keycubes import actions, config, layer
	from keycubes.keys import shortcut_from_gesture
	from keycubes.model import Category, Store, Workflow

	ran = []
	monkeypatch.setattr(actions, "run_workflow", lambda workflow: ran.append(workflow.name))
	workflows = [Workflow(name="Selected", enabled=True)]
	workflows.append(Workflow(name="Bound", enabled=True, shortcut=shortcut_from_gesture(_key(*key))))
	config._store = Store(categories=[Category(name="C", workflows=workflows)])
	layer.LeaderMenu().open()
	inputCore.manager._captureFunc(_key(*key))
	nvda.pump()
	assert "Bound" not in ran


def test_escape_and_commands_cancel_a_shortcut(capture):
	assert capture.read_shortcut(_key("escape", 0x1B)) == capture.CANCELLED
	assert capture.read_shortcut(_key("t", 0x54, "NVDA")) == capture.CANCELLED


# -- gestures -----------------------------------------------------------------------
@pytest.mark.parametrize(
	"gesture",
	[("t", 0, "control"), ("t", 0, "alt", "shift"), ("t", 0, "windows"), ("t", 0, "NVDA"), ("f5",), ("mediaPlayPause",)],
)
def test_usable_gestures(capture, gesture):
	result = capture.read_gesture(_key(*gesture))
	assert result.value.startswith("kb:")
	assert result.command == ""


@pytest.mark.parametrize("gesture", [("t",), ("t", 0, "shift"), ("tab",), ("space",), ("f",), ("numpad5",)])
def test_gestures_that_would_block_typing_are_refused(capture, gesture):
	result = capture.read_gesture(_key(*gesture))
	assert result.value is None
	assert result.refusal


def test_the_commands_of_this_addon_are_refused(capture, plugin):
	menu = plugin._gestureMap["kb:k+nvda+shift"]
	assert "Open the Keycubes menu" in capture.read_gesture(_key("k", 0, "NVDA", "shift", script=menu)).refusal
	# Also when the user has unbound the default gesture, so that it runs nothing.
	assert capture.read_gesture(_key("k", 0, "NVDA", "shift")).refusal


def test_an_existing_nvda_command_is_named(capture):
	result = capture.read_gesture(_key("t", 0, "NVDA", script=_script("title", "Reports the title")))
	assert (result.value, result.command) == ("kb:nvda+t", "Reports the title")
	assert capture.read_gesture(_key("u", 0, "alt", script=_script("hidden"))).command == "hidden"


def test_a_gesture_of_another_workflow_is_left_to_the_manager(capture):
	bound = _script("runBoundWorkflow", module=OWN)
	result = capture.read_gesture(_key("t", 0, "alt", script=bound))
	assert (result.value, result.command) == ("kb:alt+t", "")


# -- the capture itself -----------------------------------------------------------------
@pytest.fixture
def started(capture, nvda):
	"""Start a capture over another captor; returns (press, results, previous captor)."""
	import inputCore

	def previous(gesture):
		return "previous"

	def start(interpret, takes_commands, owner=True):
		inputCore.manager._captureFunc = previous
		results = []
		key_capture = capture.KeyCapture(owner, interpret, results.append, takes_commands=takes_commands)
		key_capture.start()
		return key_capture, results

	yield start, previous
	inputCore.manager._captureFunc = None


def _press(gesture):
	import inputCore

	return inputCore.manager._captureFunc(gesture)


def _captor():
	import inputCore

	return inputCore.manager._captureFunc


def test_one_key_is_captured_and_the_previous_captor_restored(capture, started, nvda):
	start, previous = started
	_capture, results = start(capture.read_shortcut, False)
	assert _press(_key("shift", 0x10, isModifier=True)) is None
	assert _press(_key("a", 0x41)) is False
	assert _captor() is previous
	nvda.pump()
	assert [r.value for r in results] == ["a"]


def test_commands_still_work_while_capturing_a_shortcut(capture, started, nvda):
	start, previous = started
	_capture, results = start(capture.read_shortcut, False)
	assert _press(_key("f3", 0x72, "NVDA", "control")) is None
	assert _captor() is previous
	nvda.pump()
	assert results == [capture.CANCELLED]


def test_modifiers_are_held_back_while_capturing_a_gesture(capture, started):
	start, _previous = started
	start(capture.read_gesture, True)
	assert _press(_key("leftWindows", 0x5B, isModifier=True)) is False
	assert _press(_key("t", 0, "windows")) is False


def test_an_error_releases_the_keyboard(capture, started, nvda):
	start, previous = started
	_capture, results = start(lambda gesture: 1 / 0, True)
	_press(_key("a", 0x41))
	assert _captor() is previous
	nvda.pump()
	assert results == [capture.CANCELLED]


def test_cancel_releases_the_keyboard_without_a_result(capture, started, nvda):
	start, previous = started
	key_capture, results = start(capture.read_shortcut, False)
	key_capture.cancel()
	key_capture.cancel()
	nvda.pump()
	assert _captor() is previous
	assert results == []


def test_no_result_reaches_a_destroyed_window(capture, started, nvda):
	start, _previous = started
	_capture, results = start(capture.read_shortcut, False, owner=False)
	_press(_key("a", 0x41))
	nvda.pump()
	assert results == []
