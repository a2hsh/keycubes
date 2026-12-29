"""The editor of Type text and of the microphone of Record audio: which choices are offered, and a list that arrives later."""
from harness import *
from keycubes.model import *
from keycubes.actions.builtins import record_audio

def event(control, kind):
	e = kind(control) if callable(kind) else wx.CommandEvent(kind, control.GetId())
	e.SetEventObject(control); control.ProcessEvent(e)
def focus_on(control): event(control, lambda c: wx.FocusEvent(wx.wxEVT_SET_FOCUS, c.GetId()))
def edit(type_, **params):
	action = Action(type=type_, params=params)
	workflow = Workflow(name="W", actions=[action]); store = Store(categories=[Category(name="C", workflows=[workflow])])
	editor = action_editor.ActionDialog(frame, action, store, workflow)
	return action, editor, {name: shown.control for name, shown in editor._fields.items()}

# pasting: the choice about line breaks does not apply
action, e, f = edit("typeText", text="x")
describe(e); keys_unique(e)
assert f["how"].GetStringSelection() == "Paste it" and not f["lineBreaks"].IsEnabled() and f["noField"].IsEnabled()
f["how"].SetStringSelection("Type it letter by letter"); event(f["how"], wx.wxEVT_COMMAND_CHOICE_SELECTED); assert f["lineBreaks"].IsEnabled()
f["how"].SetStringSelection("Paste it"); event(f["how"], wx.wxEVT_COMMAND_CHOICE_SELECTED)
# a secret in the text leaves only typing, and what was chosen comes back without it
f["text"].SetValue("{secret:x}"); assert f["how"].GetItems() == ["Type it letter by letter"] and f["lineBreaks"].IsEnabled()
f["text"].SetValue("x"); assert f["how"].GetStringSelection() == "Paste it" and f["how"].GetCount() == 2
f["text"].SetValue("{secret:x}"); assert e.onOk()
assert action.params == {"text": "{secret:x}", "how": "type", "lineBreaks": "enter", "noField": "copy", "otherWindow": "type"}, action.params
e.Destroy()

# microphones: the first entry is blank and stands for the default one; the names arrive while the user is there
names = ["Microphone (Yeti)", "ميكروفون الرأس"]; record_audio._microphone.names = lambda: names
action, e, f = edit("recordAudio"); keys_unique(e); box = f["microphone"]
assert isinstance(box, wx.ComboBox) and not box.HasFlag(wx.CB_READONLY) and box.GetValue() == ""
real, wx.Window.FindFocus = wx.Window.FindFocus, staticmethod(lambda: box)
focus_on(box); assert box.GetItems() == [""]
import time
until = time.monotonic() + 5
while box.GetCount() < 3 and time.monotonic() < until: wx.GetApp().Yield(True); time.sleep(.01)
wx.Window.FindFocus = real
assert box.GetItems() == ["", *names] and box.GetValue() == "" and box.GetSelection() == 0, box.GetItems()
box.SetSelection(1); event(box, wx.wxEVT_COMMAND_COMBOBOX_SELECTED); assert e.onOk() and action.params["microphone"] == names[0]; e.Destroy()
# one that is not connected stays
action, e, f = edit("recordAudio", microphone="Gone"); box = f["microphone"]; focus_on(box); assert box.GetValue() == "Gone" and e.onOk() and action.params["microphone"] == "Gone"; e.Destroy()
print("ALL OK")
