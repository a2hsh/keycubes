"""Press a control, Get text from the screen, and Wait until.

The stand-ins model what NVDA's source promises: objects with ``firstChild`` and ``next``, a
``doAction`` that raises NotImplementedError if there is no action, and documents with
``_iterNodesByType``.
"""

import collections
import sys
import threading
import time
import types

import pytest

from keycubes_helpers import RecogImageInfo, action, at_most

WINDOW = 100
MENU = 200


class COMError(Exception):
	pass


class CallCancelled(Exception):
	pass


State = collections.namedtuple("State", "name")


def _names(names):
	return {State(name) for name in names.split()}


class Node:
	"""An NVDA object."""

	def __init__(self, role, name=None, *children, states="", value=None, has_action=True, **more):
		self.role = types.SimpleNamespace(name=role)
		self.name, self.value = name, value
		self.states = _names(states)
		self.windowHandle = WINDOW
		self.treeInterceptor = None
		self.has_action = has_action
		self.pressed = 0
		self.children = children
		self.next = None
		for one, other in zip(children, children[1:]):
			one.next = other
		self.__dict__.update(more)

	@property
	def firstChild(self):
		return self.children[0] if self.children else None

	@property
	def isProtected(self):
		return any(state.name == "PROTECTED" for state in self.states)

	@property
	def hasIrrelevantLocation(self):
		return not getattr(self, "location", None)

	def getActionName(self):
		if not self.has_action:
			raise NotImplementedError
		return "press"

	def doAction(self):
		if not self.has_action:
			raise NotImplementedError
		self.pressed += 1

	def makeTextInfo(self, position):
		if not hasattr(self, "text"):
			raise NotImplementedError
		return TextInfo(self.text)


class TextInfo:
	def __init__(self, text, start=0, obj=None):
		self.text, self.start, self.NVDAObjectAtStart = text, start, obj

	def compareEndPoints(self, other, which):
		mine, theirs = self.start, other.start
		if which == "endToEnd":
			mine, theirs = mine + len(self.text), theirs + len(other.text)
		return mine - theirs

	def getTextInChunks(self, unit):
		yield from self.text.splitlines(keepends=True)

	def expand(self, unit):
		if unit == "line":
			self.text = self.text.splitlines()[0]


class CompoundTextInfo(TextInfo):
	pass


class Item:
	"""A quick navigation item."""

	def __init__(self, document, start, text, obj):
		self.document, self.obj = document, obj
		self.textInfo = TextInfo(text, start, obj)

	def __lt__(self, other):
		return self.textInfo.compareEndPoints(other.textInfo, "startToStart") < 0

	def moveTo(self):
		self.document.cursor = self.textInfo.start


@pytest.fixture
def screen(nvda, monkeypatch):
	"""The simulated screen: ``screen.show(...)`` puts objects in the window."""
	state = types.SimpleNamespace(root=None, menu=None, keys=[], uia=None, document=None)
	state.focus = Node("PANE")
	state.navigator = None

	class NVDAObject:
		@staticmethod
		def objectInForeground():
			return state.root

	def module(name, **attributes):
		new = types.ModuleType(name)
		new.__dict__.update(attributes)
		monkeypatch.setitem(sys.modules, name, new)
		return new

	module("comtypes", COMError=COMError)
	module("exceptions", CallCancelled=CallCancelled)
	module("compoundDocuments", CompoundTextInfo=CompoundTextInfo)
	module("NVDAObjects", NVDAObject=NVDAObject)
	state.UIA = type("UIA", (Node,), {})
	module("NVDAObjects.UIA", UIA=state.UIA)
	module("UIAHandler", handler=None)

	import api
	import textInfos
	import treeInterceptorHandler
	import winUser

	class VirtualBuffer(treeInterceptorHandler.DocumentTreeInterceptor):
		pass

	module("virtualBuffers", VirtualBuffer=VirtualBuffer)

	class Mixin:
		"""A document; ``kinds`` has the quick navigation items of each type it supports."""

		def __init__(self, text="", kinds=None, passThrough=False, isReady=True, current=None):
			self.text, self.kinds = text, kinds or {}
			self.passThrough, self.isReady = passThrough, isReady
			self.current = current
			self.cursor = None
			self.asked = []

		def _iterNodesByType(self, kind):
			self.asked.append(kind)
			if kind not in self.kinds:
				raise NotImplementedError
			return iter(self.kinds[kind])

		def makeTextInfo(self, position):
			return TextInfo(self.text, obj=self.current)

	state.Page = type("Page", (Mixin, VirtualBuffer), {})
	state.WordDocument = type("WordDocument", (Mixin, treeInterceptorHandler.DocumentTreeInterceptor), {})

	def show(*objects):
		state.root = Node("DIALOG", "Settings", *objects)

	def open_page(document):
		state.focus.treeInterceptor = state.document = document

	state.show, state.open_page = show, open_page
	show()
	for name in ("POSITION_CARET", "POSITION_FIRST", "POSITION_ALL"):
		monkeypatch.setattr(textInfos, name, name, raising=False)
	for name in ("LINE", "PARAGRAPH"):
		monkeypatch.setattr(textInfos, "UNIT_" + name, name.lower(), raising=False)

	def focus():
		state.focus.appModule = types.SimpleNamespace(appName=nvda.app)
		return state.focus

	monkeypatch.setattr(api, "getFocusObject", focus)
	monkeypatch.setattr(api, "getNavigatorObject", lambda: state.navigator, raising=False)
	monkeypatch.setattr(api, "getFocusAncestors", lambda: [state.menu] if state.menu else [], raising=False)
	monkeypatch.setattr(winUser, "getWindowThreadProcessID", lambda window: (1, 1), raising=False)

	from keycubes.actions.builtins import _controls, _keystrokes, _screen

	def gesture(name):
		return types.SimpleNamespace(send=lambda: state.keys.append(name))

	monkeypatch.setattr(_keystrokes, "gesture_from_name", gesture)
	for name in ("_FOCUS_TIMEOUT_S", "_SHORTEST_PAUSE_S", "_STALLED_PAUSE_S"):
		monkeypatch.setattr(_screen, name, 0.02)
	monkeypatch.setattr(_controls, "_FOCUS_TIMEOUT_S", 0.05)
	return state


@pytest.fixture
def do(screen, nvda, engine):
	"""Run one action on the test's thread; returns its output, raising its errors."""
	from keycubes.actions import registry

	def _do(type_, **params):
		ctx = engine.ActionContext(engine._RunState(), action(type_, **params), "", 0)
		_do.ctx = ctx
		result = registry.get(type_).run(ctx, params, "")
		nvda.pump()
		return result

	return _do


def press(do, name, **params):
	return do("pressControl", **{"name": name, "wait": 0, **params})


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
	("wanted", "how", "name", "expected"),
	[
		("save", "contains", "Save  as\n…", True),
		("save as", "exact", " SAVE   AS ", True),
		("save", "exact", "Save as", False),
		("save", "starts", "Save as", True),
		("as", "starts", "Save as", False),
		("حفظ الملف", "exact", "حَفْظ  المِلَفّ", True),
		("اضافه", "contains", "إضافة ملف", True),
		("حفظ", "exact", "\u200fحفظ\u200e", True),
		("cafe", "exact", "Café", True),
	],
)
def test_names_are_compared_loosely(nvda, wanted, how, name, expected):
	from keycubes.actions.builtins._controls import matcher

	assert matcher(wanted, how)(name) is expected


@pytest.mark.parametrize("name", ["", "  ", "\u200f"])
def test_a_name_is_needed(do, name):
	with pytest.raises(ValueError, match='"Name of the control" is empty'):
		press(do, name)


# ---------------------------------------------------------------------------
# Finding and pressing in a window
# ---------------------------------------------------------------------------
def test_press_a_button_in_a_window(screen, do):
	save = Node("BUTTON", "Save  changes")
	screen.show(Node("STATICTEXT", "Save it?"), Node("PANE", None, Node("LINK", "Help"), save))
	assert press(do, "save") == "Save changes"
	assert save.pressed == 1


def test_only_the_main_thread_touches_objects(screen, run):
	threads = set()

	class Watched(Node):
		def __getattribute__(self, name):
			threads.add(threading.current_thread())
			return super().__getattribute__(name)

	button = Watched("BUTTON", "Save")
	screen.show(Watched("PANE", None, button))
	run([action("pressControl", name="save"), action("screenText", source="window")])
	assert threads == {threading.main_thread()}
	assert button.pressed == 1


def test_the_numbers_go_in_reading_order(screen, do):
	buttons = [Node("BUTTON", "Edit %d" % n) for n in range(4)]
	screen.show(Node("GROUPING", None, buttons[0], buttons[1]), buttons[2], buttons[3])
	assert [press(do, "Edit", number=n, then="find") for n in (1, 2, 3, 0)] == [
		"Edit 0",
		"Edit 1",
		"Edit 2",
		"Edit 0",
	]
	assert not any(button.pressed for button in buttons)
	with pytest.raises(RuntimeError, match="was not found"):
		press(do, "Edit", number=5)


def test_the_type_is_respected(screen, do):
	screen.show(
		Node("HEADING", "Name"),
		Node("STATICTEXT", "Name"),
		Node("BUTTON", "Name"),
		Node("EDITABLETEXT", "Name"),
	)
	assert press(do, "Name", type="any", then="find") == "Name"
	for kind, found in {"heading": True, "button": True, "edit": True, "link": False}.items():
		if found:
			assert press(do, "Name", type=kind, then="find") == "Name"
		else:
			with pytest.raises(RuntimeError, match="was not found"):
				press(do, "Name", type=kind)


def test_unavailable_controls_have_their_own_error(screen, do):
	grey = Node("BUTTON", "Next", states="UNAVAILABLE")
	screen.show(grey)
	with pytest.raises(RuntimeError, match="Next is unavailable"):
		press(do, "Next")
	assert not grey.pressed
	other = Node("BUTTON", "Next page")
	screen.show(grey, other)
	press(do, "Next")
	assert other.pressed


def test_controls_that_nobody_sees_are_skipped(screen, do):
	screen.show(
		Node("TITLEBAR", None, Node("BUTTON", "Close window")),
		Node("PANE", None, Node("BUTTON", "Close hidden page"), states="INVISIBLE"),
		Node("BUTTON", "Close invisible", states="INVISIBLE"),
		Node("BUTTON", "Close drawer", states="OFFSCREEN"),
		Node("BUTTON", "Close in web page", states="OFFSCREEN", IA2Attributes={"tag": "button"}),
	)
	assert press(do, "Close") == "Close in web page"


def test_an_object_that_disappears_does_not_end_the_search(screen, do):
	class Dying(Node):
		@property
		def name(self):
			raise COMError

		@name.setter
		def name(self, value):
			pass

	screen.show(Dying("BUTTON"), Node("BUTTON", "Save"))
	assert press(do, "Save") == "Save"


def test_an_open_menu_comes_first(screen, do):
	screen.show(Node("BUTTON", "Copy"))
	item = Node("MENUITEM", "Copy path", windowHandle=MENU)
	screen.menu = Node("POPUPMENU", None, item, windowHandle=MENU)
	screen.focus = item
	assert press(do, "Copy") == "Copy path"


def _with_focus(screen, node, arrives=True):
	node.states |= _names("FOCUSABLE")

	def set_focus():
		if arrives:
			screen.focus = node

	node.setFocus = set_focus
	return node


@pytest.mark.parametrize(("role", "key"), [("BUTTON", "space"), ("LINK", "enter"), ("LISTITEM", "enter")])
def test_a_key_replaces_a_missing_default_action(screen, do, role, key):
	screen.show(_with_focus(screen, Node(role, "Go", has_action=False)))
	press(do, "Go")
	assert screen.keys == [key]


def test_no_key_goes_to_another_control(screen, do):
	screen.show(_with_focus(screen, Node("BUTTON", "Go", has_action=False), arrives=False))
	with pytest.raises(RuntimeError, match="focus cannot be moved"):
		press(do, "Go")
	screen.show(Node("BUTTON", "Go", has_action=False))
	with pytest.raises(RuntimeError, match="cannot be pressed"):
		press(do, "Go")
	assert not screen.keys


def test_a_failed_press_is_not_repeated(screen, do, nvda):
	class Failing(Node):
		def doAction(self):
			self.pressed += 1
			if self.opens_dialog:
				nvda.foreground = 101
			raise NotImplementedError  # what NVDA makes of a call that was cut off

	button = _with_focus(screen, Failing("BUTTON", "Go", opens_dialog=False))
	screen.show(button)
	with pytest.raises(RuntimeError, match="cannot be pressed"):
		press(do, "Go", wait=1)
	assert button.pressed == 1 and not screen.keys
	# The program only answers when the dialog it has opened is closed.
	button.opens_dialog = True
	assert press(do, "Go") == "Go"
	assert not screen.keys


def test_an_edit_field_only_gets_the_focus(screen, do):
	field = _with_focus(screen, Node("EDITABLETEXT", "Name"))
	screen.show(field)
	press(do, "Name")
	assert screen.focus is field and not field.pressed and not screen.keys


def test_messages_do_not_repeat_what_a_placeholder_stood_for(screen, engine, do):
	from keycubes.actions import registry

	state = engine._RunState()
	state.variables["topic"] = "private"
	ctx = engine.ActionContext(state, action("pressControl"), "", 0)
	with pytest.raises(RuntimeError) as error:
		registry.get("pressControl").run(ctx, {"name": "{topic}", "wait": 0}, "")
	assert str(error.value) == "{topic} was not found."


def test_it_waits_for_a_control(screen, do, nvda):
	button = Node("BUTTON", "Next")
	timer = threading.Timer(0.15, lambda: screen.show(button))
	timer.start()
	assert press(do, "Next", wait=5) == "Next"
	assert button.pressed == 1


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------
def _page(screen, **options):
	document = screen.Page(**options)
	link, menu, box = Node("LINK", "Save"), Node("MENUBUTTON", "Save menu"), Node("CHECKBOX", "Save password")
	document.kinds = {
		"link": [Item(document, 30, "Save", link)],
		"button": [Item(document, 10, "Save menu", menu)],
		"menuItem": [Item(document, 10, "Save menu", menu)],
		"checkBox": [Item(document, 20, "checked", box)],
	}
	screen.open_page(document)
	return document, link


@pytest.mark.parametrize("focus_mode", [False, True])
def test_a_web_page_is_searched_with_quick_navigation(screen, do, focus_mode):
	screen.show(Node("BUTTON", "Save in the toolbar of the browser"))
	document, link = _page(screen, passThrough=focus_mode)
	names = [press(do, "Save", number=n, then="find") for n in (1, 2, 3)]
	assert names == ["Save menu", "Save password", "Save"]
	press(do, "Save", number=3)
	assert link.pressed == 1
	with pytest.raises(RuntimeError, match="was not found"):
		press(do, "toolbar")


def test_browse_mode_against_focus_mode_in_other_documents(screen, do):
	screen.show(Node("BUTTON", "Send"))
	document = screen.WordDocument(passThrough=True)
	document.kinds = {"link": [Item(document, 1, "Send feedback", Node("LINK", "Send feedback"))]}
	screen.open_page(document)
	assert press(do, "Send") == "Send"
	document.passThrough = False
	assert press(do, "Send") == "Send feedback"


def test_a_type_that_quick_navigation_does_not_know(screen, do):
	document = screen.Page()
	document.rootNVDAObject = Node("DOCUMENT", "Page", Node("LISTITEM", "Riyadh"))
	screen.open_page(document)
	assert press(do, "Riyadh", type="listItem") == "Riyadh"


def test_moving_the_focus_in_a_document_moves_the_cursor(screen, do):
	document, link = _page(screen)
	_with_focus(screen, link)
	link.treeInterceptor = document
	press(do, "Save", match="exact", then="focus")
	assert document.cursor == 30 and screen.focus is link


def test_a_heading_presses_what_is_in_it(screen, do):
	document, link = _page(screen)
	item = Item(document, 5, "News", Node("HEADING", "News", has_action=False))
	item.textInfo.NVDAObjectAtStart = link
	document.kinds["heading"] = [item]
	assert press(do, "News", type="heading") == "News"
	assert link.pressed == 1


def test_a_page_that_is_loading_is_not_empty(screen, do):
	_page(screen, isReady=False)
	with pytest.raises(RuntimeError, match="still loading"):
		press(do, "Save")


# ---------------------------------------------------------------------------
# Time slices
# ---------------------------------------------------------------------------
def test_nvda_works_between_the_slices(screen, nvda, run, engine):
	"""A long window is searched in short pieces, and stopping ends the search at once."""

	class Slow(Node):
		@property
		def next(self):
			time.sleep(0.005)
			return Slow("STATICTEXT", "text")

		@next.setter
		def next(self, value):
			pass

	from keycubes.model import Workflow

	screen.show(Slow("STATICTEXT", "text"))
	workflow = Workflow(name="Test", enabled=True, actions=[action("pressControl", name="x", wait=60)])
	engine.run_workflow(workflow)
	longest, end = 0.0, time.monotonic() + 0.6
	while time.monotonic() < end:
		started = time.monotonic()
		nvda.pump()
		longest = max(longest, time.monotonic() - started)
		time.sleep(0.001)
	assert longest < at_most(0.2)  # a slice is 0.03, with room for a busy computer
	assert engine.is_running(workflow.id)
	engine.cancel_all()
	nvda.pump_until(lambda: not engine.is_running(workflow.id), timeout=1.0)
	assert not any("Error" in text for text in nvda.spoken)


def _slices(engine, steps, longest=5, window=0):
	from keycubes.actions.builtins._screen import in_slices

	ctx = engine.ActionContext(engine._RunState(), action("x"), "", 0)
	return in_slices(ctx, steps, longest, window)


def test_slices_pass_on_values_and_release_the_objects(screen, engine, nvda):
	closed = []

	def steps():
		try:
			for n in range(100):
				time.sleep(0.001)
				yield None
				yield n
		finally:
			closed.append(True)

	assert list(_slices(engine, steps())) == list(range(100))
	numbers = _slices(engine, steps())
	assert next(numbers) == 0
	numbers.close()
	assert len(closed) == 1  # only the main thread may release them
	nvda.pump()
	assert len(closed) == 2


def test_slices_give_up(screen, engine, nvda, monkeypatch):
	from keycubes.actions.builtins import _screen

	def endless():
		while True:
			time.sleep(0.002)
			yield None

	with pytest.raises(_screen.Interrupted, match="too long"):
		list(_slices(engine, endless(), longest=0.1))
	with pytest.raises(_screen.WindowChanged):
		list(_slices(engine, endless(), window=WINDOW + 1))
	monkeypatch.setattr(_screen, "_STALLED_S", 0.0)
	with pytest.raises(_screen.NotResponding):
		list(_slices(engine, endless()))
	monkeypatch.setattr(_screen, "_user32", types.SimpleNamespace(IsHungAppWindow=lambda window: True))
	with pytest.raises(_screen.NotResponding):
		list(_slices(engine, endless(), window=WINDOW))


@pytest.mark.parametrize(
	("error", "message"), [(COMError, "could not be read"), (CallCancelled, "not responding")]
)
def test_errors_of_other_programs_have_a_message(screen, engine, error, message):
	from keycubes.actions.builtins._screen import Interrupted

	def steps():
		yield None
		raise error

	with pytest.raises(Interrupted, match=message):
		list(_slices(engine, steps()))


def test_a_cancelled_call_ends_the_search(screen, do):
	"""Each further question to a program that hangs would block NVDA again."""
	asked = []

	class Hanging(Node):
		@property
		def name(self):
			asked.append(True)
			raise CallCancelled

		@name.setter
		def name(self, value):
			pass

	screen.show(Hanging("BUTTON"), Hanging("BUTTON"))
	with pytest.raises(RuntimeError, match="not responding"):
		press(do, "Save")
	assert len(asked) == 1


# ---------------------------------------------------------------------------
# UI Automation
# ---------------------------------------------------------------------------
class Element:
	def __init__(self, control_type, name, parent=0, enabled=True, offscreen=False, value="", **more):
		self.CachedControlType, self.CachedName = control_type, name
		self.CachedIsEnabled, self.CachedIsOffscreen = enabled, offscreen
		self.CachedIsPassword = more.pop("password", False)
		self.properties = {30045: value, 30009: True, 30008: False, **more.pop("properties", {})}
		self.patterns = more.pop("patterns", {})
		self.parent = types.SimpleNamespace(CurrentControlType=parent)
		self.threads = set()

	def GetCachedPropertyValue(self, number):
		return self.properties.get(number, False)

	GetCurrentPropertyValue = GetCachedPropertyValue

	def GetCurrentPattern(self, number):
		pattern = self.patterns.get(number)
		return pattern and types.SimpleNamespace(QueryInterface=lambda interface: pattern)

	def SetFocus(self):
		self.properties[30008] = True


class Client:
	"""IUIAutomation. A condition is the set of control types it accepts, or None for all."""

	ControlViewCondition = None
	ControlViewWalker = types.SimpleNamespace(GetParentElement=lambda element: element.parent)

	def __init__(self, *elements, error=None):
		self.elements, self.error = elements, error
		self.threads = set()

	def CreatePropertyCondition(self, number, value):
		return {value}

	def CreateOrCondition(self, one, other):
		return one | other

	def CreateCacheRequest(self):
		return types.SimpleNamespace(AddProperty=lambda number: None)

	def GetFocusedElement(self):
		return None

	def CompareElements(self, one, other):
		return True

	def ElementFromHandle(self, window):
		def find_all(scope, condition, request):
			self.threads.add(threading.current_thread())
			if self.error:
				raise self.error
			found = [e for e in self.elements if condition is None or e.CachedControlType in condition]
			return types.SimpleNamespace(Length=len(found), GetElement=found.__getitem__)

		return types.SimpleNamespace(CurrentName="Settings", FindAllBuildCache=find_all)


@pytest.fixture
def uia(screen):
	def _show(*elements, error=None):
		screen.focus = screen.UIA("PANE")
		client = Client(*elements, error=error)
		handler = sys.modules["UIAHandler"]
		handler.handler = types.SimpleNamespace(clientObject=client)
		for name in ("Invoke", "Toggle", "SelectionItem", "ExpandCollapse", "Text"):
			setattr(handler, "IUIAutomation%sPattern" % name, name)
		return client

	return _show


def test_uia_searches_away_from_the_main_thread(uia, do):
	invoked = []
	invoke = {10000: types.SimpleNamespace(Invoke=lambda: invoked.append(threading.current_thread()))}
	client = uia(
		Element(50000, "Close", parent=50037),
		Element(50000, "Close pane", offscreen=True),
		Element(50000, "Close tab", enabled=False),
		Element(50020, "Close is a text"),
		Element(50000, "Close all", offscreen=True, properties={30035: True}, patterns=invoke),
	)
	assert press(do, "Close") == "Close all"
	assert threading.main_thread() not in client.threads | set(invoked)
	assert len(invoked) == 1
	with pytest.raises(RuntimeError, match="is unavailable"):
		press(do, "Close tab")


def test_uia_press_that_opens_a_dialog(uia, do, monkeypatch):
	from keycubes.actions.builtins import _controls

	monkeypatch.setattr(_controls, "_PRESS_ANSWER_S", 0.15)
	release = threading.Event()
	uia(Element(50000, "Open", patterns={10000: types.SimpleNamespace(Invoke=lambda: release.wait(5))}))
	assert press(do, "Open") == "Open"
	release.set()


def test_uia_key_and_focus(uia, do, screen):
	link = Element(50005, "More")
	uia(link)
	press(do, "More")
	assert screen.keys == ["enter"]
	fixed = Element(50005, "More", properties={30009: False})
	uia(fixed)
	with pytest.raises(RuntimeError, match="focus cannot be moved"):
		press(do, "More", then="focus")


def test_uia_failure_falls_back_to_objects(uia, do, screen):
	uia(error=COMError())
	screen.show(Node("BUTTON", "Save"))
	assert press(do, "Save") == "Save"
	assert do("screenText", source="window") == "Settings\nSave"


def test_uia_text_of_a_window(uia, do):
	field = types.SimpleNamespace(DocumentRange=types.SimpleNamespace(GetText=lambda limit: "long text"))
	uia(
		Element(50000, "OK"),
		Element(50020, "OK"),
		Element(50004, "Name", value="Sara"),
		Element(50004, "Key", value="hunter2", password=True),
		Element(50030, "Editor", patterns={10014: field}),
		Element(50020, "not visible", offscreen=True),
		Element(50014, "Vertical"),
		Element(50000, "Line up", parent=50014),
		Element(50007, "Item 10"),
		Element(50007, "Item 1"),
	)
	assert do("screenText", source="window").splitlines() == [
		"Settings", "OK", "Name", "Sara", "Key", "Editor", "long text", "Item 10", "Item 1",
	]  # fmt: skip


# ---------------------------------------------------------------------------
# Get text from the screen
# ---------------------------------------------------------------------------
def test_text_of_the_current_item(screen, do):
	screen.focus = Node("SLIDER", "Volume", value="50")
	assert do("screenText", source="item") == "Volume 50"
	screen.focus = Node("LISTITEM", "a.txt", value="a.txt")
	assert do("screenText", source="item") == "a.txt"
	screen.focus = Node("EDITABLETEXT", "Key", value="hunter2", states="PROTECTED")
	assert do("screenText", source="item") == "Key"
	screen.focus = Node("PANE")
	assert do("screenText", source="item") == ""


def test_the_browse_cursor_counts_in_browse_mode(screen, do):
	paragraph = Node("PARAGRAPH", None, text="A paragraph")
	page = screen.Page(text="first line\nsecond\ufffc line\n", current=Node("LINK", "at the cursor"))
	screen.open_page(page)
	assert do("screenText", source="item") == "at the cursor"
	page.current = paragraph
	assert do("screenText", source="item") == "A paragraph"
	assert do("screenText", source="line") == "first line"
	assert do("screenText", source="document") == "first line\nsecond line"
	page.passThrough = True
	screen.focus.text = "in the field\nmore"
	assert do("screenText", source="item") == "in the field\nmore"
	assert do("screenText", source="line") == "in the field"
	assert do("screenText", source="paragraph") == "in the field\nmore"
	assert do("screenText", source="document") == "in the field\nmore"


def test_which_object(screen, do):
	"""In browse mode, all three can be different."""
	screen.navigator = Node("BUTTON", "navigator")
	screen.focus.name = "focus"
	assert do("screenText") == do("screenText", source="item") == "focus"
	screen.open_page(page := screen.Page(current=Node("LINK", "browse cursor")))
	assert do("screenText", source="item") == "browse cursor"
	assert do("screenText", source="focus") == "focus"
	assert do("screenText", source="navigator") == "navigator"
	page.current = None  # an empty place in the document; still not the navigator object
	assert do("screenText", source="item") == "focus"
	screen.navigator = None
	assert do("screenText", source="navigator") == ""


def test_how_to_get_the_text(screen, do):
	from keycubes.actions import registry

	text = registry.get("screenText")
	fixed = {
		value for value, _label in text.fields[0].choices if "how" in text.form_state({"source": value}).disabled
	}
	assert fixed == {"line", "paragraph", "document", "screen", "statusBar"}
	name = "Get text from the screen: "
	assert text.summarize({}) == name + "Current item"
	assert text.summarize({"source": "window", "how": "ocr"}) == name + "Window, OCR"
	assert text.summarize({"source": "screen", "how": "read"}) == name + "Whole screen, OCR"
	assert text.summarize({"source": "line", "how": "ocr"}) == name + "Current line"
	screen.focus.text = "a line"
	assert do("screenText", source="line", how="ocr") == "a line"
	with pytest.raises(ValueError, match="unknown option: elsewhere"):
		do("screenText", source="elsewhere", how="ocr")


def test_line_of_a_control_without_a_cursor(screen, do):
	def make(position):
		if position == "POSITION_CARET":
			raise NotImplementedError
		return TextInfo("OK button")

	screen.focus.makeTextInfo = make
	assert do("screenText", source="line") == "OK button"
	screen.focus.states = _names("PROTECTED")
	assert do("screenText", source="line") == do("screenText", source="document") == ""


def test_text_of_a_window(screen, do):
	page = screen.Page(text="Welcome\nto the page")
	root = Node("DOCUMENT", "Home", Node("LINK", "comes from the page"), treeInterceptor=page)
	page.rootNVDAObject = root
	screen.show(
		Node("TITLEBAR", None, Node("BUTTON", "Minimize")),
		Node("BUTTON", "Open file", Node("STATICTEXT", "file")),
		Node("EDITABLETEXT", "Address", text="example.com"),
		Node("PASSWORDEDIT", "Key", value="hunter2", states="PROTECTED"),
		Node("STATICTEXT", "elsewhere", states="OFFSCREEN"),
		root,
	)
	assert do("screenText", source="window").splitlines() == [
		"Settings", "Open file", "Address", "example.com", "Key", "Welcome", "to the page",
	]  # fmt: skip


def test_status_bar(screen, do, monkeypatch):
	import api

	monkeypatch.setattr(api, "getStatusBar", lambda: None, raising=False)
	assert do("screenText", source="statusBar") == ""
	monkeypatch.setattr(api, "getStatusBar", lambda: "bar")
	monkeypatch.setattr(api, "getStatusBarText", lambda bar: " Line 1 ", raising=False)
	assert do("screenText", source="statusBar") == "Line 1"


@pytest.fixture
def ocr(screen, monkeypatch):
	"""NVDA's text recognition. ``result`` is what it answers, or None if it never does."""
	state = types.SimpleNamespace(available=True, result=types.SimpleNamespace(text="Hello\nworld\n"))
	state.areas, state.captured = [], []

	class UwpOcr:
		def __init__(self):
			if state.available == "no language":
				raise LookupError

		def getResizeFactor(self, width, height):
			return 2

		def recognize(self, pixels, info, on_result):
			state.areas.append((info.screenLeft, info.screenTop, info.screenWidth, info.screenHeight))
			if state.result is not None:
				threading.Thread(target=on_result, args=(state.result,)).start()

	class ScreenBitmap:
		def __init__(self, width, height):
			pass

		def captureImage(self, *area):
			state.captured.append("old")
			return b""

	modules = {
		"winVersion": {"isUwpOcrAvailable": lambda: bool(state.available)},
		"contentRecog": {"RecogImageInfo": RecogImageInfo},
		"contentRecog.uwpOcr": {"UwpOcr": UwpOcr},
		"contentRecog.recogUi": {},
		"screenBitmap": {"ScreenBitmap": ScreenBitmap},
		"screenCurtain": {"screenCurtain": types.SimpleNamespace(enabled=False)},
	}
	for name, attributes in modules.items():
		module = types.ModuleType(name)
		module.__dict__.update(attributes)
		monkeypatch.setitem(sys.modules, name, module)
	content = sys.modules["contentRecog"]
	content.uwpOcr, content.recogUi = sys.modules["contentRecog.uwpOcr"], sys.modules["contentRecog.recogUi"]
	state.recogUi, state.curtain = content.recogUi, sys.modules["screenCurtain"].screenCurtain

	from keycubes.actions.builtins import _capture

	monkeypatch.setattr(_capture, "_all_screens", lambda: (0, 0, 1920, 1080))
	screen.focus = Node("GRAPHIC", "chart", location=(-10, 1000, 200, 5000))
	screen.navigator = Node("GRAPHIC", "map", location=(1, 2, 3, 4))
	return state


def test_text_recognition(screen, ocr, do):
	assert do("screenText", source="item", how="ocr") == "Hello\nworld"
	assert ocr.areas == [(0, 1000, 190, 80)]  # the part that is on the screen
	screen.root.location = (0, 0, 800, 600)
	assert do("screenText", source="window", how="ocr") == "Hello\nworld"
	assert ocr.areas[1] == (0, 0, 800, 600)
	do("screenText", source="navigator", how="ocr")
	do("screenText", source="screen", how="read")
	assert ocr.areas[2:] == [(1, 2, 3, 4), (0, 0, 1920, 1080)]
	from keycubes.actions.builtins import screen_text

	assert not screen_text._recognizing


def test_text_recognition_on_a_screen_left_of_the_main_one(screen, ocr, do, monkeypatch):
	from keycubes.actions.builtins import _capture

	monkeypatch.setattr(_capture, "_all_screens", lambda: (-1000, -200, 2000, 1200))
	screen.root.location = (-1000, -200, 800, 600)
	assert do("screenText", source="window", how="ocr") == "Hello\nworld"
	assert ocr.areas == [(-1000, -200, 800, 600)]


@pytest.mark.parametrize("available", [False, "no language"])
def test_text_recognition_that_is_not_available(ocr, do, available):
	ocr.available = available
	with pytest.raises(RuntimeError, match="not available"):
		do("screenText", source="item", how="ocr")


def test_text_recognition_that_fails(screen, ocr, do, monkeypatch):
	from keycubes.actions.builtins import screen_text

	ocr.result = RuntimeError("UWP OCR failed")
	with pytest.raises(RuntimeError, match="Text recognition failed"):
		do("screenText", source="item", how="ocr")
	ocr.result = None
	monkeypatch.setattr(screen_text, "_OCR_TIMEOUT_S", 0.1)
	with pytest.raises(RuntimeError, match="Text recognition failed"):
		do("screenText", source="item", how="ocr")
	assert len(screen_text._recognizing) == 1  # Windows may still call back into it
	for location in (None, (3000, 0, 10, 10)):
		screen.focus.location = location
		with pytest.raises(RuntimeError, match="not visible"):
			do("screenText", source="item", how="ocr")


def test_screen_curtain(ocr, do):
	"""NVDA 2026.1 has no capture that sees through it; 2026.3 has one if Windows supports it."""
	ocr.curtain.enabled = True
	with pytest.raises(RuntimeError, match="Screen Curtain"):
		do("screenText", source="item", how="ocr")
	ocr.recogUi._captureImage = lambda info: ocr.captured.append("new")
	ocr.recogUi._isWgcCaptureSupported = lambda: False
	with pytest.raises(RuntimeError, match="Screen Curtain"):
		do("screenText", source="item", how="ocr")
	assert not ocr.captured
	ocr.recogUi._isWgcCaptureSupported = lambda: True
	do("screenText", source="item", how="ocr")
	ocr.curtain.enabled = False
	do("screenText", source="item", how="ocr")
	assert ocr.captured == ["new", "new"]


# ---------------------------------------------------------------------------
# Wait until
# ---------------------------------------------------------------------------
def wait(do, until, what="", **params):
	return do("wait", **{"until": until, "what": what, "longest": 0, "otherwise": "goOn", **params})


def _both(do, subject, what):
	return wait(do, subject, what), wait(do, "not" + subject.capitalize(), what)


def test_wait_for_title_and_app(do, nvda):
	nvda.title, nvda.app = "Report.docx - Word", "winword"
	assert _both(do, "title", "report") == ("yes", "no")
	assert _both(do, "title", "excel") == ("no", "yes")
	assert _both(do, "app", "WinWord.exe") == ("yes", "no")
	assert _both(do, "app", "word") == ("no", "yes")


def test_wait_for_text_and_control(screen, do):
	screen.show(Node("STATICTEXT", "Upload finished"), Node("BUTTON", "Next", states="UNAVAILABLE"))
	assert _both(do, "text", "upload  FINISHED") == ("yes", "no")
	assert _both(do, "text", "failed") == ("no", "yes")
	assert _both(do, "control", "next") == ("yes", "no")
	assert _both(do, "control", "upload") == ("no", "yes")
	screen.open_page(screen.Page(text="On the page", kinds={"link": []}))
	assert _both(do, "text", "on the page") == ("yes", "no")
	assert _both(do, "text", "upload") == ("no", "yes")


def test_a_window_that_cannot_be_read_does_not_count_as_gone(screen, do, nvda):
	screen.open_page(screen.Page(isReady=False))
	assert _both(do, "text", "x") == ("no", "no")
	assert _both(do, "control", "x") == ("no", "no")
	nvda.locked = True
	assert _both(do, "text", "x") == ("no", "no")


def test_wait_for_a_program(do, monkeypatch):
	from keycubes.actions.builtins import wait as wait_action

	assert wait_action._program_name(sys.executable) in wait_action.running_programs()
	assert _both(do, "program", sys.executable) == ("yes", "no")
	assert _both(do, "program", "no such program.exe") == ("no", "yes")


def test_wait_for_the_clipboard(do, monkeypatch):
	from keycubes import clipboard_watch

	numbers = iter([5, 5, 5, 6])
	monkeypatch.setattr(clipboard_watch, "sequence_number", lambda: next(numbers))
	assert wait(do, "clipboard", longest=5) == "yes"
	monkeypatch.setattr(clipboard_watch, "sequence_number", lambda: 7)
	assert wait(do, "clipboard") == "no"


@pytest.fixture
def quick_files(nvda, monkeypatch):
	from keycubes.actions.builtins import wait as wait_action

	monkeypatch.setattr(wait_action, "_FILE_SETTLED_S", 0.1)
	return wait_action


def test_wait_for_a_file(do, quick_files, tmp_path):
	path = tmp_path / "Report.pdf"
	assert (wait(do, "file", file=str(path)), wait(do, "notFile", file=str(path))) == ("no", "yes")
	path.write_bytes(b"content")
	assert (wait(do, "file", file='"%s"' % path), wait(do, "notFile", file=str(path))) == ("yes", "no")


@pytest.mark.parametrize(
	"name", ["Report.pdf.crdownload", "report.crdownload", "Report.Xy12.pdf.part", "Report.pdf.tmp"]
)
def test_a_partial_download_is_not_complete(do, quick_files, tmp_path, name):
	path = tmp_path / "Report.pdf"
	path.write_bytes(b"")
	(tmp_path / "Report 2.pdf.part").write_bytes(b"")  # another download
	assert wait(do, "file", file=str(path)) == "yes"
	(tmp_path / name).write_bytes(b"part")
	assert wait(do, "file", file=str(path)) == "no"


def test_a_file_that_grows_is_not_complete(do, quick_files, tmp_path):
	path = tmp_path / "log.txt"
	path.write_bytes(b"1")
	timer = threading.Timer(0.03, lambda: path.write_bytes(b"12"))
	timer.start()
	assert wait(do, "file", file=str(path)) == "no"
	assert wait(do, "file", file=str(path), longest=3) == "yes"


def test_a_locked_file_is_not_complete(do, quick_files, tmp_path):
	import ctypes
	from ctypes import wintypes

	path = tmp_path / "video.mp4"
	path.write_bytes(b"1")
	kernel32 = ctypes.WinDLL("kernel32")
	kernel32.CreateFileW.restype = wintypes.HANDLE
	handle = kernel32.CreateFileW(str(path), 0x40000000, 0, None, 3, 0, None)  # shared with nobody
	try:
		assert wait(do, "file", file=str(path)) == "no"
	finally:
		kernel32.CloseHandle(wintypes.HANDLE(handle))
	assert wait(do, "file", file=str(path)) == "yes"


def test_not_happening_is_an_error_by_default(do, nvda):
	with pytest.raises(RuntimeError, match="did not happen in time"):
		wait(do, "title", "nothing", otherwise="fail")
	for until in ("title", "file"):
		with pytest.raises(ValueError):
			wait(do, until, " ")
	with pytest.raises(ValueError, match="unknown option"):
		wait(do, "noise", "x")


def test_stopping_ends_the_wait(screen, nvda, engine):
	from keycubes.model import Workflow

	workflow = Workflow(
		name="Test", enabled=True, actions=[action("wait", until="title", what="x", longest=99)]
	)
	engine.run_workflow(workflow)
	end = time.monotonic() + 0.1
	while time.monotonic() < end:
		nvda.pump()
	engine.cancel_all()
	nvda.pump_until(lambda: not engine.is_running(workflow.id), timeout=1.0)
	assert not any("Error" in text for text in nvda.spoken)


def test_the_fields_of_wait(nvda):
	from keycubes.actions import registry
	from keycubes.actions.builtins.wait import _IN_TREE, EVENTS

	known = registry.get("wait")
	names = [field.name for field in known.fields]

	def used(until):
		return [name for name in names if name not in known.form_state({"until": until}).disabled]

	assert used("time") == ["until", "length", "unit"]
	assert used("title") == used("program") == ["until", "what", "longest", "otherwise"]
	assert used("file") == used("notFile") == ["until", "file", "longest", "otherwise"]
	assert used("clipboard") == ["until", "longest", "otherwise"]
	assert list(_IN_TREE) == list(dict(EVENTS))


@pytest.mark.parametrize("type_", ["pressControl", "screenText", "wait"])
def test_access_keys_are_unique(nvda, type_):
	from keycubes.actions import registry

	labels = [field.label for field in registry.get(type_).fields]
	keys = [label[label.index("&") + 1].lower() for label in labels]
	assert len(set(keys)) == len(keys)
