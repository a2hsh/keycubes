"""The editor of Repeat, and building a menu in the manager: a new one, its choices and their actions."""
from harness import *
from keycubes.model import *

manager._starter_offered = True
workflow = Workflow(name="W", actions=[Action(type="calculate", params={"expression": "1"})])
config._store = Store(categories=[Category(name="C", workflows=[workflow])])
d = manager.KeycubesDialog(frame)
store = d._store
workflow = store.categories[0].workflows[0]
W, A, S = outline.WORKFLOW, outline.ACTION, outline.SLOT


def pick_type(editor, type_id):
	editor._chooser.chosen = next(t for t in editor._types if t.id == type_id)
	editor._onTypeChosen()


def said():
	text = spoken[:]
	spoken.clear()
	return text


def selected():
	return d._tree.GetItemText(d._tree.GetSelection())


def fire(control, kind):
	event = wx.CommandEvent(kind, control.GetId())
	event.SetEventObject(control)
	control.ProcessEvent(event)


# -- Repeat ---------------------------------------------------------------------------
loop = Action(type="repeat", params={"items": "a"})
workflow.actions.append(loop)
editor = action_editor.ActionDialog(d, loop, store, workflow)
keys_unique(editor)
fields = {name: shown.control for name, shown in editor._fields.items()}
describe(editor)
assert list(fields)[:4] == ["mode", "count", "items", "inFolders"] and not editor.moreCheckBox.GetValue()
usable = lambda: {name for name, control in fields.items() if control.IsEnabled()}  # noqa: E731
assert usable() == {"mode", "count", "variable"} and fields["count"] in editor._variableTargets
for wrong in ("", "x", "-1", "1.5"):
	fields["count"].SetValue(wrong)
	answers[:] = [R.OK]
	assert not editor.onOk() and focus[-1] is fields["count"]
	assert asked[-1] == "Times: type a whole number of 0 or more, or insert a variable."
fields["count"].SetValue(" {previous} ")
assert editor.onOk() and loop.params["count"] == "{previous}"
fields["count"].SetValue("7")
assert editor.onOk() and loop.params["count"] == 7
fields["count"].SetValue("x")  # does not apply with the other mode, so it is no obstacle
fields["mode"].SetSelection(1)
fire(fields["mode"], wx.wxEVT_COMMAND_CHOICE_SELECTED)
assert usable() == {"mode", "items", "inFolders", "variable"}
fields["inFolders"].SetValue(True)
fire(fields["inFolders"], wx.wxEVT_COMMAND_CHECKBOX_CLICKED)
assert usable() == set(fields) - {"count"}
fields["names"].SetValue("*.jpg")
assert editor.onOk() and (loop.params["mode"], loop.params["count"], loop.params["names"]) == ("items", 3, "*.jpg")
editor.Destroy()
editor = action_editor.ActionDialog(d, loop, store, workflow)
assert editor.moreCheckBox.GetValue()  # because of the names
editor.Destroy()

# -- a new menu -----------------------------------------------------------------------
d._refreshTree(outline.Node(W, workflow))


def new_menu(editor):
	pick_type(editor, "chooseFromMenu")
	keys_unique(editor)
	editor._fields["prompt"].control.SetValue("What now?")
	assert editor.onOk()
	return wx.ID_OK


answers[:] = [new_menu]
d.onAdd(None)
menu = workflow.actions[-1]
choices = menu.children["choices"]
assert [c.params for c in choices] == [{"name": "Choice 1"}, {"name": "Choice 2"}]
assert selected() == "Choice 1, empty"  # where the user goes on
assert d._labels[outline.Node(A, menu).key] == "Choose from a menu: What now?"
answers[:] = [lambda editor: wx.ID_CANCEL]
d._select(outline.Node(W, workflow))
d.onAdd(None)
assert workflow.actions[-1] is menu

# passing through the type leaves nothing behind, and choosing it for an existing action fills it
other = Action(type="calculate", params={"expression": "1"})
editor = action_editor.ActionDialog(d, other, store, workflow)
pick_type(editor, "chooseFromMenu")
pick_type(editor, "calculate")
assert editor.onOk() and other.children == {}
pick_type(editor, "chooseFromMenu")
assert editor.onOk() and len(other.children["choices"]) == 2
editor.Destroy()

# an existing menu keeps what it has, also if that is nothing
editor = action_editor.ActionDialog(d, menu, store, workflow)
assert editor.onOk() and menu.children["choices"] is choices
menu.children = {"choices": []}
assert editor.onOk() and menu.children == {"choices": []}
menu.children = {"choices": choices}
editor.Destroy()

# -- its choices ----------------------------------------------------------------------
def rename(name):
	def edit(editor):
		assert editor.searchCtrl is None and not editor.moreCheckBox.IsShown()
		control = editor._fields["name"].control
		assert editor.initialFocus() is control and editor.GetTitle().endswith(": Choice")
		keys_unique(editor)
		control.SetValue("")
		answers.append(R.OK)
		assert not editor.onOk()
		control.SetValue(name)
		assert editor.onOk()
		return wx.ID_OK

	return edit


d._select(outline.Node(A, choices[0]))
answers[:] = [rename("Mail")]
d.onEdit(None)
assert selected() == "Mail, empty"
answers[:] = [rename("Chat")]
d._select(outline.Node(A, menu))
d.onAdd(None)  # on the menu, this adds a choice at the end
assert selected() == "Chat, empty" and [c.params["name"] for c in choices] == ["Mail", "Choice 2", "Chat"]
d.onMoveUp(None)
assert [c.params["name"] for c in choices] == ["Mail", "Chat", "Choice 2"]

# on a choice, it adds an action
d._select(outline.Node(A, choices[0]))


def new_action(editor):
	assert editor.GetTitle() == "New action in Mail: Announce message"
	assert not any(t.id == "choice" for t in editor._types)
	pick_type(editor, "announce")
	editor._fields["message"].control.SetValue("hello")
	assert editor.onOk()
	return wx.ID_OK


answers[:] = [new_action]
d.onAdd(None)
assert selected() == "Announce message: hello" and choices[0].children["body"][0].params["message"] == "hello"

answers[:] = [lambda editor: wx.ID_CANCEL]
d.onAdd(None)  # on an action, it adds one right after it
assert selected() == "Announce message: hello" and len(choices[0].children["body"]) == 1
d._select(outline.Node(A, choices[1]))
before = store.to_dict()
answers[:] = [lambda editor: wx.ID_CANCEL]
d.onAdd(None)
assert selected() == "Chat, empty" and store.to_dict() == before and "body" not in choices[1].children

d._select(outline.Node(A, choices[0]))
d.onDuplicate(None)
assert selected() == "Mail" and choices[1].children["body"][0].params["message"] == "hello"
answers[:] = [R.YES]
d.onRemove(None)
assert len(choices) == 3 and "1 action nested" in asked[-1]

# the filter
focus.append(d._filterCtrl)
d._filterCtrl.SetValue("chat")
assert selected() == "Chat, empty"
answers[:] = [rename("Call")]
d.onEdit(None)
assert selected() == "Call, empty"
d._filterCtrl.SetValue("")

# -- Stop or go back offers what is possible where it is --------------------------------
def offered(holder):
	jump = Action(type="stopWorkflow", params={"operation": "stop", "message": "Bye"})
	holder.append(jump)
	editor = action_editor.ActionDialog(d, jump, store, workflow)
	where = editor._fields["operation"].control
	found = [where.GetString(i) for i in range(where.GetCount())]
	keys_unique(editor)
	assert editor._fields["message"].control.IsEnabled()
	if len(found) > 1:
		where.SetSelection(1)
		editor._updateEnabled()
		assert not editor._fields["message"].control.IsEnabled() and where.GetCount() == len(found)
		assert editor.onOk() and jump.params["operation"] != "stop"
	editor.Destroy()
	holder.remove(jump)
	return found


choice_actions = choices[0].children["body"]
assert offered(workflow.actions) == ["Stop the workflow"]
assert offered(choice_actions) == ["Stop the workflow", "Show this menu again"]
assert offered(loop.children.setdefault("body", [])) == ["Stop the workflow", "End this repetition", "Go on with the next item"]
lost = Action(type="stopWorkflow", params={"operation": "previousMenu"})
editor = action_editor.ActionDialog(d, lost, store, workflow)
where = editor._fields["operation"].control
assert where.GetStringSelection() == "Back to the previous menu" and where.GetCount() == 2
assert editor.onOk() and lost.params["operation"] == "previousMenu"
editor.Destroy()

# -- an action after a Repeat ---------------------------------------------------------
def add(text, title):
	def act(editor):
		assert editor.GetTitle() == title, editor.GetTitle()
		editor._fields["message"].control.SetValue(text)
		assert editor.onOk()
		return wx.ID_OK

	return act


def texts(actions):
	return [a.params.get("message", a.type) for a in actions]


loop.params, loop.children = {}, {}
block = Action(type="conditional")
workflow.actions[:] = [loop, block]
d._refreshTree(outline.Node(A, loop))
assert selected() == "Repeat: 3 times, empty"
answers[:] = [add("in", "New action in Repeat: Announce message")]
d.onAdd(None)
assert selected() == "Announce message: in" and texts(loop.children["body"]) == ["in"]
answers[:] = [add("in 2", "New action in Repeat: Announce message")]
d.onAdd(None)
assert texts(loop.children["body"]) == ["in", "in 2"]
d._select(outline.Node(A, loop))
assert selected() == "Repeat: 3 times"
answers[:] = [add("after", "New action: Announce message")]
d.onAddAfter(None)
assert selected() == "Announce message: after" and texts(workflow.actions) == ["repeat", "after", "conditional"]
d._select(outline.Node(A, block))
answers[:] = [add("after if", "New action: Announce message")]
d.onAdd(None)
assert texts(workflow.actions)[-1] == "after if"
d._select(outline.Node(S, block, "else"))
assert selected() == "Else, empty"
answers[:] = [add("no", "New action in Else: Announce message")]
d.onAdd(None)
assert texts(block.children["else"]) == ["no"]
# removing the last action goes back to the Repeat
loop.children["body"].pop()
d._refreshTree(outline.Node(A, loop.children["body"][0]))
answers[:] = [R.YES]
d.onRemove(None)
assert selected() == "Repeat: 3 times, empty"
workflow.actions.append(menu)

# -- the names of the commands --------------------------------------------------------
menus = []
manager.popup_menu = lambda window, menu, position: menus.append([i.GetItemLabel() for i in menu.GetMenuItems()]) or wx.ID_NONE


class Event:
	GetItem = staticmethod(lambda: d._tree.GetSelection())
	GetPoint = staticmethod(lambda: wx.Point(0, 0))


def add_commands(node):
	d._select(node)
	d.onTreeContextMenu(Event())
	return [label for label in menus[-1] if label.replace("&", "").startswith("Add")]


d._refreshTree()
after = "Add a&fter this..."
choice, act = "&Add choice...", "&Add action..."
assert add_commands(outline.Node(A, menu)) == [choice, after]
assert add_commands(outline.Node(A, choices[0])) == [act, after] == add_commands(outline.Node(A, loop))
assert add_commands(outline.Node(A, block)) == [act] == add_commands(outline.Node(A, choices[0].children["body"][0]))
assert add_commands(outline.Node(S, block, "then")) == [act] == add_commands(outline.Node(W, workflow))
assert add_commands(outline.Node(outline.INPUT, workflow)) == [act]
assert add_commands(outline.Node(outline.CATEGORY, store.categories[0])) == ["&Add workflow..."]

# the button says the same, but keeps its name as long as it has the focus: NVDA would read the change
button = d._buttons["add"]
focused = []
button.HasFocus = lambda: button in focused
for node, name in ((menu, choice), (choices[0], act), (block, act)):
	d._select(outline.Node(A, node))
	assert button.GetLabel() == name and button.GetBestSize().width <= button.GetSize().width
focused.append(button)
d._tree.SelectItem(d._items[outline.Node(A, menu).key])
assert button.GetLabel() == act
focused.clear()
d._onTreeFocus(wx.FocusEvent())
assert button.GetLabel() == choice
answers[:] = [rename("Next")]
d._select(outline.Node(A, choices[0]))
d.onAddAfter(None)
assert selected() == "Next, empty" and choices[1].params["name"] == "Next"
print(*d._labels.values(), sep="\n")
d.Destroy()
print("ALL OK")
