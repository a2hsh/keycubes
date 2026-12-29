"""Choosing an NVDA command: the real dialog over NVDA's own list of commands, and running the result with NVDA's own code."""
from harness import *
from pathlib import Path
import gc, weakref, inspect, collections, contextlib
from keycubes import command_dialog as cd, nvda_commands as nc
from keycubes.model import *
# NVDA's scripting: baseObject as a whole, and what is needed of inputCore and scriptHandler
mod("garbageHandler", TrackedObject=object)
bo=mod("baseObject"); exec(compile(Path("bo_src.py").read_text(encoding="utf-8"),"baseObject","exec"),bo.__dict__)
api=sys.modules["api"]; ic=sys.modules["inputCore"]; sh=sys.modules["scriptHandler"]
sp=mod("speech"); mod("speech.extensions",filter_speechSequence=types.SimpleNamespace(register=lambda h:None,unregister=lambda h:None)); sayAll=mod("speech.sayAll",SayAllHandler=types.SimpleNamespace(lastSayAllMode=None)); errors=[]
class Quiet(Log):
	def exception(self,msg,*a,**k): errors.append(msg)
maps=types.SimpleNamespace(getScriptsForAllGestures=lambda: iter(()))
import typing, collections.abc as cabc
common=dict(vars(typing)); common.update(Callable=cabc.Callable,Generator=cabc.Generator,Iterator=cabc.Iterator,log=Quiet(),baseObject=bo,api=api,weakref=weakref,time=time,types=types,scriptHandler=sh,inputCore=ic)
h_manager=manager; manager=types.SimpleNamespace(userGestureMap=maps,localeGestureMap=maps,_captureFunc=None)
ic.__dict__.update({**common,"SCRCAT_KBEMU":"Emulated system keyboard keys","SCRCAT_MISC":"Miscellaneous","ScriptNameT":str,"InputGestureBindingClassT":type,"manager":manager})
extract("ic_src.py",{"InputGesture","_AllGestureMappingsRetriever","AllGesturesScriptInfo","KbEmuScriptInfo","normalizeGestureIdentifier"},ic.__dict__)
manager.getAllGestureMappings=lambda obj=None,ancestors=None: ic._AllGestureMappingsRetriever(obj or api.getFocusObject(),ancestors or api.getFocusAncestors()).results
config=sys.modules["config"]; config.conf={"keyboard":{"allowSkimReadingInSayAll":True,"multiPressTimeout":500}}
sh.__dict__.update({**common,"config":config,"sayAll":sayAll,"_lastScriptTime":0,"_lastScriptRef":None,"_lastScriptCount":0,"_isScriptRunning":False,"_ScriptFunctionT":object})
extract("sh_src.py",{"script","executeScript","willSayAllResume","getLastScriptRepeatCount","getCurrentScript"},sh.__dict__)
script=sh.script; ran=[]
def scripts(module,name,category,**named):
	body={"scriptCategory":category,"__module__":module}
	for n,(text,fn,options) in named.items():
		exec(f"def script_{n}(self,gesture): return fn(gesture)",{"fn":fn},body); body[f"script_{n}"]=script(description=text,**options)(body[f"script_{n}"])
	return type(name,(bo.ScriptableObject,),body)()
note=lambda n: lambda g: ran.append((n,sh.getLastScriptRepeatCount(),sh.getCurrentScript().speakOnDemand,g.displayName))
commands=scripts("globalCommands","GlobalCommands","System",title=("Reports the title & more",note("title"),{"speakOnDemand":True}),clock=("Reports the time",note("clock"),{}),
	hidden=("",note("hidden"),{}),braille_routeTo=("Routes",note("route"),{"category":"Braille"}),pass_=("Passes the key on",lambda g:g.send(),{}),fails=("Fails",lambda g:1/0,{}))
profiles=scripts("globalCommands","ConfigProfileActivationCommands","Configuration profiles",profile_a=("Activates the a profile",note("a"),{}))
app=scripts("appModules.mail","AppModule","Mail",next=("تقرير الرسالة التالية",note("mail"),{}))
keycubes=scripts("keycubes","GlobalPlugin","Keycubes",openLayer=("Open the Keycubes menu",note("menu"),{}),openManager=("Open the Keycubes manager",note("manager"),{}))
mod("globalCommands",commands=commands,configProfileActivationCommands=profiles,GlobalCommands=type(commands)); sys.modules["globalPluginHandler"].runningPlugins={keycubes}
mod("braille",handler=types.SimpleNamespace(display=types.SimpleNamespace(gestureMap=None))); mod("vision",handler=types.SimpleNamespace(getActiveProviderInstances=lambda:[]))
def place(appModule):
	o=scripts("NVDAObjects","NVDAObject","Object"); o.appModule=appModule; o.treeInterceptor=None; o.sleepMode=False; return o
here,mail=place(None),place(app)
api.getFocusObject=lambda: here
api.getFocusAncestors=lambda: []
class Key:
	def __init__(s,code): s.code=code; s.skipped=False
	def GetKeyCode(s): return s.code
	def Skip(s): s.skipped=True
def enter(d): k=Key(wx.WXK_RETURN); d._onCharHook(k); return k.skipped
def shown(tree):
	out={}; g,c=tree.GetFirstChild(tree.GetRootItem())
	while g.IsOk():
		names=[]; i,c2=tree.GetFirstChild(g)
		while i.IsOk(): names.append(tree.GetItemText(i)); i,c2=tree.GetNextChild(g,c2)
		out[tree.GetItemText(g)]=names; g,c=tree.GetNextChild(tree.GetRootItem(),c)
	return out
# the list
d=cd.NvdaCommandDialog(frame,"",(None,None)); t=d._chooser.tree; s=d._chooser.search; print(shown(t)); describe(d); print(keys_unique(d))
assert focus[-1] is s and shown(t)=={"Configuration profiles":["Activates the a profile"],"Keycubes":["Open the Keycubes manager"],"System":["Fails","Passes the key on","Reports the time","Reports the title & more"]}
assert not t.IsExpanded(t.GetFirstChild(t.GetRootItem())[0]); answers[:]=[R.OK]; assert not d.onOk() and asked[-1]=="Choose a command from the tree." and focus[-1] is t and d.command is None
# search by several words, in any order; Enter goes to the best match, opens and closes a group, and chooses a command
s.SetValue("TIME system"); assert shown(t)=={"System":["Reports the time"]} and t.IsExpanded(t.GetFirstChild(t.GetRootItem())[0])
s.SetValue("zzz"); focus.append(s); assert not enter(d) and spoken[-1]=="No matching commands" and focus[-1] is s
s.SetValue("title"); focus.append(s); assert not enter(d) and focus[-1] is t and t.GetItemText(t.GetSelection())=="Reports the title & more"
g=t.GetItemParent(t.GetSelection()); pressed=[]; d.Bind(wx.EVT_BUTTON,lambda e: pressed.append(e.GetId()))
assert not enter(d) and pressed==[wx.ID_OK]; t.SelectItem(g); was=t.IsExpanded(g); assert not enter(d) and t.IsExpanded(g)!=was and len(pressed)==1; assert not d.hasChanges()
answers[:]=[R.OK]; assert not d.onOk()  # a group is not a command
focus.append(d.FindWindow(wx.ID_CANCEL)); assert enter(d); d.Destroy()
# commands of the program the user came from; the chosen command is selected at first
stored=str(nc.Command("appModules.mail","AppModule","next","old name")); d=cd.NvdaCommandDialog(frame,stored,(mail,[])); t=d._chooser.tree
assert t.GetItemText(t.GetSelection())=="تقرير الرسالة التالية" and "Mail" in shown(t); d._chooser.search.SetValue("الرساله"); assert shown(t)=={"Mail":["تقرير الرسالة التالية"]}; assert d.onOk() and str(d.command).endswith(":next:تقرير الرسالة التالية"); d.Destroy()
# the action editor
act=Action(type="nvdaCommand"); wf=Workflow(name="W",actions=[act]); store=Store(categories=[Category(name="C",workflows=[wf])])
e=action_editor.ActionDialog(frame,act,store,wf); describe(e); keys_unique(e); field=e._fields["command"]; button=next(c for c in controls(e.fieldsPanel) if isinstance(c,wx.Button))
assert not e.insertVariableButton.IsEnabled() and not field.control.IsEditable(); answers[:]=[R.OK]; assert not e.onOk() and asked[-1]=="Command: this field cannot be empty."
answers[:]=[wx.ID_CANCEL]; click(e,button); assert field.read()=="" and not e.hasChanges()
def choose(text):
	def pick(d): d._chooser.search.SetValue(text); focus.append(d._chooser.search); enter(d); assert d.onOk(); return wx.ID_OK
	return pick
answers[:]=[choose("title")]; click(e,button); assert field.control.GetValue()=="Reports the title & more" and focus[-1] is field.control and e.hasChanges(); assert e.onOk(); print(act.params)
assert act.params=={"command":"globalCommands:GlobalCommands:title:Reports the title & more","speech":"speak"}; e.Destroy()
# another type and back keeps the command
e=action_editor.ActionDialog(frame,act,store,wf); types_={x.id:x for x in e._types}
for x in ("wait","pressKeys","nvdaCommand"): e._chooser.chosen=types_[x]; e._chooser.onChosen()
assert e._fields["command"].control.GetValue()=="Reports the title & more" and e.onOk() and act.params["command"].endswith("more"); e.Destroy()
# a command that is missing: its internal name is shown, not the one from the file, and neither OK nor a cancelled choice loses it
missing="globalPlugins.gone:GlobalPlugin:go:Say hello"; act.params={"command":missing}; e=action_editor.ActionDialog(frame,act,store,wf); field=e._fields["command"]; assert field.control.GetValue()=="go" and e.initialFocus() is field.control
def look(d): t=d._chooser.tree; assert not t.GetSelection().IsOk() or t.GetItemData(t.GetSelection()) is None; answers.insert(0,R.OK); assert not d.onOk() and asked[-1].startswith("Choose a command"); return wx.ID_CANCEL
answers[:]=[look]; click(e,next(c for c in controls(e.fieldsPanel) if isinstance(c,wx.Button))); assert field.control.GetValue()=="go" and e.onOk() and act.params["command"]==missing; e.Destroy()
# running with NVDA's own gesture class and executeScript
run=lambda n,m="globalCommands",c="GlobalCommands": nc.run(nc.Command(m,c,n,n))
run("title"); run("title"); run("clock"); run("profile_a",c="ConfigProfileActivationCommands"); print(ran); assert ran==[("title",0,True,"Keycubes"),("title",0,True,"Keycubes"),("clock",0,False,"Keycubes"),("a",0,False,"Keycubes")]
for n,text in (("pass_","only works with its key"),("fails","The NVDA command failed"),("gone","is not available here")):
	try: run(n); raise SystemExit("no error for "+n)
	except (RuntimeError,LookupError) as x: assert text in str(x),x
assert not errors and sh._isScriptRunning is False
try: run("next","appModules.mail","AppModule"); raise SystemExit("found in the wrong program")
except LookupError: pass
here=mail; run("next","appModules.mail","AppModule"); assert ran[-1][0]=="mail"
# the manager remembers where the user was, because NVDA forgets it once the dialog is open
gui.mainFrame.prevFocus,gui.mainFrame.prevFocusAncestors=mail,[]; sys.modules["config"].conf=types.SimpleNamespace(listProfiles=lambda: iter(())); from keycubes import config as store_config
store_config._store=store; m=h_manager.KeycubesDialog(frame); gui.mainFrame.prevFocus=gui.mainFrame.prevFocusAncestors=None; here=place(None)
node=next(n for n,_p in outline.walk(m._store) if n.kind=="action"); opened=[]
answers[:]=[lambda e:(opened.append(nc.available(e._origin)),wx.ID_CANCEL)[1]]; assert not m._openEditor(node) and "Mail" in opened[0] and "Mail" not in nc.available()
print("ALL OK")
