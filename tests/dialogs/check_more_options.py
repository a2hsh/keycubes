"""The action editor: More options, the blank main field, and the group Common."""
from harness import *
from keycubes.model import *
from keycubes.actions import all_actions
SHOW = "--show" in sys.argv  # print the reading order of every editor


def fire(control, event=wx.wxEVT_COMMAND_CHOICE_SELECTED):
	e = wx.CommandEvent(event, control.GetId())
	e.SetEventObject(control)
	control.ProcessEvent(e)


def toggle(editor, checked):
	editor.moreCheckBox.SetValue(checked)
	fire(editor.moreCheckBox, wx.wxEVT_COMMAND_CHECKBOX_CLICKED)


def edit(type_, isNew=False, **options):
	options = {"params": options.pop("params", {}), **options}
	action = Action(type=type_, **options)
	workflow = Workflow(name="W", actions=[action])
	store = Store(categories=[Category(name="C", workflows=[workflow])])
	return action, action_editor.ActionDialog(frame, action, store, workflow, isNew)


def reachable(window):
	"""The controls that Tab stops at, in reading order."""
	for child in window.GetChildren():
		if child.IsTopLevel() or not child.IsShown():
			continue
		if isinstance(child, wx.Panel):
			yield from reachable(child)
		elif child.CanAcceptFocusFromKeyboard():
			yield child


def spoken_labels(editor):
	"""The labels of what Tab stops at, as NVDA finds them: its own, or the text before it."""
	texts, last = {}, ""
	for control in controls(editor):
		if isinstance(control, wx.StaticText):
			last = control.GetLabel()
		else:
			texts[control] = control.GetLabel() if isinstance(control, (wx.Button, wx.CheckBox)) else last
	return [texts[control].replace("&", "") for control in reachable(editor)]


# every action, with More options hidden and shown
for known in all_actions():
	action, editor = edit(known.id)
	if known.id == "question":  # alone in its block, but here it is an ordinary action
		editor.Destroy()
		continue
	more = editor.moreCheckBox
	assert more.IsShown() and not more.GetValue() and not editor.morePanel.IsShown(), known.id
	hidden_keys, hidden = keys_unique(editor), spoken_labels(editor)
	toggle(editor, True)
	assert editor.morePanel.IsShown() and keys_unique(editor) == hidden_keys, known.id
	shown = spoken_labels(editor)
	at = hidden.index("More options") + 1
	assert shown[:at] == hidden[:at] and hidden[-2:] == shown[-2:] == ["OK", "Cancel"], (hidden, shown)
	assert set(hidden[at:]) <= {"Insert variable...", "OK", "Cancel"}, hidden
	assert "On error" in shown[at:] and [f for f in shown if "previous result" in f] == [f for f in hidden if "previous result" in f]
	if SHOW:
		print("%-34s %s\n%36s%s" % (known.displayName, " | ".join(hidden[2:at]), "+ ", " | ".join(shown[at:-2])))
	toggle(editor, False)
	assert spoken_labels(editor) == hidden, known.id
	assert not editor.hasChanges(), known.id  # neither More options nor looking around is a change
	editor.Destroy()

# the box is checked if the action uses an option
used = [
	("announce", dict(params={"message": "x", "rate": "150"})),
	("announce", dict(inputFrom="clipboard")),
	("announce", dict(onError="continue")),
	("transformText", dict(outputTo="var:x")),
	("transformText", dict(outputName="mine")),
	("runScript", dict(timeoutMs=500)),
	("webPage", dict(params={"timeout": 5})),
]
unused = [
	("announce", dict(params={"message": "x", "rate": "", "whenSpeaking": "auto"})),
	("transformText", dict(outputName="transformTextOutput2")),
	("transformText", dict(outputName="")),
	("webPage", dict(params={"timeout": "30"})),
	("announce", dict(timeoutMs=500)),  # not an option of this action
	("runScript", dict(waitUntilFinished=False)),  # always visible
]
for cases, checked in ((used, True), (unused, False)):
	for type_, options in cases:
		action, editor = edit(type_, **options)
		assert (editor.moreCheckBox.GetValue(), editor.morePanel.IsShown()) == (checked, checked), (type_, options)
		editor.Destroy()

# "Wait until this is done" is among the fields, with the default of each type, and a choice stays with its type
action, editor = edit("showDocument", params={"content": "x"})


def pick(type_id):
	editor._chooser.chosen = next(t for t in editor._types if t.id == type_id)
	editor._chooser.onChosen()


wait = editor._options["wait"]
assert wait.GetLabel().replace("&", "") == "Wait until this is done" and wait.GetParent() is editor.fieldsPanel and not wait.GetValue()
wait.SetValue(True)
show_as = editor._fields["showAs"].control
show_as.SetSelection(1)
fire(show_as)
assert not wait.IsEnabled() and not editor._fields["isHtml"].control.IsEnabled()
show_as.SetSelection(0)
fire(show_as)
for type_id, checked in (("runScript", True), ("playSound", False), ("open", False), ("showDocument", True)):
	pick(type_id)
	keys_unique(editor)
	assert editor._options["wait"].GetValue() is checked, type_id
	assert ("timeout" in editor._options) is (type_id == "runScript")
assert editor.onOk() and action.waitUntilFinished is True
pick("open")
assert not editor._fields["title"].control.IsEnabled()
editor._options["wait"].SetValue(True)
fire(editor._options["wait"], wx.wxEVT_COMMAND_CHECKBOX_CLICKED)
assert editor._fields["title"].control.IsEnabled()
pick("notification")
assert "wait" not in editor._options
pick("announce")
keys_unique(editor)
assert not editor._options["wait"].GetValue() and editor.onOk() and action.waitUntilFinished is False
editor.Destroy()

# hiding loses nothing
action, editor = edit("announce", params={"message": "hi", "rate": "150"}, inputFrom="var:x", onError="continue")
toggle(editor, False)
assert not editor._fields["message"].control.IsEnabled()  # the input still replaces it
assert editor.onOk()
assert (action.params["rate"], action.params["message"], action.inputFrom, action.onError) == ("150", "hi", "var:x", "continue")
editor.Destroy()

# a hidden value that is wrong: the options appear, and the focus goes there
action, editor = edit("pressControl", params={"name": "OK", "number": 2})
editor._fields["number"].control.SetValue("x")
toggle(editor, False)
answers[:] = [R.OK]
assert not editor.onOk()
print(asked[-1])
assert editor.moreCheckBox.GetValue() and editor.morePanel.IsShown() and focus[-1] is editor._fields["number"].control
editor.Destroy()
for option, value, options in (("timeout", "0", dict(timeoutMs=5)), ("outputVariable", "a}b", dict(outputTo="var:a"))):
	action, editor = edit("runScript", params={"script": "x"}, **options)
	editor._options[option].SetValue(value)
	toggle(editor, False)
	answers[:] = [R.OK]
	assert not editor.onOk() and editor.morePanel.IsShown() and focus[-1] is editor._options[option]
	editor.Destroy()

# a blank main field is accepted, another required field is not
action, editor = edit("announce")
assert spoken_labels(editor)[2] == "Message (blank = previous result)" and editor.onOk() and action.params["message"] == ""
editor.Destroy()
action, editor = edit("fileOperation")
answers[:] = [R.OK]
assert not editor.onOk() and asked[-1] == "Path: this field cannot be empty."
editor.Destroy()

# the Browse button goes with its field
action, editor = edit("getImage")
assert not any("Browse" in label for label in spoken_labels(editor))
source = editor._fields["source"].control
source.SetSelection(source.GetCount() - 1)
fire(source)
assert "Browse for Path of the image file..." in spoken_labels(editor)
editor.Destroy()

# a drop-down list offers only what makes sense with the others, and finds the earlier choice again
action, editor = edit("conditional", params={"subject": "battery", "op": "lt", "value": "20"})
op, subject = editor._fields["op"].control, editor._fields["subject"].control


def check_what(label):
	subject.SetSelection(subject.FindString(label))
	fire(subject)
	return op.GetStringSelection()


assert op.GetStringSelection() == "is less than (number)" and "is available" not in op.GetItems()
assert check_what("Internet connection") == "is available" and op.GetItems() == ["is available", "is not available"]
assert not editor._fields["value"].control.IsEnabled()
assert check_what("Time") == "is less than (number)" and op.GetCount() == 11
op.SetSelection(op.FindString("is empty"))
fire(op)
assert not editor._fields["value"].control.IsEnabled()
assert check_what("Computer or website (type it in Value)") == "is available" and editor._fields["value"].control.IsEnabled()
op.SetSelection(1)
fire(op)
assert editor.onOk() and (action.params["subject"], action.params["op"]) == ("computer", "notAvailable")
editor.Destroy()
action, editor = edit("while", params={"subject": "internet", "op": "notAvailable"})
assert editor._fields["op"].control.GetStringSelection() == "is not available" and editor.onOk()
assert action.params["op"] == "notAvailable"
editor.Destroy()
action, editor = edit("conditional", params={"subject": "clipboard", "op": "fromLater"})
assert editor._fields["op"].control.GetStringSelection() == "(unknown option: fromLater)" and editor.onOk()
assert action.params["op"] == "fromLater"
editor.Destroy()

# what Set variable and Open ask for
action, editor = edit("setVariable")
print(spoken_labels(editor))
editor._fields["operation"].control.SetSelection(1)
fire(editor._fields["operation"].control)
assert not editor._fields["value"].control.IsEnabled() and editor._fields["number"].control.IsEnabled()
editor.Destroy()
action, editor = edit("open")
print(spoken_labels(editor))
assert not editor._fields["title"].control.IsEnabled()
editor._fields["switch"].control.SetValue(True)
fire(editor._fields["switch"].control, wx.wxEVT_COMMAND_CHECKBOX_CLICKED)
assert editor._fields["title"].control.IsEnabled()
editor.Destroy()
action, editor = edit("calculate")
print(spoken_labels(editor))
editor.Destroy()

# what the user chooses stays while they look through the types; otherwise each type decides
action, editor = edit("announce", isNew=True)
by_id = {t.id: t for t in editor._types}


def choose(type_id):
	editor._chooser.chosen = by_id[type_id]
	editor._chooser.onChosen()


choose("wait")
assert not editor.moreCheckBox.GetValue()
toggle(editor, True)
choose("webPage")
assert editor.moreCheckBox.GetValue() and editor.morePanel.IsShown()
toggle(editor, False)
choose("transformText")
assert not editor.moreCheckBox.GetValue() and not editor.morePanel.IsShown()
# Insert variable leaves out the hidden fields
choose("announce")
editor._variableTarget = editor._fields["language"].control
assert editor._insertionTarget() is editor._fields["message"].control
toggle(editor, True)
assert editor._insertionTarget() is editor._fields["language"].control
toggle(editor, False)
# Python has braces of its own
choose("runScript")
script, language = editor._fields["script"].control, editor._fields["language"].control
assert editor.insertVariableButton.IsEnabled() and editor._insertionTarget() is script
toggle(editor, True)
editor._options["wait"].SetValue(False)
fire(editor._options["wait"], wx.wxEVT_COMMAND_CHECKBOX_CLICKED)
assert not editor._options["input"].IsEnabled() and not editor._options["output"].IsEnabled()
language.SetSelection(2)
fire(language)
assert not editor.insertVariableButton.IsEnabled() and editor._insertionTarget() is None
assert not editor._options["wait"].IsEnabled() and not editor._options["timeout"].IsEnabled()
assert editor._options["input"].IsEnabled() and editor._options["output"].IsEnabled()
language.SetSelection(1)
fire(language)
assert editor._options["wait"].IsEnabled() and not editor._options["input"].IsEnabled()
editor.Destroy()

# a question has nothing under More options
question = Action(type="question", params={"question": "Q", "varName": "x"})
workflow = Workflow(name="W", actions=[Action(type="askQuestions", children={"questions": [question]})])
editor = action_editor.ActionDialog(frame, question, Store(categories=[Category(name="C", workflows=[workflow])]), workflow)
assert not editor.moreCheckBox.IsShown() and "More options" not in spoken_labels(editor)
editor.Destroy()

# the picker
action, editor = edit("announce", isNew=True)
tree, search = editor.typeTree, editor.searchCtrl


def children(item):
	found, cookie = tree.GetFirstChild(item)
	while found.IsOk():
		yield found
		found, cookie = tree.GetNextChild(item, cookie)


def listed():
	return {tree.GetItemText(g): [tree.GetItemText(i) for i in children(g)] for g in children(tree.GetRootItem())}


def chosen_path():
	item = tree.GetSelection()
	return tree.GetItemText(tree.GetItemParent(item)), tree.GetItemText(item)


groups = listed()
print(*("%s: %s" % (group, ", ".join(names)) for group, names in groups.items()), sep="\n")
assert next(iter(groups)) == "Common" and chosen_path() == ("Common", "Announce message")
everything = [name for group, names in groups.items() if group != "Common" for name in names]
assert len(everything) == len(set(everything)) and set(groups["Common"]) <= set(everything)
for words in ("a", "message", "text", "web", "common", "ask", "press", "run", "e o"):
	search.SetValue(words)
	found = [name for names in listed().values() for name in names]
	assert found and len(found) == len(set(found)), (words, found)
search.SetValue("text")
assert listed()["Text"] == groups["Text"] and "Common" not in listed()
search.SetValue("common")
assert listed() == {"Common": groups["Common"]}
search.SetValue("press keys")
editor._chooser._goToMatch()
assert chosen_path() == ("Keyboard", "Press keys") and editor._type.id == "pressKeys"
search.SetValue("base64")
editor._chooser._goToMatch()
assert chosen_path() == ("Data", "Encode, decode or hash")
search.SetValue("press keys")
editor._chooser._goToMatch()
search.SetValue("")
assert listed() == groups and chosen_path() == ("Common", "Press keys") and editor._type.id == "pressKeys"
# The same action in its other group is no other choice.
values = editor._fields
group = next(g for g in children(tree.GetRootItem()) if tree.GetItemText(g) == "Keyboard")
tree.SelectItem(next(children(group)))
assert editor._type.id == "pressKeys" and editor._fields is values
editor.Destroy()
print("ALL OK")
