"""The actions of the examples in API.md and the developer guide in the real editor, and their dialogs with the real wx."""
from harness import *
import re
mod("globalPlugins"); sys.modules["globalPlugins.keycubes"]=sys.modules["keycubes"]
from keycubes import api
sys.modules["globalPlugins.keycubes.api"]=api
mod("characterProcessing"); mod("controlTypes"); sys.modules["config"].conf.spec={}
classes={}; spaces={}
for path in (ROOT/"API.md",ROOT/"docs"/"developer-guide.md"):
	text=path.read_text(encoding="utf-8")
	for chapter in re.split(r"^## ",text,flags=re.M):
		space={"keycubes":api,"_":builtins._,"ngettext":builtins.ngettext,"__name__":"example"}
		for code in re.findall(r"^```python\n(.*?)^```$",chapter,re.M|re.S):
			if "import globalPluginHandler" in code or "import unittest" in code: continue
			exec(code,space); spaces.setdefault(chapter.partition("\n")[0],space)
			classes.update({c.id:c for c in space.values() if isinstance(c,type) and issubclass(c,api.KeycubesAction) and c.id})
			for c in space.values():
				if isinstance(c,type) and issubclass(c,api.ServiceKind) and c.id: api.register_service_kind(c)
print(len(classes)); assert len(classes)>25
for c in classes.values(): api.register_action(c)
for id,c in classes.items():
	if id=="myAddon.row": continue  # only inside its block
	act=model.Action(type=id); wf=model.Workflow(name="W",actions=[act]); store=model.Store(categories=[model.Category(name="C",workflows=[wf])])
	e=action_editor.ActionDialog(frame,act,store,wf); own=[f for f in c.fields]
	keys_unique(e); assert set(e._fields)=={f.name for f in own},id
	for f in own:
		assert "&" in f.label,(id,f.label)
	e.Destroy()
# what the examples open
with wx.TextEntryDialog(frame,"City:","Your home city") as d: assert isinstance(d,wx.Dialog) and d.GetValue()==""
ctx=types.SimpleNamespace(workflow_name="W",cancel=lambda:None,interpolate=lambda t:t)
def pick(create,read):
	d=create(frame); d.SetSelection(1); assert d.GetTitle()=="W" and read(d,wx.ID_OK)=="two" and read(d,wx.ID_CANCEL) is None; d.Destroy(); return "two"
ctx.show_dialog=pick; assert classes["myAddon.pickLine"]().run(ctx,{"text":""},"one\ntwo")=="two"
def sure(create,read):
	d=create(frame); yes,no=d.buttons; assert yes.value.id==R.YES and no.id==R.NO and no.defaultFocus and no.fallbackAction and d.title=="W"; return read(d,R.NO),read(d,R.YES)
ctx.show_dialog=sure; assert spaces["Asking the user something"]["is_sure"](ctx,"Sure?")==(False,True)
print("ALL OK")
