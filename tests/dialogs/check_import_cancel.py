"""Cancelling an import at any step: nothing is added, and NVDA says so. Fakes only (harness.py)."""
from harness import *
from keycubes.model import *

CANCELLED = "Cancelled. No workflows were added."
manager._starter_offered = True
yes = lambda dialog: (dialog.onOk(), wx.ID_OK)[-1]
cancel = lambda dialog: wx.ID_CANCEL


class File:
	"""The file dialog of wx, which the checks cannot answer themselves."""

	def __init__(self, *args, **kwargs): pass
	def __enter__(self): return self
	def __exit__(self, *args): pass
	def GetTitle(self): return "FILE"
	def GetPath(self): return os.path.join(tmp, "import.json")


wx.FileDialog = File


def pack():
	"""An import that asks everything: which workflows, the workflow they run, the risk, a question, a secret, a service."""
	return transfer.parse_pack({
		"services": [{"id": "s", "kind": "openai", "name": "Other", "address": "https://one.example", "models": {"chat": "m"}, "key": "k"}],
		"categories": [{"name": "P", "workflows": [
			{"name": "One", "actions": [
				{"type": "aiRequest", "params": {"service": "s", "prompt": "%%q%% {secret:missing}"}},
				{"type": "runSubWorkflow", "params": {"workflowId": "two"}},
			]},
			{"name": "Two", "id": "two", "actions": []},
		]}],
		"importQuestions": [{"token": "q", "prompt": "Q", "default": "x"}],
	})


def only_first(dialog):
	dialog._list.Check(1, False)
	return yes(dialog)


d = manager.KeycubesDialog(frame)
STEPS = [("the list of workflows", only_first), ("the workflow they run", R.YES), ("the warning", R.YES), ("the question", yes), ("the secret", yes), ("the service", yes)]
REFUSALS = [cancel, R.CANCEL, R.NO, cancel, cancel, cancel]
for number, ((name, _answer), refusal) in enumerate(zip(STEPS, REFUSALS, strict=True)):
	print("== cancelled at", name)
	spoken.clear(); asked.clear()
	answers[:] = [answer for _name, answer in STEPS[:number]] + [refusal]
	d._importPack(pack(), "Import")
	print(asked[-1])
	assert not answers and len(asked) == number + 1, (answers, asked)
	assert spoken == [CANCELLED], spoken
	assert not d._store.categories and not d._store.services and not vault

print("== cancelled in the file dialog")
spoken.clear(); answers[:] = [wx.ID_CANCEL]; d.onImport(None); assert spoken == [CANCELLED], spoken
print("== cancelled in the list of starter workflows")
spoken.clear(); answers[:] = [cancel]; d.onAddStarterPack(None); assert spoken == [CANCELLED], spoken
assert not d._store.categories
print("== not cancelled")
spoken.clear(); answers[:] = [R.YES]; d._importPack(transfer.parse_pack({"categories": [{"workflows": [{"name": "x", "actions": []}]}]}), "Import")
print(spoken); assert len(spoken) == 1 and spoken[0].startswith("Added 1 workflow"), spoken
print("ALL OK")
