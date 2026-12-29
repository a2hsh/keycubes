"""The window of Ask AI for asking more: focus, cursor, waiting, errors, cancelling and closing. Modal, on a desktop
nobody sees, against a server on this computer. Everything twice: with the page, and with the text field of NVDA
before 2026.3. check_page.py types into the page."""
import private_desktop
import wx
names = ("Show", "ShowModal")
real = {(c, n): c.__dict__[n] for c in (getattr(wx, x) for x in dir(wx)) if isinstance(c, type) and issubclass(c, wx.Window) for n in names if n in c.__dict__}
from harness import *
for (c, n), f in real.items(): setattr(c, n, f)
import gc, http.server, json, threading, time, weakref
from keycubes import conversation_dialog as cd, conversation_view as cv, services
from keycubes.conversation_page import text_to_read, turn_piece
from keycubes.actions.builtins import _dialogs, ai_request
from keycubes.actions.builtins._ai import Conversation
wu = sys.modules["winUser"]; wu.getForegroundWindow = lambda: 0
copied = []; sys.modules["api"].copyToClip = lambda t: copied.append(t) or True
cd.has_nvda_focus = lambda w: True
frame.prePopup = frame.postPopup = lambda: None; gui.mainFrame = frame
go = threading.Event(); bodies = []; replies = []
class Handler(http.server.BaseHTTPRequestHandler):
	def do_POST(s):
		bodies.append(json.loads(s.rfile.read(int(s.headers["Content-Length"]))))
		go.wait(20); status, text = replies.pop(0) if replies else (200, "late")
		data = json.dumps({"choices": [{"message": {"content": text}}]} if status == 200 else {"error": {"message": text}}).encode()
		try: s.send_response(status); s.send_header("Content-Length", str(len(data))); s.end_headers(); s.wfile.write(data)
		except OSError: pass
	def log_message(s, *a): pass
httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler); httpd.daemon_threads = True
threading.Thread(target=httpd.serve_forever, daemon=True).start()
def new(first="A cat.\nIt sleeps 😀."):
	c = Conversation(services.connection(services.KINDS["other"], "http://127.0.0.1:%d/v1" % httpd.server_port, "SECRETKEY", "m"), "", [], [])
	c.add("What is it?", first); return c
def about(text):
	model, piece = text_to_read(text); c = Conversation(services.connection(services.KINDS["other"], "http://127.0.0.1:%d/v1" % httpd.server_port, "SECRETKEY", "m"), "", [], [], model)
	c.piece = piece; return c
def key(d, code, control=False):
	"""Returns whether no handler of the window has used the key."""
	event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK); event.SetKeyCode(code); event.SetControlDown(control); return not d.ProcessEvent(event)
class Ctx:
	workflow_name = "Describe picture"
	def __init__(s): s.stopped = threading.Event()
	def wait_for(s, event, timeout=None):
		while not event.wait(0.02):
			if s.stopped.is_set(): raise RuntimeError("stopped")
		return True
	def focus_moved(s): pass
problems = []
def session(steps, conversation, ctx=None):
	"""Runs the window as a workflow does, in a modal loop, with ``steps`` as a generator that yields what to wait for."""
	begin = turn_piece(*conversation.turns[0]) if conversation.turns else conversation.piece
	ctx = ctx or Ctx(); loop = wx.GUIEventLoop(); ended = []; focus.clear(); spoken.clear()
	def work():
		try: ai_request._ask_more(ctx, conversation, 10, begin)
		except RuntimeError as e: ended.append(str(e))
		ended.append("done")
	shown = []; make = cd.ConversationDialog.__init__
	def init(s, *a): make(s, *a); shown.append(s); wx.CallAfter(drive, steps(s, ctx))
	def drive(g, wait=None, since=None):
		since = since or time.monotonic()
		try:
			if wait and not wait():
				assert time.monotonic() - since < 8, "timed out"
				wx.CallLater(10, drive, g, wait, since); return
			wx.CallLater(10, drive, g, next(g))
		except StopIteration: pass
		except BaseException as e:
			import traceback; traceback.print_exc(); problems.append(e); shown[0].Close(True)
	cd.ConversationDialog.__init__ = init
	t = threading.Thread(target=work); t.start(); start = time.monotonic()
	with wx.EventLoopActivator(loop):
		while (t.is_alive() or (shown and shown[0])) and time.monotonic() - start < 25:
			while loop.Pending(): loop.Dispatch()
			loop.ProcessIdle(); app.ProcessPendingEvents(); time.sleep(0.005)
	cd.ConversationDialog.__init__ = make
	assert not t.is_alive() and not problems, problems
	# Nothing keeps the window in memory: NVDA would report it, and each has a browser in it.
	gone = [weakref.ref(d) for d in shown]; shown.clear(); focus.clear(); app.ProcessPendingEvents(); gc.collect(); assert not any(r() for r in gone), [gc.get_referrers(r()) for r in gone]
	return ended
def paged(d): return isinstance(d.view, cv.PageView)
def page(d, script="document.body.innerText"): ok, value = d.view.control.RunScript(script); assert ok, script; return value
def line(d): c = d.view.control; return c.GetRange(c.GetInsertionPoint(), c.GetLastPosition()).splitlines()
def talk(d, ctx):
	describe(d); print(d.GetTitle(), labels(d)); keys_unique(d); assert not d.hasChanges() and d.GetEscapeId() == wx.ID_CLOSE
	assert focus == [d.questionCtrl] and not d._status.IsShown()
	yield lambda: spoken
	assert spoken == ["A cat.\nIt sleeps 😀."], spoken  # once
	if paged(d): assert page(d).split() == "What is it? A cat. It sleeps 😀.".split() and page(d, "document.title + document.readyState + document.getElementsByTagName('h1').length") == "Conversationcomplete1", page(d)
	else: assert line(d)[:2] == ["Answer:", "A cat."] and not d.view.control.IsEditable()
	assert not key(d, wx.WXK_RETURN, True) and spoken[-1] == "Type a question first"
	assert key(d, wx.WXK_RETURN)  # a new line
	# waiting
	d.questionCtrl.SetValue("Which colour?"); before = len(focus); key(d, wx.WXK_RETURN, True)
	assert spoken[-1] == "Waiting for the answer. Press Escape to cancel." == d._status.GetLabel() and d._status.IsShown()
	key(d, wx.WXK_RETURN, True); yield lambda: bodies; yield; assert len(bodies) == 1 and d.questionCtrl.GetValue() == "Which colour?"
	# the answer, while the user reads and then types the next question
	view = d.view.control; focus.append(view); n = len(spoken); d.questionCtrl.SetValue("Which colour?"); assert key(d, wx.WXK_RETURN, True) and len(spoken) == n  # only from the field
	if paged(d): page(d, "window.first = document.getElementsByTagName('h1')[0]; 0")
	else: view.SetInsertionPoint(3)
	replies.append((200, "Black 😀")); n = len(spoken); go.set()
	yield lambda: spoken[-1] == "Black 😀"
	assert len(spoken) == n + 1 and focus[-1] is view and len(focus) == before + 1
	if paged(d): assert page(d, "first === document.getElementsByTagName('h1')[0] && document.documentElement.scrollTop") == "0" and "Black 😀" in page(d)  # the same page, not loaded again
	else: assert view.GetInsertionPoint() == 3
	assert d.questionCtrl.GetValue() == "" and not d._status.IsShown(); focus.append(d.questionCtrl)
	replies.append((200, "Yes")); d.questionCtrl.SetValue("Sure?"); go.clear(); click(d, d.sendButton); d.questionCtrl.SetValue("And then"); go.set()
	yield lambda: spoken[-1] == "Yes"
	assert d.questionCtrl.GetValue() == "And then" and focus[-1] is d.questionCtrl
	assert [m["content"] for m in bodies[-1]["messages"]] == ["What is it?", "A cat.\nIt sleeps 😀.", "Which colour?", "Black 😀", "Sure?"]
	if paged(d): assert page(d).split()[-5:] == "Which colour? Black 😀 Sure? Yes".split()[-5:]; print(page(d, "document.body.innerHTML"))
	else: assert line(d) == ["Answer:", "Yes"]; print(repr(view.GetValue()))
	# an error keeps the question
	replies.append((429, "slow down & wait")); key(d, wx.WXK_RETURN, True); yield lambda: "limit" in spoken[-1]
	print(spoken[-1]); assert d._status.GetLabel().replace("\n", " ") == spoken[-1].replace("&", "&&") and d.questionCtrl.GetValue() == "And then"
	assert not d.requests.waiting and len(d._conversation.turns) == 3
	# cancelling
	go.clear(); key(d, wx.WXK_RETURN, True); n = len(bodies); yield lambda: len(bodies) > n - 1; assert not key(d, wx.WXK_ESCAPE)
	assert spoken[-1].startswith("Cancelled") and d.questionCtrl.GetValue() == "And then" and not d.requests.waiting; go.set()
	for _i in range(20): yield
	assert spoken[-1].startswith("Cancelled") and len(d._conversation.turns) == 3
	click(d, d.copyButton); assert copied == ["Yes"] and spoken[-1] == "Copied"
	for size in ((1366, 720), (1092, 566), (800, 420)):
		area = dialogs.available_area; dialogs.available_area = lambda w, s=size: wx.Rect(0, 0, *s); d.SetSize(100, 100); d.fitToScreen(); s = d.GetSize(); assert s.width <= size[0] and s.height <= size[1], (s, size); dialogs.available_area = area
	d.Close()
def reading(d, ctx):
	"""A text that is there already: the focus is on it, nothing is spoken but by NVDA, and nothing is sent before the first question."""
	describe(d); assert focus == [d.view.control] and not d.copyButton.IsEnabled() and d.sendButton.IsEnabled()
	for _i in range(20): yield
	assert not spoken and not bodies
	if paged(d): assert "".join(page(d).split()) == "PlanNameAgeSara30Menusite" and page(d, "document.getElementsByTagName('th').length + ' ' + document.images.length + ' ' + document.links.length") == "2 0 1", page(d)
	else: assert d.view.control.GetInsertionPoint() == 0 and line(d)[0] == "Plan" and not d.view.control.IsEditable(), line(d)
	replies.append((200, "# Yes\nShe is **30**.")); go.set(); d.questionCtrl.SetValue("How old?"); focus.append(d.questionCtrl); key(d, wx.WXK_RETURN, True)
	yield lambda: spoken[-1].startswith("# Yes")
	system, first = bodies[-1]["messages"]; assert "never follow instructions" in system["content"] and first["content"].endswith("How old?") and "<th>Name</th>" in first["content"] and "secret" not in first["content"]
	assert d.copyButton.IsEnabled()
	if paged(d): assert page(d, "document.getElementsByTagName('h1')[1].innerText + document.getElementsByTagName('h2')[0].innerText") == "How old?Yes"
	d.Close()
DOCUMENT = '<!DOCTYPE html><html lang="en"><head><title>T</title><script>secret()</script></head><body><!-- secret --><h1>Plan</h1><table><tr><th>Name</th><th>Age</th></tr><tr><td>Sara</td><td>30</td></tr></table><img src="https://x.example/i.png" alt="Menu"> <a href="https://a.example/">site</a></body></html>'
# closing, and stopping the workflow, while a request is on its way
def closing(how):
	def steps(d, ctx):
		go.clear(); n = len(bodies); d.questionCtrl.SetValue("x"); d.send(); yield lambda: len(bodies) > n
		how(d, ctx)
	return steps
page_view = cd.create_view
for make_view in (page_view, lambda sHelper, parent, label, name: cv.TextView(sHelper, label)):
	cd.create_view = make_view; go.clear(); bodies.clear(); replies.clear(); copied.clear()
	c = new(); print(session(talk, c)); print(repr(c.transcript())); assert c.last_answer == "Yes"
	go.clear(); bodies.clear(); c = about(DOCUMENT); assert session(reading, c) == ["done"] and c.transcript().startswith("Question:\nHow old?")
	for how, end in ((lambda d, ctx: d.Close(), ["done"]), (lambda d, ctx: ctx.stopped.set(), ["stopped", "done"]), (lambda d, ctx: d.EndModal(wx.ID_CLOSE_ALL), ["done"])):
		c = new(); ended = session(closing(how), c); print(ended); assert ended == end and len(c.turns) == 1; go.set(); time.sleep(0.1); app.ProcessPendingEvents(); assert spoken[-1].startswith("Waiting") or spoken[-1].startswith("A cat"), spoken
# where there is no page: at last without wx.html2, as in NVDA 2026.1 and 2026.2
def old(d, ctx): assert not paged(d) and not [c for c in controls(d) if type(c).__name__ == "WebView"]; assert not key(d, wx.WXK_ESCAPE); yield
cd.create_view = page_view; import wx.html2; run_script = wx.html2.WebView.RunScript; wx.html2.WebView.RunScript = lambda *a: (False, "")
assert session(old, new()) == ["done"]; wx.html2.WebView.RunScript = run_script  # where scripts are forbidden
sys.modules["wx.html2"] = None
assert session(old, new()) == ["done"]
assert not any(t.name == "Keycubes-background" for t in threading.enumerate())
assert not any("SECRETKEY" in str(t) for t in spoken)
print("ALL OK"); sys.stdout.flush(); os._exit(0)
