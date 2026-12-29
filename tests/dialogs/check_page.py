"""Types into the page of a conversation with real key messages: Tab and Shift+Tab lead in and out, Escape, access keys,
Alt+F4 and Control+C work in it, links open outside, and an answer moves neither the focus nor the selection.
A path as an argument is a folder for pictures of the window."""
import private_desktop, ctypes, os, sys, time
from ctypes import wintypes as w
SHOTS = sys.argv[1] if len(sys.argv) > 1 else ""
if SHOTS: ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # as sharp as in NVDA
import wx
real = {(c, n): c.__dict__[n] for c in (getattr(wx, x) for x in dir(wx)) if isinstance(c, type) and issubclass(c, wx.Window) for n in ("Show", "ShowModal", "SetFocus") if n in c.__dict__}
find = wx.Window.FindFocus
from harness import *
for (c, n), f in real.items(): setattr(c, n, f)
wx.Window.FindFocus = find
from keycubes import conversation_dialog as cd, conversation_view as cv, services
from keycubes.actions.builtins._ai import Conversation
from keycubes.conversation_page import text_to_read, turn_piece
cd.has_nvda_focus = lambda window: True
u = ctypes.WinDLL("user32"); u.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]; u.GetFocus.restype = w.HWND
u.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]; u.IsWindow.argtypes = [w.HWND]
opened = []; cv.open_with_windows = opened.append
DOCUMENT = """<!doctype html><html lang="ar"><head><title>x</title></head><body><h1>خطة إمكانية الوصول</h1><p>هذا مستند فيه <a href="https://one.example/">رابط أول</a>
 و<a href="mailto:someone@two.example">رابط ثان</a>.</p><section><h2>Budget</h2><table><thead><tr><th>البند</th><th>Cost</th></tr></thead><tbody><tr><td>التدريب</td><td>1200</td></tr></tbody></table></section>
 <ul><li>Mixed: مرحبا</li><li>مرحبا mixed</li></ul></body></html>"""
ANSWER = "Here is what matters:\n1. **Training** costs 1200.\n   - It is the only item.\n2. See [the plan](https://three.example/).\n\n| Item | Cost |\n|---|---|\n| Training | 1200 |\n\n```\nprint('x')\n```"
def conversation(text=""):
	return Conversation(services.connection(services.KINDS["other"], "http://127.0.0.1:9/v1", "K", "m"), "", [], [], text)
def hold(*keys):
	"""The state of the keys, for this thread only."""
	state = (ctypes.c_ubyte * 256)()
	for k in keys: state[k] = 0x80
	u.SetKeyboardState(state)
def press(key, *modifiers, hook=True):
	"""A key as from a keyboard. wx sees it first in a keyboard hook, which posted messages do not reach. Without ``hook``: as if that failed."""
	if hook:
		event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK); event.SetKeyCode({0x1B: wx.WXK_ESCAPE, 0x0D: wx.WXK_RETURN, 9: wx.WXK_TAB}.get(key, key)); event.SetControlDown(0x11 in modifiers); event.SetShiftDown(0x10 in modifiers); event.SetAltDown(0x12 in modifiers)
		window = find(); event.SetEventObject(window)
		if window.ProcessEvent(event): return
	hold(*modifiers); u.PostMessageW(u.GetFocus(), 0x104 if 0x12 in modifiers else 0x100, key, 0x20000001 if 0x12 in modifiers else 1)
def access_key(letter): u.PostMessageW(u.GetFocus(), 0x106, ord(letter), 0x20000001)
def window_class(): name = ctypes.create_unicode_buffer(99); u.GetClassNameW(u.GetFocus(), name, 99); return name.value
def picture(d, name):
	if not SHOTS: return
	size = d.GetSize(); bitmap = wx.Bitmap(size.width, size.height); dc = wx.MemoryDC(bitmap); ctypes.windll.user32.PrintWindow(w.HWND(d.Handle), w.HDC(dc.GetHandle()), 2); dc.SelectObject(wx.NullBitmap); bitmap.SaveFile(os.path.join(SHOTS, name + ".png"), wx.BITMAP_TYPE_PNG)
problems = []; finished = []
def show(steps, talk, begin):
	"""In a modal loop, with the pauses that ``steps`` yields in seconds."""
	d = cd.ConversationDialog(frame, "Test", talk, 5, begin); spoken.clear(); opened.clear(); hold()
	def drive(g):
		hold()
		try: pause = next(g)
		except StopIteration: finished.append(steps.__name__); return
		except BaseException as e:
			import traceback; traceback.print_exc(); problems.append(e); d and d.EndModal(1); return
		wx.CallLater(int((pause or .15) * 1000), drive, g)
	wx.CallLater(300, drive, steps(d)); d.ShowModal(); alive = d.view.control.Handle; d.Destroy(); wx.GUIEventLoop().ProcessIdle()
	assert not problems, problems; assert not u.IsWindow(alive)
def closed(d): return not d or not d.IsModal()
def js(d, script): ok, value = d.view.control.RunScript(script); assert ok, script; return value
def active(d): return js(d, "document.activeElement.tagName + ' ' + (document.activeElement.href || '')")
def in_page(d): return window_class() == "Internet Explorer_Server" and d.view.has_focus()
def add(d, question, answer): d._conversation.add(question, answer); d.view.add(turn_piece(question, answer))

def reading(d):
	assert in_page(d), window_class()  # at once, and Internet Explorer is active:
	yield
	assert active(d) == "BODY " and not spoken; picture(d, "text")
	for link in ("https://one.example/", "mailto:someone@two.example"):
		press(9); yield; assert in_page(d) and active(d) == "A " + link, active(d)
	picture(d, "link"); press(0x0D); yield; assert opened == ["mailto:someone@two.example"] and "Budget" in js(d, "document.body.innerText"), opened
	press(9); yield; assert find() is d.questionCtrl, find()  # out after the last link
	press(9, 0x10); yield; assert in_page(d), (window_class(), find())  # and in again
	press(9, 0x10); yield; press(9, 0x10); yield; assert in_page(d), window_class()
	press(9, 0x10); yield
	if in_page(d): press(9, 0x10); yield
	assert find() and find().GetId() == wx.ID_CLOSE, find()  # out before the first link
	press(9); yield; assert in_page(d)
	# the keys of a browser do nothing, or nothing bad
	for key, *modifiers in ((0x74,), (0x4E, 0x11), (0x4F, 0x11), (0x4C, 0x11), (8,), (0x46, 0x11), (0x0D, 0x11)):
		press(key, *modifiers); yield; assert "Budget" in js(d, "document.body.innerText") and in_page(d) and not d.requests.waiting and len(opened) == 1, key
	# an answer while the user reads: the same page, focus, selection and scroll position
	js(d, "var r = document.body.createTextRange(); r.findText('Budget'); r.select(); document.links[1].focus(); window.same = 1; 0"); yield
	add(d, "What does it cost?", ANSWER); yield
	assert in_page(d) and active(d).endswith("two.example") and js(d, "same + ' ' + document.documentElement.scrollTop") == "1 0"
	assert js(d, "document.getElementsByTagName('ol').length + ' ' + document.getElementsByTagName('ul').length + ' ' + document.getElementsByTagName('table').length + ' ' + document.getElementsByTagName('h1').length") == "1 2 2 2"
	press(0x41, 0x11); yield; assert "Budget" in js(d, "document.selection.createRange().text")  # Control+A, as a sign that Control+C arrives too
	access_key("n"); yield; assert find() is d.questionCtrl
	d.questionCtrl.SetValue("سؤال طويل " * 40 + "\nالسطر الثاني"); add(d, d.questionCtrl.GetValue(), "الجواب **واضح**:\n- أول\n- second"); yield; picture(d, "answer")
	assert int(js(d, "document.documentElement.scrollTop")) > 0 and find() is d.questionCtrl
	before = d.view.control.GetSize(); d.SetSize(d.GetSize() + (200, 250)); yield .3; picture(d, "larger"); d._showStatus("Waiting"); d._showStatus(""); after = d.view.control.GetSize(); assert after.width > before.width + 150 and after.height > before.height + 200, (before, after)
	js(d, "window.location.href = 'https://a.example/'; 0"); yield; assert opened[-1] == "https://a.example/" and js(d, "same") == "1"
	js(d, "try { window.location.href = 'file:///C:/Windows/win.ini'; } catch (e) {} 0"); yield; assert len(opened) == 2 and js(d, "same") == "1"
	js(d, "window.open('https://b.example/'); 0"); yield; assert opened[-1] == "https://b.example/"
	js(d, "document.body.focus()"); yield; assert in_page(d); access_key("s"); yield; assert not d.requests.waiting or d.requests.cancel() is None
	js(d, "document.body.focus()"); yield; press(0x1B, hook=False); yield; assert closed(d), "Escape by the accelerator"
def asking(d):
	assert find() is d.questionCtrl; yield; assert spoken == ["**A cat.**"]; picture(d, "conversation")
	press(9, 0x10); yield; assert in_page(d) and js(d, "document.links.length") == "0"; yield; press(9); yield; assert find() is d.questionCtrl  # a page without links
	press(9, 0x10); yield; press(9, 0x10); yield; assert find().GetId() == wx.ID_CLOSE, find(); press(9); yield; assert in_page(d)
	# Escape in the page: first it cancels, then it closes
	d.requests.start(lambda task: time.sleep(2), lambda *a: problems.append("not cancelled")); press(0x1B, hook=False); yield; assert spoken[-1].startswith("Cancelled") and d.IsModal() and in_page(d)
	press(0x1B); yield; assert closed(d)
def alt_f4(d):
	js(d, "document.body.focus()"); yield; assert in_page(d); press(0x73, 0x12); yield; assert closed(d)
frame.Show()
model, begin = text_to_read(DOCUMENT); show(reading, conversation(model), begin)
for steps in (asking, alt_f4):
	talk = conversation(); talk.add("What is in the picture?", "**A cat.**"); show(steps, talk, turn_piece("What is in the picture?", "**A cat.**"))
loop = wx.GUIEventLoop(); wx.EventLoopBase.SetActive(loop); end = time.monotonic() + 2
while len(finished) < 3 and not problems and time.monotonic() < end: app.Yield(True); time.sleep(.01)
assert finished == ["reading", "asking", "alt_f4"] and not problems, (finished, problems)
start = time.perf_counter(); big = turn_piece("Long", "\n\n".join("## Part %d\n\nText and نص %d" % (i, i) for i in range(3000))); print("prepared in %.2f s" % (time.perf_counter() - start))
d = cd.ConversationDialog(frame, "Test", conversation(), 5, begin); start = time.perf_counter(); d.view.add(big); print("%d characters added in %.2f s" % (len(big.html), time.perf_counter() - start)); d.Destroy()
print("ALL OK"); sys.stdout.flush(); os._exit(0)
