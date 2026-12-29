"""Files and pictures on a real clipboard, read back by wx and by Windows. Not the clipboard of the user."""
import ctypes
# A window station of its own as well, because the clipboard belongs to the window station.
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.CreateWindowStationW.restype = ctypes.c_void_p
_user32.SetProcessWindowStation.argtypes = [ctypes.c_void_p]
station = _user32.CreateWindowStationW(None, 0, 0x37F, None)
if not station or not _user32.SetProcessWindowStation(station): raise ctypes.WinError(ctypes.get_last_error())
from harness import *
import contextlib, io, struct
from keycubes.actions import engine, registry
from keycubes.actions.builtins import _clipboard_files as cf, _images
from keycubes.model import Action
folder = Path(tmp)
logged = []
class Target(wx.Log):
	def DoLogTextAtLevel(self, level, text): logged.append(text)
wx.Log.SetActiveTarget(Target())
_user32.OpenClipboard.argtypes = _user32.GetWindowThreadProcessId.argtypes = None
@contextlib.contextmanager
def open_clipboard(window):
	if not _user32.OpenClipboard(wintypes.HWND(window)): raise ctypes.WinError(ctypes.get_last_error())
	try: yield
	finally: _user32.CloseClipboard()
def empty_clipboard():
	if not _user32.EmptyClipboard(): raise ctypes.WinError(ctypes.get_last_error())
sys.modules["winUser"].openClipboard, sys.modules["winUser"].emptyClipboard = open_clipboard, empty_clipboard
gui.mainFrame.Handle = frame.GetHandle()
sys.modules["winUser"].getClipboardData = lambda format_: "text"
def act(mode, text=""):
	return registry.get("clipboard").run(engine.ActionContext(engine._RunState(), Action(type="clipboard"), "", 0), {"mode": mode, "text": text}, "")
kernel = ctypes.WinDLL("kernel32"); kernel.GlobalLock.restype = ctypes.c_void_p; kernel.GlobalSize.restype = ctypes.c_size_t
kernel.GlobalLock.argtypes = kernel.GlobalUnlock.argtypes = kernel.GlobalSize.argtypes = [ctypes.c_void_p]
def raw(format_):
	with open_clipboard(None):
		block = cf._user32.GetClipboardData(format_)
		if not block: return None
		data = ctypes.string_at(kernel.GlobalLock(block), kernel.GlobalSize(block)); kernel.GlobalUnlock(block); return data
def pasted(data):
	assert wx.TheClipboard.Open()
	try: return data if wx.TheClipboard.GetData(data) else None
	finally: wx.TheClipboard.Close()
def files(): return pasted(wx.FileDataObject()).GetFilenames()
def picture():
	data = pasted(wx.BitmapDataObject()); return data and data.GetBitmap().ConvertToImage()
def colour(i, x, y): return i.GetRed(x, y), i.GetGreen(x, y), i.GetBlue(x, y)
def near(a, b): return all(abs(x - y) < 12 for x, y in zip(a, b, strict=True))
RED, BLUE, WHITE = (200, 20, 10), (10, 20, 200), (255,) * 3
def halves(w, h):
	"""Red on the left, blue on the right."""
	i = wx.Image(w, h); i.SetRGB(wx.Rect(0, 0, w // 2, h), *RED); i.SetRGB(wx.Rect(w // 2, 0, w - w // 2, h), *BLUE); return i
def save(image, name, kind):
	path = folder / name; assert image.SaveFile(str(path), kind); return str(path)
PNG, EFFECT = cf._registered("PNG"), cf._registered("Preferred DropEffect")

# files, and what Get makes of them
one, two = folder / "ملف 😀 & x.txt", folder / "b.txt"
one.write_text("x"); two.write_text("y"); both = "%s\n%s" % (one, two)
assert act("setFiles", both) is None and files() == [str(one), str(two)] and act("get") == both
assert raw(EFFECT)[:4] == b"\1\0\0\0" and picture() is None and raw(PNG) is None
act("setFiles", str(one)); assert files() == [str(one)] and picture() is None
# "Copy" in a program with an open clipboard: it is waited for, and then reported
with open_clipboard(None):
	real, engine._CLIPBOARD_RETRIES_S = engine._CLIPBOARD_RETRIES_S, (0, 0)
	for mode in ("setFiles", "get"):
		try: act(mode, str(two)); print("NOTE", mode, "is not refused by a clipboard that this thread has open")
		except RuntimeError as e: assert "in use" in str(e)
	engine._CLIPBOARD_RETRIES_S = real
# pictures: the file, the pixels in the format of Windows, and a PNG file also as it is
# The odd width needs padding at the end of each row.
for kind, name in ((wx.BITMAP_TYPE_PNG, "صورة.png"), (wx.BITMAP_TYPE_JPEG, "a.jpg"), (wx.BITMAP_TYPE_BMP, "a.bmp"), (wx.BITMAP_TYPE_TIFF, "a.tif")):
	path = save(halves(41, 23), name, kind); act("setFiles", path); i = picture(); dib = raw(8)
	assert files() == [path] and i.GetSize() == (41, 23) and near(colour(i, 3, 3), RED) and near(colour(i, 38, 20), BLUE), name
	assert struct.unpack_from("<LllHHL", dib) == (40, 41, 23, 1, 24, 0) and len(dib) >= 40 + 124 * 23
	assert (raw(PNG) == Path(path).read_bytes()) == (name[-3:] == "png"), name
	assert raw(17)[:4] == struct.pack("<L", 124)  # Windows makes CF_DIBV5 from it
# transparent parts are white for programs that do not know PNG
i = halves(20, 20); i.InitAlpha(); i.SetAlpha(bytes([0] * 200 + [255] * 200)); path = save(i, "alpha.png", wx.BITMAP_TYPE_PNG); act("setFiles", path)
i = picture(); print("alpha", colour(i, 2, 2), colour(i, 2, 17)); assert colour(i, 2, 2) == WHITE and colour(i, 2, 17) == RED and wx.Image(io.BytesIO(raw(PNG))).HasAlpha()
# a photo is turned the way its camera noted it
jpeg = Path(save(halves(40, 20), "photo.jpg", wx.BITMAP_TYPE_JPEG)); data = jpeg.read_bytes()
for value, size, corner in ((1, (40, 20), RED), (3, (40, 20), BLUE), (6, (20, 40), RED), (8, (20, 40), BLUE)):
	tiff = b"II" + struct.pack("<HLH", 42, 8, 1) + struct.pack("<HHLHH", 0x0112, 3, 1, value, 0) + bytes(4)
	jpeg.write_bytes(data[:2] + b"\xff\xe1" + struct.pack(">H", len(tiff) + 8) + b"Exif\0\0" + tiff + data[2:])
	act("setFiles", str(jpeg)); i = picture(); assert i.GetSize() == size and near(colour(i, 3, 3), corner), (value, i.GetSize(), colour(i, 3, 3))
# pictures that wx cannot read, that are damaged or too large are copied as files only, and wx opens no window about it
for name, content in (("a.webp", b"RIFF\0\0\0\0WEBPVP8 " + bytes(30)), ("bad.png", b"\x89PNG\r\n\x1a\n" + bytes(50)), ("bad.jpg", b"\xff\xd8\xff" + bytes(50))):
	(folder / name).write_bytes(content); act("setFiles", str(folder / name)); assert files() == [str(folder / name)] and raw(8) is None and raw(PNG) is None
real, cf._MAX_PIXELS = cf._MAX_PIXELS, 100; act("setFiles", path); assert files() == [path] and raw(8) is None; cf._MAX_PIXELS = real
# text again replaces all of it
assert wx.TheClipboard.Open(); wx.TheClipboard.SetData(wx.TextDataObject("x")); wx.TheClipboard.Close(); cf_text = act("get"); assert cf_text in ("", "text"), cf_text
# how long NVDA waits for the clipboard: a picture of a 4K screen, and the largest one
for w, h in ((3840, 2160), (8000, 6250)):
	blocks = [(8, bytes(w * h * 3 + 40))]; started = time.perf_counter(); cf._put(blocks); print("%d x %d: %.0f ms" % (w, h, 1000 * (time.perf_counter() - started)))
cf._put([(13, b"x\0\0\0")])
wx.Log.FlushActive(); assert not logged, logged
print("ALL OK")
