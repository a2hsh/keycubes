"""Shows hostile HTML to Internet Explorer: in the page of a conversation, and in NVDA's own page for messages. Each shape has a process of
its own, whose thread has a stack of 1 megabyte like that of NVDA. Without the limits of _html_layout.py, most of them end the process
or do not come to an end. Arguments of such a process: the window, the shape, and whether its HTML is cleaned."""
import ctypes, os, subprocess, sys, threading, time
STACK_OVERFLOW = 0xC00000FD
LONGEST = 12  # seconds in which NVDA could do nothing else. Under 1 on a computer that is not busy.
RLE = "\u202b"
SHAPES = {
	"depth": lambda: "<p>x</p>" + "<div>" * 700 + "end" + "</div>" * 700,
	"tables": lambda: "<table><tr><td>" * 300 + "end" + "</td></tr></table>" * 300,
	"lists": lambda: "<ul><li><p>a</p>" * 450 + "end" + "</li></ul>" * 450,
	"spans": lambda: "<table>" + '<tr><td rowspan="1000" colspan="1000">a</td></tr>' * 1000 + "</table>end",
	"one row": lambda: "<table><tr>" + '<td colspan="1000">a</td>' * 1000 + "</tr></table>end",
	"long table": lambda: "<table>" + "<tr><td>a</td><td>b</td></tr>" * 10000 + "</table>end",
	"long line": lambda: "<p>" + "a" * 1_000_000 + "</p>end",
	"elements": lambda: "<p>" + "<b>a</b>" * 30000 + "</p>end",
	"directions": lambda: "<p>" + (RLE + "word " * 40) * 1500 + "</p>end",
	"lines": lambda: "<pre>" + (RLE + "ab\n") * 50000 + "</pre>end",
	"marks": lambda: "<p>a" + "\u0301" * 200_000 + "</p>end",
	"tabs": lambda: "<pre>" + "\t" * 500_000 + "</pre>end",
	"tabs in lines": lambda: "<pre>" + ("\t" * 20 + "x\n") * 20_000 + "</pre>end",
	"bdo": lambda: "<p>" + '<bdo dir="rtl">' * 46 + "word " * 20_000 + "</bdo>" * 46 + "</p>end",
	"bdo and directions": lambda: "<p>" + ('<bdo dir="rtl">' * 40 + RLE * 40 + "word \u0627 " * 20 + "</bdo>" * 40) * 1500 + "</p>end",
	"n'ko": lambda: "<pre>" + "\u07ca" * 100_000 + "</pre>end",
	"n'ko words": lambda: "<p>" + ("\u07ca" * 8 + " ") * 10_000 + "</p>end",
	"mongolian words": lambda: "<p>" + ("\u1823" * 8 + " ") * 20_000 + "</p>end",
	"mongolian long words": lambda: "<p>" + ("\u1823" * 100 + " ") * 500 + "</p>end",
	"tibetan": lambda: "<p>" + "\u0f56\u0f7c\u0f51\u0f0b" * 25_000 + "</p>end",
	"other scripts": lambda: "".join("<pre>%s</pre>" % (chr(block + 0x20) * 1000) for block in (*range(0xF00, 0x2000, 0x80), *range(0x10A80, 0x12000, 0x80))) + "end",
}
def show(window, shape, cleaned):
	import private_desktop, types
	from harness import NVDA, RELEASE, wx
	import wx.html2
	from keycubes.actions.builtins._html import for_page, without_loaded_content
	from keycubes.conversation_page import Piece
	from keycubes.conversation_view import PageView
	html = SHAPES[shape](); html = without_loaded_content(html) if cleaned else html
	frame = wx.Frame(None, size=(700, 500)); start = time.perf_counter()
	if window == "page":
		view = PageView(types.SimpleNamespace(addItem=lambda *a, **k: None), frame, "Test", print); control = view.control; view.add(Piece(for_page(html), ""))
	else:
		page = subprocess.run(["git", "-C", str(NVDA), "show", RELEASE + ":source/message.html"], capture_output=True, check=True).stdout.decode()
		control = wx.html2.WebView.New(frame, backend=wx.html2.WebViewBackendIE); control.SetPage(page.replace("{{MESSAGE}}", html), "")
	ctypes.windll.user32.ShowWindow(ctypes.c_void_p(frame.Handle), 1)  # on the desktop of this process; the harness keeps wx from it
	loop = wx.GUIEventLoop(); wx.EventLoopBase.SetActive(loop)
	for _i in range(40): wx.GetApp().Yield(True); time.sleep(.01)
	frame.SetSize(frame.GetSize() + (60, 60)); frame.Update(); wx.GetApp().Yield(True)
	ok, text = control.RunScript("document.body.innerText"); assert ok and "end" in text, text[-100:]
	print("%.1f" % (time.perf_counter() - start - .4), flush=True); os._exit(0)
def child(*arguments):
	ctypes.windll.kernel32.SetErrorMode(0x8003)  # no window of Windows about the crash, on any desktop
	def guarded():
		try: show(*arguments)
		except BaseException: import traceback; traceback.print_exc(); os._exit(3)
	threading.stack_size(1024 * 1024); thread = threading.Thread(target=guarded); thread.start(); thread.join()
def run(window, shape, cleaned="cleaned"):
	process = subprocess.run([sys.executable, __file__, window, shape, cleaned], capture_output=True, text=True, timeout=60, cwd=os.path.dirname(os.path.abspath(__file__)))
	return process.returncode & 0xFFFFFFFF, (process.stdout + process.stderr).strip()
if len(sys.argv) > 1: child(sys.argv[1], sys.argv[2], sys.argv[3] == "cleaned"); sys.exit()
for window in ("page", "window"):
	for shape in SHAPES:
		code, output = run(window, shape); print(window, shape, output, flush=True); assert code == 0, (window, shape, hex(code), output)
		assert float(output) < LONGEST, (window, shape, output)
code, output = run("window", "depth", "as it is"); assert code == STACK_OVERFLOW, ("this check would not notice a crash", hex(code), output)
print("ALL OK")
