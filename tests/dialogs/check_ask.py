"""The dialog of "Ask a question" for every type of answer, with real keys, and the fields of this action and of Wait in the editor."""
import private_desktop
import ctypes, time
from ctypes import wintypes
import wx

real = {
	(cls, name): cls.__dict__[name]
	for cls in (getattr(wx, n) for n in dir(wx))
	if isinstance(cls, type) and issubclass(cls, wx.Window)
	for name in ("Show", "SetFocus")
	if name in cls.__dict__
}
find = wx.Window.FindFocus
from harness import *

for (cls, name), method in real.items():
	setattr(cls, name, method)
wx.Window.FindFocus = find
from keycubes import questions_dialog
from keycubes.actions import engine
from keycubes.actions.builtins import _dialogs
from keycubes.actions.builtins._questions import Form, Question
from keycubes.model import *

user32 = ctypes.WinDLL("user32")
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
loop = wx.GUIEventLoop()
wx.EventLoopBase.SetActive(loop)
frame = wx.Frame(None)
frame.Show()


def pump(seconds=0.1):
	end = time.time() + seconds
	while time.time() < end:
		wx.GetApp().Yield(True)
		time.sleep(0.01)


def keys(control, *codes):
	for code in codes:
		message = (0x102, ord(code)) if isinstance(code, str) else (0x100, code)
		user32.PostMessageW(control.Handle, *message, 1)
		pump()


def opened(items=None, values=None, **params):
	"""The dialog as the action shows it, on the desktop of this test."""
	context = engine.ActionContext(engine._RunState(), Action(type="askQuestion"), "", 0)
	question = Question({"question": "What now?", **params}, str, items, values)
	text, title = _dialogs.question_texts(context, question.text)
	dialog = questions_dialog.QuestionsDialog(frame, title, Form(context, [question]), text)
	dialog.pressed = []
	dialog.Bind(wx.EVT_BUTTON, lambda event: dialog.pressed.append((event.GetId(), dialog.onOk())))
	dialog.Show()
	pump()
	return dialog, dialog._rows[0].control


def shown(dialog):
	return [
		(type(c).__name__, c.GetLabel() if isinstance(c, (wx.StaticText, wx.Button)) else "")
		for c in controls(dialog)
		if c.IsShownOnScreen() and not isinstance(c, (wx.Panel, wx.StaticLine))
	]


buttons = [("Button", "OK"), ("Button", "Cancel")]
accepted = [(wx.ID_OK, True)]

# text: the question is only the title, the focus is in the field, typing replaces the default, Enter accepts
dialog, field = opened(default="10")
assert dialog.GetTitle() == "What now?" and shown(dialog) == [("TextCtrl", ""), *buttons], shown(dialog)
assert field.HasFocus() and field.GetStringSelection() == "10"
keys(field, "4", "5", wx.WXK_RETURN)
assert dialog.answers() == ["45"] and dialog.pressed == accepted, (dialog.answers(), dialog.pressed)
dialog.Destroy()

# a long question is above the field, in the same place in the reading order
dialog, field = opened(question="One & only.\n" + "word " * 60, kind="password", default="x")
kinds = shown(dialog)
assert [kind for kind, _label in kinds] == ["StaticText", "TextCtrl", "Button", "Button"], kinds
assert kinds[0][1].startswith("One && only.\n") and field.GetPrevSibling().GetLabel() == kinds[0][1]
assert field.HasFlag(wx.TE_PASSWORD) and dialog.GetTitle() == "Keycubes" and dialog.GetSize().width < 700
keys(field, wx.WXK_RETURN)
assert dialog.answers() == ["x"] and dialog.pressed == accepted
dialog.Destroy()

# a list: letters move to an item, Enter chooses it, and equal items are different answers
dialog, field = opened(["apple", "banana", "blue & red", "banana"], ["0", "1", "2", "3"], kind="list")
assert field.HasFocus() and dialog.answers() == ["0"] and shown(dialog) == [("ListBox", ""), *buttons]
keys(field, "b")
assert dialog.answers() == ["1"]
keys(field, 0x23)  # End
assert dialog.answers() == ["3"] and field.GetString(2) == "blue & red"
keys(field, wx.WXK_RETURN)
assert dialog.pressed == accepted
event = wx.CommandEvent(wx.wxEVT_LISTBOX_DCLICK, field.GetId())
event.SetEventObject(field)
field.ProcessEvent(event)
assert dialog.pressed == accepted * 2
dialog.Destroy()

# several lines: Enter starts another one
dialog, field = opened(kind="multiline", default="a")
field.SetInsertionPointEnd()
keys(field, wx.WXK_RETURN, "b")
assert dialog.answers() == ["a\nb"] and not dialog.pressed, dialog.answers()
dialog.Destroy()

# a file: a field, and a button for the window of Windows; a mistake is said, and the focus goes back
dialog, field = opened(kind="file", required=True)
assert shown(dialog) == [("TextCtrl", ""), ("Button", "&Browse..."), *buttons]
keys_unique(dialog)
keys(field, "x", wx.WXK_RETURN)
assert dialog.pressed == [(wx.ID_OK, False)] and field.HasFocus()
assert spoken[-1] == "This question needs a full path, starting with the drive: What now?"
field.SetValue('"C:\\a b.txt"')
keys(field, wx.WXK_RETURN)
assert dialog.pressed[-1] == (wx.ID_OK, True) and dialog.answers() == ["C:\\a b.txt"]
dialog.Destroy()

# the editor: what Tab stops at
step = Action(type="askQuestion")
workflow = Workflow(name="W", actions=[Action(type="calculate"), step])
store = Store(categories=[Category(name="C", workflows=[workflow])])
editor = action_editor.ActionDialog(frame, step, store, workflow)
editor.Show()
keys_unique(editor)
kind = editor._fields["kind"].control


def stops():
	return [name for name, field in editor._fields.items() if editor._isUsable(field.control)]


found = {}
for index in range(kind.GetCount()):
	kind.SetSelection(index)
	editor._updateEnabled()
	found[kind.GetString(index)] = stops()
	print(kind.GetString(index), stops())
text = ["question", "kind", "default", "varName"]
assert found == {
	"Text": text, "Text with several lines": text, "File": text, "Folder": text, "Password or key (hidden)": text,
	"List": ["question", "kind", "items", "default", "varName"], "Yes or no": ["question", "kind", "varName"],
}
assert editor.initialFocus() is editor._fields["question"].control
assert "Items, one per line (blank = previous result)" in [label.replace("&", "") for label in labels(editor)]
editor._fields["question"].control.SetValue("Which one?")
kind.SetSelection(2)
editor._updateEnabled()
assert editor.onOk() and step.params["kind"] == "list" and step.params["items"] == ""
assert outline.action_label(step, store) == "Ask a question: Which one?, list, input: result of Calculate"
editor.Destroy()

# Wait: a time first, and only what the choice needs
step = Action(type="wait")
workflow.actions.append(step)
editor = action_editor.ActionDialog(frame, step, store, workflow, isNew=True)
editor.Show()
keys_unique(editor)
until = editor._fields["until"].control
assert until.GetStringSelection() == "A time has passed" and stops() == ["until", "length", "unit"]
found = {}
for index in range(until.GetCount()):
	until.SetSelection(index)
	editor._updateEnabled()
	found[until.GetString(index)] = stops()
	assert editor._options["output"].IsEnabled() == editor._options["outputName"].IsEnabled() == (index > 0)
assert found.pop("A time has passed") == ["until", "length", "unit"]
assert found.pop("The clipboard changes") == ["until", "longest"]
assert found.pop("A file exists and is complete") == found.pop("A file no longer exists") == ["until", "file", "longest"]
assert set(map(tuple, found.values())) == {("until", "what", "longest")} and len(found) == 10
print("ALL OK")
