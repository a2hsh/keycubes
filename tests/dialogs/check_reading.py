"""The window with a text that a workflow waits for: the focus, Escape, Copy and Close, with real key messages. Once with
the page, and once with the text field of NVDA before 2026.3."""
import private_desktop, ctypes, sys
from ctypes import wintypes as w
import wx
real = {(c, n): c.__dict__[n] for c in (getattr(wx, x) for x in dir(wx)) if isinstance(c, type) and issubclass(c, wx.Window) for n in ("Show", "ShowModal", "SetFocus") if n in c.__dict__}
find = wx.Window.FindFocus
from harness import *
for (c, n), f in real.items(): setattr(c, n, f)
wx.Window.FindFocus = find
from keycubes import reading_dialog
from keycubes.conversation_page import clean_piece
from keycubes.conversation_view import PageView, TextView
u = ctypes.WinDLL("user32"); u.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]; u.GetFocus.restype = w.HWND
copied = []
reading_dialog.api.copyToClip = lambda text, notify=False: copied.append(text) or True
problems = []


def escape():
	"""As from a keyboard: wx sees the key first in a hook, which posted messages do not reach."""
	event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK); event.SetKeyCode(wx.WXK_ESCAPE)
	window = find(); event.SetEventObject(window)
	if not window.ProcessEvent(event): u.PostMessageW(u.GetFocus(), 0x100, 0x1B, 1)


def show(piece, steps):
	d = reading_dialog.ReadingDialog(frame, "Title", piece)

	def drive(g):
		try: next(g)
		except StopIteration: return
		except BaseException as e:
			import traceback; traceback.print_exc(); problems.append(e); d and d.IsModal() and d.EndModal(1); return
		wx.CallLater(250, drive, g)

	wx.CallLater(300, drive, steps(d)); d.ShowModal(); d.Destroy(); wx.GUIEventLoop().ProcessIdle()
	assert not problems, problems


def text(d): return d.view.control.RunScript("document.body.innerText")[1] if isinstance(d.view, PageView) else d.view.control.GetValue()


def plain(d):
	assert d.view.has_focus() and d.GetTitle() == "Title" and "1 < 2" in text(d) and "مرحبا" in text(d)
	keys_unique(d)
	d.copyButton.Command(wx.CommandEvent(wx.wxEVT_COMMAND_BUTTON_CLICKED, d.copyButton.GetId())); yield
	assert copied[-1] == PLAIN and d.IsModal(); escape(); yield
	assert not (d and d.IsModal())  # it may be gone already


def html(d):
	assert "Heading" in text(d) and "<h1>" not in text(d)
	d.Close(True); yield  # as when the workflow is stopped
	assert not (d and d.IsModal())


PLAIN = "1 < 2 <b>\n\tمرحبا"
for kind in (PageView, TextView):
	if kind is TextView: sys.modules["wx.html2"] = None  # the import fails, as in NVDA before 2026.3
	made = []
	create = reading_dialog.create_view
	reading_dialog.create_view = lambda *args: made.append(create(*args)) or made[-1]
	show(clean_piece(PLAIN, False), plain); show(clean_piece("<h1>Heading</h1><p>x</p>", True), html)
	reading_dialog.create_view = create
	assert [type(v) for v in made] == [kind] * 2, made
print("ALL OK")
