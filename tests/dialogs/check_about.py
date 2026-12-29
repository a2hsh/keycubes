"""About this action, and F1 in the manager and its editors, with real key messages: what opens, the way of the focus, the
cursor in the fields, and the links. Once with the page, and once with the text field of NVDA before 2026.3.
A path as an argument is a folder for pictures of the window."""
import private_desktop, ctypes, os, sys, time
from ctypes import wintypes as w
from pathlib import Path
SHOTS = sys.argv[1] if len(sys.argv) > 1 else ""
import wx
real = {(c, n): c.__dict__[n] for c in (getattr(wx, x) for x in dir(wx)) if isinstance(c, type) and issubclass(c, wx.Window) for n in ("Show", "ShowModal", "SetFocus", "Raise") if n in c.__dict__}
find = wx.Window.FindFocus; navigate = wx.Window.Navigate
from harness import *
for (c, n), f in real.items(): setattr(c, n, f)
wx.Window.FindFocus = find; wx.Window.Navigate = navigate
dialogs.show_modal = lambda d: d.ShowModal()
from keycubes import guide, guide_dialog, conversation_view as cv
from keycubes.actions import registry
from keycubes.actions.base import KeycubesAction
from keycubes.model import *
sys.path.insert(0, str(HERE.parent)); sys.dont_write_bytecode = True
import help_page
guide._DOC = Path(tmp) / "مجلد doc"; help_page.build(guide._DOC)
u = ctypes.WinDLL("user32"); u.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]; u.GetFocus.restype = w.HWND
opened = []
def opens(path): opened.append(re.search(r"readme\.html#?([\w-]*)\"", Path(path).read_text(encoding="utf-8"))[1] if path.endswith(".html") else path)
import re
guide.open_with_windows = cv.open_with_windows = opens
def press(key, *modifiers):
	"""A key as from a keyboard. wx sees it first in a keyboard hook, which posted messages do not reach."""
	event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK); event.SetKeyCode({0x1B: wx.WXK_ESCAPE, 0x0D: wx.WXK_RETURN, 9: wx.WXK_TAB, 0x70: wx.WXK_F1}.get(key, key)); event.SetShiftDown(0x10 in modifiers); event.SetControlDown(0x11 in modifiers)
	window = find(); event.SetEventObject(window)
	taken = window.ProcessEvent(event)
	# Windows sends F1 a second time, as WM_KEYF1, which becomes WM_HELP, also if the hook takes the key.
	if key == 0x70: u.PostMessageW(u.GetFocus(), 0x4D, 0, 0)
	if taken or key == 0x70: return
	state = (ctypes.c_ubyte * 256)()
	for k in modifiers: state[k] = 0x80
	u.SetKeyboardState(state); u.PostMessageW(u.GetFocus(), 0x100, key, 1)
def picture(d, name):
	if not SHOTS: return
	size = d.GetSize(); bitmap = wx.Bitmap(size.width, size.height); dc = wx.MemoryDC(bitmap); ctypes.windll.user32.PrintWindow(w.HWND(d.Handle), w.HDC(dc.GetHandle()), 2); dc.SelectObject(wx.NullBitmap); bitmap.SaveFile(os.path.join(SHOTS, name + ".png"), wx.BITMAP_TYPE_PNG)
def about():
	"""The window that explains something, if it is open."""
	return next((x for x in wx.GetTopLevelWindows() if isinstance(x, guide_dialog._GuideDialog) and x and x.IsModal()), None)
def text(d): return d.view.control.RunScript("document.body.innerText")[1] if PAGE else d.view.control.GetValue()
def js(d, script): ok, value = d.view.control.RunScript(script); assert ok, script; return value
problems = []; finished = []
def drive(g):
	try: pause = next(g)
	except StopIteration: finished.append(g.__name__); return
	except BaseException as e:
		import traceback; traceback.print_exc(); problems.append(e)
		for x in reversed(wx.GetTopLevelWindows()):
			if isinstance(x, wx.Dialog) and x.IsModal(): x.EndModal(wx.ID_CANCEL)
		return
	wx.CallLater(int((pause or .2) * 1000), drive, g)
def explained(title, *parts, by=lambda: press(0x70)):
	"""F1 opens the explanation, the focus is in it, and Escape goes back to exactly the same place."""
	before = find(); selection = place(before); by(); yield .4
	d = about(); assert d and d.GetTitle() == "About: " + title, (title, d and d.GetTitle(), find())
	assert d.view.has_focus(), find(); assert not spoken, spoken
	for part in parts: assert part in text(d), (part, text(d)[:300])
	picture(d, re.sub(r"\W", "", title) + str(PAGE)); behind = len(opened); press(0x70); yield; assert about() is d and len(opened) == behind and not spoken, (opened, spoken)  # F1 does nothing there
	press(0x1B); yield .3
	assert not about() and find() is before and place(before) == selection, (title, before, find(), selection, place(before))
def place(c):
	if isinstance(c, wx.ComboBox): return c.GetTextSelection()
	if isinstance(c, wx.TextCtrl): return c.GetSelection()
	return c.GetSelection() if isinstance(c, wx.TreeCtrl) else None
def choose(d, id):
	tree = d.typeTree; group, c = tree.GetFirstChild(tree.GetRootItem())
	while group.IsOk():
		item, k = tree.GetFirstChild(group)
		while item.IsOk():
			if tree.GetItemData(item).id == id: tree.SelectItem(item); return
			item, k = tree.GetNextChild(group, k)
		group, c = tree.GetNextChild(tree.GetRootItem(), c)
	raise AssertionError(id)
def editing(d):
	yield; assert find() is d.searchCtrl; d.searchCtrl.SetValue("speak"); d.searchCtrl.SetSelection(1, 3)
	yield from explained("Announce message", "Speaks a message and shows it in braille.", "Rate %")
	press(9, 0x10); yield; assert find() is d.aboutButton and d.aboutButton.GetLabel() == "Hel&p (F1)", find(); picture(d, "editor" + str(PAGE))  # one step back from the first control
	before = d.aboutButton; press(0x20); u.PostMessageW(u.GetFocus(), 0x101, 0x20, 1); yield .4
	assert about() and about().view.has_focus(); press(0x1B); yield .3; assert find() is before
	d.searchCtrl.SetValue(""); d.typeTree.SetFocus(); choose(d, "transformText"); yield; assert find() is d.typeTree
	yield from explained("Transform text", "Replace using a list", "Slugify")
	choose(d, "announce"); yield; d.moreCheckBox.SetValue(True); d._onMoreOptions(None); f = d._fields
	c = f["message"].control; c.SetValue("one two three"); c.SetFocus(); c.SetSelection(4, 7); yield; yield from explained("Announce message")
	assert c.GetValue() == "one two three"; c.SetInsertionPoint(5); yield from explained("Announce message")
	choose(d, "aiRequest"); yield; combo = d._fields["model"].control; assert isinstance(combo, wx.ComboBox)
	combo.SetValue("abcdef"); combo.SetFocus(); yield; combo.SetTextSelection(2, 2); yield from explained(d._type.displayName)
	# links
	choose(d, "repeat"); yield; d.typeTree.SetFocus(); yield; press(0x70); yield .4; a = about(); opened.clear()
	if PAGE:
		assert js(a, "document.getElementsByTagName('h1').length") != "0" and js(a, "document.getElementsByTagName('table').length") == "1"
		press(9); yield; target = js(a, "document.activeElement.href").removeprefix("guide:"); assert target == "adding", target
		press(0x0D); yield .4; assert opened == [target] and about() is a and "Runs the actions inside it" in text(a), (opened, target); opened.clear()
	button = next(c for c in controls(a) if isinstance(c, wx.Button) and "guide" in c.GetLabel()); assert button.GetLabel() == "Open the user &guide"
	button.Command(wx.CommandEvent(wx.wxEVT_COMMAND_BUTTON_CLICKED, button.GetId())); yield; assert opened == ["repeat"], opened
	press(0x1B); yield .3; assert find() is d.typeTree
	# actions of other add-ons
	choose(d, "other.silent"); yield; assert not d.aboutButton.IsEnabled(); press(0x70); yield; assert not about() and spoken == ["There is no description"]; spoken.clear()
	choose(d, "other.explained"); yield; assert d.aboutButton.IsEnabled(); press(0x70); yield .4; a = about()
	assert a.GetTitle() == "About: Explained" and "It explains." in text(a) and not [c for c in controls(a) if isinstance(c, wx.Button) and "guide" in c.GetLabel()]
	if PAGE: assert js(a, "document.links.length + document.links[0].href") == "1https://a.example/" and js(a, "document.getElementsByTagName('li').length") == "2" and js(a, "document.scripts.length") == js(a, "2")
	press(0x1B); yield .3
	d.EndModal(wx.ID_CANCEL)
def question(d):
	yield; assert d._isFixed; yield from explained("Ask several questions (one dialog)", "Asks everything")
	d.EndModal(wx.ID_CANCEL)
def settings(titles):
	def run(d):
		yield; yield from explained(*titles); d.EndModal(wx.ID_CANCEL)
	return run
def managing(d):
	yield; d._tree.SetFocus(); store = d._store; wf = store.categories[0].workflows[0]; info = d._buttons["info"]
	def by(): wx.PostEvent(info, wx.CommandEvent(wx.wxEVT_COMMAND_BUTTON_CLICKED, info.GetId()))  # posted, because the window that opens is modal
	for node, title, part, name in (
		(outline.Node(outline.CATEGORY, store.categories[0]), "Category settings", "A category has two settings", "categories"),
		(outline.Node(outline.WORKFLOW, wf), "Workflow settings", "Enable workflow", "workflows"),
		(outline.Node(outline.INPUT, wf), "Workflow input", "Start with", "the workflow input"),
		(outline.Node(outline.ACTION, wf.actions[0]), "Wait", "Waits for a time", "Wait"),
		(outline.Node(outline.ACTION, wf.actions[1]), "If condition", "Checks something", "If condition"),
		(outline.Node(outline.SLOT, wf.actions[1], "then"), "If condition", "Checks something", "If condition"),
		(outline.Node(outline.ACTION, wf.actions[1].children["then"][0]), "Show notification", "Windows notification", "Show notification"),
		(outline.Node(outline.ACTION, wf.actions[2].children["questions"][0]), "Ask several questions (one dialog)", "Asks everything", "Question"),
	):
		d._select(node); yield; assert info.IsEnabled() and info.GetLabel() == "More &info about " + name, info.GetLabel(); yield from explained(title, part, by=by); assert d._selected().key == node.key
	wf.description = "Does it.\n<b>Workflow settings</b>"; d._select(outline.Node(outline.WORKFLOW, wf)); yield; assert info.GetLabel() == "More &info about this workflow", info.GetLabel(); yield from explained("Workflow settings", "Description of this workflow", "Does it.", "<b>Workflow settings</b>", "Enable workflow", by=by)
	by(); yield .4; shown = text(about()); assert shown.index("Does it.") < shown.index("Enable workflow"), shown[:300]
	if PAGE: assert js(about(), "document.getElementsByTagName('blockquote')[0].innerText").split() == ["Does", "it.", "<b>Workflow", "settings</b>"] and js(about(), "document.getElementsByTagName('b').length") == js(about(), "document.querySelectorAll('.piece > div b').length")
	press(0x1B); yield .3; wf.description = ""
	d._select(outline.Node(outline.ACTION, wf.actions[3])); yield; by(); yield; assert spoken == ["There is no description"] and not about(); spoken.clear()
	# F1 and Help open the guide at its beginning, wherever the focus is.
	for c in (d._tree, d._filterCtrl, d._buttons["more"], info):
		c.SetFocus(); yield; opened.clear(); press(0x70); yield; assert opened == [""] and not spoken and not about() and find() is c, (opened, spoken, find())
	opened.clear(); d.onHelp(None); assert opened == [""] and d._buttons["help"].GetLabel() == "&Help (F1)"
	d._filterCtrl.SetFocus(); d._filterCtrl.SetValue("zz"); yield .3; assert not info.IsEnabled() and info.GetLabel() == "More &info" and d._buttons["help"].IsEnabled(), info.GetLabel()
	d.Hide()
class Silent(KeycubesAction):
	id = "other.silent"; displayName = "Silent"; category = "Other"
	def run(self, ctx, params, input): return None
class Explained(Silent):
	id = "other.explained"; displayName = "Explained"
	description = "It explains.\n\n- One\n- [Two](https://a.example/)\n\n<script>bad()</script><img src='http://b.example/'>"
for t in (Silent, Explained): registry.register(t)
A = Action
def run_loop(done):
	loop = wx.GUIEventLoop(); active = wx.EventLoopActivator(loop); end = time.monotonic() + 40
	while not done() and not problems and time.monotonic() < end: app.Yield(True); app.ProcessPendingEvents(); time.sleep(.01)
	del active
frame.Show(); manager._starter_offered = True
view = cv.PageView
class NoPage:
	def __new__(cls, *a): raise ImportError
for PAGE in (True, False):
	cv.PageView = view if PAGE else NoPage
	config._store = Store(categories=[Category(name="C", workflows=[Workflow(name="W", actions=[A(type="wait"), A(type="conditional", children={"then": [A(type="notification")]}), A(type="askQuestions", children={"questions": [A(type="question")]}), A(type="gone.action")])])])
	d = manager.KeycubesDialog(frame); d.Show(); count = len(finished); wx.CallLater(200, drive, managing(d)); run_loop(lambda: len(finished) > count); assert not problems and len(finished) > count, (problems, finished)
	wf = d._store.categories[0].workflows[0]; new = A(type="announce"); wf.actions.append(new)
	for dialog, steps in (
		(lambda: action_editor.ActionDialog(frame, new, d._store, wf, True), editing),
		(lambda: action_editor.ActionDialog(frame, wf.actions[2].children["questions"][0], d._store, wf), question),
		(lambda: workflow_editor.CategoryDialog(frame, d._store.categories[0]), settings(("Category settings",))),
		(lambda: workflow_editor.WorkflowDialog(frame, wf, d._store), settings(("Workflow settings",))),
		(lambda: workflow_editor.InputDialog(frame, wf), settings(("Workflow input",))),
	):
		x = dialog(); spoken.clear(); count = len(finished); wx.CallLater(300, drive, steps(x)); x.ShowModal(); x.Destroy(); assert not problems and len(finished) == count + 1, (problems, finished)
	d.Destroy(); app.ProcessPendingEvents(); SettingsDialog._instances.clear()
print(finished); print("ALL OK"); sys.stdout.flush(); os._exit(0)
