"""Images with the real wx: converting for a request, saving a picture of the screen, and the clipboard."""
import ctypes
# A window station of its own as well, because the clipboard belongs to the window station.
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.CreateWindowStationW.restype = ctypes.c_void_p
_user32.SetProcessWindowStation.argtypes = [ctypes.c_void_p]
station = _user32.CreateWindowStationW(None, 0, 0x37F, None)
if not station or not _user32.SetProcessWindowStation(station): raise ctypes.WinError(ctypes.get_last_error())
from harness import *
import base64, io, struct, threading
from pathlib import Path
from keycubes.actions import engine, registry
from keycubes.actions.builtins import _images, get_image
from keycubes.model import Action
from keycubes import temp_files
folder = Path(tmp); tempfile.tempdir = tmp
logged = []
class Target(wx.Log):
	def DoLogTextAtLevel(self, level, text): logged.append(text)
wx.Log.SetActiveTarget(Target())
def on_worker(f, *args):
	"""On another thread, as in a workflow. Also returns how long this one was held up."""
	box, worst, last = {}, 0, time.perf_counter()
	def work():
		try: box["result"] = f(*args)
		except Exception as e: box["error"] = e
	t = threading.Thread(target=work); t.start()
	while t.is_alive():
		time.sleep(0.001); now = time.perf_counter(); worst, last = max(worst, now - last), now
	wx.Log.FlushActive()
	if "error" in box: raise box["error"]
	return box["result"], worst
def address(data, name="a.x"):
	(folder / name).write_bytes(data); (text, worst) = on_worker(_images.data_address, str(folder / name))
	kind, _comma, encoded = text.partition(";base64,"); return kind, base64.b64decode(encoded), worst
def encoded(image, kind, quality=95):
	image.SetOption(wx.IMAGE_OPTION_QUALITY, quality); s = io.BytesIO(); assert image.SaveFile(s, kind); return s.getvalue()
def look(data): i = wx.Image(io.BytesIO(data)); assert i.IsOk(); return i
def colour(i, x, y): return i.GetRed(x, y), i.GetGreen(x, y), i.GetBlue(x, y)
def near(a, b): return all(abs(x - y) < 12 for x, y in zip(a, b, strict=True))
RED, BLUE, WHITE, BLACK = (200, 20, 10), (10, 20, 200), (255,) * 3, (0,) * 3
def halves(w, h):
	"""Red on the left, blue on the right."""
	i = wx.Image(w, h); i.SetRGB(wx.Rect(0, 0, w // 2, h), *RED); i.SetRGB(wx.Rect(w // 2, 0, w - w // 2, h), *BLUE); return i

# sent as it is, to the last byte
for kind, mime in ((wx.BITMAP_TYPE_PNG, "image/png"), (wx.BITMAP_TYPE_JPEG, "image/jpeg")):
	data = encoded(halves(40, 20), kind); assert address(data)[:2] == ("data:" + mime, data)
# types that services do not accept
for kind in (wx.BITMAP_TYPE_BMP, wx.BITMAP_TYPE_TIFF, wx.BITMAP_TYPE_ICO):  # wx cannot save a GIF: see below
	source = halves(40, 20)
	mime, data, _w = address(encoded(source, kind)); i = look(data); print(kind, mime, i.GetSize(), colour(i, 5, 10))
	assert mime == "data:image/jpeg" and data[:3] == b"\xff\xd8\xff" and i.GetSize() == (40, 20) and near(colour(i, 5, 10), colour(source, 5, 10))
# transparent parts become white, both kinds of transparency
i = wx.Image(20, 20); i.InitAlpha(); i.SetAlpha(bytes([0] * 200 + [255] * 200))
j = look(address(encoded(i, wx.BITMAP_TYPE_TIFF))[1]); print("alpha", colour(j, 2, 2), colour(j, 2, 17)); assert near(colour(j, 2, 2), WHITE) and near(colour(j, 2, 17), BLACK)
gif = b"GIF89a" + struct.pack("<HHBBB", 1, 1, 0x80, 0, 0) + bytes(6) + b"!\xf9\4\1\0\0\0\0" + b"," + struct.pack("<HHHHB", 0, 0, 1, 1, 0) + b"\2\2D\1\0;"
j = look(address(gif)[1]); print("mask", colour(j, 0, 0)); assert near(colour(j, 0, 0), WHITE)
# too large: the worst case, noise, has to stay below the limit, whatever its shape
noise = wx.Image(4000, 4000, os.urandom(4000 * 4000 * 3))
for kind in (wx.BITMAP_TYPE_PNG, wx.BITMAP_TYPE_JPEG):
	big = encoded(noise, kind, 100); started = time.perf_counter(); mime, data, worst = address(big); i = look(data)
	print("large", len(big), "->", len(data), i.GetSize(), "%.1f s, main thread held up %.0f ms" % (time.perf_counter() - started, worst * 1000))
	assert len(big) > _images._MAX_SENT_BYTES > len(data) and mime == "data:image/jpeg" and i.GetSize() == (2560, 2560)
	assert len(data) * 4 / 3 < 15_000_000 and worst < 0.25
limit, _images._MAX_SENT_BYTES = _images._MAX_SENT_BYTES, 100  # from here on, everything is too large
assert look(address(encoded(halves(9000, 30), wx.BITMAP_TYPE_JPEG))[1]).GetSize().width == 2560
assert look(address(encoded(halves(9000, 1), wx.BITMAP_TYPE_PNG))[1]).GetSize() == (2560, 1)
# a photo is turned the way its camera noted it, in both byte orders
jpeg = encoded(halves(40, 20), wx.BITMAP_TYPE_JPEG)
def with_note(order, value):
	tiff = {"<": b"II", ">": b"MM"}[order] + struct.pack(order + "HLH", 42, 8, 2) + struct.pack(order + "HHLHH", 0x010F, 3, 1, 9, 0) + struct.pack(order + "HHLHH", 0x0112, 3, 1, value, 0) + bytes(4)
	return jpeg[:2] + b"\xff\xe0\0\4xx" + b"\xff\xe1" + struct.pack(">H", len(tiff) + 8) + b"Exif\0\0" + tiff + jpeg[2:]
for order in "<>":
	for value, size, corner in ((1, (40, 20), RED), (3, (40, 20), BLUE), (6, (20, 40), RED), (8, (20, 40), BLUE), (2, (40, 20), BLUE), (4, (40, 20), RED), (5, (20, 40), RED), (7, (20, 40), BLUE)):
		i = look(address(with_note(order, value))[1]); assert i.GetSize() == size and near(colour(i, 3, 3), corner), (order, value, i.GetSize(), colour(i, 3, 3))
assert _images._orientation(with_note("<", 6)[:30]) == 1 and _images._orientation(jpeg[:3]) == 1
_images._MAX_SENT_BYTES = limit
# a damaged file has an error, and wx opens no window about it
for bad in (b"BM" + bytes(50), gif[:20], b"II*\0" + bytes(9)):
	try: address(bad); raise SystemExit("no error")
	except RuntimeError as e: assert "damaged" in str(e), e
assert not logged, logged

# Change image: new files, the original stays, and nothing but pixels is kept
def change(*pictures, **params):
	files = []
	for number, data in enumerate(pictures):
		files.append(folder / ("picture %d" % number)); files[-1].write_bytes(data)
	step = Action(type="changeImage", params=params); ctx = engine.ActionContext(engine._RunState(), step, "", 0)
	text, worst = on_worker(registry.get("changeImage").run, ctx, params, "\n".join(map(str, files)))
	assert [f.read_bytes() for f in files] == list(pictures) and worst < 0.25, worst
	return [Path(line).read_bytes() for line in text.splitlines()]
def scene(w, h):
	"""The four corners differ: red and blue above, white and black below."""
	i = wx.Image(w, h); i.SetRGB(wx.Rect(0, 0, w // 2, h // 2), *RED); i.SetRGB(wx.Rect(w // 2, 0, w - w // 2, h // 2), *BLUE); i.SetRGB(wx.Rect(0, h // 2, w // 2, h - h // 2), *WHITE); return i
def corners(i): w, h = i.GetSize(); return [min((RED, BLUE, WHITE, BLACK), key=lambda c: sum(abs(x - y) for x, y in zip(c, colour(i, x0, y0)))) for x0, y0 in ((2, 2), (w - 3, 2), (2, h - 3), (w - 3, h - 3))]
upright_jpeg = encoded(scene(80, 40), wx.BITMAP_TYPE_JPEG)
stored = {1: lambda i: i, 2: lambda i: i.Mirror(), 3: lambda i: i.Rotate180(), 4: lambda i: i.Mirror(False), 5: lambda i: i.Rotate90().Mirror(), 6: lambda i: i.Rotate90(False), 7: lambda i: i.Rotate90(False).Mirror(), 8: lambda i: i.Rotate90()}
for value, turn in stored.items():  # as a camera saves the same scene
	jpeg = encoded(turn(scene(80, 40)), wx.BITMAP_TYPE_JPEG); (data,) = change(with_note("<", value), longestSide=40, format="jpeg"); i = look(data)
	assert i.GetSize() == (40, 20) and corners(i) == [RED, BLUE, WHITE, BLACK] and b"Exif" not in data, (value, i.GetSize(), corners(i))
(small, tall, wide) = change(encoded(scene(30, 20), wx.BITMAP_TYPE_PNG), encoded(scene(100, 400), wx.BITMAP_TYPE_BMP), encoded(scene(9000, 10), wx.BITMAP_TYPE_PNG), longestSide=200, format="png")
assert all(d.startswith(b"\x89PNG") for d in (small, tall, wide)) and look(small).GetSize() == (30, 20) and look(tall).GetSize() == (50, 200) and look(wide).GetSize() == (200, 1)
assert corners(look(small)) == [RED, BLUE, WHITE, BLACK] and colour(look(small), 2, 2) == RED
i = wx.Image(80, 80); i.InitAlpha(); i.SetAlpha(bytes([0] * 3200 + [255] * 3200)); clear = encoded(i, wx.BITMAP_TYPE_PNG)
(j,) = map(look, change(clear, longestSide=20, format="png")); assert j.HasAlpha() and j.GetAlpha(3, 3) == 0 and j.GetAlpha(3, 17) == 255
(j,) = map(look, change(clear, longestSide=20, format="jpeg")); assert near(colour(j, 3, 3), WHITE) and near(colour(j, 3, 17), BLACK)
(j,) = map(look, change(gif, longestSide=20, format="png")); assert j.HasAlpha() and j.GetAlpha(0, 0) == 0
import zlib
def chunk(kind, body): return struct.pack(">L", len(body)) + kind + body + struct.pack(">L", zlib.crc32(kind + body))
secret = small[:33] + chunk(b"tEXt", b"Comment\0my secret place") + small[33:]; assert look(secret).IsOk()
for kind in ("png", "jpeg"): assert b"secret" not in change(secret, format=kind)[0]
# billions of pixels in a tiny file are refused before they are read, in every type that says how many
def huge(w, h): return small[:16] + struct.pack(">LL", w, h) + small[24:]
bmp, tiff, photo = (bytearray(encoded(halves(40, 20), kind)) for kind in (wx.BITMAP_TYPE_BMP, wx.BITMAP_TYPE_TIFF, wx.BITMAP_TYPE_JPEG))
assert [_images._dimensions(bytes(d), k) for d, k in ((bmp, "image/bmp"), (tiff, "image/tiff"), (photo, "image/jpeg"), (gif, "image/gif"), (small, "image/png"))] == [(40, 20)] * 3 + [(1, 1), (30, 20)]
bmp[18:26] = struct.pack("<ll", 50000, -50000)
for data in (huge(50000, 50000), bytes(bmp), gif[:6] + struct.pack("<HH", 60000, 60000) + gif[10:]):
	try: change(data); raise SystemExit("no error")
	except RuntimeError as e: assert "too large" in str(e), e
photo = encoded(wx.Image(12000, 9000), wx.BITMAP_TYPE_JPEG)  # 108 million pixels
started = time.perf_counter(); assert look(change(photo, longestSide=1600)[0]).GetSize() == (1600, 1200); print("photo %.1f s" % (time.perf_counter() - started))
try: change(photo, longestSide=60000); raise SystemExit("no error")
except RuntimeError as e: assert "too large" in str(e), e
try: change(b"RIFFxxxxWEBP" + bytes(40)); raise SystemExit("no error")
except RuntimeError as e: assert "cannot be changed" in str(e), e
wx.Log.FlushActive(); assert not logged, logged
for path in Path(temp_files._folder).glob("image-*"): path.unlink()

# a picture of the screen: blue, green, red, unused, in the arrays that NVDA returns
class RGBQUAD(ctypes.Structure): _fields_ = [(n, ctypes.c_ubyte) for n in ("b", "g", "r", "x")]
w, h = 3840, 2160; pixels = (RGBQUAD * w * h)(); pixels[0][0] = RGBQUAD(1, 2, 3, 0); pixels[h - 1][w - 1] = RGBQUAD(4, 5, 6, 0)
path, worst = on_worker(lambda: get_image._save(_images.from_pixels(pixels, w, h))); i = wx.Image(path); print("screen", i.GetSize(), "held up %.0f ms" % (worst * 1000))
assert i.GetSize() == (w, h) and colour(i, 0, 0) == (3, 2, 1) and colour(i, w - 1, h - 1) == (6, 5, 4) and not i.HasAlpha() and worst < 0.25

# the real clipboard, but not the user's
kernel = ctypes.WinDLL("kernel32"); kernel.GlobalAlloc.restype = kernel.GlobalLock.restype = ctypes.c_void_p
kernel.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]; kernel.GlobalLock.argtypes = kernel.GlobalUnlock.argtypes = [ctypes.c_void_p]
_user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
def put(data):
	assert wx.TheClipboard.Open(); wx.TheClipboard.Clear(); assert wx.TheClipboard.SetData(data); wx.TheClipboard.Close()
def put_raw(format_, raw):
	block = kernel.GlobalAlloc(2, len(raw)); ctypes.memmove(kernel.GlobalLock(block), raw, len(raw)); kernel.GlobalUnlock(block)
	assert _user32.OpenClipboard(None); _user32.EmptyClipboard(); assert _user32.SetClipboardData(format_, block); _user32.CloseClipboard()
def get(): return registry.get("getImage").run(engine.ActionContext(engine._RunState(), Action(type="getImage"), "", 0), {"source": "clipboard"}, "")
def fails(text):
	try: get(); raise SystemExit("no error: " + text)
	except RuntimeError as e: assert text in str(e), e
put(wx.BitmapDataObject(wx.Bitmap(halves(300, 100)))); i = wx.Image(get()); assert i.GetSize() == (300, 100) and colour(i, 5, 5) == RED and colour(i, 295, 5) == BLUE
# many programs copy 32 bits per pixel and leave the last 8 empty, which must not mean transparent
put_raw(8, struct.pack("<IiiHHIIiiII", 40, 30, 20, 1, 32, 0, 2400, 0, 0, 0, 0) + bytes((10, 20, 200, 0)) * 600); i = wx.Image(get())
assert i.GetSize() == (30, 20) and colour(i, 5, 5) == (200, 20, 10) and not i.HasAlpha()
picture = folder / "صورة.png"; picture.write_bytes(encoded(halves(9, 9), wx.BITMAP_TYPE_PNG))
files = wx.FileDataObject(); files.AddFile(str(picture)); both = wx.DataObjectComposite(); both.Add(files); both.Add(wx.BitmapDataObject(wx.Bitmap(halves(3, 3)))); put(both); assert get() == str(picture)
files = wx.FileDataObject(); files.AddFile(str(picture)); files.AddFile(__file__); put(files); fails("several files")
files = wx.FileDataObject(); files.AddFile(__file__); put(files); fails("not an image")
put(wx.TextDataObject("x")); fails("no image")
wx.Log.FlushActive(); assert not logged, logged
session = Path(temp_files._folder); assert len(list(session.iterdir())) == 4; temp_files.end(); assert not session.exists()
print("ALL OK")
