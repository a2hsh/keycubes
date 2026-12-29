"""Setting up what an action lacks: the question and the real windows after it, in modal loops, while the workflow waits in
its thread and the manager is open. On a desktop nobody sees, against a server on this computer."""
import private_desktop
import wx
names = ("Show", "ShowModal")
real = {(c, n): c.__dict__[n] for c in (getattr(wx, x) for x in dir(wx)) if isinstance(c, type) and issubclass(c, wx.Window) for n in names if n in c.__dict__}
from harness import *
for (c, n), f in real.items(): setattr(c, n, f)
import copy, faulthandler, http.server, json, threading, time
from keycubes import services as sv, services_dialog as vd, secrets_dialog as sd, setup_needed, history
from keycubes.actions import engine
from keycubes.actions.builtins import change_setting as cs
from keycubes.model import *
class Message(wx.Dialog):
	"""Behaves like NVDA's MessageDialog, as far as closing and return codes are concerned."""
	def __init__(s, parent, message, title, kind, *, buttons):
		super().__init__(parent, title=title); s.message, s.buttons, s.code = message, buttons, 0
		s.Bind(wx.EVT_CLOSE, s.closed)
	def closed(s, evt): s.Hide(); s.code = s.code or next((b.id for b in s.buttons if b.fallbackAction), s.buttons[0].id); s.EndModal(s.code); s.DestroyLater()
	def press(s, code): s.code = code; s.Close()
import keycubes.dialogs as dl
dl.MessageDialog = Message
def shown_for_real(dialog):
	if dl._closing: return wx.ID_CANCEL
	with dl._modal(): return dialog.ShowModal()
for m in (dl, vd, sd): m.show_modal = shown_for_real
sys.modules["queueHandler"].queueFunction = lambda q, f, *a, **k: wx.CallAfter(f, *a, **k)
wu = sys.modules["winUser"]; wu.getForegroundWindow = lambda: 0; wu.isWindowVisible = lambda w: False
frame.prePopup = frame.postPopup = lambda: None; frame.prevFocus = frame.prevFocusAncestors = None; gui.mainFrame = frame
engine.read_focus = lambda: {"focusedApp": "", "windowTitle": ""}; engine._read_selection = lambda: ""; engine._read_clipboard = lambda state: ""
KEY = "typed-VALUE"; requests = []
class Handler(http.server.BaseHTTPRequestHandler):
	def do_POST(s):
		s.rfile.read(int(s.headers["Content-Length"])); requests.append((s.path, s.headers["Authorization"]))
		data = json.dumps({"choices": [{"message": {"content": "OK"}}]}).encode(); s.send_response(200); s.send_header("Content-Length", str(len(data))); s.end_headers(); s.wfile.write(data)
	def log_message(s, *a): pass
httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler); threading.Thread(target=httpd.serve_forever, daemon=True).start()
LOCAL = "http://127.0.0.1:%d/v1" % httpd.server_port
def modal(): return setup_needed._open_dialogs()
problems = []
def session(start, steps):
	"""Run ``start()``, which starts a workflow, with ``steps`` as a generator that yields what to wait for."""
	spoken.clear(); loop = wx.GUIEventLoop(); begun = time.monotonic(); over = []
	def drive(g, wait=None, since=None):
		since = since or time.monotonic()
		try:
			if wait and not wait():
				assert time.monotonic() - since < 8, "timed out"
				wx.CallLater(10, drive, g, wait, since); return
			wx.CallLater(10, drive, g, next(g))
		except StopIteration: over.append(1); wx.CallLater(8000, stuck)
		except BaseException as e:
			import traceback; traceback.print_exc(); problems.append(e); over.append(1); engine.cancel_all()
	def stuck():
		if engine._runs and not done:
			faulthandler.dump_traceback(all_threads=True); print("asking:", setup_needed._asking.locked())
			problems.append([getattr(w, "message", w.GetTitle()) for w in modal()]); print("STUCK", problems); engine.cancel_all()
	done = []
	with wx.EventLoopActivator(loop):
		start(); wx.CallAfter(drive, steps())
		while (engine._runs or not over or modal()) and time.monotonic() - begun < 25:
			while loop.Pending(): loop.Dispatch()
			loop.ProcessIdle(); app.ProcessPendingEvents(); time.sleep(0.005)
	app.ProcessPendingEvents(); done.append(1); assert not engine._runs and not modal() and not problems, problems
	assert not setup_needed._asking.locked()
	print("->", spoken, history.entries()[0]); return list(spoken)
def ok(d): wx.PostEvent(d, wx.CommandEvent(wx.wxEVT_COMMAND_BUTTON_CLICKED, wx.ID_OK))
def saved(): return json.loads(open(config._file.path, encoding="utf-8").read())
def workflow(name, *actions): return Workflow(name=name, actions=list(actions), onStart=[], onFinish=["speak"])
ask = workflow("Ask", Action("aiRequest", params={"service": "", "prompt": "Hi"}))
# What is on the clipboard is remembered while the user sets something up. Here, not that of whoever runs this.
kept = []; setup_needed._remember_clipboard = lambda ctx: "before"; setup_needed._bring_back_clipboard = lambda ctx, content: kept.append(content)
manager._starter_offered = True
config._store = Store(categories=[Category(name="C", workflows=[ask])]); config.set_store(config.get_store())
def reopen():
	"""Cancel the manager, and open it again."""
	if d: config.set_store(config.get_store()); config.unfollow(d._store); d._store = config.follow(copy.deepcopy(d._original)); d.onCancel(wx.CommandEvent()); assert len(config.all_copies()) <= 2; SettingsDialog._instances.clear()
	return manager.KeycubesDialog(frame)
d = None; d = reopen(); assert not d._hasChanges()

print("== No, and Escape")
def no(code):
	def steps():
		yield modal; (q,) = modal(); print(q.GetTitle(), "|", q.message, "|", [(b.id.name, b.defaultFocus, b.fallbackAction) for b in q.buttons])
		assert q.GetTitle() == "Ask" and q.message == "This needs a service for asking AI. Do you want to set one up?" and q.GetParent() is frame
		q.press(code) if code else q.Close()
	return steps
for code in (R.NO, 0): assert session(lambda: engine.run_workflow(ask), no(code)) == [] and history.entries()[0].result == "stopped"
print("== Yes, then Cancel")
def give_up():
	yield modal; modal()[0].press(R.YES); yield lambda: modal() and isinstance(modal()[0], vd.ServiceDialog); modal()[0].Close()
assert session(lambda: engine.run_workflow(ask), give_up) == [] and not config.get_store().services

print("== a saved workflow, while the manager is open with an unsaved change")
d._store.categories[0].name = "Changed"
def set_up():
	yield modal; modal()[0].press(R.YES); yield lambda: modal() and isinstance(modal()[0], vd.ServiceDialog); (s,) = modal()
	describe(s); keys_unique(s); print(s.GetTitle(), s.kindCtrl.GetStrings()); assert "Voices" not in s.kindCtrl.GetStrings() and s.kindCtrl.GetCount() == 5 and focus[-1] is s.kindCtrl
	s.kindCtrl.SetSelection(4); s._onKind(None); s.nameCtrl.SetValue("Mine"); s.addressCtrl.SetValue(LOCAL); s.typedCtrl.SetValue(KEY); s._models[0].control.SetValue("m"); ok(s)
class Voices(sv.ServiceKind): id = "voices.kind"; displayName = "Voices"; capabilities = [sv.Capability("voices.speak", "speaking")]
sv.register_service_kind(Voices)
said = session(lambda: engine.run_workflow(ask), set_up); print(said); assert said == ["Ask done"] and requests == [("/v1/chat/completions", "Bearer " + KEY)]
assert vault == {"Keycubes/Mine key": KEY} and KEY not in json.dumps(saved())
assert [s["name"] for s in saved()["services"]] == ["Mine"] == [s.name for s in d._store.services] and saved()["categories"][0]["name"] == "C"
assert d._store.services[0] is not config.get_store().services[0]
assert d._hasChanges(); d._store.categories[0].name = "C"; assert not d._hasChanges()  # what was set up is no change of the user
print("== Save and Cancel of the manager keep it")
d._store.categories[0].name = "Changed"; assert d._save(); assert saved()["categories"][0]["name"] == "Changed" and len(saved()["services"]) == 1

print("== Run now: the working copy counts, also what is not saved")
config._store = Store(categories=[Category(name="C", workflows=[ask])]); config.set_store(config.get_store()); d = reopen()
def select(): d._refreshTree(outline.Node("workflow", d._store.categories[0].workflows[0]))
d._store.services.append(Service("Unsaved", "other", LOCAL, "gone", {"chat": "m"})); select()
def type_key():
	yield modal; (q,) = modal(); print(q.message); assert "service Unsaved is missing" in q.message; q.press(R.YES)
	yield lambda: modal() and isinstance(modal()[0], sd.SecretValueDialog); (s,) = modal(); print(s.GetTitle()); assert focus[-1] is s.valueCtrl; s.valueCtrl.SetValue(KEY); ok(s)
assert session(lambda: d.onRunNow(None), type_key) == ["Ask done"] and vault["Keycubes/gone"] == KEY and not saved()["services"]
d._store.services.clear(); assert session(lambda: d.onRunNow(None), set_up) == ["Ask done"]
assert [s.name for s in d._store.services] == ["Mine"] == [s["name"] for s in saved()["services"]] and not d._hasChanges()

print("== stopping while a question is open inside the window")
d._store.services.clear(); config.get_store().services.clear()
def stop():
	yield modal; modal()[0].press(R.YES); yield lambda: modal() and isinstance(modal()[0], vd.ServiceDialog); (s,) = modal()
	s.kindCtrl.SetSelection(4); s._onKind(None); s.nameCtrl.SetValue(""); ok(s); yield lambda: len(modal()) == 2; print([w.GetTitle() for w in modal()])
	engine.cancel_all(); yield lambda: not modal()
assert session(lambda: engine.run_workflow(ask), stop) == [] and history.entries()[0].result == "stopped" and not config.get_store().services and dl._modal_depth == 0
print("== the names in the manager count, and a file that cannot be written")
d._store.services.append(Service("Mine", "openai", "https://api.openai.com/v1")); canWrite[0] = False
def taken():
	yield modal; modal()[0].press(R.YES); yield lambda: modal() and isinstance(modal()[0], vd.ServiceDialog); (s,) = modal()
	s.kindCtrl.SetSelection(4); s._onKind(None); s.nameCtrl.SetValue("Mine"); s.addressCtrl.SetValue(LOCAL); s.keyCtrl.SetSelection(1); s._models[0].control.SetValue("m"); ok(s)
	yield lambda: len(modal()) == 2; assert "already a service" in modal()[1].message; modal()[1].press(R.OK); yield lambda: len(modal()) == 1; s.nameCtrl.SetValue("Mine too"); ok(s)
	yield lambda: modal() and isinstance(modal()[0], Message); print(modal()[0].message); assert "could not be saved" in modal()[0].message; modal()[0].press(R.OK)
assert session(lambda: engine.run_workflow(ask), taken) == ["Ask done"] and [s.name for s in d._store.services] == ["Mine", "Mine too"]; canWrite[0] = True

print("== a voice")
step = Action("changeSetting", params={"setting": "synth.voice", "operation": "set", "value": "Zoe"}); config.get_store().categories[0].workflows.append(workflow("V", step))
d = reopen(); mine = d._store.categories[0].workflows[-1].actions[0]
cs._settings.find = lambda id: types.SimpleNamespace(suggestions=lambda: ["Ann", "Naayf"])
def apply(ctx, id, operation, text, back):
	if text == "Zoe": raise cs._synthesizer.VoiceMissing("There is no such voice.")
	return text, text
cs._apply = apply
def pick():
	yield modal; (q,) = modal(); print(q.message); q.press(R.YES); yield lambda: modal() and isinstance(modal()[0], dl.PickDialog); (p,) = modal(); print(p.GetTitle(), labels(p), p._list.GetStrings()); keys_unique(p); p._list.SetSelection(1); ok(p)
assert session(lambda: engine.run_workflow(config.get_store().categories[0].workflows[-1]), pick) == ["V done"]
assert mine.params["value"] == step.params["value"] == "Naayf" and saved()["categories"][0]["workflows"][-1]["actions"][0]["params"]["value"] == "Naayf" and not d._hasChanges()
class Active:
	def GetActive(s): return True
	def Skip(s): pass
d._select(outline.Node(outline.ACTION, mine)); item = d._tree.GetSelection(); assert "Zoe" in d._tree.GetItemText(item); d._onActivate(Active()); print(d._tree.GetItemText(item)); assert "Naayf" in d._tree.GetItemText(item)
assert not any(KEY in str(t) for t in spoken)
print("ALL OK"); sys.stdout.flush(); os._exit(0)
