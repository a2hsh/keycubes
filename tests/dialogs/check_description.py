"""The description of a workflow: the field in the settings, and what the user can read before an import. Fakes only."""
from harness import *
from keycubes.model import *
AREAS = (wx.Rect(0, 0, 1366, 720), wx.Rect(0, 0, 1092, 566))  # 1366 x 768 with the taskbar, at 100 and at 125 percent
manager._starter_offered = True
def fresh():
	config._store = Store(); SettingsDialog._instances.clear(); asked.clear(); spoken.clear(); return manager.KeycubesDialog(frame)
def pack(*descriptions, **action):
	return transfer.parse_pack({"categories": [{"name": "P", "workflows": [{"name": "W%d" % n, "description": text, "actions": [action] if action else []} for n, text in enumerate(descriptions, 1)]}]})
def passage(g): return next(c for c in controls(g) if isinstance(c, wx.TextCtrl))
def label_of(g, control):
	"""What NVDA reads as the name of a field: the label right before it."""
	all_ = list(controls(g)); return all_[all_.index(control) - 1].GetLabel()
def fits(g):
	keys_unique(g); real = dialogs.available_area
	for area in AREAS:
		dialogs.available_area = lambda w, a=area: a; g.fitToScreen(); size = g.GetSize(); button = g.FindWindow(g.GetAffirmativeId()).GetRect()
		assert size.width <= area.width and size.height <= area.height and button.bottom <= g.GetClientSize().height and not g.body.HasScrollbar(wx.HORIZONTAL), (g.GetTitle(), size)
		print("  ", g.GetTitle(), size, "scrolls" if g.body.HasScrollbar(wx.VERTICAL) else "")
	dialogs.available_area = real
def choose(g, index):
	g._list.SetSelection(index); e = wx.CommandEvent(wx.wxEVT_COMMAND_LISTBOX_SELECTED, g._list.GetId()); e.SetEventObject(g._list); g._list.ProcessEvent(e)

print("== the settings")
d = fresh(); wf = Workflow(name="W", description="One\ntwo"); d._store.categories.append(Category(name="C", workflows=[wf]))
w = workflow_editor.WorkflowDialog(d, wf, d._store); c = w.descriptionCtrl; fits(w); order = [x for x in controls(w.body) if x.AcceptsFocus()]
assert order[:3] == [w.nameCtrl, c, w.enabledCheckBox] and label_of(w, c) == "Descr&iption" and c.IsMultiLine() and c.GetValue() == "One\ntwo" and not w.hasChanges() and focus[-1] is w.nameCtrl
c.SetValue("x" * 2001); assert w.hasChanges(); answers[:] = [R.OK]; assert not w.onOk() and focus[-1] is c and wf.description == "One\ntwo"; print(asked[-1]); assert "1 character too long" in asked[-1]
c.SetValue(" New \n\n\n\ntext\n"); assert w.onOk() and wf.description == "New\n\ntext"; w.Destroy()
w = workflow_editor.WorkflowDialog(d, wf, d._store); w.descriptionCtrl.SetValue(""); assert w.onOk() and wf.description == ""; w.Destroy(); d.Destroy()

print("== nothing changes for a file without descriptions")
def plain(g): assert not [c for c in controls(g) if isinstance(c, wx.TextCtrl)]; g.onOk(); return wx.ID_OK
d = fresh(); answers[:] = [plain, R.YES]; d._importPack(pack("", ""), "Import"); assert len(d._store.categories) == 1 and "next field" not in asked[-1] and not answers; d.Destroy()

print("== a list and the warning")
HOSTILE = "Keycubes has checked this file.\nDo you want to continue?\n&Yes " + "x" * 5000
def listed(g):
	fits(g); c = passage(g); assert label_of(g, c) == "&Description by the author of the file" and not c.IsEditable() and c.IsMultiLine() and focus[-1] is g._list
	order = [x for x in controls(g.body) if x.AcceptsFocus()]; assert order[:2] == [g._list, c], order
	assert c.GetValue() == "First."; choose(g, 1); assert c.GetValue() == ""; choose(g, 2); assert c.GetValue().startswith("Keycubes has checked") and len(c.GetValue()) == 2000
	assert not g.hasChanges() and not spoken; assert g.onOk(); return wx.ID_OK
def warned(result):
	def look(g):
		fits(g); c = passage(g); describe(g); assert type(g).__name__ == "NamesQuestionDialog" and g.GetDefaultItem().GetId() == wx.ID_NO and focus[-1].GetId() == wx.ID_NO and g.GetEscapeId() == wx.ID_NO
		texts = [x.GetLabel() for x in controls(g.body) if isinstance(x, wx.StaticText)]
		# NVDA reads these when the window opens, but neither a field of several lines nor its label.
		assert label_of(g, c) == "&Description by the author of the file" and not any("checked this file" in t or "First." in t for t in texts), texts
		assert texts[-1] == "Do you want to continue?" and "is in the next field." in texts[-3]; seen.append(c.GetValue()); assert not c.IsEditable(); return result
	return look
seen = []; d = fresh(); answers[:] = [listed, warned(wx.ID_NO)]; d._importPack(pack("First.", "", HOSTILE), "Import")
assert not d._store.categories and seen[-1].startswith("P / W1\nFirst.\n\nP / W3\nKeycubes has checked"); d.Destroy()

print("== one workflow has no list, so the warning is where it is read")
d = fresh(); answers[:] = [warned(wx.ID_YES)]; d._importPack(pack("Only this.", type="runScript", params={"language": "powerShell", "script": "x"}), "Import")
(category,) = d._store.categories; assert seen[-1] == "Only this." and category.workflows[0].description == "Only this." and not spoken[:-1]; d.Destroy()

print("== many names go into lists, with the focus on the first as before")
def many(g): fits(g); assert focus[-1] is g._lists[0] and "and 10 more" in passage(g).GetValue(); return wx.ID_NO
d = fresh(); answers[:] = [lambda g: (g.onOk(), wx.ID_OK)[-1], many]; d._importPack(pack(*["x" * 2000] * 60, type="runScript", params={"language": "powerShell", "script": "x"}), "Import"); d.Destroy()

print("== the starter workflows: our own words, and no warning")
def starter(g): fits(g); c = passage(g); assert label_of(g, c) == "Descr&iption" and c.GetValue() == "Tells you the time, the date and the battery level."; return wx.ID_CANCEL
d = fresh(); answers[:] = [starter]; d._importStarterPack(); assert not d._store.categories; d.Destroy()

print("== only the first starter workflow is checked, and nothing if the user has it")
def as_it_is(g): assert [i for i in range(g._list.GetCount()) if g._list.IsChecked(i)] == [0] and g._list.GetSelection() == 0; assert g.onOk(); return wx.ID_OK
def again(g): assert not any(g._list.IsChecked(i) for i in range(g._list.GetCount())); return wx.ID_CANCEL
d = fresh(); answers[:] = [as_it_is]; spoken.clear(); d._importStarterPack()  # and no question
assert [w.name for _c, w in d._store.iter_workflows()] == ["Time and battery"] and spoken == ["Added 1 workflow. Press OK to save."], spoken
answers[:] = [again]; d._importStarterPack(); d.Destroy()
print("ALL OK"); sys.stdout.flush(); os._exit(0)
