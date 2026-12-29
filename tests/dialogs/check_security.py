"""Security round: what an import reaches, long lists, broken editors, storing typed secrets. Fakes only (harness.py)."""
from harness import *
from keycubes import secrets_dialog as sd, secret_store as ss
from keycubes.model import *
import json
A=lambda t,**k: Action(t,params=k)
VALUES=("s3cr3t-VALUE","typed-VALUE")
manager._starter_offered=True
def fresh(own=None):
	config._store=own or Store(); SettingsDialog._instances.clear(); asked.clear(); spoken.clear(); return manager.KeycubesDialog(frame)
def pack(*wfs): return transfer.parse_pack({"categories":[{"name":"P","workflows":[dict(name=n,actions=a) for n,a in wfs]}]})
act=lambda t,**p: {"type":t,"params":p}
allw=lambda g:(g.onOk(),wx.ID_OK)[-1]
vault.update({"Keycubes/key":VALUES[0],"git:https://github.com":VALUES[0]}); ss.link_secret("hub","git:https://github.com")
print("== a workflow that is already here, transitively, with its secret and its Python")
own=lambda: Store(categories=[Category(name="Mine",workflows=[Workflow(name="Get token",id="abc123",onFailure="deep"),Workflow(name="Deep",id="deep",actions=[A("setVariable",name="t",value="{secret:hub}"),A("runScript",language="python",script="1")])])])
d=fresh(own()); answers[:]=[R.YES,R.NO]; d._importPack(pack(("W",[act("runSubWorkflow",workflowId="abc123")])),"Import"); print(*asked,sep="\n--\n")
assert "1 workflow could do everything" in asked[0] and "P / W" in asked[0]
assert "Mine / Get token\nMine / Deep" in asked[1] and "hub, linked to" in asked[1] and len(d._store.categories)==1
print("== remembered variables"); d=fresh(Store(categories=[Category(name="Mine",workflows=[Workflow(name="Notes",actions=[A("announce",message="{global:notesPath}")])])])); answers[:]=[R.NO]; d._importPack(pack(("W",[act("setVariable",name="notesPath",value="x",remember=True)])),"Import"); print(asked[-1]); assert "Variables of your own workflows that they can change:\nnotesPath" in asked[-1] and len(d._store.categories)==1
print("== existing workflow without secrets"); d=fresh(Store(categories=[Category(name="Mine",workflows=[Workflow(name="Plain",id="p")])])); vault["FAIL"]=""; answers[:]=[R.YES,R.YES]; d._importPack(pack(("W",[act("runSubWorkflow",workflowId="p")])),"Import"); print(asked[-1]); assert "Mine / Plain" in asked[-1] and len(d._store.categories)==2; del vault["FAIL"]
print("== twelve secrets, twelve scripts: lists")
for i in range(12): vault["Keycubes/s%02d"%i]="v"
def lists(g):
	assert type(g).__name__=="NamesQuestionDialog"; describe(g); print(labels(g)); keys_unique(g)
	assert g.GetEscapeId()==wx.ID_NO and g.GetAffirmativeId()==wx.ID_YES and g.GetDefaultItem().GetId()==wx.ID_NO and focus[-1] is g._lists[0]
	print([l.GetStrings() for l in g._lists]); assert not g.hasChanges() and not dialogs.has_unsaved_edits(d)
	pressed=[]; g.Bind(wx.EVT_BUTTON,lambda e:pressed.append(e.GetId()),id=wx.ID_NO)
	k=wx.KeyEvent(wx.wxEVT_CHAR_HOOK); k.SetKeyCode(wx.WXK_ESCAPE); k.SetEventObject(g); g.ProcessEvent(k); assert pressed==[wx.ID_NO]
	for size in ((1366,720),(1092,566),(800,420)):
		dialogs.available_area=lambda w,s=size: wx.Rect(0,0,*s); g.fitToScreen(); s=g.GetSize(); assert s.width<=size[0] and s.height<=size[1],(s,size); ok=g.FindWindow(wx.ID_YES).GetRect(); assert ok.bottom<=g.GetClientSize().height
		assert not g.body.HasScrollbar(wx.HORIZONTAL); print("  ",s,"scrolls" if g.body.HasScrollbar(wx.VERTICAL) else "")
	dialogs.available_area=area
	return result
area=dialogs.available_area
big=lambda: pack(*[("W%02d"%i,[act("runScript",language="powerShell",script="x {secret:s%02d}"%i)]) for i in range(12)])
d=fresh(own()); result=wx.ID_CANCEL; answers[:]=[allw,lists]; d._importPack(big(),"Import"); assert len(d._store.categories)==1
d=fresh(own()); result=wx.ID_YES; answers[:]=[allw,lists,lists]; d._importPack(big(),"Import"); assert len(d._store.categories)==2 and not answers; print(spoken[-1])
print("== a broken editor")
d=fresh(Store(categories=[Category(name="C",workflows=[Workflow(name="W",actions=[A("announce",message="x")])])]))
n=outline.Node(outline.ACTION,d._store.categories[0].workflows[0].actions[0]); before=len(wx.GetTopLevelWindows())
real=action_editor.ActionDialog._buildFields
def boom(self): raise RuntimeError("add-on error")
action_editor.ActionDialog._buildFields=boom; answers[:]=[R.OK]; import io,contextlib
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()): assert d._openEditor(n) is False
assert not dialogs.has_unsaved_edits(d); app.ProcessPendingEvents()
loop=wx.GUIEventLoop()
with wx.EventLoopActivator(loop):
	for _i in range(5): loop.ProcessIdle(); app.ProcessPendingEvents()
left=[w for w in wx.GetTopLevelWindows() if isinstance(w,action_editor.ActionDialog)]; assert not left,left
action_editor.ActionDialog._buildFields=real
bad=A("runSubWorkflow",workflowId=[]); d._store.categories[0].workflows[0].actions.append(bad); answers[:]=[wx.ID_CANCEL]; assert d._openEditor(outline.Node(outline.ACTION,bad)) is False; print(asked[-1])
idle=[]; dialogs.wx.CallLater=lambda *a: idle.append(a); gone=[]; d.DestroyLater=lambda: gone.append(1); d.closeForReload(); assert gone and not idle; d.Destroy(); dialogs._closing=False
print("== typed values: all or none, undone when the import fails")
two=lambda: pack(("W",[act("announce",message="{secret:one} {secret:two}")]))
def typed(m):
	print(m.body.GetChildren()[1].GetLabel().replace("\n"," ")); m._keepValue("one",VALUES[1]); m._keepValue("two",VALUES[1]); fail[0]=True; answers.insert(0,R.OK); assert not m.onOk(); print(asked[-1]); assert "Keycubes/one" not in vault and focus[-1] is m._list and m._selected()=="two"
	fail[0]=False; assert m.onOk(); return wx.ID_OK
fail=[False]; write=cm.write
def flaky(t,*a):
	if fail[0] and t.endswith("two"): raise OSError("refused")
	write(t,*a)
cm.write=flaky
d=fresh(); answers[:]=[R.YES,typed]; d._importPack(two(),"Import"); assert vault["Keycubes/one"]==vault["Keycubes/two"]==VALUES[1]; print(spoken[-1])
for k in ("one","two"): del vault["Keycubes/"+k]
d=fresh(own()); refresh=d._refreshTree
def explode(*a): raise RuntimeError("x")
d._refreshTree=explode; answers[:]=[R.YES,lambda m:(m._keepValue("one",VALUES[1]),allw(m))[-1],R.OK]
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()): d._runImport(lambda: d._importPack(two(),"Import"))
print(asked[-1]); assert "Keycubes/one" not in vault and len(d._store.categories)==1
print("== a cURL command that cannot take another name")
def instead(m): m._instead["k"]="key"; return allw(m)
d=fresh(); answers[:]=[R.YES,instead,R.OK]; d._importPack(pack(("W",[act("webRequest",how="curl",command="curl x.com -H {sec''ret:k}")])),"Import"); print(asked[-1]); print(spoken[-1]); assert "1 secret is still missing" in spoken[-1]
print("== an export that is refused"); 
import base64
class FD:
	def __init__(s,*a,**k): pass
	def __enter__(s): return s
	def __exit__(s,*a): pass
	def GetPath(s): return os.path.join(tmp,"p.json")
	def GetTitle(s): return "FILE"
wx.FileDialog=FD
d=fresh(Store(categories=[Category(name="C",workflows=[Workflow(name="W",actions=[A("aiRequest",apiKey=VALUES[1]),A("announce",message="x"+base64.b64encode(("me:"+VALUES[1]).encode()).decode())])])]))
answers[:]=[allw,lambda g:([g._list.Check(i,VALUES[1] in s) for i,s in enumerate(g._list.GetStrings())],allw(g))[-1],allw,wx.ID_OK,R.OK]; d.onExport(None); print(asked[-1]); assert not os.path.exists(FD().GetPath())
print("== variables only where they are expanded")
wf=Workflow(name="W",actions=[A("runScript",language="python",script="x"),A("announce",message="")]); d=fresh(Store(categories=[Category(name="C",workflows=[wf])])); wf=d._store.categories[0].workflows[0]
for a,on in zip(wf.actions,(False,True)): e=action_editor.ActionDialog(d,a,d._store,wf); assert e.insertVariableButton.IsEnabled() is on and (e._insertionTarget() is not None) is on; e.Destroy()
assert not any(v in t for v in VALUES for t in map(str,spoken+asked)), "a value was spoken or shown"
print("ALL OK")
