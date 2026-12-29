"""The input as the first item of a workflow in the manager's tree: its window, and every command on it."""
from harness import *
from keycubes.model import *

ALL = {"newCategory", "add", "edit", "remove", "duplicate", "run", "moveUp", "moveDown", "moveTo", "more", "help", "info"}
say = Action(type="announce", params={"message": ""})
config._store = Store(categories=[Category(name="C", workflows=[
	Workflow(name="First", actions=[say, Action(type="wait", params={"length": 1})]), Workflow(name="Empty")])])
d = manager.KeycubesDialog(frame)
manager._starter_offered = True
tree = d._tree
workflow, empty = d._store.categories[0].workflows; tree.Expand(tree.GetSelection())

class Key:
	def __init__(self, code, control=False): self.code, self.control, self.skipped = code, control, False
	def GetKeyCode(self): return self.code
	def GetModifiers(self): return wx.MOD_CONTROL if self.control else wx.MOD_NONE
	def GetKeyEvent(self): return self
	def Skip(self): self.skipped = True
def node(obj, kind): return outline.Node(kind, obj)
def select(wf): d._select(node(wf, outline.INPUT)); d._updateButtons()
def selected(): return tree.GetItemText(tree.GetSelection())
def enabled(): return {name for name, button in d._buttons.items() if button.IsEnabled()}
def shown(wf):
	item = d._items[node(wf, outline.WORKFLOW).key]; tree.Expand(item)
	child, cookie = tree.GetFirstChild(item); found = []
	while child.IsOk(): found.append(tree.GetItemText(child)); child, cookie = tree.GetNextChild(item, cookie)
	return found
def ev(control):
	event = wx.CommandEvent(wx.wxEVT_COMMAND_CHOICE_SELECTED, control.GetId()); event.SetEventObject(control); control.ProcessEvent(event)

# labels, also in an empty workflow, and what can be done with the item
print(shown(workflow), shown(empty))
assert shown(workflow) == ["Input: nothing, but Announce message needs something", "Announce message: nothing yet", "Wait: 1 second"]
assert shown(empty) == ["Input: nothing"]
for wf in (workflow, empty): select(wf); assert enabled() == {"newCategory", "add", "edit", "more", "help", "info"}, enabled()

def check(box, value):
	box.SetValue(value); event = wx.CommandEvent(wx.wxEVT_CHECKBOX, box.GetId()); event.SetEventObject(box); box.ProcessEvent(event)
def stored(wf): return wf.inputChain, wf.inputAccepts, wf.inputExtensions, wf.inputRequired
NOTHING = ([], ["text"], [], False)

# Enter opens the window; Cancel changes nothing
select(workflow)
def look(g):
	describe(g); keys_unique(g); assert g.GetTitle() == "Workflow input" and g.initialFocus() is g.sourceChoice and focus[-1] is g.sourceChoice
	assert g.sourceChoice.GetStrings() == ["Nothing", "Selection", "Clipboard", "Selection, or clipboard", "Clipboard, or selection"]
	fields = [g.sourceChoice, g.textCheckBox, g.filesCheckBox, g.extensionsCtrl, g.foldersCheckBox, g.requiredCheckBox]
	assert [w for w in g.body.GetChildren() if not isinstance(w, wx.StaticText)] == fields  # the order of Tab
	def available(): return [w.IsEnabled() for w in fields[1:]]
	assert g.sourceChoice.GetSelection() == 0 and available() == [False] * 5 and not g.hasChanges()
	assert [w.GetValue() for w in fields[1:]] == [True, False, "", False, False]
	g.sourceChoice.SetSelection(1); ev(g.sourceChoice); assert available() == [True, True, False, True, True] and g.hasChanges()
	check(g.filesCheckBox, True); assert available() == [True] * 5
	check(g.filesCheckBox, False); assert not g.extensionsCtrl.IsEnabled()
	return wx.ID_CANCEL
answers[:] = [look]; d._onCharHook(Key(wx.WXK_RETURN)); assert not answers and not d._hasChanges() and focus[-1] is tree and selected().startswith("Input: nothing")
def choose(index, required):
	def act(g): g.sourceChoice.SetSelection(index); ev(g.sourceChoice); g.requiredCheckBox.SetValue(required); assert g.onOk(); return wx.ID_OK
	return act
answers[:] = [choose(3, True)]; d.onEdit(None)
assert stored(workflow) == (["selection", "clipboard"], ["text"], [], True) and d._hasChanges() and focus[-1] is tree
assert selected() == "Input: selection, or clipboard" and shown(workflow)[1] == "Announce message: workflow input"
def reopened(g): assert g.sourceChoice.GetStringSelection() == "Selection, or clipboard" and g.requiredCheckBox.GetValue() and not g.hasChanges(); return choose(0, True)(g)
answers[:] = [reopened]; d.onEdit(None); assert stored(workflow) == NOTHING and not d._hasChanges()

# files with their extensions, and folders
def files(g):
	g.sourceChoice.SetSelection(3); ev(g.sourceChoice); check(g.textCheckBox, False); asked.clear(); answers.append(R.OK)
	assert not g.onOk() and asked == ["Check what the workflow accepts: text, files or folders."] and focus[-1] is g.textCheckBox
	check(g.filesCheckBox, True); g.extensionsCtrl.SetValue("pdf, *"); asked.clear(); answers.append(R.OK)
	assert not g.onOk() and len(asked) == 1 and asked[0].startswith("Type file extensions") and focus[-1] is g.extensionsCtrl and stored(workflow) == NOTHING
	g.extensionsCtrl.SetValue(".PDF; *.jpg png"); assert g.onOk(); return wx.ID_OK
answers[:] = [files]; d.onEdit(None)
assert stored(workflow) == (["selection", "clipboard"], ["files"], ["pdf", "jpg", "png"], False)
assert selected() == "Input: selection, or clipboard, files: pdf, jpg, png"
def folders(g):
	assert g.extensionsCtrl.GetValue() == "pdf, jpg, png" and not g.textCheckBox.GetValue() and g.filesCheckBox.GetValue() and not g.hasChanges()
	check(g.filesCheckBox, False); check(g.foldersCheckBox, True); g.extensionsCtrl.SetValue("*"); assert g.onOk(); return wx.ID_OK
answers[:] = [folders]; d.onEdit(None)
assert stored(workflow) == (["selection", "clipboard"], ["folders"], [], False) and selected() == "Input: selection, or clipboard, folders"
answers[:] = [choose(0, True)]; d.onEdit(None); assert stored(workflow) == NOTHING and not d._hasChanges()

# it cannot be moved, removed, copied or run, whatever calls the command
before = d._store.to_dict(); answers.clear(); asked.clear()
for code in (wx.WXK_UP, wx.WXK_DOWN):
	spoken.clear(); key = Key(code, control=True); d.onTreeKeyDown(key); assert spoken == ["This item cannot be moved"] and not key.skipped
for command in (d.onRemove, d.onDuplicate, d.onMoveTo, d.onRunNow): command(None)
assert d._store.to_dict() == before and not asked and selected().startswith("Input")
menus = []
def popup(window, menu, position): menus.append([item.GetItemLabel() for item in menu.GetMenuItems()]); return wx.ID_NONE
manager.popup_menu = popup
class Menu:
	def GetItem(self): return tree.GetSelection()
	def GetPoint(self): return wx.Point(0, 0)
d.onTreeContextMenu(Menu()); assert menus[-1] == ["&Add action...", "Edit...", "New category..."], menus

# Add puts an action right after it. Cancelling leaves the input selected
answers[:] = [wx.ID_CANCEL]; d.onAdd(None); assert selected().startswith("Input") and d._store.to_dict() == before and focus[-1] is tree
def typed(text):
	def act(g): g._fields["message"].control.SetValue(text); assert g.onOk(); return wx.ID_OK
	return act
answers[:] = [typed("hello")]; d.onAdd(None)
assert workflow.actions[0].params["message"] == "hello" and len(workflow.actions) == 3 and selected() == "Announce message: hello" and focus[-1] is tree
assert enabled() == ALL - {"run", "moveUp"}, enabled()
spoken.clear(); d.onTreeKeyDown(Key(wx.WXK_UP, control=True)); assert spoken == ["Already at the top"] and shown(workflow)[0].startswith("Input")
d.onMoveDown(None); assert shown(workflow)[2] == selected() == "Announce message: hello"

# in an empty workflow; removing the only action goes back to the input
select(empty); answers[:] = [typed("only")]; d.onAdd(None); assert selected() == "Announce message: only" and enabled() == ALL - {"run", "moveUp", "moveDown"}
answers[:] = [R.YES]; d.onRemove(None); assert selected() == "Input: nothing" and shown(empty) == ["Input: nothing"] and focus[-1] is tree
def places(g): print(g._labels); assert not any("Input" in label for label in g._labels); return wx.ID_CANCEL
d._select(node(workflow.actions[0], outline.ACTION)); answers[:] = [places]; d.onMoveTo(None)

# a block cannot be moved either, and says what it is for
block = Action(type="conditional"); workflow.actions.append(block); spoken.clear(); d._refreshTree(); d._select(outline.Node(outline.SLOT, block, "then"))
d.onTreeKeyDown(Key(wx.WXK_UP, control=True)); d.onEdit(None); assert spoken[-2:] == ["This item cannot be moved", "This block only groups actions. Use Add to put an action in it."]

# the settings of the workflow have no input any more
w = workflow_editor.WorkflowDialog(d, workflow, d._store); keys_unique(w); assert not any("input" in label for label in labels(w)); workflow.inputChain, workflow.inputRequired = ["clipboard"], True
w.nameCtrl.SetValue("Renamed"); assert w.onOk() and (workflow.inputChain, workflow.inputRequired) == (["clipboard"], True); w.Destroy()
print("ALL OK")
