"""Arabic: the real dialogs with the Arabic catalogue. Usage: python check_arabic.py [labels]"""
import gettext, builtins, sys, os, struct
os.environ["LL_LANG"]="ar"
from pathlib import Path
import harness as H
from harness import *
import polib, io
po=polib.pofile(str(H.ROOT / "addon/locale/ar/LC_MESSAGES/nvda.po"))
cat=gettext.GNUTranslations(io.BytesIO(po.to_binary()))
nv=polib.pofile(H.nvda_source("locale/ar/LC_MESSAGES/nvda.po").decode("utf-8"))
nvt={e.msgid:e.msgstr for e in nv if any("keyLabels" in o[0] for o in e.occurrences)}
import re as _re
src=H.nvda_source("keyLabels.py").decode("utf-8")
labs={k:nvt.get(v,v) for k,v in _re.findall(r'"(\w+)": (?:_\(|pgettext\("keyLabel", )"([^"]+)"',src)}
mod("languageHandler",getLanguage=lambda:"ar"); mod("keyLabels",localizedKeyLabels=labs)
# reload the package with Arabic functions: harness imported it in English
for n in [n for n in sys.modules if n.startswith("keycubes.")]: del sys.modules[n]
mod("keycubes").__dict__.clear(); sys.modules["keycubes"].__dict__.update(__name__="keycubes",__path__=[str(PKG)],__spec__=None)
builtins._=cat.gettext; builtins.ngettext=cat.ngettext; builtins.pgettext=cat.pgettext
from keycubes import credential_manager as cm
cm.read, cm.list_all, cm.write = H._read, H._list_all, H._write
cm.delete = lambda t: vault.pop(t, None) is not None
for _n in ("CredReadW","CredWriteW","CredDeleteW","CredEnumerateW"): setattr(cm._advapi32,_n,forbid)
from keycubes import dialogs, manager, action_editor, workflow_editor, config, model, outline, transfer, secrets_dialog as sd, secret_store as ss, keys, history
from keycubes.actions import all_actions
from keycubes.model import *
config.get_store()
for m in (dialogs,manager,action_editor): m.show_modal=show_modal
manager._starter_offered=True
SHOW="labels" in sys.argv
shifted="أإآ"; report=[]
def pick(dlg, tid):
	tree=dlg.typeTree; it,ck=tree.GetFirstChild(tree.GetRootItem())
	while it.IsOk():
		l,c2=tree.GetFirstChild(it)
		while l.IsOk():
			if tree.GetItemData(l).id==tid: tree.SelectItem(l); return
			l,c2=tree.GetNextChild(it,c2)
		it,ck=tree.GetNextChild(tree.GetRootItem(),ck)
raw=set()
for e in po: raw.update([e.msgstr] if not e.msgid_plural else e.msgstr_plural.values())
area=wx.Rect(0,0,1366,720)
def look(w,name):
	ks=keys_unique(w); s=w.GetSize(); assert s.height<=area.height and s.width<=area.width,(name,s)
	assert not any(k in shifted or not k.isalpha() for k in ks),(name,ks)
	moved=[l for l in labels(w) if l and l not in raw]
	bare=[l for l in labels(w) if l and "&" not in l]
	latin=[k for k in ks if k.isascii()]
	report.append((s.height,name,s.width,w.body.HasScrollbar(wx.VERTICAL) if hasattr(w,"body") else "",w.body.HasScrollbar(wx.HORIZONTAL) if hasattr(w,"body") else ""))
	print("##",name,w.GetTitle(),"|moved",moved,"|bare",bare if not SHOW else "","|latin",latin)
	if SHOW: describe(w)
for area in (wx.Rect(0,0,1366,720),wx.Rect(0,0,1092,566)):
	dialogs.available_area=lambda w: area
	wf=Workflow(name="أول",actions=[Action(type="announce"),Action(type="runSubWorkflow")],shortcut="a",gesture="kb:alt+control+t",enabled=True)
	config._store=Store(categories=[Category(name="بريد",workflows=[wf,Workflow(name="ثان")])]); SettingsDialog._instances.clear()
	d=manager.KeycubesDialog(frame); look(d,"manager")
	wf=d._store.categories[0].workflows[0]
	w=workflow_editor.WorkflowDialog(d,wf,d._store); look(w,"workflow"); print(w.shortcutDisplay.GetValue(),"/",w.gestureDisplay.GetValue()); w.Destroy()
	w=workflow_editor.CategoryDialog(d,d._store.categories[0]); look(w,"category"); w.Destroy()
	w=workflow_editor.InputDialog(d,wf); look(w,"input"); w.Destroy()
	a=action_editor.ActionDialog(d,wf.actions[0],d._store,wf)
	assert len(a._types)==len(all_actions())-2
	for t in a._types: pick(a,t.id); assert a._type is t; look(a,t.id)
	q=Action(type="question",params={"question":"س","varName":"x"}); fw=Workflow(name="W",actions=[Action(type="askQuestions",children={"questions":[q]})]); e=action_editor.ActionDialog(d,q,Store(categories=[Category(name="C",workflows=[fw])]),fw); print("QUESTION",e.GetTitle(),keys_unique(e)); look(e,"question"); e.Destroy()
	if SHOW and area.width==1366:
		tree=a.typeTree; it,ck=tree.GetFirstChild(tree.GetRootItem())
		while it.IsOk():
			print("*",tree.GetItemText(it)); l,c2=tree.GetFirstChild(it)
			while l.IsOk(): print("   -",tree.GetItemText(l)); l,c2=tree.GetNextChild(it,c2)
			it,ck=tree.GetNextChild(tree.GetRootItem(),ck)
		for g in a._variableGroups(): print(g)
	a.Destroy()
	vault.update({"Keycubes/key":"v","git:x":"v"})
	for w in (sd.SecretsDialog(d,d._store),sd.AddSecretDialog(d),sd.LinkDialog(d,ss.list_linkable(),[]),sd.MissingSecretsDialog(d,"t",["a"],ss.list_secrets()),dialogs.CheckListDialog(d,"t",_("&Workflows to export"),["a"],[0]),dialogs.CheckListDialog(d,"t",_("&Workflows to import"),["a"],[0]),dialogs.PickDialog(d,"t",_("&Move to"),["a"])): look(w,type(w).__name__); w.Destroy()
	menu=[]
	def pop(w,m,p): menu[:]=[i.GetItemLabel() for i in m.GetMenuItems()]; return 0
	manager.popup_menu=pop; click(d,d._buttons["more"]); print(menu); ks=[x[x.index("&")+1] for x in menu if "&" in x]; assert len(ks)==len(set(ks)),ks
	d.Destroy(); report.sort(key=lambda r:(-r[0],r[1])); print("TALLEST",report[:5],"HSCROLL",[r for r in report if r[4]]); report.clear()
# starter pack
pack=transfer.read_pack(transfer.starter_pack_path("ar")); assert pack.store.categories[0].name=="كل يوم"
def walk(nodes,depth=0):
	for n in nodes: print("  "*depth+outline.label(n,pack.store)); walk(outline.children(n),depth+1)
walk(outline.roots(pack.store))
print("ALL OK")
