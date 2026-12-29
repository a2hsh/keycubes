"""The editor inside of Do something meanwhile: {progress}, actions that take the focus, and what Stop or go back offers."""
from harness import *
from keycubes.model import *

say, ask, ai, stop = (Action(type=type_) for type_ in ("announce", "askQuestion", "aiRequest", "stopWorkflow"))
say.params, ask.params, ai.params = {"message": "x"}, {"question": "x"}, {"prompt": "x"}
main_say = Action(type="announce", params={"message": "x"})
inside = Action(type="repeat", params={"count": 2}, children={"body": [stop]})
owner = Action(type="doMeanwhile", children={"do": [main_say], "meanwhile": [say, ask, ai, inside]})
loop = Action(type="repeat", params={"count": 2}, children={"body": [owner]})
workflow = Workflow(name="W", actions=[loop])
store = Store(categories=[Category(name="C", workflows=[workflow])])


def edit(action):
	return action_editor.ActionDialog(frame, action, store, workflow)


def offered(editor):
	return [name for _label, variables in editor._variableGroups() for _text, name in variables]


# the action itself has nothing but its blocks
editor = edit(owner)
describe(editor)
keys_unique(editor)
assert not editor._fields and editor.onOk() and owner.children["do"] == [main_say]
editor.Destroy()

# {progress} is offered only in Meanwhile
for action, expected in ((say, True), (main_say, False)):
	editor = edit(action)
	assert ("progress" in offered(editor)) == expected
	editor.Destroy()

# a question is refused there, with a message and the focus on the tree of types
REFUSED = "This action takes the focus, so it cannot run in Meanwhile. Put it in Do."
editor = edit(ask)
answers[:] = [R.OK]
assert not editor.onOk() and asked[-1] == REFUSED and focus[-1] is editor.typeTree
editor.Destroy()

# Ask AI only if it opens a window
editor = edit(ai)
assert editor.onOk()
editor._fields["whenAnswered"].control.SetSelection(1)
answers[:] = [R.OK]
assert not editor.onOk() and asked[-1] == REFUSED
editor.Destroy()

# only the repetition inside of Meanwhile can be left, and nothing around it
editor = edit(stop)
assert editor._fields["operation"].control.GetItems() == ["Stop the workflow", "End this repetition", "Go on with the next item"]
editor.Destroy()
owner.children["meanwhile"].append(stop)
inside.children["body"].clear()
editor = edit(stop)
assert editor._fields["operation"].control.GetItems() == ["Stop the workflow"]
editor.Destroy()
print("ALL OK")
