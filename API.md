# Keycubes API reference

An NVDA add-on can add actions and kinds of services to Keycubes. This reference describes every name that it can use. To learn how to write an action, read the [developer guide](docs/developer-guide.md) instead. It starts with a complete add-on.

All names are in one module:

```python
from globalPlugins.keycubes import api as keycubes
```

The import raises `ImportError` if Keycubes is not installed or is disabled. Everything else in the package `globalPlugins.keycubes` is internal and can change in any release. The same is true for names that begin with an underscore.

The examples call the module `keycubes`. They leave out the comments for translators, and `_` stands for the translation function of your add-on.

## Contents

- [All names](#all-names)
- [What is guaranteed](#what-is-guaranteed)
- [Threads](#threads)
- [Registering actions](#registering-actions)
- [KeycubesAction](#keycubesaction)
- [Field](#field)
- [FormState](#formstate)
- [ActionContext](#actioncontext)
- [Starting a workflow](#starting-a-workflow)
- [Services](#services)
- [Web requests](#web-requests)
- [SetupNeeded](#setupneeded)
- [Placeholders](#placeholders)
- [Secrets](#secrets)
- [Errors](#errors)

## All names

| Name | Purpose |
|---|---|
| `API_VERSION` | The version of this interface, 1. See [what is guaranteed](#what-is-guaranteed). |
| `KeycubesAction` | The base class of an action. See [KeycubesAction](#keycubesaction). |
| `Field` | One setting of an action. See [Field](#field). |
| `FormState` | Says which fields do not apply at the moment. See [FormState](#formstate). |
| `ActionContext` | The type of the argument `ctx`, through which an action reaches its workflow and NVDA. See [ActionContext](#actioncontext). |
| `register_action` | Adds an action. See [registering actions](#registering-actions). |
| `unregister_action` | Removes it. See [registering actions](#registering-actions). |
| `get_action` | Finds a registered action. See [registering actions](#registering-actions). |
| `all_actions` | Lists the registered actions. See [registering actions](#registering-actions). |
| `get_store` | The categories and workflows of the user. See [starting a workflow](#starting-a-workflow). |
| `run_workflow` | Starts a workflow. See [starting a workflow](#starting-a-workflow). |
| `ServiceKind` | The base class of a kind of web service. See [ServiceKind](#servicekind). |
| `Capability` | Something that a service can do and an action needs. See [Capability](#capability). |
| `CHAT` | The capability of answering questions, which **Ask AI** uses. See [Capability](#capability). |
| `register_service_kind` | Adds a kind of service. See [registering a kind](#registering-a-kind). |
| `unregister_service_kind` | Removes it. See [registering a kind](#registering-a-kind). |
| `service_field` | A field in which the user chooses a service. See [service_field](#service_field). |
| `fetch` | Makes a web request. See [web requests](#web-requests). |
| `WebError` | The error that `fetch` raises. See [WebError](#weberror). |
| `SetupNeeded` | An error that offers to set up what is missing. See [SetupNeeded](#setupneeded). |

## What is guaranteed

`API_VERSION` is a whole number, 1. Everything in this reference belongs to version 1, and stays as described here as long as `API_VERSION` is 1. It changes only if something changes in an incompatible way. While Keycubes is a beta, before version 1.0.0, that can happen more often.

Names can be added without changing the version: functions, members of `ctx`, attributes with a default, and optional arguments. To use something that was added later, check for it, for example with `hasattr(ctx, "name")`.

Leave your actions out if `API_VERSION` is a number that you do not know. The [developer guide](docs/developer-guide.md#a-first-action-in-ten-minutes) shows an `__init__.py` that does this.

## Threads

NVDA does nearly all its work in one thread, and is silent while something else holds it up. This reference calls it the **main thread**. NVDA's functions, its objects and all of wx can be used only there.

Each run of a workflow has a thread of its own, the **workflow thread**. Keycubes calls `run` there.

| What | Thread |
|---|---|
| `run` of an action | Workflow thread |
| The members of `ctx` | Workflow thread, unless their description says something else |
| `form_state`, `takes_focus` | Both |
| `suggestions`, `summarize`, `produced_vars` | Main thread |
| `list_models` and `test` of a kind of service | A thread in the background |
| `fetch` | Workflow thread, or where `list_models` and `test` run. Never the main thread |
| Functions given to `ctx.call_on_main`, `ctx.run_on_main`, `ctx.at_end`, `ctx.show_dialog` and `SetupNeeded` | Main thread |
| `register_action`, `unregister_action`, `register_service_kind`, `unregister_service_kind`, `run_workflow` | Main thread |

In a [meanwhileBlock](#meanwhileblock), actions run on a second workflow thread, at the same time as those in the other block. So `run` of the same action can be called twice at once, as with two workflows. Keep nothing about a run in the instance.

NVDA creates and terminates global plugins on the main thread, so `GlobalPlugin.__init__` and `GlobalPlugin.terminate` are the right places for registering.

## Registering actions

An action must be registered before a workflow uses it. If a workflow has an action that is not registered, this action fails, and the user hears its id. Its settings are kept, so it works again when your add-on returns.

### register_action

`register_action(action)`

Adds an action, given as a class or as an instance. From then on, users find it in the action editor. Returns the registered instance.

If there is an action with the same `id`, the first registration counts. `register_action` then returns that one, and writes a warning to the NVDA log. So an add-on cannot replace an action of Keycubes or of another add-on.

Raises `TypeError` if the argument is not a `KeycubesAction`, and `ValueError` if it has no `id`. Main thread only.

### unregister_action

`unregister_action(action)`

Removes the class or instance that you registered. It does nothing if another registration counts for this `id`, so an add-on cannot remove an action that is not its own. Main thread only.

### get_action

`get_action(action_id)`

Returns the registered instance with this id, or `None`.

### all_actions

`all_actions()`

Returns a list of all registered instances, in the order of registration.

## KeycubesAction

The base class of every action. Make a subclass, set its attributes, and write the method `run`.

One instance is created for each action. It is used for all runs, also for several at the same time. So do not store anything in it. What belongs to one run is in `params` and `ctx`.

```python
class Greet(keycubes.KeycubesAction):
	id = "myAddon.greet"
	displayName = _("Greet someone")
	category = _("My add-on")
	description = _("Greets someone.\n\n- **Who**: the name of the person.\n\nOutput: the greeting.")
	fields = [keycubes.Field("who", _("&Who"), optional=False)]
	mainField = "who"
	consumesInput = True
	producesOutput = True
	summaryTemplate = "{who}"

	def run(self, ctx, params, input):
		who = input or ctx.interpolate(params["who"])
		return _("Hello, {name}").format(name=who)
```

### Attributes

| Attribute | Default | Purpose |
|---|---|---|
| `id` | `""` | Required. It is unique and is stored in workflows, so it never changes after a release. It begins with the name of your add-on and a dot, as in `"myAddon.greet"`. |
| `displayName` | `""` | Required. The translated name of the action. |
| `category` | `""` | The translated group in the list of actions. Without one, the action is in the group "Other". Use the name of your add-on, so that users know where the action comes from. |
| `searchWords` | `""` | Translated words by which **Search actions** finds the action too, such as `_("dialog, prompt")`. Other names for what it does belong here. The search always finds the name, the group and the labels of the choices in `fields`. |
| `description` | `""` | A translated text that explains the action: in the manager with **More info**, and in the editor with **Help (F1)**. See [description](#description). |
| `fields` | `[]` | A list of [Field](#field) objects. |
| `mainField` | `""` | The name of the field that the input stands in for. See [mainField](#mainfield). |
| `consumesInput` | `False` | Whether the editor has the option **Input from**. |
| `producesOutput` | `False` | Whether the editor has the options **Output to** and **Output name (for later actions)**. Set it to `True` if `run` returns something for later actions. |
| `handsOnResult` | `False` | For an action whose result is meant for the next action, although it has no options for its output. An example is **Set variable**, which has stored the value already. The tree then names this action as the source of the next one, unless [form_state](#form_state) disables `"outputTo"`. |
| `supportsWait` | `False` | Whether the editor has the check box **Wait until this is done**, for an action that starts something and can go on without it. Your code has to follow it. See [ctx.wait_until_finished](#ctxwait_until_finished). |
| `waitsByDefault` | `True` | Whether this check box is checked at first. |
| `supportsTimeout` | `False` | Whether the editor has the option **Timeout (ms, blank = default)**. Your code has to follow it. See [ctx.timeout_seconds](#ctxtimeout_seconds). |
| `summaryTemplate` | `""` | What the tree says after the name, as a template for `str.format`. The names in braces are names of fields, as in `"{who}"`. |
| `aboutField` | `""` | The name of a second field that says what the action is about, such as the instructions for an AI. The tree adds it if the main field is blank. |
| `blocks` | `[]` | Blocks of nested actions. See [blocks](#blocks). |
| `blockTypes` | `{}` | The only actions that a block can hold. See [blockTypes](#blocktypes). |
| `runsOneBlock` | `False` | Whether at most one block runs, and only once. See [blocks](#blocks). |
| `meanwhileBlock` | `""` | The id of the block that runs at the same time as another one. See [meanwhileBlock](#meanwhileblock). |
| `isLoop` | `False` | Whether the block runs once for each round. See [isLoop](#isloop). |
| `isMenu` | `False` | Whether the action is a menu. See [isMenu](#ismenu). |
| `firstItems` | `{}` | What the blocks of an action hold when the user adds it. See [blockTypes](#blocktypes). |

### description

What users read when they press **More info** in the manager, or F1 in the editor of the action. The actions of Keycubes itself show their section of the user guide instead. Without a description, the button **Help (F1)** is unavailable, and F1 says that there is none.

The text can have Markdown formatting, and HTML in it is cleaned. The best form is the one of the user guide: one sentence that says what the action does, a list with the fields, and a line for the output. Links to web pages open in the browser. Leave out the name of the action, which is the title of the window.

### mainField

The name of the field that holds what the action works on. Set it, and set `consumesInput` to `True`, if the action can work on the result of the action before it. Then this happens:

- If the user leaves the field blank and chooses nothing in **Input from**, the argument `input` of `run` is the previous result. The label of the field in the editor ends with "(blank = previous result)".
- If the user chooses something in **Input from**, `input` is that. The editor disables the field, and it is empty in `params`.
- If the user types something in the field, `input` is `""`. This is so even if it is a placeholder without a value.
- If [form_state](#form_state) disables the field, because it has no meaning with the present choices, `input` is `""` unless the user chose something in **Input from**.

With `optional=False` in the field, a blank main field is an error if no action has given a result yet, and `run` is not called. An empty result, or an empty text from **Input from**, reaches `run` as `""`, so check for an empty text if it matters. The editor accepts a blank main field in any case.

Leave `mainField` empty if a result that nobody meant for the action could do harm, for example if the action runs it, deletes it or sends it to other people.

### blocks

A list with an `(id, label)` pair for each block of nested actions. The id is stored in workflows, so it never changes after a release. `run` decides when the actions run:

```python
class Twice(keycubes.KeycubesAction):
	id = "myAddon.twice"
	displayName = _("Do twice")
	blocks = [("body", _("Actions"))]
	isLoop = True

	def run(self, ctx, params, input):
		for _attempt in range(2):
			ctx.check_cancelled()
			ctx.run_children("body")
```

See [ctx.run_children](#ctxrun_children).

How the tree shows blocks depends on how many there are:

- One block: its actions are directly under the action, and the user selects the action to add to it. The label of the block is not shown. The label of the action ends with "empty" if there is nothing in it.
- Several blocks: each is an item with its label, as **Then** and **Else** in **If condition**.

Give a block a useful label even if it is the only one. If a later version of the action adds a second block, the tree shows both with their labels. If a later version drops a block, and a workflow still has actions in it, the tree shows this block with its id, so that the user can move or remove them.

If `run` runs at most one of the blocks, and only once, as **If condition** does, set `runsOneBlock` to `True`. The tree then knows what the first action in a block works on. Otherwise it has to assume that a block can run several times, and that the action can get the result of the last one in the block.

### meanwhileBlock

The id of one of the `blocks`, for an action that has a block that runs beside its main one, as **Do something meanwhile** has. [ctx.run_children](#ctxrun_children) with `meanwhile=True` starts both. This action runs its first block, and the second one until the first is done:

```python
class Backup(keycubes.KeycubesAction):
	id = "myAddon.backup"
	displayName = _("Backup")
	blocks = [("steps", _("Steps")), ("report", _("Meanwhile"))]
	meanwhileBlock = "report"
	runsOneBlock = True

	def run(self, ctx, params, input):
		ctx.run_children("steps", meanwhile=True)
```

- `runsOneBlock` is about the other blocks only.
- The actions in this block get a copy of the variables and of the previous result. What they set is gone afterwards.
- In this block, `{progress}` says what the other one is doing, and the editor offers it. The text is the one of the window **Running workflows**, so it comes from [ctx.set_status](#ctxset_status).
- Actions that [take the focus](#takes_focus) are refused in it.
- For [ctx.jump](#ctxjump), there are no menus and repetitions around the block. Only `"stop"` leads out of it. It ends the workflow, and the other block is stopped as if the user had done it.

Any action can be in such a block, without anything to do for it. When the other block is done, `ctx.cancelled` is `True`, and the members that wait or check raise the same exception as when the user stops the workflow. What NVDA is speaking for the action at that moment is cut off, if it was spoken with [ctx.speak](#ctxspeak), or in a function for `ctx.call_on_main` or `ctx.run_on_main`.

### isLoop

Set it to `True` if the block runs once for each round, as in **Repeat**. The user can then use the action **Stop or go back** inside it, and the editor offers **End this repetition** and **Go on with the next item** there. You do not have to do anything else:

- If the user goes on with the next item, [ctx.run_children](#ctxrun_children) returns, and your loop goes on.
- If the user ends the repetition, `run` is left with an exception, as when the workflow is stopped, and the action gives no result. So clean up with `finally`. See [waiting and stopping](#waiting-and-stopping).

### isMenu

Set it to `True` if the user chooses here what to do, as in **Choose from a menu**. The action **Stop or go back** can then show your menu again, from inside of it or from a menu in it. Keycubes leaves `run` with an exception, and calls it again from the start with the same `input`. After 10,000 times, the action fails.

An action of yours can also do what **Stop or go back** does, with [ctx.jump](#ctxjump).

### blockTypes

For a block that holds data and not steps. **Ask several questions (one dialog)** works like this: each question is an action of its own type that never runs.

`blockTypes` is a dictionary from the id of a block to the ids of the only actions that the block can hold. The manager offers these actions in this block and nowhere else. `run` reads them with [ctx.block_items](#ctxblock_items):

```python
class Row(keycubes.KeycubesAction):
	id = "myAddon.row"
	displayName = _("Row")
	fields = [keycubes.Field("name", _("&Name"), optional=False), keycubes.Field("value", _("&Value"))]

	def run(self, ctx, params, input):
		raise RuntimeError(_("A row works only inside the action Make a table."))


class MakeTable(keycubes.KeycubesAction):
	id = "myAddon.makeTable"
	displayName = _("Make a table")
	blocks = [("rows", _("Rows"))]
	blockTypes = {"rows": (Row.id,)}
	producesOutput = True

	def run(self, ctx, params, input):
		rows = [params for type_id, params in ctx.block_items("rows") if type_id == Row.id]
		return "\n".join("%s\t%s" % (row["name"], ctx.interpolate(row["value"])) for row in rows)
```

- Register both actions.
- Check the types. A workflow from a file can hold others.
- `run` of the inner type raises an error that says where it belongs.

The items can have blocks of actions themselves, as the choices of **Choose from a menu** do. Run such a block with [ctx.run_item_block](#ctxrun_item_block). This action runs the first case that fits:

```python
class Case(keycubes.KeycubesAction):
	id = "myAddon.case"
	displayName = _("Case")
	fields = [keycubes.Field("value", _("&Value"), optional=False)]
	blocks = [("body", _("Actions"))]
	runsOneBlock = True
	summaryTemplate = "{value}"

	def run(self, ctx, params, input):
		raise RuntimeError(_("A case works only inside the action Compare."))


class Compare(keycubes.KeycubesAction):
	id = "myAddon.compare"
	displayName = _("Compare")
	fields = [keycubes.Field("text", _("&Text"))]
	mainField = "text"
	consumesInput = True
	blocks = [("cases", _("Cases"))]
	blockTypes = {"cases": (Case.id,)}
	runsOneBlock = True
	firstItems = {"cases": [(Case.id, {"value": "1"}), (Case.id, {"value": "2"})]}

	def run(self, ctx, params, input):
		text = input or ctx.interpolate(params["text"])
		for index, (type_id, case) in enumerate(ctx.block_items("cases")):
			if type_id == Case.id and ctx.interpolate(case["value"]) == text:
				ctx.run_item_block("cases", index, "body")
				return
```

- With `runsOneBlock` in the outer action, the tree knows that only the block of one item runs. So it does not offer the variables of the other items in this block. Set it in the inner action too.
- `firstItems` is a dictionary from the id of a block to a list of `(type id, params)` pairs. When the user adds the action, it has these items, so that the user sees at once what belongs in the block. If the action has only this block, the first item is then selected in the tree. `params` can leave out fields. An existing action is not changed.

### run

`run(self, ctx, params, input)`

Required. Does the work. Called on the workflow thread.

- `ctx` is an [ActionContext](#actioncontext).
- `params` is a dictionary with a value for each field, by name. If the workflow has no value for a field, because the field was added later, it is the default. Texts are as the user typed them: fill in the placeholders with [ctx.interpolate](#ctxinterpolate).
- `input` is the text to work on, or `""`. It is what the user chose in **Input from**, or the previous result if the [main field](#mainfield) is blank.

Returns the result as a text, or `None` if there is none. After `None`, the result of the action before stays the previous result.

Raise an exception if something goes wrong. See [errors](#errors).

Fields that `form_state` disables arrive blank: a text is `""`, and a choice, check box or number has its default.

A workflow file that somebody has edited can hold values that the editor would not accept, such as a text for a number or an unknown choice. You do not have to check for that everywhere. But make sure that a wrong value ends in an error, and not in harm.

### form_state

`form_state(self, values)`

Optional. Returns a [FormState](#formstate), which says which fields do not apply with these values. The default disables nothing.

`values` has the value of each field, and also `"inputFrom"`, `"outputTo"` and `"waitUntilFinished"` for the shared options, and `"jumps"`:

- `"inputFrom"` is `"none"`, `"previous"`, `"clipboard"` or `"var:"` and the name of a variable.
- `"outputTo"` is `"none"`, `"clipboard"` or `"var:"` and the name of a variable.
- `"waitUntilFinished"` is `True` or `False`.
- `"jumps"` is a list of what [ctx.jump](#ctxjump) can do where the action is in the workflow, for an action that offers it as a choice. Only the editor knows this. Before a run, all of them are in the list.

In the editor, a field of the kind `"int"` has the text that the user has typed so far. It can be empty, or not a number.

Called on the main thread by the editor after every change, and on the workflow thread before each run. So it has to be fast, and it cannot use NVDA or wx. If it raises an exception, the error is logged and nothing is disabled.

### suggestions

`suggestions(self, name, values)`

Optional. Returns the values that the editor offers for the field `name`. Called only for fields with `suggestions=True`. `values` is the same as for [form_state](#form_state), but for a `"choice"` it does not have the shared options.

- For a field of the kind `"text"`, return a list of texts. The user can still type anything else, also placeholders. The method is called when the field gets the focus, and again only after another value has changed.
- For a `"choice"`, return a list of `(value, label)` pairs, which replace `choices` in the editor. The method is called when the form is built. If the stored value is not among the pairs, the editor keeps it as an unknown option.

Called on the main thread. It can use NVDA, but the user waits for it, so it cannot use the internet or read large files. If it raises an exception, the error is logged. A text field then has an empty list, and a choice shows `choices`.

### produced_vars

`produced_vars(self, params)`

Optional. Returns a list with the names of the variables that the action sets with [ctx.set_var](#ctxset_var). The menu **Insert variable...** offers them to the actions inside and after this one, and users are warned before they remove an action whose variables are in use. Leave out the output name and the variable of **Output to**, because Keycubes knows them.

`params` is the same as for `run`, but no field is blanked. Called on the main thread.

### takes_focus

`takes_focus(self, params)`

Optional. Returns `True` if the action needs the user for itself with these `params`: if it opens a window, asks something, brings another window to the front, or records what the user says. The default is `False`.

Such an action is refused in the block **Meanwhile** of **Do something meanwhile**, and in every other [meanwhileBlock](#meanwhileblock). With two windows at once, the user would not know where they are. The editor says so when the user accepts it there, and in a run the action fails before `run` is called. If only some choices open a window, look at them:

```python
import wx


class CountWords(keycubes.KeycubesAction):
	id = "myAddon.countWords"
	displayName = _("Count words")
	fields = [
		keycubes.Field("text", _("&Text")),
		keycubes.Field("window", _("&Show the number in a window"), "bool", default=False),
	]
	producesOutput = True

	def takes_focus(self, params):
		return params["window"]

	def run(self, ctx, params, input):
		number = str(len(ctx.interpolate(params["text"]).split()))
		if params["window"]:
			ctx.show_dialog(
				lambda parent: wx.MessageDialog(parent, number, ctx.workflow_name), lambda dialog, result: None
			)
		return number
```

`params` is the same as for `run`, but in the editor no field is blanked. Called on the main thread by the editor, and on the workflow thread before a run. So it has to be fast, and it cannot use NVDA or wx. An action that calls [ctx.show_dialog](#ctxshow_dialog) without this method fails at that point instead.

### summarize

`summarize(self, params)`

Optional. Returns the text for the action in the tree. The default is `displayName`, a colon and the filled `summaryTemplate`. In that, a choice, workflow, category or service appears with its label.

If you write your own, `params` has the stored values of choices, and the labels of workflows, categories and services. A blank main field has a description such as "previous result". Never include a key. Called on the main thread. If it raises an exception, the tree shows `displayName`.

## Field

`Field(name, label, kind="text", choices=None, default="", optional=True, pathMode="open", placeholders=True, suggestions=False, more=False)`

One setting of an action. The editor makes a control for it.

- `name`: the key in `params`. It is stored in workflows, so it never changes after a release.
- `label`: the translated label. An ampersand marks the access key. If two controls have the same one, the editor changes the later one. A hint can stand in parentheses at the end. Messages about the field leave it out.
- `kind`: which control it is. See [kinds of fields](#kinds-of-fields).
- `choices`: for the kind `"choice"`, a list of `(value, label)` pairs. The values are texts. They are stored in workflows, so they never change after a release.
- `default`: the value in an action that has none. For `"choice"`, give one of the values. For `"int"` and `"count"`, give a number, and for `"bool"`, `True` or `False`.
- `optional`: if it is `False`, the editor does not accept an empty value.
- `pathMode`: for the kind `"path"`, what the button **Browse for** is for. `"open"` is a file that exists, `"save"` a file that may not exist yet, and `"folder"` a folder. It does not restrict what the user can type.
- `placeholders`: set it to `False` if `run` does not fill in placeholders in this field. The editor then does not offer **Insert variable...** for it.
- `suggestions`: whether the editor offers the values that [suggestions](#suggestions) returns. For the kinds `"text"` and `"choice"`. A choice still needs `choices`, because they are used where there is no editor, such as in the tree.
- `more`: whether the field is under **More options**, for what most users never change.

### Kinds of fields

| Kind | Control | Value in `params` |
|---|---|---|
| `"text"` | A text field with one line, or a list in which the user can type, with `suggestions=True` | A text |
| `"multiline"` | A text field with several lines | A text |
| `"path"` | A text field, and a button **Browse for** | A text |
| `"choice"` | A list of the `choices` | The value of the chosen pair |
| `"bool"` | A check box | `True` or `False` |
| `"int"` | A text field that accepts a whole number, also a negative one | A whole number |
| `"count"` | A text field that accepts a whole number of 0 or more, or a text with a placeholder | A whole number, or that text |
| `"workflow"` | A list of the other workflows | The id of a workflow, or `""` |
| `"category"` | A list of the categories | The id of a category, or `""` |

For a field in which the user chooses a service, use [service_field](#service_field).

- The kinds `"text"`, `"multiline"`, `"path"` and `"count"` take placeholders. The others never do.
- For a `"count"`, use `ctx.interpolate(str(params["name"]))`, and check the result: the value of a placeholder can be anything.
- An optional `"int"` that the user leaves empty gets its default, or 0 if that is no number.
- Use `"workflow"` and `"category"` for references, and not a text. Keycubes updates the ids when the user copies or imports workflows.

## FormState

`FormState(disabled=set(), literal=set(), choices={})`

What [form_state](#form_state) returns.

- `disabled`: a set with the names of the fields that do not apply. The editor disables them but leaves them in place, and `run` gets them blank. It can also contain the shared options `"inputFrom"`, `"outputTo"`, `"waitUntilFinished"` and `"timeout"`. These keep their values and still have an effect in a run. So ignore `input` if you disable `"inputFrom"`, and return `None` if you disable `"outputTo"`.
- `literal`: a set with the names of fields in which `run` does not fill in placeholders with these values, although it does with others. The editor then does not offer **Insert variable...** for them.
- `choices`: a dict from the names of `"choice"` fields to the values that make sense with these values of the others, as in `{"op": ["yes", "no"]}`. The editor offers only these. If the user goes back to values with other choices, their earlier choice is selected again. All values still have to be in `choices` of the [Field](#field). `run` gets the stored value as it is, also if it is not among them.

You do not have to disable the main field if **Input from** is in use, or the output and the timeout if **Wait until this is done** is not checked. Keycubes does that itself.

```python
class Convert(keycubes.KeycubesAction):
	id = "myAddon.convert"
	displayName = _("Convert text")
	fields = [
		keycubes.Field("text", _("&Text"), "multiline", optional=False),
		keycubes.Field(
			"how", _("&How"), "choice", choices=[("upper", _("Uppercase")), ("join", _("Join lines"))], default="upper"
		),
		keycubes.Field("separator", _("&Between the lines")),
	]
	mainField = "text"
	consumesInput = True
	producesOutput = True

	def form_state(self, values):
		return keycubes.FormState(disabled=set() if values["how"] == "join" else {"separator"})

	def run(self, ctx, params, input):
		text = input or ctx.interpolate(params["text"])
		if params["how"] == "join":
			return ctx.interpolate(params["separator"]).join(text.splitlines())
		return text.upper()
```

## ActionContext

The argument `ctx` of `run`. It belongs to one action in one run. Do not create one yourself, and do not keep it after `run` has returned.

Its members are made for the workflow thread. Some of them wait, so do not use them on the main thread unless their description says that you can.

### Input and variables

#### ctx.input

The input of the action, the same as the argument `input` of `run`.

#### ctx.refresh_input

`ctx.refresh_input()`

Reads the input again and stores it in `ctx.input`. For an action that repeats a block, if the actions in the block can change where the input comes from, such as a variable. Raises what [ctx.get_clipboard](#ctxget_clipboard) raises.

#### ctx.previous

The result of the most recent action that gave one, or `""`. Use the argument `input` instead if the user should be able to choose something else.

#### ctx.get_var

`ctx.get_var(name, default="")`

Returns the value of a variable of the workflow, or `default` if it does not exist.

#### ctx.set_var

`ctx.set_var(name, value)`

Sets a variable of the workflow. The value is stored as a text. Later actions use it as `{name}`. The variable exists until the workflow ends.

#### ctx.variables

The dictionary with all variables of the workflow. A value can be something other than a text if a Python script of the user has set it.

#### ctx.interpolate

`ctx.interpolate(text, transform=None)`

Returns `text` with its [placeholders](#placeholders) filled in. Give it only what the user typed in a field. A text from anywhere else could contain `{secret:name}`.

`transform` is a function for a text that is not read as plain text afterwards, but as JSON, an address or a command. It gets each value before it is inserted, and returns it in an escaped form. It can also raise an exception to refuse the value. It does not get the text around the values.

```python
import urllib.parse


class SearchAddress(keycubes.KeycubesAction):
	id = "myAddon.searchAddress"
	displayName = _("Address of a search")
	fields = [keycubes.Field("address", _("&Address"), default="https://example.com/?q={selectedText}")]
	producesOutput = True

	def run(self, ctx, params, input):
		return ctx.interpolate(params["address"], transform=urllib.parse.quote)
```

Raises an exception with a message for the user if a secret cannot be read. If it does not exist, that is a [SetupNeeded](#setupneeded), so call `interpolate` before the action has any effect. Raises `RuntimeError` if the text contains `{clipboard}` and the clipboard [cannot be read](#ctxget_clipboard).

#### ctx.inserted_values

A list of all values that `ctx.interpolate` has inserted for this action so far. They can be secrets. Use it to keep them out of a message from another program, for example as the argument `private` of [fetch](#fetch).

### Speech and dialogs

#### ctx.speak

`ctx.speak(text, interrupt=None, wait=False)`

Speaks a message and shows it in braille. Does nothing if `text` is empty. Can also be used on the main thread, but not with `wait`: it raises `RuntimeError` then, because NVDA could not speak while you wait.

It does not wait until the message is spoken. With `wait=True`, it returns when NVDA has spoken the message to its end, or as soon as it is clear that NVDA never will, for example because the user has silenced it or the speech mode is off. If the user stops the workflow, it ends the action like [ctx.wait_for](#ctxwait_for). An error of the synthesizer is raised here.

If the main thread is busy and has several messages or calls of this workflow left to do, `speak` waits for one of them. After the user has stopped the workflow, it does nothing, and messages that NVDA has not received yet are dropped.

By default, the message waits for what NVDA is saying, except right after [ctx.focus_moved](#ctxfocus_moved). With `True` it interrupts in any case, and with `False` it always waits.

#### ctx.focus_moved

`ctx.focus_moved()`

Call this after your action has moved the focus, for example to another window. The next message then interrupts NVDA reading the window title, instead of getting lost. After [ctx.show_dialog](#ctxshow_dialog) this is not necessary. Can also be used on the main thread.

#### ctx.show_dialog

`ctx.show_dialog(create, read)`

Shows a modal dialog, waits until it is closed, and returns what `read` returns.

- `create(parent)` makes a wx dialog with this parent and returns it. Do not show it.
- `read(dialog, result)` gets the dialog and the value that `ShowModal` returned. The dialog is destroyed afterwards.

Both functions are called on the main thread. An exception in one of them is raised here. Both can call [ctx.cancel](#ctxcancel).

The dialog opens in front of the other windows. Afterwards, `show_dialog` waits a moment until the focus is back in the window from before. If the user stops the workflow, the dialog is closed as if they had cancelled it, and `read` is called, but its result is not used. This does not work for the file dialogs of Windows.

Raises `RuntimeError` with a message for the user in a [meanwhileBlock](#meanwhileblock), where no window can open. Return `True` from [takes_focus](#takes_focus), so that the user learns it in the editor.

```python
import wx


class AskForNumber(keycubes.KeycubesAction):
	id = "myAddon.askForNumber"
	displayName = _("Ask for a number")
	producesOutput = True

	def takes_focus(self, params):
		return True

	def run(self, ctx, params, input):
		answer = ctx.show_dialog(
			lambda parent: wx.TextEntryDialog(parent, _("Number:"), ctx.workflow_name),
			lambda dialog, result: dialog.GetValue() if result == wx.ID_OK else None,
		)
		if answer is None:
			ctx.cancel()
		return str(float(answer))
```

Never call it on the main thread. It would wait for itself.

### The main thread

#### ctx.call_on_main

`ctx.call_on_main(fn, *args)`

Calls `fn(*args)` on the main thread, waits, and returns its result. An exception in it is raised here.

NVDA is blocked while the function runs, so it has to be short. It must not wait, least of all for the thread of `run`, and not open a modal dialog.

Raises `TimeoutError` if the function has not begun within 15 seconds. It is never called then, so nothing has happened. Once it has begun, `call_on_main` waits for its end, so you always know whether it has taken effect. Only if that takes longer than 2 minutes, a `TimeoutError` says that this is not known.

If the user stops the workflow while `call_on_main` waits, a function that has not begun is not called, and the workflow ends at once. A function that has begun gets about two more seconds. If it ends within them, you get its result as usual, so that you can close what it has opened: put everything after the call in a `try`, and close it in the `finally`. The next member that waits or checks ends the workflow. So before another step that changes something, call [ctx.check_cancelled](#ctxcheck_cancelled). If the function takes longer or fails, the workflow ends. In a `finally` after that, `call_on_main` works as usual, so you can put something back.

#### ctx.run_on_main

`ctx.run_on_main(fn, *args)`

Calls `fn(*args)` on the main thread without waiting for it. An exception is only written to the log, so prefer [ctx.call_on_main](#ctxcall_on_main), unless you clean up. Can also be used on the main thread.

If the main thread is busy and has several messages or calls of this workflow left to do, `run_on_main` waits for one of them. The call is not dropped if the user stops the workflow.

#### ctx.live_context

`ctx.live_context()`

Returns a dictionary with the name of the app that has the focus as `"focusedApp"`, and the title of the window in front as `"windowTitle"`. The placeholders of the same names have the values from the start of the workflow.

### The clipboard

#### ctx.get_clipboard

`ctx.get_clipboard()`

Returns the text on the clipboard, or `""` if there is none. Raises `RuntimeError` if another program keeps the clipboard in use, or if the workflow has started automatically and a password manager has marked the text as private.

#### ctx.set_clipboard

`ctx.set_clipboard(text)`

Puts a text on the clipboard. An empty text clears it. Raises `RuntimeError` if another program keeps the clipboard in use.

### Keeping secrets

A secret that one action hands to the next is an ordinary text there. So the run remembers the values of the secrets it has read until it ends, with all of its blocks and the workflows it runs. Keycubes leaves them out of errors, the log, the run history and [ctx.set_status](#ctxset_status), also if they are encoded, for example for a web address. It knows the values of `{secret:name}`, the key from [ctx.get_connection](#ctxget_connection) and hidden answers. Values of fewer than four characters do not count, because they are in every other text.

#### ctx.contains_secret

`ctx.contains_secret(text)`

Returns `True` if one of these secrets is in `text`, in whatever encoding. Ask before your action does something with a text that the user has not told it to do, such as copying it because it could not be inserted. What the user has told it to do needs no check. For a long text this can take a second, so do not call it on the main thread.

#### ctx.mark_secret

`ctx.mark_secret(value)`

Treats `value` as such a secret until the run ends. For a password or key that your action gets in another way. It is not stored.

### Waiting and stopping

The user can stop all workflows at any time. Keycubes checks for this between two actions. An action that takes longer has to use the members in this section. They end the workflow by raising an exception. It is not derived from `Exception`, so `except Exception` does not catch it. If you catch `BaseException`, raise it again. Use `finally` to clean up.

#### ctx.sleep

`ctx.sleep(seconds)`

Waits. Use it instead of `time.sleep`. Ends the workflow at once if the user asks to stop.

#### ctx.wait_for

`ctx.wait_for(event, timeout=None)`

Waits until a `threading.Event` is set, and returns `True`. Returns `False` if `timeout` is over, in seconds. Without a timeout it waits as long as it takes. Ends the workflow if the user asks to stop.

#### ctx.set_status

`ctx.set_status(text="", seconds=None, percent=None)`

Says what the action is doing at the moment. The user hears it when they ask which workflows are running, as in "My workflow: Copying, 2 minutes left", and `{progress}` gives it to the block **Meanwhile** of **Do something meanwhile**. By itself, it speaks nothing. Without a call, the name of the action is there, and how long it has been running. That is enough for most actions.

- `text` stands in place of the name of the action. Give a short phrase of your own, such as `_("Copying")`, or leave it out to keep the name. Put nothing private in it: no text the action works with, no address and no name of a file. Only the [secrets](#keeping-secrets) that Keycubes knows are left out.
- `seconds` is how long this still takes. The user hears how much of it is left.
- `percent` is how much is done, from 0 to 100, as in "Copying, 40 percent". It is heard instead of a time.

With neither of the two, the user hears how much time has passed since the call.

Raises `TypeError` if `text` is not a `str`, or `seconds` or `percent` is not a number (`"40"` is a text), and `ValueError` for infinity and NaN. The status then stays as it was.

Each call replaces the one before, and you can call it as often as you like, from any thread. What an action that repeats a block says is also heard while the actions in the block are running, as in "My workflow: page 3 of 10, Web request". The status is gone when `run` returns.

#### ctx.check_cancelled

`ctx.check_cancelled()`

Ends the workflow if the user has asked to stop, and otherwise does nothing. Call it in every loop. Can be used in any thread.

#### ctx.cancelled

Whether the user has asked to stop, or the action is in one of two blocks that run at the same time (see [meanwhileBlock](#meanwhileblock)), and the other one is done or has stopped the workflow. `True` or `False`. Can be read in any thread, for example in a helper thread that is to end as well.

#### ctx.cancel

`ctx.cancel()`

Ends the whole workflow without an error, because the user does not want to go on. An example is that they have cancelled a dialog. Nothing is spoken. In a [meanwhileBlock](#meanwhileblock), only this block ends. Can also be called in a function that runs on the main thread for `ctx.call_on_main` or `ctx.show_dialog`.

#### ctx.jump

`ctx.jump(to)`

Goes on somewhere else than with the next action, as the action **Stop or go back** does. It does not return.

| `to` | Where the workflow goes on |
|---|---|
| `"stop"` | Nowhere: it ends as done. |
| `"menu"` | At the nearest menu around this action, which is shown again. |
| `"previousMenu"` | At the menu around that one, which is shown again. |
| `"endLoop"` | After the nearest repetition around this action. |
| `"nextRound"` | At the next round of this repetition. |

Raises `RuntimeError` with a message for the user if there is no such menu or repetition. A workflow that another one runs cannot leave it, and only `"stop"` leads out of a [meanwhileBlock](#meanwhileblock): it also stops what the other block is doing. What the block has spoken before that is not cut off. Like `ctx.cancel`, it can also be called in a function for `ctx.call_on_main` or `ctx.show_dialog`. This action ends the repetition if a text is empty:

```python
class EndIfEmpty(keycubes.KeycubesAction):
	id = "myAddon.endIfEmpty"
	displayName = _("End the repetition if a text is empty")
	fields = [keycubes.Field("text", _("&Text"))]
	mainField = "text"
	consumesInput = True

	def run(self, ctx, params, input):
		if not (input or ctx.interpolate(params["text"])).strip():
			ctx.jump("endLoop")
```

#### ctx.at_end

`ctx.at_end(fn, *args)`

Arranges that `fn(*args)` is called on the main thread when the run ends. Use it to put back what the action changes only for the time of the workflow. The function is called when the workflow is done, fails or is stopped, and before Keycubes or NVDA closes. If there are several, the latest is called first. An exception in one is logged, and the others are called.

Call it on the main thread, in the function that you give to [ctx.call_on_main](#ctxcall_on_main), right before the change. If Keycubes is closing already, `at_end` ends the workflow, so nothing is changed. The same happens in a [meanwhileBlock](#meanwhileblock) if the other block is done. The end of the run is the end of the whole workflow there too.

### Options of the action

#### ctx.wait_until_finished

Whether the check box **Wait until this is done** is checked. If it is not, your action starts its work and returns at once, without a result. For actions with `supportsWait`. For all others it is `True`.

If it is checked, wait with [ctx.wait_for](#ctxwait_for) or [ctx.sleep](#ctxsleep), so that the user can stop it, and say what you are waiting for with [ctx.set_status](#ctxset_status).

#### ctx.timeout_seconds

`ctx.timeout_seconds()`

Returns the timeout that the user has set for this action, in seconds, or `None` if they have set none. For actions with `supportsTimeout`.

### Other actions and workflows

These members run other actions on the same thread, with the same variables, except for a [meanwhileBlock](#meanwhileblock). Blocks and workflows can be nested 25 levels deep. Going deeper raises `RuntimeError`.

#### ctx.run_children

`ctx.run_children(slot, meanwhile=False)`

Runs the actions of the block with the id `slot`. See [blocks](#blocks). It returns when they are done, and does nothing if the block is empty. If one of them fails and is set to stop the workflow, the workflow ends. In an action with `isLoop`, it also returns when the user goes on with the next round.

With `meanwhile=True`, the [meanwhileBlock](#meanwhileblock) of the action begins at the same time. It is stopped when the block `slot` ends, in whatever way. An error in it is spoken and ends only that block. If it stops the workflow with [ctx.jump](#ctxjump), the block `slot` is stopped, and `run_children` does not return. If one of the two blocks is empty, only the block `slot` counts. Raises `ValueError` if the action has no `meanwhileBlock`.

#### ctx.block_items

`ctx.block_items(slot)`

Returns the actions of a block without running them, as a list of `(type id, params)` pairs. For a block that holds data. See [blockTypes](#blocktypes). The placeholders in `params` are not filled in yet.

#### ctx.run_item_block

`ctx.run_item_block(slot, index, item_slot)`

Runs the actions in a block of an item, for items that have blocks themselves. `slot` is the block that holds the item, `index` is the position of the item in the list that [ctx.block_items](#ctxblock_items) returns, and `item_slot` is the id of the block in the item. Otherwise it is the same as [ctx.run_children](#ctxrun_children).

#### ctx.get_store

`ctx.get_store()`

Returns the categories and workflows that this run works with, as the function [get_store](#get_store) does. If the user has pressed **Run now**, these are the ones in the manager, with changes that are not saved.

#### ctx.find_workflow

`ctx.find_workflow(workflow_id)`

Returns the workflow with this id, or `None`. Use it with a field of the kind `"workflow"`.

#### ctx.run_workflow_inline

`ctx.run_workflow_inline(workflow)`

Runs the actions of another workflow and waits for them. They share the variables and the previous result with the workflow that runs. If the other workflow fails, its error has been spoken, and an exception without a message is raised here. Let it through: your action then fails too, without a second message.

```python
class RunTwoWorkflows(keycubes.KeycubesAction):
	id = "myAddon.runTwoWorkflows"
	displayName = _("Run two workflows")
	fields = [
		keycubes.Field("first", _("&First"), "workflow", optional=False),
		keycubes.Field("second", _("&Second"), "workflow", optional=False),
	]

	def run(self, ctx, params, input):
		for name in ("first", "second"):
			workflow = ctx.find_workflow(params[name])
			if workflow is None:
				raise ValueError(_("One of the workflows does not exist any more."))
			ctx.run_workflow_inline(workflow)
```

#### ctx.workflow_name

The name of the workflow that the user started, also if that one runs another one. Use it as the title of a dialog. It can be `""`.

#### ctx.get_connection

`ctx.get_connection(capability, service_id="", model="")`

Returns how to reach the service that the user has chosen. See [using a service in an action](#using-a-service-in-an-action).

## Starting a workflow

These functions are for the other parts of your add-on, such as a script with a gesture. In an action, use [ctx.run_workflow_inline](#ctxrun_workflow_inline) instead.

```python
def run_by_name(name):
	"""Start the first workflow with this name. Returns whether there is one."""
	for _category, workflow in keycubes.get_store().iter_workflows():
		if workflow.name == name:
			keycubes.run_workflow(workflow)
			return True
	return False
```

### get_store

`get_store()`

Returns the saved categories and workflows of the user. Do not change them: only the manager can save changes. Do not keep them either, because after a change in the manager there is another store.

| Member | Purpose |
|---|---|
| `store.categories` | The categories, in the order of the tree. Each has `id`, `name` and `workflows`. |
| `store.iter_workflows()` | All workflows, as `(category, workflow)` pairs. |
| `store.find_workflow(workflow_id)` | The workflow with this id, or `None`. |

A workflow has `id`, `name`, `description` and `enabled`. `description` is what its author says about it: plain text of up to 2000 characters, with `\n` between the lines, or `""`. It can come from a file by a stranger, so do not interpret it as HTML or Markdown, and make clear whose words it is when you show it. `enabled` says whether the user can start it from the Keycubes menu. If you store which workflow to run, store its `id`, because the user can change the name. Everything else in these objects is internal.

### run_workflow

`run_workflow(workflow, *, automatic=False)`

Starts a workflow in the background and returns at once. What it says and how it ends is up to the workflow. It also starts if it is not enabled. If the workflow needs input and there is none, the user hears that, and it does not start. If the workflow is recording with **Record audio** at this moment, this ends the recording and starts nothing, unless you pass `automatic=True`.

Pass `automatic=True` if the user did not ask for it at this moment, for example because a timer in your add-on starts it. Such a workflow never asks the user to set up something that is missing, and cannot record from the microphone. The selected text is read only if the workflow uses it.

Main thread only, because the focus and the selected text are read before it starts.

## Services

The user sets up web services once, in the manager under **More...**, **Services...**. Each service has a name, an address and a key. An add-on can add its own kind of service, and actions that use it. Keycubes provides the windows, stores the key in Windows Credential Manager, and puts it in the headers.

### A complete add-on

This add-on has a service for weather forecasts and an action that uses it. The service does not exist. All files are in the folder [examples/weatherly](examples/weatherly/README.md).

The file `__init__.py` is the same as in the [first action](docs/developer-guide.md#addonglobalpluginsreadingtime__init__py) of the developer guide. The file `actions.py` has the rest:

```python
import json

import addonHandler
from globalPlugins.keycubes import api as keycubes

try:
	addonHandler.initTranslation()
except addonHandler.AddonError:
	pass  # The code runs from NVDA's scratchpad, where add-ons have no translations.

# Translators: what a service is used for, as in "This needs a service for weather forecasts".
FORECAST = keycubes.Capability("weatherly.forecast", _("weather forecasts"))


class WeatherlyService(keycubes.ServiceKind):
	id = "weatherly.service"
	# Translators: a kind of service in Keycubes.
	displayName = _("Weatherly")
	capabilities = [FORECAST]
	address = "https://api.weatherly.example/v1"
	keyHeader = "X-Weatherly-Key"
	keyValue = "{key}"

	def test(self, ctx, connection):
		keycubes.fetch(ctx, connection.address + "/account", headers=connection.headers)


class GetForecast(keycubes.KeycubesAction):
	id = "weatherly.getForecast"
	# Translators: the name of an action in Keycubes.
	displayName = _("Weather forecast")
	category = "Weatherly"
	fields = [
		# Translators: the field for the name of a city.
		keycubes.Field("city", _("&City"), optional=False),
		keycubes.service_field(FORECAST),
	]
	producesOutput = True
	summaryTemplate = "{city}"

	def run(self, ctx, params, input):
		connection = ctx.get_connection(FORECAST, params["service"])
		city = ctx.interpolate(params["city"])
		response = keycubes.fetch(
			ctx,
			connection.address + "/forecast",
			method="POST",
			headers={**connection.headers, "Content-Type": "application/json"},
			body=json.dumps({"city": city}).encode("utf-8"),
			private=[city],
		)
		try:
			return json.loads(response.text())["forecast"]
		except (ValueError, KeyError, TypeError):
			# Translators: the error if the weather service sends something unexpected.
			raise RuntimeError(_("The answer of the service could not be read.")) from None


def register():
	keycubes.register_service_kind(WeatherlyService)
	keycubes.register_action(GetForecast)


def unregister():
	keycubes.unregister_action(GetForecast)
	keycubes.unregister_service_kind(WeatherlyService)
```

### Capability

`Capability(id, label, hasModels=False)`

Something that a service can do. It joins actions with services: an action asks for a service with a capability, and not for a certain kind. A capability exists as long as a registered kind has it, so it needs no registration.

- `id`: unique, and stored with the services, so it never changes after a release.
- `label`: the translated task, not the name of an action. It stands after "for", as in "This needs a service for weather forecasts".
- `hasModels`: whether the user chooses a model for it. If it is `True`, the window for the service has a field for the model, and `connection.model` has it.

The id of a kind, the ids of its capabilities and the ids of the actions that use them begin with the same name, that of your add-on, and a dot. Keycubes recognizes by it what belongs together.

`CHAT` is the capability that **Ask AI** uses. A kind of your add-on can have it too. **Ask AI** then sends its requests to `/chat/completions` under the address of the service, in the format of OpenAI. Actions of your add-on can use `CHAT` only with services of your own kinds. A `service_field` for `CHAT` still lists all services that have it, so give your action a capability of your own.

### ServiceKind

The base class of a kind of service. One instance is created for each kind and used for all of its services, so do not store anything in it.

| Attribute | Default | Purpose |
|---|---|---|
| `id` | `""` | Required. Unique, such as `"weatherly.service"`. It is stored with the services, so it never changes after a release. |
| `displayName` | `""` | Required. The translated name in the list of kinds. |
| `capabilities` | `[]` | Required. A list of [Capability](#capability) objects. |
| `address` | `""` | The usual web address, without a slash at the end. The user can change it. Without one, the user has to type it. |
| `needsKey` | `True` | Whether the user is expected to have a key. |
| `keyHeader` | `"Authorization"` | The header for the key. `""` if the key belongs somewhere else, such as in the address. |
| `keyValue` | `"Bearer {key}"` | The value of this header. It has to contain `{key}`. |
| `defaultModels` | `{}` | A dictionary from the id of a capability to the model that the window suggests for it. |
| `list_models` | `None` | An optional method. See [list_models](#list_models). |
| `test` | `None` | An optional method. See [test](#test). |

#### list_models

`list_models(self, ctx, connection, capability)`

Optional. Returns a list with the names of the models for this [Capability](#capability), the best first. The user can choose one, or type another name.

Called on a thread in the background. `connection` is [a connection](#using-a-service-in-an-action) without a model. `ctx` is not an `ActionContext` here. Pass it to [fetch](#fetch), and do not use it for anything else.

Raise `RuntimeError` with a message for the user if something is wrong. `WebError` is one already. Keycubes removes the key from the message. Any other exception counts as a mistake in the code: the user hears "Something went wrong", and only the type of the exception is logged.

#### test

`test(self, ctx, connection)`

Optional. Makes a small request, and returns nothing if the service works. The button **Test** in the window calls it. Without this method, the button is disabled. `connection.model` is the model for the first capability. Everything else is as in [list_models](#list_models).

### Registering a kind

#### register_service_kind

`register_service_kind(kind)`

Adds a kind of service, given as a class or as an instance. Returns the registered instance. If the id exists already, the first registration counts, and that instance is returned. So the kinds of Keycubes cannot be replaced.

Raises `TypeError` if the argument is not a `ServiceKind`, or if `capabilities` contains something other than `Capability` objects. Raises `ValueError` if something is missing or wrong. The message says what it is. Main thread only.

#### unregister_service_kind

`unregister_service_kind(kind)`

Removes the class or instance that you registered. It does nothing if another registration counts for this id. Main thread only.

You can register and remove a kind at any time. Services of a kind that is not registered stay stored as they are. The window lists them as not available, and actions that use them fail with a message. They work again when your add-on returns.

### Using a service in an action

#### service_field

`service_field(capability, name="service", label="")`

Returns a [Field](#field) for the list `fields`. In it, the user chooses one of their services with this capability. The first choice is the main service. The value in `params` is the id of a service, or `""` for the main service. `name` is the key in `params`, and `label` replaces the usual label "Service".

#### A connection

[ctx.get_connection](#ctxget_connection) returns an object with these attributes:

| Attribute | Purpose |
|---|---|
| `address` | The web address without a slash at the end. |
| `headers` | A dictionary with the header for the key. It is empty if there is no key. |
| `key` | The key, or `""`. Use it only if the service does not want it in a header. |
| `model` | The argument `model`, or otherwise the model that the user has chosen for the service. |

- Its first argument is the `Capability` itself. The second is the value of the field.
- Call it before the action has any effect. If there is no service yet, or its key has been deleted, it raises a [SetupNeeded](#setupneeded). Keycubes then asks the user to set it up and calls `run` again.
- If the user has chosen **No key**, nothing is raised, also with `needsKey`. `key` and `headers` are then empty.
- It raises an exception with a message for the user if the service cannot be used. This is also so if the service is of a kind that another add-on or Keycubes has added.
- Do not store the key, and do not put it in the result or a variable. Keycubes removes it from the errors and the log entries of the workflow.

## Web requests

### fetch

`fetch(ctx, url, *, timeout=30, method="GET", headers=None, body=None, private=())`

Makes a request over HTTP or HTTPS and returns the complete response. It ends at once if the user stops the workflow. Call it in `run`, or in `list_models` or `test` of a [ServiceKind](#servicekind). Never call it on the main thread.

- `ctx`: the argument `ctx` of your method.
- `url`: the address. It begins with `http://` or `https://`. Spaces and letters of other scripts are encoded.
- `timeout`: the longest time for the whole request, in seconds.
- `method`: the method, such as `"POST"`.
- `headers`: a dictionary of texts.
- `body`: what to send, as bytes, or `None`.
- `private`: a list of texts that must not appear in an error, such as what you send. The values of the headers, the values in the query of the address, and passwords in it are left out in any case.

Redirects are followed. The key and other special headers are not sent to another host. A response can have up to 10 megabytes.

Raises [WebError](#weberror) if the request fails, takes too long, or if the server answers with an error.

The response has these members:

| Member | Purpose |
|---|---|
| `response.status` | The number of the status, such as 200. |
| `response.reason` | The words that the server sent with it, such as "OK". |
| `response.headers` | The headers. `response.headers.get(name)` ignores upper and lower case. |
| `response.body` | The content as bytes, already decompressed. |
| `response.text()` | The content as a text, in the encoding that the server names. |
| `response.url` | The address after redirects. |

### WebError

`WebError(message, status=0, detail="")`

The error of [fetch](#fetch). It is a `RuntimeError`, and its message is a sentence for the user. Let it through, or catch it if you can explain an error better.

- `error.status`: the number of the status if the server answered with an error, such as 404, and otherwise 0.
- `error.detail`: what the server said about it, without private texts, or `""`.

```python
class IsPageOnline(keycubes.KeycubesAction):
	id = "myAddon.isPageOnline"
	displayName = _("Check a web page")
	fields = [keycubes.Field("address", _("&Address"), optional=False)]
	producesOutput = True

	def run(self, ctx, params, input):
		try:
			response = keycubes.fetch(ctx, ctx.interpolate(params["address"]), timeout=10)
		except keycubes.WebError as error:
			if error.status == 404:
				return _("The page does not exist.")
			raise
		return _("The page is there: {address}").format(address=response.url)
```

## SetupNeeded

`SetupNeeded(message, question, show)`

An exception that you raise in `run` if your action needs something that the user has not set up yet. Keycubes offers to set it up, and then calls `run` again.

- `message`: the error for a workflow that a trigger started. It also stands in the run history.
- `question`: a short question that can be answered with Yes. Yes is the default.
- `show(parent)`: a function that opens your window after Yes. It is called on the main thread. Open a modal window with this parent, and return `True` if the action can go on.

```python
import wx

known = {}


def type_name(parent):
	with wx.TextEntryDialog(parent, _("Your name:"), _("Your name")) as dialog:
		if dialog.ShowModal() == wx.ID_OK:
			known["name"] = dialog.GetValue()
	return bool(known.get("name"))


class Signature(keycubes.KeycubesAction):
	id = "myAddon.signature"
	displayName = _("Signature")
	producesOutput = True

	def run(self, ctx, params, input):
		if not known.get("name"):
			raise keycubes.SetupNeeded(_("There is no name yet."), _("Do you want to type your name?"), type_name)
		return known["name"]
```

What happens then:

- If `show` returns `True`, Keycubes waits until the user is back in the window from before the question, and calls `run` again from the start. So raise `SetupNeeded` before your action has any effect. The clipboard has what was on it before the question. If that window does not come back, the action fails with a message.
- If the user answers No, or `show` returns `False`, the workflow ends without an error.
- If `show` raises an exception, that is the error of the action.
- If the same message comes again in the same run, it is an ordinary error.
- If a trigger started the workflow, nobody is asked, and the action fails with `message`.
- If the user stops the workflow meanwhile, Keycubes closes the windows as if the user had cancelled them. This does not work for the file dialogs of Windows.

[ctx.interpolate](#ctxinterpolate) and [ctx.get_connection](#ctxget_connection) raise a `SetupNeeded` themselves if a secret or a service does not exist. It is derived from `Exception`. If you catch `Exception` around them, raise it again, or nobody is asked.

## Placeholders

The user writes placeholders in the text fields of an action. [ctx.interpolate](#ctxinterpolate) fills them in:

- `{name}` is a variable of the workflow, the output of an earlier action, or one of the built-in placeholders. The [user guide](docs/user-guide.md#placeholders) lists them.
- `{name.path}` is a value inside a variable that holds JSON, such as `{forecast.current.temperature}`. If the value does not exist, it is empty. A list has one item per line, and an object is JSON on one line. See [values inside a JSON text](docs/user-guide.md#values-inside-a-json-text).
- `{secret:name}` is a [secret](#secrets).
- `{global:name}` is a variable that a workflow has remembered with **Set variable**. A placeholder can be part of its name, as in `{global:note for {focusedApp}}`.
- `{{name}}` stands for the text `{name}`.

A single word that is not known becomes empty. Other text in braces, such as JSON, stays as it is. Values are inserted once: a placeholder in a value is not filled in.

The placeholders `{selectedText}`, `{focusedApp}` and `{windowTitle}` have the values from the moment when the workflow started.

## Secrets

The user stores passwords and keys as secrets, and writes `{secret:name}` in a text field. [ctx.interpolate](#ctxinterpolate) puts in the value.

- Say in the label of a field for a key that `{secret:name}` can be used.
- There is no function that lists secrets or reads other passwords in Windows.
- Keep the value out of messages, labels, variables and the log. Keycubes helps with [errors and the log](#keeping-secrets), but not with what you speak or write yourself.
- Do not put `{secret:name}` together in code. Keycubes finds the secrets of a workflow by looking for it in the fields. It needs this to warn the user when a workflow is imported.

For the key of one certain service, a [kind of service](#services) is easier for the user.

## Errors

If `run` raises an exception, the action has failed. Keycubes speaks the name of the action and the message of the exception. It writes the message and the place in the code to the NVDA log. If the error stops the workflow, the run history has the message too. A failure workflow gets the message as `{errorMessage}`. Then the option **On error** decides whether the workflow stops or goes on.

- The type of the exception makes no difference, except for [SetupNeeded](#setupneeded). `ValueError` and `RuntimeError` are usual.
- The message is a translated sentence for the user. It says what is wrong and what to do.
- The message does not repeat the text that the action worked on, because errors are heard and logged. Errors of Python can do that, for example the path in an `OSError`. Raise one of your own instead, with `from None`.
- If there is no message, the user hears the type of the exception.
