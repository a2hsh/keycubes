"""The window Running workflows: what it shows and does, and that Windows tells NVDA nothing while it updates itself."""
from harness import *
import re, threading
from keycubes import running, running_dialog
from keycubes.actions import engine, registry
from keycubes.actions.base import KeycubesAction
from keycubes.model import Action, Workflow

frame.prePopup = frame.postPopup = lambda: None
gui.mainFrame = frame
wx.Dialog.Show = running_dialog.RunningDialog.Raise = lambda self: None  # the windows stay hidden
running.sounds = types.SimpleNamespace(stop=lambda: False)
queue = []
sys.modules["queueHandler"].queueFunction = lambda q, f, *a, **k: queue.append((f, a, k))
sys.modules["api"].getFocusObject = sys.modules["api"].getForegroundObject = lambda: None
sys.modules["winUser"].getForegroundWindow = lambda: 0


class Hold(KeycubesAction):
	id, displayName = "test.hold", "Hold"

	def run(self, ctx, params, input):
		if "text" in params:
			ctx.set_status(params["text"], 600)
		ctx.wait_for(go_on[params["go_on"]])


go_on = {}
registry.register(Hold)
loop = wx.GUIEventLoop()
wx.EventLoopBase.SetActive(loop)


def pump(until=lambda: True):
	"""Process messages and the calls for the main thread until something is the case."""
	deadline = time.monotonic() + 5
	while True:
		while queue:
			f, a, k = queue.pop(0)
			f(*a, **k)
		while loop.Pending():
			loop.Dispatch()
		app.ProcessPendingEvents()
		loop.ProcessIdle()
		if until():
			return
		assert time.monotonic() < deadline, "timed out"
		time.sleep(0.01)


def start(name, **params):
	go_on[name] = threading.Event()
	before = len(engine.running())
	hold = Action(type="test.hold", params={"go_on": name, **params})
	engine.run_workflow(Workflow(name=name, actions=[hold], onStart=[], onFinish=[]))
	pump(lambda: len(engine.running()) == before + 1 and engine.running()[-1].steps)


def end(name):
	before = len(engine.running())
	go_on[name].set()
	pump(lambda: len(engine.running()) == before - 1)


def said():
	text = spoken[:]
	spoken.clear()
	return text


def open_windows():
	return [w for w in wx.GetTopLevelWindows() if isinstance(w, running_dialog.RunningDialog)]


def shown():
	return [d._list.GetItemText(index) for index in range(d._list.GetItemCount())]


def button(name):
	return next(c for c in controls(d) if isinstance(c, wx.Button) and c.GetLabel().replace("&", "") == name)


# -- nothing is running
running_dialog.show()
assert not open_windows() and said() == ["No workflows are running"]

# -- several
for name in "ABC":
	start(name, text="Working")
running_dialog.show()
(d,) = open_windows()
d._timer.Stop()  # the updates come from here
assert d.GetTitle() == "Running workflows"
describe(d)
keys_unique(d)
assert shown() == ["%s: Working, 10 minutes left" % name for name in "ABC"]
assert focus[-1] is d._list and d._list.GetFirstSelected() == d._list.GetFocusedItem() == 0
running_dialog.show()  # goes to the same one
assert open_windows() == [d]
d.Disable()  # as long as a workflow asks something
focus.clear(); running_dialog.show(); assert not focus
d.Enable()

# -- what Windows tells NVDA about the list while it updates itself
user32 = ctypes.WinDLL("user32")
HOOK = ctypes.WINFUNCTYPE(None, ctypes.c_void_p, wintypes.DWORD, wintypes.HWND, wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD)
user32.SetWinEventHook.restype = ctypes.c_void_p
user32.SetWinEventHook.argtypes = [wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, HOOK, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD]
user32.SetFocus.argtypes = [wintypes.HWND]; user32.GetFocus.restype = wintypes.HWND
NAMES = {0x8000: "create", 0x8001: "destroy", 0x8004: "reorder", 0x8005: "focus", 0x8006: "selection", 0x8007: "selection add", 0x8008: "selection remove", 0x8009: "selection within", 0x800A: "state", 0x800C: "name", 0x800E: "value"}
events, window = [], d._list.GetHandle()
@HOOK
def on_event(hook, event, hwnd, obj, child, thread, when):
	if hwnd == window: events.append((NAMES.get(event, hex(event)), child))
hook = user32.SetWinEventHook(0x8000, 0x80FF, None, on_event, os.getpid(), 0, 0)
assert hook
# On this desktop, which nobody sees. A list in a hidden window sends no event for the focus.
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]; user32.ShowWindow(d.GetHandle(), 5)
user32.SetFocus(window)
assert user32.GetFocus() == window
pump(); events.clear()
d._list.choose(1)
pump(lambda: ("focus", 2) in events)  # the hook works, and the list has the focus
print("moving:", events)
for change in (lambda: None, lambda: end("A"), lambda: start("D"), lambda: end("C"), lambda: end("B")):
	change()
	pump(); events.clear()
	d.update()
	time.sleep(0.05); pump()
	print("updating:", events, shown())
	# Rows come and go, but nothing happens to the one the user is on.
	assert {event for event, _child in events} <= {"create", "destroy"} and ("destroy", 2) not in events
	assert d._list.GetFirstSelected() == d._list.GetFocusedItem() == 1
assert shown()[:2] == ["A: ended", "B: ended"] and shown()[2].startswith("D: Hold")
assert not said()

# -- stopping. The focus stays on the button.
start("E", text="Working"); d.update(); focus.clear(); user32.SetFocus(button("Stop").GetHandle()); pump(); events.clear()
click(d, button("Stop")); assert said() == ["B had already ended. Selected: " + shown()[0]]
assert [label[0] for label in shown()] == ["D", "E"] and d._list.GetFirstSelected() == 0 and not focus
click(d, button("Stop")); assert said() == ["D stopped. Selected: E: Working, 10 minutes left"]
pump(lambda: len(engine.running()) == 1); assert "selection" in dict(events) and "focus" not in dict(events), events
click(d, button("Stop")); assert said() == ["E stopped"]  # nothing is left
pump(lambda: not engine.running() and not open_windows())
start("A"); start("B"); running_dialog.show(); (d,) = open_windows()
click(d, button("Stop all")); assert said() == ["Workflows stopped"]
pump(lambda: not engine.running() and not open_windows())

# -- the clock updates it, and Escape, Close and the end of the plugin close it
start("A"); running_dialog.show(); (d,) = open_windows()
end("A"); start("B")
pump(lambda: [label[:7] for label in shown()] == ["A: ende", "B: Hold"])
assert d.GetEscapeId() == wx.ID_CLOSE
click(d, wx.ID_CLOSE); pump(lambda: not open_windows())
running_dialog.show(); (d,) = open_windows(); released = weakref.ref(d._rows); del d
running_dialog.close(); assert not said()
pump(lambda: gc.collect() is not None and released() is None and not open_windows())  # nothing is kept
running_dialog.close()
engine.cancel_all(); pump(lambda: not engine.running())
print("ALL OK"); sys.stdout.flush(); os._exit(0)
