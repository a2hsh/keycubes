"""Test support: runs the add-on's real code outside NVDA.

NVDA's modules exist only inside NVDA, so the few this package touches are replaced by
the stubs below. The stubs are deliberately small: they model the parts of the contract
the add-on relies on (the main-thread queue, the capture slot, the clipboard), and any
other attribute access fails loudly.

The test's own thread plays NVDA's main thread. Code under test that marshals work to it
only progresses while the test calls ``nvda.pump_until(...)``.
"""

from __future__ import annotations

import builtins
import http.server
import queue
import sys
import threading
import time
import types
from pathlib import Path

import pytest

from keycubes_helpers import Items, action, at_most

PACKAGE_DIR = Path(__file__).resolve().parent.parent / "addon" / "globalPlugins" / "keycubes"

# The layout directions of a wx window.
LEFT_TO_RIGHT, RIGHT_TO_LEFT = 1, 2

# NVDA installs these as builtins at startup.
builtins._ = lambda text: text
builtins.ngettext = lambda one, many, n: one if n == 1 else many
builtins.pgettext = lambda context, text: text


def _module(name: str, **attrs) -> types.ModuleType:
	module = types.ModuleType(name)
	module.__dict__.update(attrs)
	sys.modules[name] = module
	if "." in name:
		parent, _dot, child = name.rpartition(".")
		setattr(sys.modules[parent], child, module)
	return module


class _Log:
	def __init__(self):
		self.records = []

	def __getattr__(self, level):
		return lambda message, *args, **kwargs: self.records.append((level, str(message)))


class _Action:
	"""Stand-in for extensionPoints.Action."""

	def __init__(self):
		self.handlers = []

	def register(self, handler):
		self.handlers.append(handler)

	def unregister(self, handler):
		self.handlers.remove(handler)

	def notify(self, **kwargs):
		for handler in list(self.handlers):
			handler(**kwargs)


class _Decider(_Action):
	"""Stand-in for extensionPoints.Decider."""

	def decide(self, **kwargs):
		return all(handler(**kwargs) for handler in list(self.handlers))


class KeyboardInputGesture:
	isExtended = False

	def __init__(self, main="", vk=0, modifiers=(), isModifier=False):
		self.mainKeyName = main
		self.vkCode = vk
		self.modifierNames = list(modifiers)
		self.isModifier = isModifier


class _Timer:
	def Start(self, ms):
		self.interval = ms

	def Stop(self):
		self.interval = None


class _Clipboard:
	"""The clipboard while a program has it open."""

	def __init__(self, state):
		if state.clipboard_busy:
			state.clipboard_busy -= 1
			raise OSError("in use")

	def __enter__(self):
		return self

	def __exit__(self, *exc):
		return False


class Nvda:
	"""The state of the simulated NVDA, and helpers to drive it."""

	def __init__(self, config_dir: Path):
		self.config_dir = config_dir
		self.spoken: list[str] = []
		self.interrupting: list[str] = []  # those that did not wait for earlier speech
		self.focus_window = 100  # where NVDA thinks the focus is
		self.role, self.states, self.browsing = "", (), False  # of the control with the focus
		self.held_keys: set = set()
		self.clipboard = ""
		self.clipboard_is_private = False
		self.clipboard_busy = 0  # how many more attempts to open it fail
		self.can_write = True
		self.app = "notepad"
		self.title = "Untitled - Notepad"
		self.selection = ""
		self.foreground = 100
		self.locked = False
		self.language = "en"
		self.layout = LEFT_TO_RIGHT
		self.key_labels = {}
		self.questions: list[tuple] = []  # (title, question) of the offers to set something up
		self.accepts = lambda: False  # the answer to them
		self.closed_windows: set = set()
		self.log = _Log()
		self.queue = queue.SimpleQueue()

	def pump(self):
		while not self.queue.empty():
			fn, args, kwargs = self.queue.get_nowait()
			fn(*args, **kwargs)

	def pump_until(self, condition, timeout=5.0):
		deadline = time.monotonic() + at_most(timeout)
		while not condition():
			assert time.monotonic() < deadline, "timed out; spoken so far: %r" % self.spoken
			self.pump()
			time.sleep(0.002)
		self.pump()

	def copy(self, text, notify=False):
		if self.clipboard_busy:
			self.clipboard_busy -= 1
			return False
		if not text:
			return False
		self.clipboard = text
		return True


@pytest.fixture
def nvda(tmp_path, monkeypatch):
	state = Nvda(tmp_path)

	def text_info(_position):
		return types.SimpleNamespace(isCollapsed=not state.selection, text=state.selection)

	def focus():
		return types.SimpleNamespace(
			appModule=types.SimpleNamespace(appName=state.app),
			treeInterceptor=types.SimpleNamespace(passThrough=False) if state.browsing else None,
			makeTextInfo=text_info,
			windowHandle=state.focus_window,
			role=types.SimpleNamespace(name=state.role),
			states=[types.SimpleNamespace(name=name) for name in state.states],
		)

	before = set(sys.modules)
	_module("logHandler", log=state.log)
	_module("addonHandler", AddonError=type("AddonError", (Exception,), {}), initTranslation=lambda: None)
	_module(
		"NVDAState",
		WritePaths=types.SimpleNamespace(configDir=str(tmp_path)),
		shouldWriteToDisk=lambda: state.can_write,
	)
	_module(
		"queueHandler",
		eventQueue=state.queue,
		queueFunction=lambda q, fn, *args, **kwargs: q.put((fn, args, kwargs)),
	)
	def message(text, speechPriority=None):
		state.spoken.append(text)
		if speechPriority == "now":
			state.interrupting.append(text)

	_module("ui", message=message)
	_module("speech", _manager=types.SimpleNamespace(removeCancelledSpeechCommands=lambda: None))
	_module("speech.priorities", Spri=types.SimpleNamespace(NOW="now"))
	_module("speech.extensions", filter_speechSequence=_Action())
	_module("speech.commands", _CancellableSpeechCommand=object)
	_module("speech.manager", _shouldCancelExpiredFocusEvents=lambda: True)
	_module("eventHandler", isPendingEvents=lambda name: False)
	_module("exceptions", CallCancelled=type("CallCancelled", (Exception,), {}))
	_module("tones", beep=lambda *args: state.spoken.append("<beep>"))
	_module(
		"api",
		getFocusObject=focus,
		getForegroundObject=lambda: types.SimpleNamespace(name=state.title),
		copyToClip=state.copy,
	)
	_module("languageHandler", getLanguage=lambda: state.language)
	_module("keyLabels", localizedKeyLabels=state.key_labels)
	_module("textInfos", POSITION_SELECTION="selection")
	_module("treeInterceptorHandler", DocumentTreeInterceptor=type("DocumentTreeInterceptor", (), {}))
	_module(
		"gui",
		mainFrame=types.SimpleNamespace(
			Handle=1,
			GetLayoutDirection=lambda: state.layout,
			prePopup=lambda: None,
			postPopup=lambda: None,
		),
	)
	_module(
		"winUser",
		openClipboard=lambda hwnd: _Clipboard(state),
		getClipboardData=lambda format_: state.clipboard,
		emptyClipboard=lambda: setattr(state, "clipboard", ""),
		getForegroundWindow=lambda: state.foreground,
		getAncestor=lambda window, flags: window,
		isWindow=lambda window: window not in state.closed_windows,
		isWindowVisible=lambda window: window not in state.closed_windows,
		setForegroundWindow=lambda window: (setattr(state, "foreground", window), setattr(state, "focus_window", window)),
		getAsyncKeyState=lambda key: 0x8000 if key in state.held_keys else 0,
		GA_ROOT=2,
		VK_SHIFT=0x10,
		VK_CONTROL=0x11,
		VK_MENU=0x12,
		VK_LEFT=0x25,
		VK_UP=0x26,
		VK_RIGHT=0x27,
		VK_DOWN=0x28,
		VK_HOME=0x24,
		VK_END=0x23,
		VK_PRIOR=0x21,
		VK_NEXT=0x22,
		VK_RETURN=0x0D,
		VK_SPACE=0x20,
		VK_ESCAPE=0x1B,
		VK_LWIN=0x5B,
		VK_RWIN=0x5C,
	)
	_module("winAPI")
	_module("winAPI.sessionTracking", isLockScreenModeActive=lambda: state.locked)
	_module("inputCore", manager=types.SimpleNamespace(_captureFunc=None), decide_executeGesture=_Decider())
	_module("keyboardHandler", KeyboardInputGesture=KeyboardInputGesture, trappedKeys=set())
	_module(
		"config",
		post_configProfileSwitch=_Action(),
		conf=types.SimpleNamespace(profiles=[types.SimpleNamespace(name=None)]),
	)
	_module("core", postNvdaStartup=_Action())
	_module(
		"wx",
		Timer=_Timer,
		CallAfter=lambda fn, *args: state.queue.put((fn, args, {})),
		CallLater=lambda ms, fn, *args: threading.Timer(ms / 1000, state.queue.put, [(fn, args, {})]).start(),
		Layout_LeftToRight=LEFT_TO_RIGHT,
		Layout_RightToLeft=RIGHT_TO_LEFT,
	)
	# The package itself, without running its __init__ (which builds the NVDA plugin).
	_module("keycubes").__path__ = [str(PACKAGE_DIR)]
	# Tests must not touch the passwords of whoever runs them. Those that need Credential
	# Manager bring a fake.
	from keycubes import credential_manager

	monkeypatch.setattr(credential_manager, "_advapi32", None)
	from keycubes import clipboard_watch

	monkeypatch.setattr(clipboard_watch, "has_text", lambda: bool(state.clipboard))
	monkeypatch.setattr(clipboard_watch, "is_private", lambda: state.clipboard_is_private)
	# There are no windows here.
	from keycubes import setup_needed

	def offer(parent, question, title):
		state.questions.append((title, question))
		return state.accepts()

	monkeypatch.setattr(setup_needed, "_offer", offer)
	monkeypatch.setattr(setup_needed, "_open_dialogs", list)

	# Tests must not touch the clipboard of whoever runs them. Here, it only holds a text.
	def bring_back(ctx, content):
		if state.clipboard != content:
			ctx.set_clipboard(content)

	monkeypatch.setattr(setup_needed, "_remember_clipboard", lambda ctx: ctx.get_clipboard())
	monkeypatch.setattr(setup_needed, "_bring_back_clipboard", bring_back)
	yield state
	if temp_files := sys.modules.get("keycubes.temp_files"):
		temp_files.end()  # its folder is a real one
	for name in set(sys.modules) - before:
		if name.partition(".")[0] in ("keycubes",) or name in _STUBBED:
			del sys.modules[name]


_STUBBED = {
	"addonHandler", "logHandler", "NVDAState", "queueHandler", "ui", "tones", "api", "textInfos",
	"languageHandler", "keyLabels",
	"speech", "speech.priorities", "speech.extensions", "speech.commands", "speech.manager", "eventHandler", "exceptions", "treeInterceptorHandler", "gui", "winUser", "winAPI", "winAPI.sessionTracking",
	"inputCore", "keyboardHandler", "config", "core", "wx",
}  # fmt: skip


@pytest.fixture
def engine(nvda):
	from keycubes.actions import engine

	# In NVDA, the plugin has loaded these before any workflow runs. Otherwise the thread of a workflow would load them,
	# and could still be doing so while the next test loads the package again. Python reports that as a deadlock.
	from keycubes import outline, running  # noqa: F401

	return engine


@pytest.fixture
def manager(nvda, monkeypatch):
	"""A file manager with settable windows, focus and selection."""
	import keycubes.actions  # noqa: F401 - loads the built-in actions
	from keycubes.actions.builtins import _file_manager

	state = types.SimpleNamespace(
		windows=[], desktop=None, name="", classes={100: "CabinetWClass"}, com=[], module=_file_manager
	)
	nvda.app = "explorer"

	def text_info(_position):
		if not nvda.selection:
			raise NotImplementedError  # as for an item in a list of files
		return types.SimpleNamespace(isCollapsed=False, text=nvda.selection)

	focus = types.SimpleNamespace(
		appModule=types.SimpleNamespace(appName=""), treeInterceptor=None, windowHandle=100, makeTextInfo=text_info
	)

	def get_focus():
		focus.appModule.appName, focus.name = nvda.app, state.name
		return focus

	def find_desktop(place, root, kind, handle, options):
		assert (place, root, kind, options) == (0, None, 8, 1)
		return state.desktop

	def windows():
		found = Items(state.windows)
		found.FindWindowSW = find_desktop
		return found

	comtypes = _module(
		"comtypes",
		CoInitialize=lambda: state.com.append("in"),
		CoUninitialize=lambda: state.com.append("out"),
	)
	client = types.SimpleNamespace(CreateObject=lambda name, dynamic: types.SimpleNamespace(Windows=windows))
	monkeypatch.setitem(sys.modules, "comtypes.client", client)
	comtypes.client = client
	monkeypatch.setattr(sys.modules["api"], "getFocusObject", get_focus)
	sys.modules["winUser"].getClassName = lambda window: state.classes.get(window, "")
	sys.modules["winUser"].OBJID_CLIENT = -4
	yield state
	assert state.com.count("in") == state.com.count("out")
	del sys.modules["comtypes"]


@pytest.fixture
def run(nvda, engine):
	"""Run a list of actions as a workflow to completion; returns what was spoken."""
	from keycubes.model import Workflow

	def _run(actions, automatic=False, **workflow_fields):
		workflow = Workflow(name="Test", enabled=True, actions=actions, **workflow_fields)
		engine.run_workflow(workflow, automatic=automatic)
		nvda.pump_until(lambda: not engine.is_running(workflow.id))
		return nvda.spoken

	return _run


@pytest.fixture
def step(engine):
	"""Makes an action that calls a function with its context, on the thread of its block."""
	from keycubes.actions import registry
	from keycubes.actions.base import KeycubesAction

	functions = []

	class Step(KeycubesAction):
		id = displayName = "test.step"
		producesOutput = True

		def run(self, ctx, params, input):
			return functions[params["index"]](ctx)

	registry.register(Step)

	def _step(function, **attributes):
		functions.append(function)
		result = action("test.step", index=len(functions) - 1)
		for name, value in attributes.items():
			setattr(result, name, value)
		return result

	yield _step
	registry.unregister(Step)


@pytest.fixture
def dialogs(nvda, monkeypatch):
	"""Stand-ins for the dialogs of questions. ``answer`` is the button; ``None`` leaves the dialog open.
	``value`` is what is typed, and ``index`` the chosen item of a list. ``texts`` are the text and the title of the latest
	one, and ``question`` is the question that was asked."""
	import enum

	import gui
	import wx

	control = types.SimpleNamespace(answer=5100, value="typed", index=1, events=[], open=None, question=None)
	wx.ID_OK, wx.ID_CANCEL, wx.ID_YES, wx.ID_NO = 5100, 5101, 5103, 5104
	message = types.ModuleType("gui.message")
	message.ReturnCode = enum.IntEnum("ReturnCode", {"OK": 5100, "CANCEL": 5101, "YES": 5103, "NO": 5104})
	message.DefaultButtonSet = types.SimpleNamespace(YES_NO_CANCEL="yesNoCancel")
	monkeypatch.setitem(sys.modules, "gui.message", message)

	class _Dialog:
		def __init__(self, parent, text, title, buttons=None):
			self.closed = None
			control.texts = (text, title)

		def ShowModal(self):
			control.events.append("shown")
			if control.answer is None:  # a real modal loop keeps processing events
				control.open = self
				nvda.pump_until(lambda: self.closed is not None)
				return self.closed
			return control.answer

		def IsModal(self):
			return True

		def Close(self, force):
			self.closed = wx.ID_CANCEL

		def Destroy(self):
			control.events.append("destroyed")

	class _ReadingDialog(_Dialog):
		def __init__(self, parent, title, piece):
			super().__init__(parent, piece, title)

	class _QuestionsDialog(_Dialog):
		def __init__(self, parent, title, form, text=None):
			super().__init__(parent, text, title)
			(control.question,) = form.questions

		def answers(self):
			values = control.question.values
			return [values[control.index] if values else control.value]

	message.MessageDialog = _Dialog
	monkeypatch.setitem(sys.modules, "keycubes.questions_dialog", types.SimpleNamespace(QuestionsDialog=_QuestionsDialog))
	monkeypatch.setitem(sys.modules, "keycubes.reading_dialog", types.SimpleNamespace(ReadingDialog=_ReadingDialog))
	gui.mainFrame.prePopup = lambda: control.events.append("pre")
	gui.mainFrame.postPopup = lambda: control.events.append("post")
	return control


class _Server(http.server.ThreadingHTTPServer):
	daemon_threads = True


@pytest.fixture
def server():
	"""A server whose answers are chosen per path; ``requests`` records what it received."""
	state = types.SimpleNamespace(requests=[], routes={}, stop=threading.Event())

	class Handler(http.server.BaseHTTPRequestHandler):
		def _handle(self):
			body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
			state.requests.append(
				types.SimpleNamespace(method=self.command, path=self.path, headers=self.headers, body=body)
			)
			reply = state.routes.get(self.path.split("?")[0], b"ok")
			if callable(reply):
				try:
					reply(self)
				except OSError:
					pass  # the client went away, as some tests intend
				return
			status, headers, body = reply if isinstance(reply, tuple) else (200, {}, reply)
			self.send_response(status)
			for name, value in {"Content-Length": str(len(body)), **headers}.items():
				self.send_header(name, value)
			self.end_headers()
			if self.command != "HEAD":
				self.wfile.write(body)

		do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = _handle

		def log_message(self, *args):
			pass

	httpd = _Server(("127.0.0.1", 0), Handler)
	threading.Thread(target=httpd.serve_forever, args=(0.02,), daemon=True).start()
	state.httpd = httpd
	state.port = httpd.server_port
	state.url = "http://127.0.0.1:%d" % state.port
	state.other = "http://localhost:%d" % state.port  # another host name for the same server
	yield state
	state.stop.set()
	httpd.shutdown()
	httpd.server_close()


@pytest.fixture
def act(engine):
	"""Run one action directly; returns its output, raising its errors."""
	from keycubes.actions import registry
	from keycubes.model import Action

	def _act(type_, input="", variables=None, timeoutMs=None, waits=None, run=None, **params):
		state = engine._RunState({}, run)
		state.variables.update(variables or {})
		saved = Action(type=type_, params=params, waitUntilFinished=waits, timeoutMs=timeoutMs)
		return registry.get(type_).run(engine.ActionContext(state, saved, input, 0), params, input)

	return _act
