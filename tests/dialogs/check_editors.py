"""Review round: small displays, following the focus, closing, clashes, references, More, starter pack."""
from harness import *
from keycubes.model import *
from keycubes.actions import all_actions
from keycubes import history
A=lambda t,**k: Action(type=t, **k)
def ev(c,kind=wx.wxEVT_COMMAND_CHOICE_SELECTED):
	e=wx.CommandEvent(kind,c.GetId()); e.SetEventObject(c); c.ProcessEvent(e)
def pick(dlg, tid):
	tree=dlg.typeTree; it,ck=tree.GetFirstChild(tree.GetRootItem())
	while it.IsOk():
		l,c2=tree.GetFirstChild(it)
		while l.IsOk():
			if tree.GetItemData(l).id==tid: tree.SelectItem(l); return
			l,c2=tree.GetNextChild(it,c2)
		it,ck=tree.GetNextChild(tree.GetRootItem(),ck)
def store2():
	t=Workflow(name="Target"); u=Workflow(name="User",onFailure=t.id,actions=[A("runSubWorkflow",params={"workflowId":t.id})])
	return Store(categories=[Category(name="C",workflows=[u,t]),Category(name="Word",apps=["winword"],workflows=[Workflow(name="First",enabled=True,shortcut="a")]),Category(name="Excel",apps=["excel"],workflows=[Workflow(name="Second",enabled=True,shortcut="a")])])
real_area=dialogs.available_area
print("PPI",wx.ScreenDC().GetPPI())
# 1366x768 with the 48 px taskbar; at 125 % the same display holds 1/1.25 of the units
AREAS={"100%":wx.Rect(0,0,1366,720),"125%":wx.Rect(0,0,1092,566)}
def visible(dlg,c):
	b=dlg.body; r=c.GetScreenRect(); p=b.ClientToScreen(wx.Point(0,0)); s=b.GetClientSize()
	# wx reports the position of the client area, inside a border of 2 pixels
	return r.y>=p.y and (r.bottom<=p.y+s.height+3 or r.height>s.height) and r.x>=p.x-1
def check(dlg,area,name):
	keys_unique(dlg)
	size=dlg.GetSize(); pos=dlg.GetPosition()
	assert size.height<=area.height and size.width<=area.width,(name,size)
	dialogs.keep_on_screen(dlg); pos=dlg.GetPosition()  # it was centred on the real display
	assert area.Contains(pos) and pos.y+size.height<=area.y+area.height,(name,pos,size)
	ok=dlg.FindWindow(wx.ID_OK); r=ok.GetRect(); cs=dlg.GetClientSize()
	assert r.bottom<=cs.height and r.right<=cs.width,(name,"OK hidden",r,cs)
	hs=dlg.body.HasScrollbar(wx.HORIZONTAL); 
	for c in list(controls(dlg.body))+list(reversed(list(controls(dlg.body)))):
		if c.IsShown() and c.GetParent().IsShown() and isinstance(c,(wx.TextCtrl,wx.Choice,wx.CheckBox,wx.Button,wx.ComboBox,wx.ListBox,wx.TreeCtrl)):
			dlg.body.ProcessEvent(wx.ChildFocusEvent(c)); assert visible(dlg,c),(name,type(c),c.GetScreenRect(),dlg.body.GetScreenRect())
	return "%s %dx%d%s%s"%(name,size.width,size.height," v-scroll" if dlg.body.HasScrollbar(wx.VERTICAL) else ""," H-SCROLL" if hs else "")
for label,area in list(AREAS.items())+[("real",None)]:
	dialogs.available_area=(lambda w,a=area:a) if area else real_area
	area=area or real_area(frame)
	config._store=store2()
	d=manager.KeycubesDialog(frame); s=d.GetSize(); print("==",label,area.GetSize(),"MANAGER",s,"tree",d._tree.GetSize())
	assert s.height<=area.height; keys_unique(d)
	ok=d.FindWindow(wx.ID_OK); assert ok.GetRect().bottom<=d.GetClientSize().height; assert all(b.GetRect().bottom<ok.GetRect().y for b in d._buttons.values())
	wf=d._store.categories[0].workflows[0]
	w=workflow_editor.WorkflowDialog(d,wf,d._store); print(check(w,area,"workflow")); w.Destroy()
	c=workflow_editor.CategoryDialog(d,d._store.categories[0]); print(check(c,area,"category")); c.Destroy()
	i=workflow_editor.InputDialog(d,wf); print(check(i,area,"input")); i.Destroy()
	a=action_editor.ActionDialog(d,wf.actions[0],d._store,wf); out=[]
	assert len(a._types)==len(all_actions())-2
	for a._wantsMore in (True,False):
		for t in a._types: pick(a,t.id); assert a._type is t and a.morePanel.IsShown() is a._wantsMore; out.append((a.GetSize().height,check(a,area,t.id+" +"*a._wantsMore)))
	print([x for _h,x in sorted(out,reverse=True)[:8]]); assert not any("H-SCROLL" in x for _h,x in out) ; pick(a,"wait"); print(check(a,area,"back to delay")); a.Destroy()
	f=dialogs.FormDialog(d,"t",[("Question %d"%i,"") for i in range(30)]); print(check(f,area,"form30")); f.Destroy()
	for g in (dialogs.CheckListDialog(d,"t","&Items",["a"]*40,range(40)),dialogs.PickDialog(d,"t","&Move to",["a"]*40)): print(check(g,area,type(g).__name__)); g.Destroy()
	d.Destroy(); SettingsDialog._instances.clear()
dialogs.available_area=real_area
# suggestions
config._store=store2(); d=manager.KeycubesDialog(frame); wf=d._store.categories[0].workflows[0]
w=workflow_editor.WorkflowDialog(d,wf,d._store); assert not w.hasChanges()
seen=[]
for i in range(len(w._triggers)): w.triggerChoice.SetSelection(i); ev(w.triggerChoice); seen.append((w._trigger(),w.minutesCtrl.GetValue(),[n for n in ("profile","minutes","time","from","to","days") if getattr(w,n+"Ctrl").IsEnabled()]))
print(*seen,sep="\n")
w.triggerChoice.SetSelection(3); ev(w.triggerChoice); w.minutesCtrl.SetValue("7"); w.triggerChoice.SetSelection(4); ev(w.triggerChoice); assert w.minutesCtrl.GetValue()=="7"
assert w.hasChanges(); w.triggerChoice.SetSelection(5); ev(w.triggerChoice); answers[:]=[R.OK]; assert not w.onOk(); print(asked[-1]); assert focus[-1] is w.timeCtrl
w.timeCtrl.SetValue("7:30"); w.daysCtrl.SetValue("sun-thu"); print(w.failureChoice.GetStrings(), w.failureChoice.GetStringSelection()); assert w.onOk(); print(wf.triggerType,wf.triggerParams,bool(wf.onFailure))
w.failureChoice.SetSelection(0); w.triggerChoice.SetSelection(6); ev(w.triggerChoice); assert w.onOk(); assert (wf.onFailure,wf.triggerType,wf.triggerParams)==("","clipboard",{}); wf.onFailure="gone"; w=workflow_editor.WorkflowDialog(d,wf,d._store); print(w.failureChoice.GetStringSelection()); assert w.onOk() and wf.onFailure=="gone"
# failure variables
tgt=d._store.categories[0].workflows[1]; act=A("announce"); tgt.actions.append(act); wf.onFailure=tgt.id
print([g for g in action_editor.ActionDialog(d,act,d._store,tgt)._variableGroups() if g[0]=="Failure"]); assert not [g for g in action_editor.ActionDialog(d,wf.actions[0],d._store,wf)._variableGroups() if g[0]=="Failure"]
# move into a clash, both answers; category apps
def node(name): return next(n for n,_p in outline.walk(d._store) if getattr(n.obj,"name",None)==name)
for keep in (R.YES,R.NO):
	d._store=store2(); d._refreshTree(); d._select(node("Second")); asked.clear(); spoken.clear()
	answers[:]=[lambda g:(g._list.SetSelection(1),g.onOk(),wx.ID_OK)[-1],keep]; d.onMoveTo(None); print(asked[-1],spoken,[(w.name,w.shortcut) for _c,w in d._store.iter_workflows()])
def apps(g): g.appsCtrl.SetValue("excel\nwinword"); assert g.onOk(); return wx.ID_OK
d._store=store2(); d._refreshTree(); d._select(node("Word")); answers[:]=[apps,R.YES]; d.onEdit(None); print(asked[-1],spoken[-1],[(w.name,w.shortcut) for _c,w in d._store.iter_workflows()])
# two owners at once
new=Workflow(name="New",enabled=True); d._store=store2(); d._store.categories.append(Category(name="Office",apps=["winword","excel"],workflows=[new])); w=workflow_editor.WorkflowDialog(d,new,d._store); w._shortcut="a"; answers[:]=[R.YES]; assert w.onOk(); print(asked[-1]); assert d._store.shortcut_owners(new,"a")==[]
# removal
d._refreshTree(); d._select(node("Target")); answers[:]=[R.NO]; d.onRemove(None); print(asked[-1])
# duplicate action
x=A("transformText",params={"text":"x"},outputName="transformTextOutput"); node("User").obj.actions.append(x); d._refreshTree(); d._select(next(n for n,_p in outline.walk(d._store) if n.obj is x)); d.onDuplicate(None); print(spoken[-1])
# More menu
menus=[]
def popup(w,m,p): menus.append([i.GetItemLabel() for i in m.GetMenuItems()]); return m.GetMenuItems()[choice].GetId() if choice is not None else wx.ID_NONE
manager.popup_menu=popup; shown=[]; sys.modules["ui"].browseableMessage=lambda *a,**k: shown.append((a,k))
choice=5; click(d,d._buttons["more"]); print(menus[-1],shown)
# starter pack through the menu
answers[:]=[lambda g:(print(g._list.GetStrings()),g._onSetAll(True),g.onOk(),wx.ID_OK)[-1],lambda g:(print(g.GetTitle(),[labels(g)]),g.onOk(),wx.ID_OK)[-1]]
answers.append(lambda g:(g.onOk(),wx.ID_OK)[-1])  # the missing ai-key: left for later
n=len(d._store.categories); choice=2; asked.clear(); click(d,d._buttons["more"]); print(asked,spoken[-1],len(d._store.categories)-n)
# export with references, include / leave / cancel
class FD:
	path=os.path.join(tmp,"p.json")
	def __init__(s,*a,**k): pass
	def __enter__(s): return s
	def __exit__(s,*a): pass
	def GetPath(s): return s.path
	def GetTitle(s): return "FILE"
wx.FileDialog=FD
d._store=store2(); d._refreshTree(); import json
only=lambda g:([g._list.Check(i,i==0) for i in range(g._list.GetCount())],g.onOk(),wx.ID_OK)[-1]
answers[:]=[only,R.YES,wx.ID_OK]; asked.clear(); d.onExport(None); print(asked,spoken[-1]); assert len(json.load(open(FD.path,encoding="utf-8"))["categories"][0]["workflows"])==2
answers[:]=[only,R.NO,wx.ID_OK]; d.onExport(None); assert len(json.load(open(FD.path,encoding="utf-8"))["categories"][0]["workflows"])==1
answers[:]=[only,R.CANCEL]; d.onExport(None); print(spoken[-1])
# failed save, then Don't save
config._store=orig=store2(); d.Destroy(); SettingsDialog._instances.clear(); d=manager.KeycubesDialog(frame); d._store.categories[0].name="Edited"; canWrite[0]=False; answers[:]=[R.OK]; d.onOk(None); assert config.get_store() is orig and orig.categories[0].name!="Edited"; answers[:]=[R.NO]; d.onCancel(None); assert config.get_store() is orig; canWrite[0]=True
# empty store: offered once
SettingsDialog._instances.clear(); app.ProcessPendingEvents(); print("asked before", manager._starter_offered)
config._store=Store(); d=manager.KeycubesDialog(frame); answers[:]=[R.NO]; asked.clear(); app.ProcessPendingEvents(); print(asked); assert manager._starter_offered and not answers
d.Destroy(); SettingsDialog._instances.clear(); d=manager.KeycubesDialog(frame); asked.clear(); app.ProcessPendingEvents(); assert not asked
manager.popup_menu=popup; choice=None
class E:
	def GetItem(s): return d._tree.GetSelection()
	def GetPoint(s): return wx.Point(0,0)
d.onTreeContextMenu(E()); print(menus[-1])
# Closing on reload goes through Close(True), never EndModal: NVDA's MessageDialog cleans up in
# its close handler, and wxDialogBase::OnCloseWindow ends a plain modal dialog with ID_CANCEL.
editor=workflow_editor.CategoryDialog(d,Category(name="x")); closed=[]
editor.Bind(wx.EVT_CLOSE,lambda e:(closed.append(e.CanVeto()),e.Skip()))
editor.IsModal=lambda:True; editor.EndModal=forbid
dialogs._modal_depth=1; dialogs.wx.CallLater=lambda *a: None; dialogs.close_when_idle(d)
assert closed==[False], closed
dialogs._closing=False; dialogs._modal_depth=0
print("ALL OK")
