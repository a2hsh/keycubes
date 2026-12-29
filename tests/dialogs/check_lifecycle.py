"""Runs the plugin's real start-up, commands and termination with NVDA's own gesture code."""
import sys, types, importlib.util, json, os, time
from pathlib import Path
from harness import *
import harness as h

# Undo the submodule imports of the harness: the package has to be imported from scratch.
for n in [n for n in sys.modules if n.startswith("keycubes")]: del sys.modules[n]
mod("garbageHandler", TrackedObject=object)
import logHandler
src = Path("bo_src.py").read_text(encoding="utf-8")
bo = mod("baseObject"); exec(compile(src, "baseObject", "exec"), bo.__dict__)
ic = sys.modules["inputCore"]
ienv = extract("ic_src.py", {"normalizeGestureIdentifier"}, {}); ic.normalizeGestureIdentifier = ienv["normalizeGestureIdentifier"]
import typing
senv = extract("sh_src.py", {"script"}, dict(log=logHandler.log, Optional=typing.Optional, List=typing.List, Any=typing.Any, Callable=typing.Callable, speech=types.SimpleNamespace(), Iterator=typing.Iterator, Iterable=typing.Iterable, inputCore=ic, types=types, __name__="scriptHandler"))
sys.modules["scriptHandler"].script = senv["script"]
genv = extract("gp_src.py", {"GlobalPlugin"}, dict(baseObject=bo, __name__="globalPluginHandler"))
sys.modules["globalPluginHandler"].GlobalPlugin = genv["GlobalPlugin"]
class Action:
	def __init__(s): s.h = []
	def register(s, f): s.h.append(f)
	def unregister(s, f): s.h.remove(f)
core = sys.modules["core"]; core.postNvdaStartup = Action()
conf = sys.modules["config"]; conf.post_configProfileSwitch = Action(); conf.conf.profiles = [types.SimpleNamespace(name=None)]
secure = sys.modules["globalVars"].appArgs = types.SimpleNamespace(secure=False)
tray = wx.Frame(None); tray.toolsMenu = wx.Menu()
popped = []
gui.mainFrame = types.SimpleNamespace(sysTrayIcon=tray, popupSettingsDialog=popped.append, Handle=1)
documents = []
sys.modules["ui"].browseableMessage = lambda *a, **k: documents.append(a)
timers = []
wx.CallLater = lambda ms, f, *a: timers.append((ms, f)) or types.SimpleNamespace(Stop=lambda: timers.clear())

def load():
	for n in [n for n in sys.modules if n.startswith("keycubes")]: del sys.modules[n]
	spec = importlib.util.spec_from_file_location("keycubes", h.PKG / "__init__.py", submodule_search_locations=[str(h.PKG)])
	m = importlib.util.module_from_spec(spec); sys.modules["keycubes"] = m; spec.loader.exec_module(m); return m

def wf(name, gesture, **k): return dict(name=name, enabled=True, gesture=gesture, actions=[], **k)
path = Path(h.tmp) / "keycubes.json"
path.write_text(json.dumps({"categories": [{"name": "C", "workflows": [
	wf("A", "kb:control+alt+k"), wf("B", "kb:nvda+shift+k"), wf("T", None, triggerType="timeOfDay", triggerParams={"time": "09:00"})]}]}))
import tempfile; tempfile.tempdir = h.tmp; left = Path(h.tmp) / "keycubes-files-crashed"; left.mkdir(); (left / "in-use").touch(); (left / "image-1.png").touch()
m = load(); p = m.GlobalPlugin()
picture = Path(m.temp_files.new_path(".png")); picture.touch()  # a picture of this session, and one that a crash left
g = {k: v.__name__ for k, v in p._gestureMap.items()}
print(g)
assert g == {"kb:k+nvda+shift": "script_openLayer", "kb:alt+control+k": "script_runBoundWorkflow"}
assert tray.toolsMenu.GetMenuItemCount() == 1 and p._toolsMenuItem.GetItemLabelText().startswith("Keycubes")
assert list(p._triggers._pollTimers) == ["timeOfDay"]
ran = []; m.actions.run_workflow = lambda w, **k: ran.append(w.name)
p.script_runBoundWorkflow(types.SimpleNamespace(normalizedIdentifiers=["kb(desktop):alt+control+k", "kb:alt+control+k"])); assert ran == ["A"]
p.script_openManager(None); p._onToolsMenu(None); assert len(popped) == 2
p.script_showHistory(None); assert documents
h.spoken.clear(); p.script_stopWorkflows(None); p.script_reportRunning(None); assert h.spoken == ["No workflows are running"] * 2
# what is running: once speaks, twice opens the window, and the end of the plugin closes it
run = m.actions.engine._Run("", "Timer"); m.actions.engine._runs.add(run); shows = []; gui.mainFrame.prePopup = gui.mainFrame.postPopup = lambda: None
h.spoken.clear(); p.script_reportRunning(None); assert h.spoken == ["Timer"] and not m.running_dialog._window
m.getLastScriptRepeatCount = lambda: 1; real = m.running_dialog.RunningDialog; m.running_dialog.RunningDialog = lambda parent: real(tray)
wx.Dialog.Show = lambda self: shows.append(self); p.script_reportRunning(None); app.ProcessPendingEvents(); assert shows == [m.running_dialog._window]
opened = m.running_dialog
# changing the store rebinds without losing the leader
s = m.config.get_store(); s.categories[0].workflows[0].gesture = "kb:f9"; assert m.config.set_store(s)
g = {k: v.__name__ for k, v in p._gestureMap.items()}
assert g == {"kb:k+nvda+shift": "script_openLayer", "kb:f9": "script_runBoundWorkflow"}, g
assert opened._window; p.terminate(); assert not opened._window; m.actions.engine._runs.clear()
assert not picture.parent.exists() and not left.exists()
assert tray.toolsMenu.GetMenuItemCount() == 0 and not core.postNvdaStartup.h and not conf.post_configProfileSwitch.h and not p._triggers._pollTimers
# reload, as NVDA+Control+F3 does
m = load(); p = m.GlobalPlugin(); assert "kb:f9" in p._gestureMap; p.terminate()
# damaged file
path.write_text("{broken"); h.spoken.clear(); m = load(); p = m.GlobalPlugin(); app.ProcessPendingEvents(); print(h.spoken); assert "damaged" in h.spoken[0]; p.terminate()
# locked file: told, retried, then available
path.write_text(json.dumps({"categories": [{"name": "Kept"}]}))
handle = ctypes.WinDLL("kernel32", use_last_error=True); handle.CreateFileW.restype = wintypes.HANDLE
handle.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]; handle.CloseHandle.argtypes = [wintypes.HANDLE]
f = handle.CreateFileW(str(path), 0x80000000, 0, None, 3, 0, None)
h.spoken.clear(); popped.clear(); m = load(); p = m.GlobalPlugin(); app.ProcessPendingEvents(); print(h.spoken); assert "cannot read" in h.spoken[0] and timers
p.script_openManager(None); assert not popped
timers.pop()[1](); assert timers
handle.CloseHandle(f); h.spoken.clear(); timers.pop()[1](); print(h.spoken); assert "available again" in h.spoken[0] and m.config.get_store().categories[0].name == "Kept"
p.script_openManager(None); assert popped; p.terminate()
# secure screen: the inert base class
secure.secure = True; m = load(); assert m.GlobalPlugin is genv["GlobalPlugin"]; q = m.GlobalPlugin(); assert not q._gestureMap; q.terminate()
print("ALL OK"); sys.stdout.flush(); os._exit(0)
