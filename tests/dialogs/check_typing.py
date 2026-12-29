"""Types into the filter fields of the real dialogs. The focus has to stay in the field with every letter."""
import private_desktop, ctypes, time
from ctypes import wintypes as w
import wx
real={(c,n):c.__dict__[n] for c in (getattr(wx,x) for x in dir(wx)) if isinstance(c,type) and issubclass(c,wx.Window) for n in ("Show","SetFocus") if n in c.__dict__}
find=wx.Window.FindFocus
from harness import *
for (c,n),f in real.items(): setattr(c,n,f)
wx.Window.FindFocus=find
from keycubes.model import *
from keycubes import command_dialog, nvda_commands
u=ctypes.WinDLL("user32"); u.PostMessageW.argtypes=[w.HWND,w.UINT,w.WPARAM,w.LPARAM]
loop=wx.GUIEventLoop(); wx.EventLoopBase.SetActive(loop)
def pump(s=.15):
	e=time.time()+s
	while time.time()<e: wx.GetApp().Yield(True); time.sleep(.01)
def type_in(name,field,text,pause=.15):
	"""Real key messages, as from a keyboard, including Backspace."""
	field.SetFocus(); pump(); assert field.HasFocus(),name
	for ch in text:
		u.PostMessageW(field.Handle,0x102,ord(ch),1); pump(pause); assert field.HasFocus(),(name,"focus lost after",repr(field.GetValue()))
	return field.GetValue()
def press(window,key):
	"""Enter, Escape or Down Arrow. wx looks at them in a keyboard hook, which posted messages do not reach."""
	event=wx.KeyEvent(wx.wxEVT_CHAR_HOOK); event.SetKeyCode(key); event.SetEventObject(window); window.ProcessEvent(event); pump()
frame=wx.Frame(None); frame.Show()
new=Action(type="announce"); wf=Workflow(name="W",actions=[new]); st=Store(categories=[Category(name="C",workflows=[wf])])
d=action_editor.ActionDialog(frame,new,st,wf,isNew=True); d.Show()
assert type_in("action editor",d.searchCtrl,"ask zz\b\b\b")=="ask"
assert type_in("action editor",d.searchCtrl,"\b\b\b")=="" and d.typeTree.GetSelection().IsOk() and d.typeTree.GetItemData(d.typeTree.GetSelection()).id=="announce"
d.Destroy(); pump()
chooser=dialogs.EditorDialog.__subclasses__()
groups={"System":[("Report time","a"),("Report battery","b")],"Speech":[("Rate up","c")]}
class T(dialogs.EditorDialog):
	def makeContent(self,h): self.c=dialogs.SearchTree(h,"&Search","&Tree",groups,"none",chosen="b")
d=T(frame,"t"); d.Show(); assert type_in("tree",d.c.search,"rep\b\b\bspe\b\b\b")=="" and d.c.chosen=="b"; d.Destroy()

# The manager: with an item selected, and with branches open. NVDA says the number once, after a pause.
manager._starter_offered=True
def say(text): return Action(type="announce",params={"message":text})
block=Action(type="conditional",children={"then":[say("deep")]})
config._store=Store(categories=[Category(name="Email",workflows=[Workflow(name="Reply",actions=[say("hello"),block]),Workflow(name="Archive",actions=[say("done")])]),
	Category(name="Notes",workflows=[Workflow(name="Réplique",actions=[say("hello")])])])
d=manager.KeycubesDialog(frame); d.Show(); pump(); tree,field=d._tree,d._filterCtrl; assert tree.HasFocus()
def selected(): return tree.GetItemText(tree.GetSelection())
def quiet(): pump(.75); said=spoken[:]; spoken.clear(); return said
reply=d._store.categories[0].workflows[0]; block=reply.actions[1]
for node in (outline.Node(outline.CATEGORY,d._store.categories[0]),outline.Node(outline.WORKFLOW,reply),outline.Node(outline.ACTION,block),outline.Node(outline.ACTION,block.children["then"][0])):
	d._select(node); before=selected(); shown=set(d._items); spoken.clear()
	assert type_in("manager",field,"zz",.05)=="zz" and not tree.GetSelection().IsOk() and quiet()==["No matches"]
	assert type_in("manager",field,"\b\bdeep",.05)=="deep" and quiet()==["1 workflow"] and selected() in (before,"Announce message: deep")
	assert type_in("manager",field,"\b\b\b\brepl",.05)=="repl" and quiet()==["2 workflows"]
	assert type_in("manager",field,"\b\b\b\b",.05)=="" and quiet()==["3 workflows"] and selected()==before and set(d._items)==shown,(selected(),before)
	type_in("manager",field,"hello",.05); quiet(); press(field,wx.WXK_ESCAPE); assert field.GetValue()=="" and field.HasFocus() and quiet()==["3 workflows"] and selected()==before
	if node.obj is block: tree.CollapseAll(); d._select(node)
# not after the field has lost the focus, and only for the last letter
type_in("manager",field,"arch",.05); press(field,wx.WXK_DOWN); assert tree.HasFocus() and selected().startswith("Archive") and quiet()==[]
type_in("manager",field,"\b\b\b\bnotes",.05); tree.SetFocus(); pump(.05); field.SetFocus(); assert quiet()==[]
press(field,wx.WXK_RETURN); assert tree.HasFocus() and selected()=="Notes, 1 workflow"
type_in("manager",field,"q"); press(field,wx.WXK_RETURN); assert field.HasFocus() and "No matches" in quiet()
press(field,wx.WXK_ESCAPE); assert field.HasFocus() and selected()=="Notes, 1 workflow" and d and not d.IsBeingDeleted()
assert not d._hasChanges(); type_in("manager",field,"q\b",.01); press(field,wx.WXK_ESCAPE); assert not d,"Escape in the empty field has to close the manager"
import gc; gc.disable(); d=None; pump(.05)  # the pause after typing is not over; NVDA would refuse a second manager while the first is in memory

# A large collection. The time includes what Windows tells NVDA about the tree.
events=[]; P=ctypes.WINFUNCTYPE(None,w.HANDLE,w.DWORD,w.HWND,w.LONG,w.LONG,w.DWORD,w.DWORD); hook=P(lambda *a: events.append(a[1]))
u.SetWinEventHook.argtypes=[w.DWORD,w.DWORD,w.HMODULE,P,w.DWORD,w.DWORD,w.DWORD]
for first,last in ((0x8001,0x8003),(0x8005,0x8006),(0x8007,0x800E)): assert u.SetWinEventHook(first,last,None,hook,0,0,0)
kinds=[("announce",{"message":"Hello"}),("wait",{"length":1}),("typeText",{"text":"Text"}),("aiRequest",{"prompt":"Describe"}),("transformText",{"text":""})]*2
config._store=Store(categories=[Category(name="Group %d"%c,workflows=[Workflow(name="Workflow %d-%d"%(c,n),actions=[Action(type=t,params=dict(p)) for t,p in kinds]) for n in range(50)]) for c in range(20)])
start=time.perf_counter(); d=manager.KeycubesDialog(frame); d.Show(); print("opens in %.2f s"%(time.perf_counter()-start)); pump(); field=d._filterCtrl; slowest=(0,"")
real_filter=d._onFilter
def timed(evt):
	global slowest
	start=time.perf_counter(); real_filter(evt); slowest=max(slowest,(time.perf_counter()-start,field.GetValue()))
field.Unbind(wx.EVT_TEXT); field.Bind(wx.EVT_TEXT,timed)
for text in ("announce h","workflow 1-1 describe","e","zz","delay group 7"): type_in("large",field,text,.02); type_in("large",field,"\b"*len(text),.02)
print("slowest letter %.3f s, in %r; %d events"%(*slowest,len(events))); assert slowest[0]<.5,slowest
print("ALL OK")
