"""The leader menu. The property that matters most: the keyboard is never trapped."""

import pytest


@pytest.fixture
def ran(nvda, monkeypatch):
	from keycubes import actions

	started = []
	monkeypatch.setattr(actions, "run_workflow", lambda wf: started.append(wf.name))
	return started


@pytest.fixture
def layer(nvda, ran):
	from keycubes import config
	from keycubes.layer import LeaderMenu
	from keycubes.model import Category, Store, Workflow

	config._store = Store(
		categories=[
			Category(
				name="General",
				workflows=[
					Workflow(name="One", enabled=True, shortcut="a"),
					Workflow(name="Two", enabled=True, shortcut="shift+a"),
					Workflow(name="Off", enabled=False, shortcut="b"),
				],
			),
			Category(name="Word", apps=["winword.exe"], workflows=[Workflow(name="W", enabled=True)]),
		],
	)
	return LeaderMenu()


def _press(main="", vk=0, *modifiers, isModifier=False):
	import inputCore
	from keyboardHandler import KeyboardInputGesture

	capture = inputCore.manager._captureFunc
	return capture(KeyboardInputGesture(main, vk, modifiers, isModifier)) if capture else None


def _captured():
	import inputCore

	return inputCore.manager._captureFunc is not None


def test_open_announces_and_escape_releases_the_keyboard(layer, nvda):
	layer.toggle()
	nvda.pump()
	assert "General, One" in nvda.spoken[0]
	assert _press("escape", 0x1B) is False
	assert not _captured()


def test_what_it_says_without_workflows(layer, nvda):
	"""Someone who has none yet must not think that the app is the reason."""
	from keycubes import config
	from keycubes.model import Store

	for category in config._store.categories:
		category.apps = ["excel.exe"]
	layer.toggle()
	nvda.pump()
	assert nvda.spoken.pop().startswith("Keycubes: no workflows for this app.") and not _captured()
	config._store = Store()
	layer.toggle()
	nvda.pump()
	assert nvda.spoken.pop().startswith("Keycubes: you have no workflows yet.") and not _captured()


def _running(workflow, *steps):
	"""A run with steps as (name of the action, what it says about itself)."""
	from keycubes.actions import engine

	run = engine._Run(workflow.id, workflow.name)
	run.steps = [engine._Step(name, text) for name, text in steps]
	engine._runs.add(run)
	return run


@pytest.mark.parametrize(
	("steps", "status"),
	[
		([("Record audio", "recording")], "recording"),
		([("Repeat", "round 2 of 3"), ("Wait", "")], "running"),
		([("Wait", "Wait until: The clipboard changes")], "running"),
		([], "running"),  # it is about to start
	],
)
def test_the_menu_says_what_is_running(layer, nvda, steps, status):
	from keycubes import config

	one, two = config._store.categories[0].workflows[:2]
	run = _running(one, *steps)
	layer.toggle()
	_press("downArrow", 0x28)
	_press("downArrow", 0x28)
	_running(one)  # once is enough
	nvda.pump()
	assert nvda.spoken[0].startswith("Keycubes. General, One, %s. Arrows" % status)
	assert nvda.spoken[1:] == ["Two (2 of 2)", "One, %s (1 of 2)" % status]
	run.workflow_ids.append(two.id)  # it runs the other one inline
	run.steps = [type(run.steps[0])(two.name, two.name)] if run.steps else []
	_press("downArrow", 0x28)
	nvda.pump()
	assert nvda.spoken[-1] == "Two, running (2 of 2)"


def test_moving_to_a_category_whose_first_workflow_is_running(layer, nvda):
	from keycubes import config

	nvda.app = "winword"
	_running(config._store.categories[1].workflows[0])
	layer.toggle()
	_press("rightArrow", 0x27)
	nvda.pump()
	assert nvda.spoken[-1] == "Word, W, running (1 of 1)"


def test_categories_follow_the_focused_app(layer, nvda):
	layer.toggle()
	assert [c.name for c in layer._categories] == ["General"]
	layer.close()
	nvda.app = "WINWORD"
	layer.toggle()
	assert [c.name for c in layer._categories] == ["General", "Word"]


@pytest.mark.parametrize(
	("language", "forward", "back"),
	[("left to right", ("rightArrow", 0x27), ("leftArrow", 0x25)), ("right to left", ("leftArrow", 0x25), ("rightArrow", 0x27))],
)
def test_left_and_right_follow_the_layout_of_nvda(layer, nvda, language, forward, back):
	"""As in the NVDA menu, where Windows swaps them for right-to-left languages."""
	import wx
	from keycubes import config
	from keycubes.model import Category, Workflow

	config._store.categories.append(Category(name="Third", workflows=[Workflow(name="T", enabled=True)]))
	nvda.app = "WINWORD"
	nvda.layout = wx.Layout_RightToLeft if language == "right to left" else wx.Layout_LeftToRight
	layer.toggle()
	visited = []
	for key in (forward, forward, back):
		assert _press(*key) is False
		visited.append(layer._currentCategory().name)
	assert visited == ["Word", "Third", "Word"]


@pytest.mark.parametrize(("modifiers", "expected"), [((), "One"), (("shift",), "Two")])
def test_shortcut_is_case_sensitive(layer, nvda, ran, modifiers, expected):
	layer.toggle()
	assert _press("a", 0x41, *modifiers) is False
	nvda.pump()
	assert ran == [expected]
	assert not _captured()


def test_disabled_workflow_does_not_run(layer, nvda, ran):
	layer.toggle()
	_press("b", 0x42)
	nvda.pump()
	assert ran == []


def test_command_gestures_pass_through(layer):
	layer.toggle()
	assert _press("f3", 0x72, "NVDA", "control") is None
	assert _press("tab", 0x09, "alt") is None


def test_leaving_the_window_releases_the_keyboard(layer, nvda, ran):
	layer.toggle()
	nvda.foreground = 200  # the Start menu opened; the user types "a"
	assert _press("a", 0x41) is None
	nvda.pump()
	assert not _captured()
	assert ran == []


@pytest.mark.parametrize("vk", [0x5B, 0x5C])
def test_the_windows_key_closes_the_menu(layer, nvda, ran, vk):
	"""Pressing it twice opens and closes the Start menu, so the window is the same as before."""
	layer.toggle()
	assert _press("leftWindows", vk, isModifier=True) is None
	assert not _captured()
	assert _press("a", 0x41) is None
	nvda.pump()
	assert ran == []


def test_the_menu_does_not_wait_for_a_key_to_notice_another_window(layer, nvda):
	layer.toggle()
	layer.foregroundChanged()  # an event for the same window
	assert _captured()
	nvda.foreground = 200
	layer.foregroundChanged()
	nvda.foreground = 100  # back again, without a key in between
	assert not _captured()


def test_lock_screen_releases_the_keyboard(layer, nvda, ran):
	layer.toggle()
	nvda.locked = True
	assert _press("a", 0x41) is None
	assert not _captured()


@pytest.mark.parametrize("key", [("f1", 0x70, ()), ("/", 0xBF, ("shift",)), ("ظ", 0xBF, ("shift",))])
def test_help_keys(layer, nvda, key):
	name, vk, modifiers = key
	layer.toggle()
	_press(name, vk, *modifiers)
	nvda.pump()
	assert "Keycubes help." in nvda.spoken[-1]


def test_reopens_after_losing_the_capture_slot(layer, nvda):
	import inputCore

	layer.toggle()
	inputCore.manager._captureFunc = None  # what turning input help off does
	layer.toggle()
	assert _captured()


def test_error_in_capture_releases_the_keyboard(layer, monkeypatch):
	layer.toggle()
	monkeypatch.setattr(layer, "_contextChanged", lambda: 1 / 0)
	assert _press("a", 0x41) is None
	assert not _captured()


def test_punctuation_shortcut_survives_a_layout_change(nvda):
	from keyboardHandler import KeyboardInputGesture
	from keycubes import keys

	english = KeyboardInputGesture(";", 0xBA)
	arabic = KeyboardInputGesture("ك", 0xBA)
	assert keys.shortcut_from_gesture(english) == keys.shortcut_from_gesture(arabic) == ";"


def test_app_category_overrides_a_global_shortcut(layer, nvda, ran):
	from keycubes import config

	config._store.categories[1].workflows[0].shortcut = "a"
	config._store.categories.reverse()  # the result must not depend on the order
	nvda.app = "winword"
	layer.toggle()
	_press("a", 0x41)
	nvda.pump()
	assert ran == ["W"]


@pytest.mark.parametrize(
	("mine", "other", "clash"),
	[
		([], [], True),
		([], ["winword"], False),
		(["WinWord.exe"], ["winword", "excel"], True),
		(["winword"], ["excel"], False),
	],
)
def test_which_shortcuts_clash(nvda, mine, other, clash):
	from keycubes.model import Category, Store, Workflow

	workflow = Workflow(name="Mine", enabled=True)
	taken = Workflow(name="Other", enabled=True, shortcut="a")
	store = Store(
		categories=[
			Category(name="1", apps=mine, workflows=[workflow]),
			Category(name="2", apps=other, workflows=[taken]),
		]
	)
	other_clash = Workflow(name="Same category", enabled=True, shortcut="a")
	store.categories[0].workflows.append(other_clash)
	assert other_clash in [wf for _category, wf in store.shortcut_owners(workflow, "a")]
	assert (taken in [wf for _category, wf in store.shortcut_owners(workflow, "a")]) is clash
