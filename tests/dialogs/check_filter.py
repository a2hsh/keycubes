"""The filter of the manager: what the tree shows, and every command while the filter is on."""
from harness import *
from keycubes.model import *

def say(text): return Action(type="announce", params={"message": text})
def workflow(name, *actions): return Workflow(name=name, enabled=True, actions=list(actions))
manager._starter_offered = True
config._store = Store(categories=[
	Category(name="Email", workflows=[workflow("Reply", say("hello"), say("bye"), say("hello again")), workflow("Archive"), workflow("Forward", say("bye"))]),
	Category(name="Notes", workflows=[workflow("New note", say("hello"))])])
d = manager.KeycubesDialog(frame); keys_unique(d); print(labels(d))
tree, store = d._tree, d._store
email, notes = store.categories
reply, archive, forward = email.workflows
C, W, A, I = outline.CATEGORY, outline.WORKFLOW, outline.ACTION, outline.INPUT
def node(kind, obj): return outline.Node(kind, obj)
def selected(): return tree.GetItemText(tree.GetSelection())
def shown(item=None):
	"""The tree as nested lists. Opens nothing: "+" marks a closed item."""
	item, found = item or tree.GetRootItem(), []
	child, cookie = tree.GetFirstChild(item)
	while child.IsOk():
		text = tree.GetItemText(child).split(",")[0].replace("Announce message: ", "")
		inside = shown(child) if tree.IsExpanded(child) else "+" if tree.ItemHasChildren(child) else ""
		found.append((text, inside) if inside else text)
		child, cookie = tree.GetNextChild(item, cookie)
	return found
def type_in(text): focus.append(d._filterCtrl); d._filterCtrl.SetValue(text); assert focus[-1] is d._filterCtrl
def pick(kind, obj): d._select(node(kind, obj))
def said(): text = spoken[:]; spoken.clear(); return text
def check(expected, at): print(shown(), "|", selected()); assert shown() == expected and selected() == at, (expected, at)
class Key:
	def __init__(self, code, control=False): self.code, self.control, self.skipped = code, control, False
	def GetKeyCode(self): return self.code
	def GetModifiers(self): return wx.MOD_CONTROL if self.control else wx.MOD_NONE
	def Skip(self): self.skipped = True
def press(code): key = Key(code); d._onCharHook(key); return not key.skipped

# matches with what is around them; a match is closed, with everything in it
assert focus[-1] is tree and shown() == [("Email", "+"), ("Notes", "+")]
type_in("HELLO"); check([("Email", [("Reply", ["hello", "hello again"])]), ("Notes", [("New note", ["hello"])])], "Email, 3 workflows")
assert d._matches.workflows == 2
type_in("note"); check([("Notes", "+")], "Notes, 1 workflow"); tree.Expand(tree.GetSelection()); check([("Notes", [("New note", "+")])], "Notes, 1 workflow")
type_in("bye email"); check([("Email", [("Reply", ["bye"]), ("Forward", ["bye"])])], "Email, 3 workflows")
type_in("  "); check([("Email", "+"), ("Notes", "+")], "Email, 3 workflows")

# Enter and Down Arrow go to the first match, Escape clears
type_in("again"); assert press(wx.WXK_DOWN) and focus[-1] is tree and selected() == "Announce message: hello again"
type_in("bye"); assert press(wx.WXK_RETURN) and focus[-1] is tree and selected() == "Announce message: bye"
assert not press(wx.WXK_ESCAPE)  # closes the manager from anywhere else
type_in("zz"); assert not tree.GetSelection().IsOk() and press(wx.WXK_RETURN) and said() == ["No matches"] and focus[-1] is d._filterCtrl
assert press(wx.WXK_ESCAPE) and d._filterCtrl.GetValue() == "" and selected() == "Announce message: bye" and not press(wx.WXK_ESCAPE)
focus.append(d._filterCtrl); assert press(wx.WXK_DOWN) and focus[-1] is tree and selected() == "Announce message: bye"

# moving goes by the real order, and says where the item is if the tree looks the same
pick(A, reply.actions[2]); type_in("hello"); said()
again = reply.actions[2]
d.onMoveUp(None); assert reply.actions[1] is again and said() == ["Before Announce message: bye"] and selected() == "Announce message: hello again" and focus[-1] is tree
d.onMoveUp(None); assert reply.actions[0] is again and said() == []
check([("Email", [("Reply", ["hello again", "hello"])]), ("Notes", [("New note", ["hello"])])], "Announce message: hello again")
d.onMoveUp(None); assert said() == ["Already at the top"]
d.onMoveDown(None); d.onMoveDown(None); assert said() == ["After Announce message: bye"] and reply.actions[2] is again

# what is added or changed stays, also if it does not match
def typed(text):
	def act(g): g._fields["message"].control.SetValue(text); assert g.onOk(); return wx.ID_OK
	return act
pick(A, again); answers[:] = [typed("other")]; d.onEdit(None)
check([("Email", [("Reply", ["hello", "other"])]), ("Notes", [("New note", ["hello"])])], "Announce message: other")
answers[:] = [typed("new")]; d.onAdd(None); assert selected() == "Announce message: new" and shown()[0] == ("Email", [("Reply", ["hello", "other", "new"])])
d.onDuplicate(None); assert said() and shown()[0] == ("Email", [("Reply", ["hello", "other", "new", "new"])])
answers[:] = [wx.ID_CANCEL]; d.onAdd(None); assert selected() == "Announce message: new" and len(reply.actions) == 5
# Remove goes to a neighbour that is visible
answers[:] = [R.YES] * 4
for expected in ("new", "other", "hello"): d.onRemove(None); assert selected() == "Announce message: " + expected, selected()
d.onRemove(None); check([("Email", [("Reply")]), ("Notes", [("New note", ["hello"])])], "Reply"); assert [a.params["message"] for a in reply.actions] == ["bye"]
# a hidden place appears with what is moved there, but not with the rest of its content
pick(A, notes.workflows[0].actions[0]); said()
answers[:] = [lambda g: (g._list.SetSelection(g._labels.index("Email / Forward")), g.onOk(), wx.ID_OK)[-1]]; d.onMoveTo(None)
check([("Email", [("Reply"), ("Forward", ["hello"])]), ("Notes", ["New note"])], "Announce message: hello"); print(said())
pick(W, forward); d.onMoveUp(None); assert said() == ["Before Archive"] and email.workflows == [reply, forward, archive]
answers[:] = [lambda g: (g.nameCtrl.SetValue("Travel"), g.onOk(), wx.ID_OK)[-1]]; d.onNewCategory(None); assert selected() == "Travel, 0 workflows"

# no matches: New category works, and is what Enter then goes to
type_in("zz"); assert {n for n, b in d._buttons.items() if b.IsEnabled()} == {"newCategory", "more", "help"}
answers[:] = [lambda g: (g.nameCtrl.SetValue("Work"), g.onOk(), wx.ID_OK)[-1]]; d.onNewCategory(None); check(["Work"], "Work, 0 workflows")
focus.append(d._filterCtrl); assert press(wx.WXK_RETURN) and focus[-1] is tree and selected() == "Work, 0 workflows"
type_in(""); assert [c if isinstance(c, str) else c[0] for c in shown()] == ["Email", "Notes", "Travel", "Work"] and selected() == "Work, 0 workflows"

# the item the user was on comes back, with what was open; also after visiting the empty tree
pick(I, forward); before = shown()
for text in ("zz", "archive"): type_in(text); assert selected() != "Input: nothing" if text != "zz" else True
type_in(""); assert shown() == before and selected() == "Input: nothing"
type_in("zz"); d._onTreeFocus(Key(0)); type_in(""); assert shown() == before and selected() == "Input: nothing"

# too many matches to open them all: they are inside, and Enter still finds the first
manager._MOST_OPENED = 1
type_in("e bye"); assert press(wx.WXK_RETURN) and selected() == "Announce message: bye"; print(shown())
type_in("")
# the filter is not a change
canceled = d._store.to_dict(); config._store = Store.from_dict(canceled); d.Destroy(); SettingsDialog._instances.clear(); d = manager.KeycubesDialog(frame)
d._filterCtrl.SetValue("bye"); assert not d._hasChanges(); answers.clear(); d.onCancel(None)
print("ALL OK")
