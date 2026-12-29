"""Builds the real dialogs without ever showing a window."""
import private_desktop  # before anything that uses wx
import ast, builtins, gc, importlib, os, subprocess, sys, types, weakref, tempfile
from enum import IntEnum, Enum, auto
from pathlib import Path
import wx

from nvda_clone import NVDA

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
PKG = ROOT / "addon" / "globalPlugins" / "keycubes"
RELEASE = "release-2026.3.3"
# The dialogs run with NVDA's own helpers. They are read from the clone, not kept here.
SOURCES = {
	"bo_src.py": "baseObject.py", "gp_src.py": "globalPluginHandler.py", "ic_src.py": "inputCore.py",
	"msg_src.py": "gui/message.py", "sd_src.py": "gui/settingsDialogs.py", "sh_src.py": "scriptHandler.py",
	"nc_src.py": "gui/nvdaControls.py", "gui/guiHelper.py": "gui/guiHelper.py", "gui/dpiScalingHelper.py": "gui/dpiScalingHelper.py",
}
def nvda_source(path):
	return subprocess.run(["git", "-C", str(NVDA), "show", f"{RELEASE}:source/{path}"], capture_output=True, check=True).stdout
for _copy, _path in SOURCES.items():
	if not (HERE / _copy).exists():
		(HERE / _copy).parent.mkdir(exist_ok=True)
		(HERE / _copy).write_bytes(nvda_source(_path))
os.chdir(HERE)
builtins._ = lambda t: t
builtins.ngettext = lambda a, b, n: a if n == 1 else b
builtins.pgettext = lambda c, t: t

def forbid(*a, **k):
	raise AssertionError("tried to show a window")
def windows_only(method):
	"""``method`` for controls. A window of its own must not appear, even on this desktop."""
	def checked(self, *args, **kwargs):
		return forbid() if self.IsTopLevel() else method.__get__(self)(*args, **kwargs)
	return checked
focus = []
for name in dir(wx):
	cls = getattr(wx, name)
	if isinstance(cls, type) and issubclass(cls, wx.Window):
		for attr in ("Show", "ShowModal", "ShowWithEffect", "ShowFullScreen", "Raise", "PopupMenu", "GetPopupMenuSelectionFromUser"):
			if attr in cls.__dict__:
				setattr(cls, attr, windows_only(cls.__dict__[attr]) if attr == "Show" else forbid)
		if "SetFocus" in cls.__dict__:
			cls.SetFocus = lambda self: focus.append(self)
wx.Window.FindFocus = staticmethod(lambda: focus[-1] if focus and focus[-1] else None)
wx.Window.Navigate = lambda self, flags=0: focus.append("NAVIGATE")
wx.MessageBox = forbid

def mod(name, **attrs):
	m = sys.modules.get(name) or types.ModuleType(name)
	m.__dict__.update(attrs)
	sys.modules[name] = m
	if "." in name:
		p, _, c = name.rpartition(".")
		setattr(sys.modules[p], c, m)
	return m

class Log:
	def __getattr__(self, n):
		def f(msg, *a, **k):
			if n in ("error", "exception", "critical"):
				import traceback
				print("LOG", n, msg); traceback.print_exc()
		return f
	def isEnabledFor(self, x): return False
	DEBUG = 10
spoken = []
tmp = tempfile.mkdtemp()
mod("logHandler", log=Log())
mod("addonHandler", AddonError=type("AddonError", (Exception,), {}), initTranslation=lambda: None)
mod("NVDAState", WritePaths=types.SimpleNamespace(configDir=tmp), shouldWriteToDisk=lambda: canWrite[0])
canWrite = [True]
mod("core", _hasShutdownBeenTriggered=False, postNvdaStartup=types.SimpleNamespace())
mod("ui", message=lambda text, speechPriority=None: spoken.append(text))
mod("speech"); mod("speech.priorities", Spri=types.SimpleNamespace(NOW="now", NORMAL="normal"))
mod("queueHandler", eventQueue=None, queueFunction=lambda q, f, *a, **k: None)
for n in ("api", "tones", "textInfos", "treeInterceptorHandler", "globalVars"):
	mod(n)
mod("synthDriverHandler", getSynth=lambda: None)
mod("textInfos", POSITION_SELECTION="s"); mod("treeInterceptorHandler", DocumentTreeInterceptor=object)
import ctypes
from ctypes import wintypes
_send = ctypes.WinDLL("user32").SendMessageW
_send.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]; _send.restype = ctypes.c_ssize_t
mod("winUser", sendMessage=_send)
mod("languageHandler", getLanguage=lambda: "en"); mod("keyLabels", localizedKeyLabels={})
mod("winAPI"); mod("winAPI.sessionTracking", isLockScreenModeActive=lambda: False)
mod("inputCore", manager=types.SimpleNamespace(_captureFunc=None))
class KG: pass
mod("keyboardHandler", KeyboardInputGesture=KG)
mod("globalPluginHandler", runningPlugins=set())
mod("scriptHandler", getScriptName=lambda s: s.__name__[7:], getLastScriptRepeatCount=lambda: 0)
mod("config", conf=types.SimpleNamespace(listProfiles=lambda: iter(["b", "A", "النص"])))

gui = mod("gui"); gui.__path__ = [str(HERE / "gui")]
gui._isDebug = lambda: False
gui.mainFrame = types.SimpleNamespace(prevFocus=None, prevFocusAncestors=None)
guiHelper = importlib.import_module("gui.guiHelper")
importlib.import_module("gui.dpiScalingHelper")
class ContextHelpMixin:
	"""As in NVDA, for a window without a page in the guide of NVDA."""

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self.Bind(wx.EVT_HELP, lambda evt: spoken.append("No help available here."))


mod("gui.contextHelp", ContextHelpMixin=ContextHelpMixin)
mod("gui.nvdaControls", CustomCheckListBox=wx.CheckListBox)

def extract(path, names, env):
	tree = ast.parse(Path(path).read_text(encoding="utf-8"))
	body = [n for n in tree.body if getattr(n, "name", None) in names]
	m = ast.Module(body, []); exec(compile(m, str(path), "exec"), env); return env
import time
from abc import abstractmethod
from collections.abc import Callable as CallableType
from typing import NamedTuple, Callable, Any
import wx.lib.mixins.listctrl as listmix
gui.nvdaControls.AutoWidthColumnListCtrl = extract(
	HERE / "nc_src.py", {"AutoWidthColumnListCtrl"}, dict(wx=wx, listmix=listmix, Callable=CallableType)
)["AutoWidthColumnListCtrl"]
env = extract(HERE / "sd_src.py", {"SettingsDialog"}, dict(wx=wx, gui=gui, guiHelper=guiHelper, log=Log(), weakref=weakref, IntEnum=IntEnum, abstractmethod=abstractmethod, time=time,
	DpiScalingHelperMixinWithoutInit=gui.dpiScalingHelper.DpiScalingHelperMixinWithoutInit, __name__="gui.settingsDialogs"))
SettingsDialog = env["SettingsDialog"]
mod("gui.settingsDialogs", SettingsDialog=SettingsDialog)
menv = extract(HERE / "msg_src.py", {"ReturnCode", "Button", "DefaultButton", "DefaultButtonSet", "DialogType"},
	dict(wx=wx, IntEnum=IntEnum, Enum=Enum, auto=auto, NamedTuple=NamedTuple, _=lambda t: t, _Callback_T=object, wxArtID=int, __name__="gui.message"))
class MessageDialog:
	def __init__(self, parent, message, title, kind, *, buttons):
		self.message, self.title, self.kind, self.buttons = message, title, kind, buttons
mod("gui.message", MessageDialog=MessageDialog, **{k: menv[k] for k in ("ReturnCode", "DefaultButton", "DefaultButtonSet", "DialogType")})
R = menv["ReturnCode"]
mod("keycubes").__path__ = [str(PKG)]

app = wx.App(False)
frame = wx.Frame(None)
answers = []   # callables taking the dialog, or plain results
asked = []
def show_modal(d):
	asked.append(d.message if isinstance(d, MessageDialog) else d.GetTitle())
	a = answers.pop(0)
	return a(d) if callable(a) else a
# Never the real Credential Manager: this runs on the user's own computer.
from keycubes import credential_manager as cm
vault = {}  # target -> value, or an exception to raise
users = {}
def _read(target):
	if isinstance(vault.get(target), Exception): raise vault[target]
	return vault.get(target)
def _list_all():
	if "FAIL" in vault: raise OSError("refused")
	return [cm.CredentialInfo(t, users.get(t, "")) for t in sorted(vault, key=str.casefold)]
def _write(target, value, user, comment):
	same = next((t for t in vault if t.casefold() == target.casefold()), target); vault[same] = value
cm.read, cm.list_all, cm.write = _read, _list_all, _write
cm.delete = lambda target: vault.pop(target, None) is not None
for _n in ("CredReadW", "CredWriteW", "CredDeleteW", "CredEnumerateW"): setattr(cm._advapi32, _n, forbid)
from keycubes import focus_settling
# There is no message loop that could wait for NVDA, so messages are spoken at once.
focus_settling.when_settled = lambda fn, closing=None: fn()
from keycubes import dialogs, manager, action_editor, workflow_editor, config, model, outline, transfer
config.get_store()  # storage refuses to write a file it has never read
for m in (dialogs, manager, action_editor):
	m.show_modal = show_modal

def controls(window, depth=0):
	for c in window.GetChildren():
		if c.IsTopLevel(): continue
		yield c
		yield from controls(c)
def labels(window):
	return [c.GetLabel() for c in controls(window) if isinstance(c, (wx.StaticText, wx.Button, wx.CheckBox))]
def keys_unique(window):
	ks = [l.replace("&&", "")[l.replace("&&", "").index("&") + 1].casefold() for l in labels(window) if "&" in l.replace("&&", "")]
	dup = {k for k in ks if ks.count(k) > 1}
	assert not dup, (dup, labels(window))
	return ks
def describe(window):
	last = ""
	for c in controls(window):
		if isinstance(c, wx.StaticText): last = c.GetLabel(); continue
		if isinstance(c, (wx.Panel, wx.StaticLine)) and type(c).__name__ in ("Panel", "StaticLine"): continue
		own = c.GetLabel() if isinstance(c, (wx.Button, wx.CheckBox)) else "[%s]" % last
		print("  ", type(c).__mro__[1].__name__ if type(c).__name__ == "WxCtrlWithEnableEvnt" else type(c).__name__, own, "" if c.IsEnabled() else "(disabled)")
def click(window, button):
	window.ProcessEvent(wx.CommandEvent(wx.wxEVT_COMMAND_BUTTON_CLICKED, button if isinstance(button, int) else button.GetId())) if isinstance(button, int) else button.Command(wx.CommandEvent(wx.wxEVT_COMMAND_BUTTON_CLICKED, button.GetId()))
