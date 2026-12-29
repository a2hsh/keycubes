"""The dialog of "Ask several questions" and the editor of a question, on a desktop nobody sees."""
import private_desktop
import wx
real={c:c.__dict__["Show"] for c in (getattr(wx,n) for n in dir(wx)) if isinstance(c,type) and issubclass(c,wx.Window) and "Show" in c.__dict__}
from harness import *
for c,s in real.items(): c.Show=s
from keycubes import action_editor, model, questions_dialog as qd
from keycubes.actions import engine
from keycubes.model import *
def q(name,**p): return Action(type="question",params={"question":name,"varName":name.lower(),**p})
qs=[q("What",kind="list",items="describe\nedit & more\nother"),q("Change",required=True,when="if",expr="{what}",op="startsWith",value="edit"),
    q("Notes",kind="multiline"),q("Urgent",kind="yesNo"),q("Key",kind="password",when="if",expr="{urgent}",op="equals",value="yes")]
st=engine._RunState(); act=Action(type="askQuestions",children={"questions":qs}); ctx=engine.ActionContext(st,act,"",0)
form=qd.Form(ctx,[qd.Question(p,ctx.interpolate) for _t,p in ctx.block_items("questions")])
frame=wx.Frame(None); d=qd.QuestionsDialog(frame,"My title",form); d.Show()
def seen():
    out=[]
    def visit(w):
        for c in w.GetChildren():
            if c.IsShownOnScreen():
                out.append(('StaticText' if isinstance(c,wx.StaticText) else type(c).__name__)+":"+(c.GetLabel() if isinstance(c,(wx.StaticText,wx.CheckBox,wx.Button)) else "")); visit(c)
    visit(d); return [x for x in out if not x.startswith(("Panel","ScrolledPanel","StaticLine"))]
rows={r.question.variable:r for r in d._rows}
def fire(w,e): ev=wx.CommandEvent(e.typeId,w.GetId()); ev.SetEventObject(w); w.ProcessWindowEvent(ev)
a=seen(); print(a); assert "StaticText:Change" not in a and "StaticText:Key" not in a and focus[-1] is rows["what"].control
h0=d.GetSize().height
rows["what"].control.SetSelection(1); fire(rows["what"].control,wx.EVT_LISTBOX); a=seen(); print(a, spoken[-1:]); assert spoken[-1]=="Added question: Change" and d.GetSize().height>h0
assert a.index("StaticText:What")<a.index("StaticText:Change")<a.index("StaticText:Notes")
assert d.onOk() is False and focus[-1] is rows["change"].control and spoken[-1]=="This question needs an answer: Change" and "StaticText:This question needs an answer: Change" in seen()
rows["change"].control.SetValue("brighter"); rows["urgent"].control.SetValue(True); fire(rows["urgent"].control,wx.EVT_CHECKBOX); assert "StaticText:Key" in seen()
rows["key"].control.SetValue("k"); assert d.onOk() is True; print(st.variables)
assert st.variables=={"what":"edit & more","change":"brighter","notes":"","urgent":"yes","key":"k"}
n=len(spoken); rows["what"].control.SetSelection(0); fire(rows["what"].control,wx.EVT_LISTBOX); assert len(spoken)==n and st.variables["change"]=="" and "StaticText:Change" not in seen()
keys_unique(d); d.Destroy()
# files and folders: the window opens on top of the dialog and starts where the path leads, and the focus comes back
from keycubes import dialogs
opened=[]
class Picker(wx.Dialog):
    def __init__(s,parent,title,**k): super().__init__(parent,title=title); opened.append((parent,title,k))
    def GetPath(s): return picked
wx.FileDialog=wx.DirDialog=Picker
paths=[q("Photo",kind="file",default=os.path.join(tmp,"a & b.txt"),required=True),q("Where",kind="folder",when="if",expr="{photo}",op="contains",value=".jpg"),q("Plain")]
st2=engine._RunState(); act2=Action(type="askQuestions",children={"questions":paths}); ctx2=engine.ActionContext(st2,act2,"",0)
d=qd.QuestionsDialog(frame,"Paths",qd.Form(ctx2,[qd.Question(p,ctx2.interpolate) for _t,p in ctx2.block_items("questions")])); d.Show(); a=seen(); print(a)
assert "Button:Browse for Photo..." in a and "Button:Browse for Where..." not in a; keys_unique(d)
buttons={b.GetLabel():b for b in controls(d) if isinstance(b,wx.Button)}; rows={r.question.variable:r for r in d._rows}
picked="C:\\new.jpg"; dialogs.show_modal=lambda g: wx.ID_CANCEL; n=len(focus); click(d,buttons["Browse for Photo..."])
assert rows["photo"].read()==os.path.join(tmp,"a & b.txt") and focus[n:]==[rows["photo"].control]
assert opened[-1]==(d,"Choose a file",dict(defaultDir=tmp,defaultFile="a & b.txt",style=wx.FD_OPEN|wx.FD_FILE_MUST_EXIST)),opened
dialogs.show_modal=lambda g: wx.ID_OK; click(d,buttons["Browse for Photo..."]); fire(rows["photo"].control,wx.EVT_TEXT)
a=seen(); assert "Button:Browse for Where..." in a and st2.variables["photo"]==picked and spoken[-1]=="Added question: Where" and focus[-1] is rows["photo"].control
picked=tmp; click(d,buttons["Browse for Where..."]); assert opened[-1][1:]==("Choose a folder",dict(defaultPath="")) and rows["where"].read()==tmp
click(d,buttons["Browse for Where..."]); assert opened[-1][2]==dict(defaultPath=tmp)
rows["where"].control.SetValue("folder"); assert d.onOk() is False and focus[-1] is rows["where"].control and spoken[-1]=="This question needs a full path, starting with the drive: Where"
rows["where"].control.SetValue(' "C:\\x y" '); assert d.onOk() is True and st2.variables=={"photo":"C:\\new.jpg","where":"C:\\x y","plain":""}
rows["photo"].control.SetValue(""); assert d.onOk() is False and spoken[-1]=="This question needs an answer: Photo"
d.Destroy()
wf=Workflow(name="W",actions=[act]); store=Store(categories=[Category(name="C",workflows=[wf])])
e=action_editor.ActionDialog(frame,qs[1],store,wf); print(e.GetTitle(),[(n,c.control.IsEnabled()) for n,c in e._fields.items()]); assert e.searchCtrl is None and "onError" not in e._options and e.initialFocus() is e._fields["question"].control
keys_unique(e); before=dict(qs[1].params); assert e.onOk(); print(qs[1].params); assert {k:v for k,v in qs[1].params.items() if k in before}==before; e.Destroy()
e=action_editor.ActionDialog(frame,act,store,wf); assert e.searchCtrl is not None and not any(t.id=="question" for t in e._types); assert e.onOk() and act.children["questions"] is qs; keys_unique(e); e.Destroy()
print("ALL OK")
