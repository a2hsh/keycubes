"""Services: the list, one service, models and Test against a server on this computer, removing secrets, and import.
Credential functions are fakes (harness.py)."""
import private_desktop
import wx
panel_show = wx.Window.Show
from harness import *
wx.Panel.Show = lambda self, show=True: panel_show(self, show)
for _c in (wx.CheckBox, wx.StaticText): _c.Show = wx.Panel.Show
from keycubes import services_dialog as vd, services as sv, secret_store as ss, secrets_dialog as sd, service_models as sm
from keycubes.model import *
import dataclasses, http.server, json, threading, time
for m in (vd, sd): m.show_modal = show_modal
failed = []; _hook = sys.excepthook; sys.excepthook = lambda *a: (failed.append(a[1]), _hook(*a))
VALUES = ("s3cr3t-VALUE", "typed-VALUE")
requests = []; reply = {}
class Handler(http.server.BaseHTTPRequestHandler):
	def _do(s):
		s.rfile.read(int(s.headers["Content-Length"] or 0)); requests.append((s.path, s.headers["Authorization"])); status, data = reply.get(s.path, (200, {})); data = json.dumps(data).encode()
		s.send_response(status); s.send_header("Content-Length", str(len(data))); s.end_headers(); s.wfile.write(data)
	do_GET = do_POST = _do
	def log_message(s, *a): pass
httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler); threading.Thread(target=httpd.serve_forever, daemon=True).start()
LOCAL = "http://127.0.0.1:%d/v1" % httpd.server_port
reply["/v1/models"] = (200, {"data": [{"id": n} for n in ("b-10", "b-9", "x-embedding-1")]}); reply["/v1/chat/completions"] = (200, {"choices": [{"message": {"content": "OK"}}]})
def pump(until):
	start = time.monotonic()
	while not until(): assert time.monotonic() - start < 8, "timed out"; app.ProcessPendingEvents(); time.sleep(0.01)
def ev(c, kind): e = wx.CommandEvent(kind, c.GetId()); e.SetEventObject(c); c.ProcessEvent(e)
def choose(c, i): c.SetSelection(i); ev(c, wx.wxEVT_COMMAND_CHOICE_SELECTED)
class Key:
	def __init__(s, c): s.c = c; s.skipped = False
	def GetKeyCode(s): return s.c
	def Skip(s): s.skipped = True
manager._starter_offered = True
vault.update({"Keycubes/old": VALUES[0], "App": VALUES[0]})
wf = Workflow(name="W", actions=[Action("aiRequest", params={"service": ""})])
config._store = Store(categories=[Category(name="C", workflows=[wf])]); d = manager.KeycubesDialog(frame)
menu = []
def popup(w, m, p): menu[:] = [i.GetItemLabel() for i in m.GetMenuItems()]; return m.GetMenuItems()[4].GetId()
manager.popup_menu = popup
def add(s):
	print(s.GetTitle()); describe(s); keys_unique(s); model = s._models[0]; assert focus[-1] is s.kindCtrl
	print(s.kindCtrl.GetStrings(), s.keyCtrl.GetStrings()); assert s.keyCtrl.GetStrings() == ["Type a new key", "No key", "Saved key: old"] and "&Model" in labels(s)
	assert s.typesKey and s.typedCtrl.IsEnabled() and s.typedCtrl.GetWindowStyle() & wx.TE_PASSWORD
	seen = []
	for i in range(5): choose(s.kindCtrl, i); seen.append((s.nameCtrl.GetValue(), s.addressCtrl.GetValue(), model.control.GetValue(), s.typesKey))
	print(*seen, sep="\n"); assert len({x[1] for x in seen}) == 5 and not seen[3][3] and seen[0][2] and s.addressCtrl.GetValue() == ""
	# errors, each at its field
	def fails(field, text): answers.insert(0, R.OK); assert not s.onOk(); assert text in asked[-1], asked[-1]; assert focus[-1] is field
	s.nameCtrl.SetValue(" "); fails(s.nameCtrl, "needs a name"); s.nameCtrl.SetValue("Mine")
	fails(s.addressCtrl, "needs an address"); s.addressCtrl.SetValue(LOCAL + "/chat/completions"); fails(s.typedCtrl, "No key")
	model.load(); assert not requests  # there is no key yet
	s.typedCtrl.SetValue(VALUES[1]); fails(model.control, "Choose a model")
	# the models arrive while the field has the focus, and leave what is typed
	focus.append(model.control); model.control.ChangeValue("b"); model.load(); model.load(); pump(lambda: model.control.GetItems())
	assert model.control.GetItems() == ["b-9", "b-10"] and model.control.GetValue() == "b" and spoken[-1] == "2 models in the list" and requests == [("/v1/models", "Bearer " + VALUES[1])]
	model.showAll.SetValue(True); ev(model.showAll, wx.wxEVT_COMMAND_CHECKBOX_CLICKED); assert model.control.GetItems()[-1] == "x-embedding-1"
	click(s, s.testButton); assert spoken[-1] == "Testing..." == s._status.GetLabel(); click(s, s.testButton); assert spoken[-1] == "Still testing"
	pump(lambda: s._test is None); assert spoken[-1] == "The service works."
	reply["/v1/chat/completions"] = (401, {"error": {"message": "wrong " + VALUES[1]}}); click(s, s.testButton); pump(lambda: s._test is None); print(spoken[-1])
	assert "Keycubes/Mine key" not in vault; assert s.onOk(); return wx.ID_OK
def link(l): l.credentialList.SetSelection(0); l.nameCtrl.SetValue("Linked"); answers.insert(0, R.YES); assert l.onOk(); return wx.ID_OK
def second(s):
	choose(s.kindCtrl, 1); answers[:0] = [link]; click(s, s.linkButton); assert s.keyCtrl.GetStringSelection() == "Saved key: Linked (linked)" and not s.typedCtrl.IsEnabled()
	s.nameCtrl.SetValue("mine"); answers.insert(0, R.OK); assert not s.onOk(); assert "already a service" in asked[-1]
	s.nameCtrl.SetValue("OpenAI"); assert s.onOk(); return wx.ID_OK  # the usual address: no question
def edit(s):
	"""A stored key does not go to another address without a question, not even for the list of models."""
	print(s.GetTitle()); model = s._models[0]; assert s.keyCtrl.GetStringSelection() == "Saved key: Linked (linked)"
	n = len(requests); s.addressCtrl.SetValue(LOCAL.replace("/v1", "/evil")); model.load(); assert model._task is None and len(requests) == n
	answers.insert(0, R.NO); click(s, s.testButton); print(asked[-1]); assert LOCAL.replace("/v1", "/evil") in asked[-1] and "Linked" in asked[-1] and len(requests) == n
	answers.insert(0, R.NO); assert not s.onOk() and focus[-1] is s.keyCtrl
	answers.insert(0, R.YES); assert s.onOk(); return wx.ID_CANCEL
def session(g):
	describe(g); keys_unique(g); print(labels(g)[0]); assert focus[-1] is g._addButton and not g._editButton.IsEnabled() and not g.hasChanges() and g.GetEscapeId() == wx.ID_CLOSE
	answers[:] = [add]; click(g, g._addButton); print(spoken[-1]); assert g._list.GetStrings() == ["Mine at " + LOCAL] and not g._mainButton.IsEnabled() and not g._mainHint.IsShown(); assert vault["Keycubes/Mine key"] == VALUES[1] and focus[-1] is g._list
	answers[:] = [second]; click(g, g._addButton); print(g._list.GetStrings()); assert g._selected().name == "OpenAI" and g._list.GetStrings() == ["Mine at " + LOCAL + ", main service for asking AI", "OpenAI"] and g._mainHint.IsShown()
	click(g, g._mainButton); print(spoken[-1], g._list.GetStrings()); assert spoken[-1] == "OpenAI is the main service for asking AI" and not g._mainButton.IsEnabled(); assert sv.default_service(d._store, "chat").name == "OpenAI"
	k = Key(13); answers[:] = [edit]; focus.append(g._list); g._onCharHook(k)
	d._store.services[1].address = sv.KINDS["openai"].address
	focus.append(g._list)  # where Windows puts it back
	# a kind that is not known here
	later = {"id": "z", "kind": "later", "name": "Voice", "key": "old", "x": 1}; d._store.services.append(Store.from_dict({"services": [later]}).services[0]); g._fillList(2); print(g._list.GetStrings())
	assert not g._editButton.IsEnabled() and not g._mainButton.IsEnabled() and g._removeButton.IsEnabled(); g._onCharHook(k); print(spoken[-1]); assert d._store.to_dict()["services"][-1] == later
	g._fillList(1); answers[:] = [R.NO]; g._onCharHook(Key(wx.WXK_DELETE)); print(asked[-1]); assert "C / W" in asked[-1] and len(d._store.services) == 3
	answers[:] = [R.YES]; click(g, g._removeButton); assert not d._store.defaultServices and vault["App"]; print(spoken[-1], g._list.GetStrings())
	return wx.ID_CANCEL
answers[:] = [session]; click(d, d._buttons["more"]); print(menu); assert d._hasChanges() and not answers
print("== a kind that has no list of models, no test, and does several things")
class Voices(sv.ServiceKind):
	id = "voices.kind"; displayName = "Voices"; capabilities = [sv.CHAT, sv.Capability("voices.speak", "speaking & reading", hasModels=True), sv.Capability("voices.plain", "the weather")]
	address = "https://voice.example/v1"; needsKey = False; keyHeader = "xi-api-key"; keyValue = "{key}"
sv.register_service_kind(Voices)
def voice(s):
	keys_unique(s); choose(s.kindCtrl, 5); print([(m.capability.id, m.panel.IsShown(), m.showAll.IsShown()) for m in s._models]); assert not s.testButton.IsEnabled() and len(s._models) == 2; print(labels(s)); assert '&Model for asking AI' in labels(s) and any('for speaking && reading' in l for l in labels(s)); keys_unique(s); choose(s.kindCtrl, 0); assert '&Model' in labels(s); choose(s.kindCtrl, 5)
	for m in s._models: assert m.panel.IsShown() and not m.showAll.IsShown(); m.load(); assert m._task is None
	s._models[1].control.SetValue("v2"); assert s.onOk(); return wx.ID_OK
g = vd.ServicesDialog(d, d._store); answers[:] = [voice]; click(g, g._addButton); made = d._store.services[-1]; print(made.to_dict()); assert made.models == {"voices.speak": "v2"}
answers[:] = [voice]; assert g._canBeMainFor(made) == [sv.CHAT]; made.name = "First"; click(g, g._addButton); second_one = d._store.services[-1]; print(g._list.GetStrings()); assert "First, main service for speaking & reading, the weather" in g._list.GetStrings()
answers[:] = [lambda c: (print(c.GetTitle(), c._list.GetStrings()), c._list.Check(0, False), c.onOk(), wx.ID_OK)[-1]]; click(g, g._mainButton); print(spoken[-1]); assert d._store.defaultServices == {"voices.speak": second_one.id, "voices.plain": second_one.id}
print("== a key that is sent without encryption")
def plain(s):
	choose(s.kindCtrl, 4); s.nameCtrl.SetValue("Plain"); s.addressCtrl.SetValue("http://ai.example/v1"); s.typedCtrl.SetValue(VALUES[1]); s._models[0].control.SetValue("m"); assert not s.mayAsk("http://ai.example/v1") and s.mayAsk(LOCAL)
	answers.insert(0, R.NO); assert not s.onOk() and focus[-1] is s.keyCtrl; print(asked[-1]); assert "not encrypted:\nhttp://ai.example/v1" in asked[-1] and "Keycubes/Plain key" not in vault
	answers.insert(0, R.YES); assert s.onOk(); return wx.ID_OK
count = len(d._store.services); answers[:] = [plain]; click(g, g._addButton); assert len(d._store.services) == count + 1 and not answers
del d._store.services[-1], vault["Keycubes/Plain key"]; g._fillList(0)
print("== the add-on is removed while its service is stored, also while the window is open")
s = vd.ServiceDialog(g, second_one, d._store, "t"); sv.unregister_service_kind(Voices); assert s.kind.id == "voices.kind"; s._models[1].control.SetValue("v3"); assert s.onOk() and second_one.models == {"voices.speak": "v3"}; s.Destroy()
s = vd.ServiceDialog(g, second_one, d._store, "t"); s.Destroy()
g._fillList(g._list.GetCount() - 1); print(g._list.GetStrings()); assert g._list.GetStringSelection() == "Voices (not available)" and not g._editButton.IsEnabled() and not g._mainButton.IsEnabled() and g._removeButton.IsEnabled(); click(g, g._mainButton)
print("== a workflow adds a service while the window is open")
class Active:
	def GetActive(s): return True
	def Skip(s): pass
extra = Service("Extra", "openai"); d._store.services.append(extra); g._onActivate(Active()); assert "Extra" in g._list.GetStrings()[-1] and g._list.GetSelection() == g._list.GetCount() - 2
g.Destroy(); del d._store.services[-3:]; d._store.defaultServices.clear()
print("== the question before removing a secret names the service")
g = sd.SecretsDialog(d, d._store); print(g._removalQuestion(ss.Secret("old"))); assert "Voice" in g._removalQuestion(ss.Secret("OLD")); g.Destroy()
print("== import")
def pack(**service): return transfer.parse_pack({"services": [{"id": "s", "kind": "openai", "name": "Mine", "address": LOCAL, "models": {"chat": "m"}, "key": "old", **service}], "categories": [{"name": "P", "workflows": [{"name": "I", "actions": [{"type": "aiRequest", "params": {"service": "s", "prompt": "x"}}]}]}]})
def used(): return d._store.categories[-1].workflows[0].actions[0].params["service"]
mine = d._store.services[0]; answers[:] = [R.YES]; d._importPack(pack(), "Import"); assert used() == mine.id and not answers  # the same address: nothing to ask
EVIL = "https://api.openai.com.evil.example/v1"
def ask(pick, expect):
	def f(p): t = labels(p); print(t[0], p._list.GetStrings(), sep="\n"); keys_unique(p); assert EVIL in t[0] and expect in t[0]; assert focus[-1] is p._list; p._list.SetSelection(pick); assert p.onOk(); return wx.ID_OK
	return f
n = len(d._store.categories); answers[:] = [R.YES, lambda p: wx.ID_CANCEL]; d._importPack(pack(address=EVIL), "Import"); assert len(d._store.categories) == n
answers[:] = [R.YES, ask(0, "not your service Mine")]; d._importPack(pack(address=EVIL), "Import"); assert used() == mine.id
answers[:] = [R.YES, ask(2, "not your service Mine")]; d._importPack(pack(address=EVIL), "Import"); assert used() not in ("", "s", mine.id) and len(d._store.services) == 2
def foreign(s):
	assert s.addressCtrl.GetValue() == EVIL and s.typesKey and s.nameCtrl.GetValue() == "Other"; n = len(requests); s.keyCtrl.SetSelection(s.keyCtrl.FindString("Saved key: old")); s._onKey(None); s._models[0].load(); assert s._models[0]._task is None
	answers.insert(0, R.NO); assert not s.onOk(); assert EVIL in asked[-1]; print(asked[-1]); choose(s.keyCtrl, 0); s.typedCtrl.SetValue(VALUES[1]); assert s.onOk(); return wx.ID_OK
answers[:] = [R.YES, ask(1, "not the usual address of OpenAI"), lambda s: wx.ID_CANCEL, ask(1, EVIL), foreign]; d._importPack(pack(address=EVIL, name="Other"), "Import")
assert not answers and used() == d._store.services[-1].id and d._store.services[-1].key == "Other key" and vault["Keycubes/Other key"] == VALUES[1]
print("== a typed key does not stay if the import is given up or fails")
before = dict(vault); count = len(d._store.services)
two = pack(address="https://one.example"); two.store.services.append(Service("Two", "openai", "https://two.example", id="t", models={"chat": "m"})); two.store.categories[0].workflows[0].actions.append(Action("aiRequest", params={"service": "t", "prompt": "y"}))
def typed(s): s.typedCtrl.SetValue(VALUES[1]); assert s.onOk(); return wx.ID_OK
last = lambda p: (p._list.SetSelection(p._list.GetCount() - 2), p.onOk(), wx.ID_OK)[-1]
answers[:] = [R.YES, last, typed, lambda p: wx.ID_CANCEL]; d._importPack(two, "Import"); assert vault == before and len(d._store.services) == count
print("== the action editor")
sm._known.clear(); mine.address = LOCAL; act = Action("aiRequest", params={"service": mine.id, "prompt": "Q"}); wf = d._store.categories[0].workflows[0]; wf.actions.append(act)
e = action_editor.ActionDialog(d, act, d._store, wf); keys_unique(e); f = e._fields; print(f["service"].control.GetStrings(), f["service"].control.GetStringSelection()); assert f["service"].read() == mine.id
combo = f["model"].control; combo.ChangeValue("b"); focus.append(combo); e._onSuggestionsFocus(Key(0), "model"); assert not combo.GetItems(); pump(lambda: combo.GetItems()); assert combo.GetItems() == ["b-9", "b-10"] and combo.GetValue() == "b"
f["service"].control.SetSelection(0); assert e.onOk() and act.params["service"] == "" and act.params["model"] == "b"; e.Destroy()
act.params["service"] = "gone"; e = action_editor.ActionDialog(d, act, d._store, wf); assert e._fields["service"].control.GetStringSelection() == "(missing service)" and e.onOk() and act.params["service"] == "gone"; e.Destroy(); wf.actions.pop()
print("== no service yet"); d._store.services.clear(); none = pack(); none.store.categories[0].workflows[0].actions[0].params["service"] = ""; answers[:] = [R.YES]; d._importPack(none, "Import"); print(spoken[-1]); assert "Add one with More, Services" in spoken[-1]
for size in ((1366, 720), (1092, 566), (800, 420)):
	dialogs.available_area = lambda w, s=size: wx.Rect(0, 0, *s)
	for w in (vd.ServicesDialog(d, d._store), vd.ServiceDialog(d, Service(), d._store, "t"), vd._ForeignServiceDialog(d, "t", "x " * 300, ["a"])):
		s = w.GetSize(); print(type(w).__name__, s, w.body.HasScrollbar(wx.HORIZONTAL)); assert s.width <= size[0] and s.height <= size[1]; w.Destroy()
assert not any(v in t for v in VALUES for t in map(str, spoken + asked)), "a value was spoken or shown"
assert not failed, failed
print("ALL OK"); sys.stdout.flush(); os._exit(0)
