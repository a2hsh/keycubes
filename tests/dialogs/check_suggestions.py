"""Fields with suggestions in the action editor: the action NVDA setting, with a stand-in for the synthesizer."""
from harness import *
from ctypes import wintypes
from keycubes.model import *
from keycubes.actions import get as get_action
from keycubes.actions.base import Field

class DriverSetting:
	useConfig, defaultVal, minVal, maxVal = True, 50, 0, 100
	def __init__(self, id, name): self.id, self.displayName = id, name
class Number(DriverSetting): pass
class OnOff(DriverSetting): pass
mod("autoSettingsUtils"); mod("autoSettingsUtils.driverSetting", NumericDriverSetting=Number, BooleanDriverSetting=OnOff)
listed = []
class Synth:
	name, description = "stand-in", "Stand-in"
	supportedSettings = [DriverSetting("voice", "Voice"), Number("rate", "Rate"), OnOff("rateBoost", "Rate boost"), Number("pitch", "Pitch"), Number("volume", "Volume")]
	def isSupported(self, id): return any(x.id == id for x in self.supportedSettings)
	@property
	def availableVoices(self):
		listed.append(1)
		return {id: types.SimpleNamespace(id=id, displayName=name) for id, name in (("a", "Ann & Co"), ("b", "Bob"), ("m", "ماجد"))}
sys.modules["synthDriverHandler"].getSynth = lambda: synth
synth = Synth()

def event(control, kind):
	e = kind(control) if callable(kind) else wx.CommandEvent(kind, control.GetId())
	e.SetEventObject(control); control.ProcessEvent(e)
def focus_on(control): event(control, lambda c: wx.FocusEvent(wx.wxEVT_SET_FOCUS, c.GetId()))
def choose(editor, name, value):
	control = editor._fields[name].control
	labels = [label for id, label in editor._optionsFor(editor._fields[name].field, value) if id == value]
	assert control.SetStringSelection(labels[0]), (value, labels); event(control, wx.wxEVT_COMMAND_CHOICE_SELECTED)
def edit(**params):
	action = Action(type="changeSetting", params=params)
	workflow = Workflow(name="W", actions=[action]); store = Store(categories=[Category(name="C", workflows=[workflow])])
	return action, action_editor.ActionDialog(frame, action, store, workflow)

# a standard editable combo box with its label right in front of it
action, e = edit(setting="speech.symbolLevel", operation="set", value="{previous}")
setting, value = e._fields["setting"].control, e._fields["value"].control
describe(e); keys_unique(e)
assert isinstance(value, wx.ComboBox) and not value.HasFlag(wx.CB_READONLY)
user32 = ctypes.WinDLL("user32"); user32.GetWindow.restype = wintypes.HWND; user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
before = ctypes.create_unicode_buffer(100); user32.GetWindowTextW(user32.GetWindow(value.GetHandle(), 3), before, 100)  # GW_HWNDPREV
assert before.value.replace("&", "") == "Value", before.value

# the list is filled when the user gets there, and keeps what is typed
assert value.GetCount() == 0 and value.GetValue() == "{previous}"
focus_on(value); assert value.GetItems() == ["none", "some", "most", "all"] and value.GetValue() == "{previous}" and not e.hasChanges()
# the voices are not listed for a key press, only when the field gets the focus after a change
choose(e, "setting", "synth.voice"); assert not listed
for text in ("B", "Bo", "Bob"): value.ChangeValue(text); event(value, wx.wxEVT_TEXT)
assert not listed; focus_on(value); assert len(listed) == 1 and value.GetItems() == ["Ann & Co", "Bob", "ماجد"]
assert value.GetValue() == "Bob" and value.GetSelection() == 1; focus_on(value); assert len(listed) == 1
choose(e, "operation", "toggle"); assert value.IsEnabled(); choose(e, "setting", "synth.rateBoost"); assert not value.IsEnabled()
choose(e, "operation", "set"); assert value.IsEnabled(); focus_on(value); assert value.GetItems() == ["on", "off"] and value.GetValue() == "Bob"
choose(e, "setting", "synth.voice"); focus_on(value)
# choosing from the list
value.SetSelection(2); event(value, wx.wxEVT_COMMAND_COMBOBOX_SELECTED); assert value.GetValue() == "ماجد" and e.hasChanges()
# a placeholder, typed or inserted
value.SetValue("Bob"); value.SetTextSelection(0, 3); action_editor.popup_menu = lambda window, menu, point: next(
	item.GetId() for group in menu.GetMenuItems() for item in group.GetSubMenu().GetMenuItems() if "{clipboard}" in item.GetItemLabel())
click(e, e.insertVariableButton); assert value.GetValue() == "Bob{clipboard}" and focus[-1] is value, value.GetValue()
value.SetValue("{clipboard}"); focus_on(value); assert value.GetValue() == "{clipboard}"
assert e.onOk() and action.params == {"setting": "synth.voice", "operation": "set", "value": "{clipboard}", "putBack": False, "announce": False}, action.params
e.Destroy()

# with another synthesizer, a stored setting stays, and so does a stored voice that is not installed
synth.supportedSettings = [x for x in Synth.supportedSettings if x.id in ("rate", "volume")]
for stored in ({"setting": "synth.voice", "value": "Zoe"}, {"setting": "speech.pitch", "value": "20"}, {"setting": "gone", "value": "x"}):
	action, e = edit(operation="set", **stored); setting, value = e._fields["setting"].control, e._fields["value"].control
	print(setting.GetStringSelection()); focus_on(value)
	assert ("not available" if stored["setting"] != "gone" else "unknown option") in setting.GetStringSelection() and value.GetValue() == stored["value"]
	assert not e.hasChanges() and e.onOk() and stored.items() <= action.params.items(); e.Destroy()
synth.supportedSettings = Synth.supportedSettings
action, e = edit(setting="synth.voice", operation="set", value="Zoe"); value = e._fields["value"].control
focus_on(value); assert value.GetValue() == "Zoe" and value.GetCount() == 3 and value.GetSelection() == wx.NOT_FOUND
# another type and back keeps the setting and the value
types_ = {x.id: x for x in e._types}
for x in ("wait", "changeSetting"): e._chooser.chosen = types_[x]; e._chooser.onChosen()
assert e.onOk() and action.params["setting"] == "synth.voice" and action.params["value"] == "Zoe"; e.Destroy()

# an action of another add-on: errors leave a field that can be typed into
own = get_action("changeSetting"); original = type(own).suggestions; errors = []
class Quiet(Log):
	def error(self, message, *args, **kwargs): errors.append(message)
action_editor.log = Quiet()
type(own).suggestions = lambda self, name, values: 1 / 0
action, e = edit(setting="speech.rate", operation="set", value="5"); value = e._fields["value"].control
focus_on(value); assert len(errors) == 2 and value.GetCount() == 0 and e.onOk() and action.params["setting"] == "speech.rate"; e.Destroy()
type(own).suggestions = original
assert Field("x", "X").suggestions is False
print("ALL OK")
