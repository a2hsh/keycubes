"""Secrets: the dialogs, import, export, Insert variable. Credential functions are fakes (harness.py)."""
from harness import *
from keycubes import secrets_dialog as sd, secret_store as ss
from keycubes.model import *
import json
A=lambda t,**k: Action(type=t, **k)
VALUES=("s3cr3t-VALUE","tok3n-VALUE","typed-VALUE")
real_err=dialogs.show_error
vault.update({"Keycubes/alpha":VALUES[0],"Keycubes/Beta":VALUES[0],"git:https://github.com":VALUES[1],"Zoom/bin":ValueError("x"),"App & Co":VALUES[1]}); users["git:https://github.com"]="me"
def store():
	return Store(categories=[Category(name="C",workflows=[Workflow(name="W",actions=[A("conditional",children={"then":[A("aiRequest",params={"apiKey":"{secret:ALPHA}"})]})])])])
failed=[]; _hook=sys.excepthook
sys.excepthook=lambda *a: (failed.append(a[1]),_hook(*a))
config._store=store(); d=manager.KeycubesDialog(frame)
def cmd(kind,c):
	e=wx.CommandEvent(kind,c.GetId()); e.SetEventObject(c); c.ProcessEvent(e)
class Key:
	def __init__(s,c): s.c=c; s.skipped=False
	def GetKeyCode(s): return s.c
	def Skip(s): s.skipped=True
def flush(): return spoken[-1]
# open through More
menu=[]
def popup(w,m,p): menu[:]=[i.GetItemLabel() for i in m.GetMenuItems()]; return m.GetMenuItems()[3].GetId()
manager.popup_menu=popup
def session(g):
	describe(g); print(sorted(keys_unique(g))); print(labels(g)[0]); print(g._list.GetStrings()); assert not g.hasChanges()
	assert g.GetEscapeId()==wx.ID_CLOSE and g.FindWindow(wx.ID_CANCEL) is None and focus[-1] is g._list, focus[-1]
	# Escape and Close both end it
	# wxDialogBase ends the dialog for its escape button (dlgcmn.cpp, OnButton); a hidden one only hides.
	pressed=[]; g.Bind(wx.EVT_BUTTON,lambda e:(pressed.append(e.GetId()),e.Skip()),id=wx.ID_CLOSE)
	k=wx.KeyEvent(wx.wxEVT_CHAR_HOOK); k.SetKeyCode(wx.WXK_ESCAPE); k.SetEventObject(g); g.ProcessEvent(k); assert pressed==[wx.ID_CLOSE]
	# add: errors keep it open
	def add(a):
		describe(a); keys_unique(a); assert focus[-1] is a.nameCtrl
		answers.insert(0,R.OK); assert not a.onOk(); print(asked[-1]); assert focus[-1] is a.nameCtrl
		a.nameCtrl.SetValue("a:b"); answers.insert(0,R.OK); assert not a.onOk(); print(asked[-1])
		a.nameCtrl.SetValue("new"); answers.insert(0,R.OK); assert not a.onOk(); print(asked[-1]); assert focus[-1] is a.valueCtrl
		h=a.valueCtrl.GetHandle(); pw=lambda: ctypes.windll.user32.GetWindowLongW(h,-16)&0x20
		a.valueCtrl.SetValue(VALUES[2]); assert pw() and not a.showCheckBox.GetValue()
		a.showCheckBox.SetValue(True); cmd(wx.wxEVT_COMMAND_CHECKBOX_CLICKED,a.showCheckBox); assert not pw()
		a.showCheckBox.SetValue(False); cmd(wx.wxEVT_COMMAND_CHECKBOX_CLICKED,a.showCheckBox); assert pw() and a.valueCtrl.GetValue()==VALUES[2]
		a.nameCtrl.SetValue("ALPHA"); answers.insert(0,R.NO); assert not a.onOk(); print(asked[-1]); assert vault["Keycubes/alpha"]==VALUES[0]
		a.nameCtrl.SetValue("new"); assert a.onOk() and not a.replaced; return wx.ID_OK
	answers[:]=[add]; click(g,g._addButton); print(flush()); assert g._selected().name=="new" and vault["Keycubes/new"]==VALUES[2] and focus[-1] is g._list
	def again(a): a.nameCtrl.SetValue("beta"); a.valueCtrl.SetValue("x"); answers.insert(0,R.YES); assert a.onOk(); return wx.ID_OK
	answers[:]=[again]; click(g,g._addButton); print(flush()); assert vault["Keycubes/Beta"]=="x" and g._selected().name=="Beta"
	# replace, through Enter
	def value(a): print(a.GetTitle(),labels(a)); keys_unique(a); assert focus[-1] is a.valueCtrl; a.valueCtrl.SetValue("y"); assert a.onOk(); return wx.ID_OK
	answers[:]=[value]; g._onCharHook(Key(wx.WXK_RETURN)); print(flush()); assert vault["Keycubes/Beta"]=="y"
	# link
	def link(l):
		describe(l); keys_unique(l); print(l.credentialList.GetStrings(),repr(l.nameCtrl.GetValue()))
		l.filterCtrl.SetValue("zzz"); assert not l._shown and l.nameCtrl.GetValue()==""; focus.append(l.filterCtrl); l._onCharHook(Key(13)); print(flush()); assert not l.onOk()
		l.filterCtrl.SetValue("ME"); print(l.credentialList.GetStrings(),l.nameCtrl.GetValue()); l._onCharHook(Key(13)); assert focus[-1] is l.credentialList
		l.nameCtrl.SetValue("Mine"); l.filterCtrl.SetValue(""); assert l._selected().target.startswith("git") and l.nameCtrl.GetValue()=="Mine"
		l.credentialList.SetSelection(2); answers.insert(0,R.OK); assert not l.onOk(); print(asked[-1]); assert focus[-1] is l.credentialList
		l.nameCtrl.SetValue("BETA"); answers.insert(0,R.OK); assert not l.onOk(); print(asked[-1]); assert focus[-1] is l.nameCtrl
		l.nameCtrl.SetValue("Mine"); l.credentialList.SetSelection(1); answers.insert(0,R.NO); assert not l.onOk(); print(asked[-1]); assert not ss.find("mine")
		answers.insert(0,R.YES); assert l.onOk(); return wx.ID_OK
	answers[:]=[link]; click(g,g._linkButton); print(flush(),g._list.GetStrings()); assert g._selected().target and not g._replaceButton.IsEnabled() and g._removeButton.IsEnabled()
	g._onCharHook(Key(13)); print(flush())
	def linked(a): a.nameCtrl.SetValue("mine"); a.valueCtrl.SetValue("x"); answers.insert(0,R.OK); assert not a.onOk(); print(asked[-1]); return wx.ID_CANCEL
	answers[:]=[linked]; click(g,g._addButton)
	# remove: a link in the middle, one that is used, then all
	g._reload(select="mine"); i=g._list.GetSelection(); answers[:]=[R.YES]; focus.append(g._list); g._onCharHook(Key(wx.WXK_DELETE)); print(asked[-1],"|",flush()); assert vault["git:https://github.com"]==VALUES[1] and g._list.GetSelection()==i and g._selected().name=="new"
	g._reload(select="alpha"); answers[:]=[R.NO]; g.onRemove(None); print(asked[-1]); assert len(g._secrets)==3
	for _i in range(3): answers[:]=[R.YES]; click(g,g._removeButton)
	assert not g._secrets and focus[-1] is g._addButton and not g._removeButton.IsEnabled() and not g._replaceButton.IsEnabled(); print(flush())
	g._onCharHook(Key(13))
	vault["FAIL"]=""; answers[:]=[R.OK]; g.onLink(None); print(asked[-1]); del vault["FAIL"]
	for t in [t for t in vault]:
		pass
	keep=dict(vault); vault.clear(); answers[:]=[R.OK]; g.onLink(None); print(asked[-1]); vault.update(keep)
	return wx.ID_CANCEL
asked.clear(); answers[:]=[session]; click(d,d._buttons["more"]); print(menu); assert not d._hasChanges()
vault["FAIL"]=""; answers[:]=[R.OK]; click(d,d._buttons["more"]); print(asked[-1]); del vault["FAIL"]
# insert variable
ss.set_secret("a&b","v"); ss.link_secret("Hub","git:https://github.com")
wf=d._store.categories[0].workflows[0]; act=A("announce",params={"message":""}); wf.actions.append(act)
a=action_editor.ActionDialog(d,act,d._store,wf); print([x for x in a._variableGroups() if x[0]=="Secrets"])
def pop(w,m,p):
	sub=next(i.GetSubMenu() for i in m.GetMenuItems() if i.GetItemLabelText()=="Secrets"); print([i.GetItemLabel() for i in sub.GetMenuItems()]); return next(i for i in sub.GetMenuItems() if "Hub" in i.GetItemLabel()).GetId()
action_editor.popup_menu=pop; a._onInsertVariable(None); print(a._fields["message"].control.GetValue()); assert a._fields["message"].control.GetValue()=="{secret:Hub}"
vault["FAIL"]=""; import io,contextlib
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()): assert not [x for x in a._variableGroups() if x[0]=="Secrets"]
del vault["FAIL"]; a.Destroy(); wf.actions.pop()
# import
def pack(): return transfer.parse_pack({"categories":[{"name":"P","workflows":[{"name":"I","enabled":True,"actions":[
	{"type":"aiRequest","params":{"apiKey":"{secret:hub}","prompt":"{secret:one} {secret:two}","system":"%%q%%"}},
	{"type":"conditional","params":{},"children":{"then":[{"type":"announce","params":{"message":"{secret:three}"}}]}}]}]}],
	"importQuestions":[{"token":"q","prompt":"Q","default":"{secret:A&B}"}]})
n=len(d._store.categories)
yes=lambda g: (g.onOk(),wx.ID_OK)[-1]
all_of_them=lambda g: (g._onSetAll(True),yes(g))[-1]
answers[:]=[R.YES,yes,R.NO]; asked.clear(); d._importPack(pack(),"Import workflows"); print(asked); assert len(d._store.categories)==n and not answers
def miss(m):
	describe(m); keys_unique(m); print(labels(m)[0],m._list.GetStrings()); assert focus[-1] is m._list and not m._laterButton.IsEnabled()
	def big(v): v.valueCtrl.SetValue("x"*3000); answers.insert(0,R.OK); assert not v.onOk(); print(asked[-1]); v.valueCtrl.SetValue(VALUES[2]); assert v.onOk(); return wx.ID_OK
	answers.insert(0,big); m._onCharHook(Key(13)); print(flush()); assert "Keycubes/one" not in vault and m._laterButton.IsEnabled()
	m._list.SetSelection(1); m._updateButtons()
	def pick(p): print(p.GetTitle(),p._list.GetStrings()); p._list.SetSelection(1); p.onOk(); return wx.ID_OK
	answers.insert(0,pick); click(m,m._insteadButton); print(flush()); click(m,m._laterButton); print(flush()); answers.insert(0,pick); click(m,m._insteadButton); assert m.hasChanges(); print(m._list.GetStrings())
	return result(m)
result=lambda m: wx.ID_CANCEL
answers[:]=[R.YES,yes,R.YES,miss]; d._importPack(pack(),"Import workflows"); assert len(d._store.categories)==n and "Keycubes/one" not in vault
result=lambda m: (m.onOk(),wx.ID_OK)[-1]
answers[:]=[R.YES,yes,R.YES,miss]; d._importPack(pack(),"Import workflows"); print(flush()); assert vault["Keycubes/one"]==VALUES[2]
new=d._store.categories[-1].workflows[0]; print([x.params for x in outline.walk_actions(new.actions)]); assert new.actions[0].params["prompt"]=="{secret:one} {secret:Hub}"
vault["FAIL"]=""; answers[:]=[R.YES,yes,R.OK]
n=len(d._store.categories); d._runImport(lambda: d._importPack(pack(),"t")); print(asked[-1]); assert len(d._store.categories)==n; del vault["FAIL"]
# the starter pack needs a service, but no secret
vault["FAIL"]=""; answers[:]=[all_of_them,yes]; d.onAddStarterPack(None); print(flush()); assert "Services" in flush() and not answers; del vault["FAIL"]
# adding it again: its workflows go into the categories that are there already
n=len(d._store.categories); w=len(list(d._store.iter_workflows())); vault["FAIL"]=""; answers[:]=[all_of_them,yes]; d.onAddStarterPack(None); flush(); del vault["FAIL"]
assert len(d._store.categories)==n and len(list(d._store.iter_workflows()))==w+26 and d._selected().kind==outline.WORKFLOW
# no secrets used: nothing asked, nothing listed
vault["FAIL"]=""; answers[:]=[R.YES]; d._importPack(transfer.parse_pack({"categories":[{"workflows":[{"name":"x","actions":[]}]}]}),"t"); print(flush()); del vault["FAIL"]
# reload while a value dialog is open over the secrets
g=sd.SecretsDialog(d,d._store); v=sd.AddSecretDialog(g); v.nameCtrl.SetValue("q"); order=[]
for w in (g,v):
	w.IsModal=lambda: True; w.Bind(wx.EVT_CLOSE,lambda e,w=w: order.append(w))
assert dialogs.has_unsaved_edits(d); dialogs._modal_depth=2; dialogs.wx.CallLater=lambda *a: None; dialogs.close_when_idle(d); assert order==[v]
dialogs._closing=False; dialogs._modal_depth=0; v.Destroy()
# the real display and a small one
for size in ((1366,720),(1092,566),(800,420)):
	dialogs.available_area=lambda w,s=size: wx.Rect(0,0,*s)
	for w in (sd.SecretsDialog(d,d._store),sd.AddSecretDialog(d),sd.LinkDialog(d,ss.list_linkable(),[]),sd.MissingSecretsDialog(d,"t",["a"],ss.list_secrets())):
		s=w.GetSize(); print(type(w).__name__,s,w.body.HasScrollbar(wx.HORIZONTAL),w.body.HasScrollbar(wx.VERTICAL)); assert s.width<=size[0] and s.height<=size[1]; w.Destroy()
assert not failed, failed
assert not any(v in t for v in VALUES for t in map(str,spoken+asked)), "a value was spoken or shown"
assert not any(v in open(os.path.join(tmp,f),encoding="utf-8").read() for f in os.listdir(tmp) for v in VALUES)
print("ALL OK")
