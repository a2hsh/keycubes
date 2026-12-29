# Keycubes developer guide

An add-on for NVDA can add its own actions to Keycubes. Users find them in the action editor, next to the actions of Keycubes, and use them in the same way. This guide shows how to write such an action, and how to write it well.

You need to know Python, and it helps if you have made an NVDA add-on before. If you have not, read the [NVDA Add-on Development Guide](https://github.com/nvdaaddons/DevGuide/wiki/NVDA-Add-on-Development-Guide) as well. You do not need to know how Keycubes works inside.

Read the first four chapters in order. The chapters after them are about one need each, so read those that you need, and the last five before you publish. The [API reference](../API.md) lists every name with all its details. The [user guide](user-guide.md) explains what users see.

## Contents

- [A first action in ten minutes](#a-first-action-in-ten-minutes)
- [What an action consists of](#what-an-action-consists-of)
- [Being a good guest](#being-a-good-guest)
- [Threads, and using NVDA](#threads-and-using-nvda)
- [Reading the screen without freezing NVDA](#reading-the-screen-without-freezing-nvda)
- [Asking the user something](#asking-the-user-something)
- [Working with files](#working-with-files)
- [Long work that can be stopped](#long-work-that-can-be-stopped)
- [A web service with a key](#a-web-service-with-a-key)
- [A kind of service](#a-kind-of-service)
- [A block of nested actions](#a-block-of-nested-actions)
- [Suggestions in a field](#suggestions-in-a-field)
- [Changing something for a while](#changing-something-for-a-while)
- [Offering to set up what is missing](#offering-to-set-up-what-is-missing)
- [Testing](#testing)
- [Translating](#translating)
- [Publishing](#publishing)
- [Offering an action to be built in](#offering-an-action-to-be-built-in)
- [The mistakes that cost the most](#the-mistakes-that-cost-the-most)

## A first action in ten minutes

This chapter builds a complete add-on with one action. The action is called **Reading time**. It takes a text and says how many minutes it takes to read it.

You need NVDA 2026.1 or later with Keycubes, and a text editor. The same files are in the folder [examples/readingTime](../examples/readingTime/README.md) of the repository.

### The folder

Create a folder `readingTime`. In it, create these three files. The folder `addon` holds what NVDA installs.

- `addon/manifest.ini`
- `addon/globalPlugins/readingTime/__init__.py`
- `addon/globalPlugins/readingTime/actions.py`

Save them as UTF-8. The Python files are indented with tabs, as is usual in NVDA.

### `addon/manifest.ini`

This file tells NVDA what the add-on is called and which versions of NVDA it is for.

```ini
name = readingTime
summary = "Reading time"
description = """An action for the add-on Keycubes that says how long it takes to read a text."""
author = "Your Name"
version = 1.0.0
minimumNVDAVersion = 2026.1
lastTestedNVDAVersion = 2026.3
```

### `addon/globalPlugins/readingTime/__init__.py`

NVDA loads this file when it starts. It registers the actions, and removes them when NVDA unloads the add-on.

Your add-on has to work without Keycubes too, because users can remove or disable Keycubes at any time. So the file first tries to import a name from Keycubes. If that fails, it leaves the actions out. It never imports `actions.py` in that case, because that file cannot be loaded without Keycubes.

```python
import globalPluginHandler

try:
	from globalPlugins.keycubes.api import API_VERSION
except ImportError:
	API_VERSION = 0  # Keycubes is not installed.

# The actions are written for version 1 of the interface. With any other, the add-on does without them.
if API_VERSION == 1:
	from . import actions
else:
	actions = None


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	def __init__(self):
		super().__init__()
		if actions is not None:
			actions.register()

	def terminate(self):
		if actions is not None:
			actions.unregister()
		super().terminate()
```

### `addon/globalPlugins/readingTime/actions.py`

This file has the action itself.

`globalPlugins.keycubes.api` is the only module of Keycubes that you import. The other modules can change in any release.

```python
import math

import addonHandler
from globalPlugins.keycubes import api as keycubes

try:
	addonHandler.initTranslation()
except addonHandler.AddonError:
	pass  # The code runs from NVDA's scratchpad, where add-ons have no translations.


class ReadingTime(keycubes.KeycubesAction):
	id = "readingTime.estimate"
	# Translators: the name of an action in Keycubes. It says how long it takes to read a text.
	displayName = _("Reading time")
	# Translators: the group in the list of actions in Keycubes that has the actions of this add-on.
	category = _("Reading time")
	fields = [
		# Translators: the field for the text whose reading time the user wants to know.
		keycubes.Field("text", _("&Text"), "multiline", optional=False),
		# Translators: the field for how many words the user reads in a minute.
		keycubes.Field("speed", _("&Words per minute"), "int", default=200),
	]
	mainField = "text"
	consumesInput = True
	producesOutput = True
	summaryTemplate = "{text}"

	def run(self, ctx, params, input):
		text = input or ctx.interpolate(params["text"])
		if params["speed"] < 1:
			# Translators: the error if the number of words per minute is 0 or less.
			raise ValueError(_("The number of words per minute must be 1 or more."))
		minutes = math.ceil(len(text.split()) / params["speed"])
		# Translators: how long it takes to read a text. {minutes} is a number.
		return ngettext("{minutes} minute", "{minutes} minutes", minutes).format(minutes=minutes)


ACTIONS = [ReadingTime]


def register():
	for action in ACTIONS:
		keycubes.register_action(action)


def unregister():
	for action in ACTIONS:
		keycubes.unregister_action(action)
```

This is what the parts of the class do:

- `id` is the name under which workflows store the action. It begins with the name of your add-on, so that it cannot clash with another one. It never changes.
- `displayName` and `category` are what users see in the list of actions. If users could look for the action under another name, put it in `searchWords`.
- `description`, which this example does not have, is a text that users read when they press **More info** on the action in the manager, or F1 in its editor. Say what the action does, what its fields mean and what comes out. It can have Markdown formatting, such as a list.
- `fields` are the settings of the action. Keycubes builds the editor from them, with labels, access keys and checks.
- `mainField` names the field that users can leave blank. The action then works on the previous result. This is how actions are joined.
- `consumesInput` and `producesOutput` add the options **Input from** and **Output to**.
- `summaryTemplate` is what the tree shows after the name of the action. Here it is the text.
- `run` does the work. `input` is the text to work on, if it does not come from the field. `params` has the values of the fields. `ctx` connects the action with its workflow. Here it fills in placeholders such as `{clipboard}`.
- What `run` returns is the result. The next action can use it. An error that `run` raises is spoken, so its message is written for the user.

### Packing it

An add-on is a zip file with another ending. Open a command line in the folder `readingTime`, and run these two commands. They work in the Command Prompt and in PowerShell.

```bat
tar -a -c -f readingTime-1.0.0.zip -C addon manifest.ini globalPlugins
ren readingTime-1.0.0.zip readingTime-1.0.0.nvda-addon
```

In the zip file, `manifest.ini` must be at the top level, not inside a folder `addon`. The first command takes care of it.

### Trying it

1. Open the file `readingTime-1.0.0.nvda-addon`, confirm the installation, and restart NVDA.
2. Open **Keycubes...** in the Tools submenu of the NVDA menu, and add a workflow. The user guide shows this [step by step](user-guide.md#your-first-workflow-in-five-minutes).
3. Add your action to it. You find it by typing `reading` in **Search actions**. Type a few words in the field **Text**, and set **Words per minute** to 1.
4. Add the action **Announce message** after it, and leave its field blank.
5. Select the workflow and press **Run now**. NVDA says the number of minutes.

If the action is not in the list, open the NVDA log with NVDA+F1 and look for an error that names your add-on.

### Changing it

You do not have to install the add-on again after each change:

1. Remove the installed add-on, so that there are not two of it, and restart NVDA.
2. In NVDA's settings, open the category Advanced, and turn on "Enable loading custom code from Developer Scratchpad directory".
3. Copy the folder `addon/globalPlugins/readingTime` to the folder `scratchpad\globalPlugins` in the configuration folder of NVDA. The button "Open developer scratchpad directory" in the same category opens the scratchpad.
4. Press NVDA+Control+F3. NVDA loads all plugins again. Do the last two steps after each change.

In the scratchpad there are no translations, which is why `actions.py` catches `AddonError`. Before you give the add-on to others, always install the packed file and test that.

## What an action consists of

The examples from here on are classes for the module `actions.py` of an add-on called `myAddon`. They use the names that this module has already: `keycubes`, `_` and `ngettext`. To use one, copy it into the module, and add the class to the list `ACTIONS`. They leave out the comments for translators, to be short. Your code needs them: see [translating](#translating).

### Fields

A field is one setting. This action has four, each of another kind:

```python
class Shorten(keycubes.KeycubesAction):
	id = "myAddon.shorten"
	displayName = _("Shorten text")
	category = _("My add-on")
	fields = [
		keycubes.Field("text", _("&Text"), "multiline", optional=False),
		keycubes.Field("length", _("&Longest length in characters"), "int", default=100),
		keycubes.Field(
			"cut",
			_("&Cut"),
			"choice",
			choices=[("end", _("At the end")), ("start", _("At the start"))],
			default="end",
		),
		keycubes.Field("mark", _("Put &dots where text is missing"), "bool", default=True, more=True),
	]
	mainField = "text"
	consumesInput = True
	producesOutput = True
	summaryTemplate = "{text}"

	def run(self, ctx, params, input):
		text = input or ctx.interpolate(params["text"])
		length = params["length"]
		if len(text) <= length:
			return text
		dots = "..." if params["mark"] else ""
		keep = max(0, length - len(dots))
		if params["cut"] == "start":
			return dots + text[len(text) - keep :]
		return text[:keep] + dots
```

Every field costs all users time, because they hear it each time they go through the editor. So:

- Have as few fields as you can, and put the main field first.
- Give each field a default that is right for most people. `params` always has a value for every field. If the workflow is older than the field, it is this default.
- Put fields that few people need under **More options**, with `more=True`.
- Keep labels short. A hint can follow in parentheses at the end, as in "Language (blank = automatic)". Messages about the field leave it out.
- Put an ampersand before the letter that is the access key.

`params` has what the user typed, with the placeholders in it. `ctx.interpolate` fills them in. If a field does not take placeholders, such as the name of a variable, set `placeholders=False`, so that the editor does not offer them.

All kinds of fields are in the [reference](../API.md#kinds-of-fields).

### Where the text comes from

Most actions work on one text. The user has three ways to give it to them, and one line covers all of them:

```python
def text_of(ctx, params, input):
	return input or ctx.interpolate(params["text"])
```

- The user leaves the main field blank. Then `input` is the previous result.
- The user chooses something in **Input from**, such as a variable. Then `input` is that, and the main field is disabled and empty in `params`.
- The user types something in the field. Then `input` is empty.

The main field can be left blank also with `optional=False`. Then it is an error if there is no result yet, and `run` is not called. The [reference](../API.md#mainfield) has the exact rules.

Do not set `mainField` if your action runs something, deletes something, or sends something to other people. A result that nobody meant for it could do harm. Let the user type `{previous}` where they want it.

### Fields that depend on others

If a field has no meaning with some values of the others, disable it. `form_state` says which ones. The editor calls it after every change:

```python
class Repeat(keycubes.KeycubesAction):
	id = "myAddon.repeatText"
	displayName = _("Repeat text")
	category = _("My add-on")
	fields = [
		keycubes.Field("text", _("&Text"), optional=False),
		keycubes.Field("times", _("&How often"), "int", default=2),
		keycubes.Field("separate", _("&Put something in between"), "bool", default=False),
		keycubes.Field("separator", _("&What to put in between")),
	]
	producesOutput = True

	def form_state(self, values):
		if values["separate"]:
			return keycubes.FormState()
		return keycubes.FormState(disabled={"separator"})

	def run(self, ctx, params, input):
		separator = ctx.interpolate(params["separator"])
		return separator.join([ctx.interpolate(params["text"])] * params["times"])
```

`run` does not check `separate` again. A disabled text field always arrives empty, even if there is still text in it. So what the user hears in the editor and what the action does cannot differ.

## Being a good guest

Your action runs as the user, inside their screen reader. It can read every file they can read, send anything to anyone, and press any key. NVDA has no fence around add-ons, and neither has Keycubes. Think of yourself as a guest in their house: you have been let in, the doors are open, and people trust you not to look into drawers. For many users, NVDA is also the only way to use the computer. If you break it, they cannot even look up how to repair it.

So act like a guest. This chapter says what that means.

### Keys and passwords stay with their owner

- Do not store a key yourself, in a file or in the configuration of NVDA. Those are plain text, and people copy and share them. Keycubes stores keys in Windows Credential Manager. Use a [kind of service](#a-kind-of-service), or let the user write `{secret:name}` in a [field](#a-web-service-with-a-key).
- Use a key for the request it is for, and forget it. Do not put it in a result, in a variable or in the log.
- Send a key only over https, and only to the address it belongs to.
- A text from an earlier action can have a secret in it. Before you copy or save a text without being told to, ask [ctx.contains_secret](../API.md#ctxcontains_secret). If your action gets a password in its own way, tell Keycubes with [ctx.mark_secret](../API.md#ctxmark_secret).

### Errors and logs are not private

Keycubes speaks an error and writes it to the NVDA log. If the workflow stops, the error is in the run history too. Other people may be in the room. Users send their log to strangers when they ask for help. So an error says what is wrong, but it does not repeat the text the action worked on. That can be a letter, a password or a medical report. Keycubes leaves out only the secrets that it knows.

The errors of Python often repeat it. `ValueError` quotes the text that it could not read, and `OSError` contains the path of the file. This action raises an error of its own instead:

```python
import calendar
import datetime


class DayOfWeek(keycubes.KeycubesAction):
	id = "myAddon.dayOfWeek"
	displayName = _("Day of the week")
	category = _("My add-on")
	fields = [keycubes.Field("date", _("&Date, as in 2026-12-31"), optional=False)]
	mainField = "date"
	consumesInput = True
	producesOutput = True

	def run(self, ctx, params, input):
		text = input or ctx.interpolate(params["date"])
		try:
			date = datetime.date.fromisoformat(text.strip())
		except ValueError:
			raise ValueError(_("This is not a date in the form 2026-12-31.")) from None
		return calendar.day_name[date.weekday()]
```

`from None` matters. Without it, the log has the first error too, with the text in it.

An exception is a sentence for the user. It says what is wrong and, if possible, what to do. If your code has a mistake and raises a `KeyError`, the user hears only something like `'date'`, and it does not help them.

### Everything that comes in can be hostile

The input of your action can come from a web page, a mail, the name of a file, or a workflow that the user has got from a stranger. Whoever wrote it may want your action to do something else.

- Never run it. No `eval`, no `exec`, and no command line that you put together from it.
- To start a program, pass a list of arguments to `subprocess`, never `shell=True`, and give the full path of the program. There is an example in [long work that can be stopped](#long-work-that-can-be-stopped).
- To build JSON, use `json.dumps`. To build a web address, use `urllib.parse.quote`. If the user writes a template with placeholders in it, let `ctx.interpolate` escape each value with its argument `transform`.
- Give only what the user has typed in a field to `ctx.interpolate`. A text from anywhere else could have `{secret:name}` in it, and you would put the user's key into it.
- A name that becomes a part of a path can contain `..\`. Check that it is only a name.
- Do not open an address or a file only because it is in the text. Opening a file can start a program.

This action lets the user write a template for JSON. `transform` gets each value before it is inserted. So a quotation mark in the selected text stays a quotation mark, and does not end the text in the JSON:

```python
import json


class FillTemplate(keycubes.KeycubesAction):
	id = "myAddon.fillTemplate"
	displayName = _("Fill in a JSON template")
	category = _("My add-on")
	fields = [keycubes.Field("template", _("&Template"), "multiline", optional=False)]
	producesOutput = True

	def run(self, ctx, params, input):
		return ctx.interpolate(params["template"], transform=lambda value: json.dumps(value)[1:-1])
```

### Ask before you do harm

Deleting, overwriting, sending and paying cannot be undone. Ask first, say exactly what is going to happen, and make No the default. [Asking the user something](#asking-the-user-something) shows how. Better still, do nothing that needs a question: put a file in the recycle bin instead of deleting it, or write a second file next to the first one.

### Do not make NVDA wait

While NVDA waits for you, it neither speaks nor reacts to keys. To a blind person, the computer has then stopped working. The next chapter explains how to avoid it. It is the most important rule for the code.

### Do not move the focus

The user is somewhere, and your action should leave them there. A window that opens unasked takes them out of their text. So speak a message instead of showing one, return a result instead of opening a window, and open a window only if the action is about that. If your action has to move the focus, call `ctx.focus_moved()` afterwards. The next message is then not lost while NVDA reads the window title.

### Clean up after yourself

Delete your temporary files, close what you open, and put back what you change. Use `finally`, because the user can stop your action at any point. To put something back at the end of the workflow, see [changing something for a while](#changing-something-for-a-while).

### Say what you do

If your action sends something over the internet, say so in the description of the add-on: what, and to whom. Do not collect anything about users.

On the sign-in screen and other secure screens of Windows, Keycubes does nothing, so your actions do not run there. The other parts of your add-on may run there, with the rights of the system, if the user has copied their configuration. Leave them out if `globalVars.appArgs.secure` is true.

## Threads, and using NVDA

NVDA does nearly everything in one thread, the main thread: speech, braille, all windows, and its objects. While that thread waits, NVDA is silent.

For this reason, Keycubes calls `run` in a thread of its own. There your code can take its time. But it must not use NVDA directly, because NVDA's functions are only made for the main thread. Some of them seem to work and fail later, or do nothing at all.

`ctx` has what most actions need, and all of it is safe in `run`: `ctx.speak`, `ctx.get_clipboard`, `ctx.set_clipboard` and more. For everything else, write a function and let `ctx.call_on_main` call it on the main thread. It waits for the result and gives it to you.

This action spells a text with a word for each letter, as NVDA does for the current letter if you press Numpad 2 twice in the desktop layout:

```python
import characterProcessing
import languageHandler


def words_for(text):
	"""Main thread only."""
	language = languageHandler.getLanguage()
	words = []
	for character in text:
		found = characterProcessing.getCharacterDescription(language, character.lower())
		words.append(found[0] if found else character)
	return words


class Spell(keycubes.KeycubesAction):
	id = "myAddon.spell"
	displayName = _("Spell with words")
	category = _("My add-on")
	fields = [keycubes.Field("text", _("&Text"), optional=False)]
	mainField = "text"
	consumesInput = True
	producesOutput = True

	def run(self, ctx, params, input):
		text = input or ctx.interpolate(params["text"])
		if len(text) > 100:
			raise ValueError(_("The text is too long. Up to 100 characters can be spelled."))
		return ", ".join(ctx.call_on_main(words_for, text))
```

- NVDA is blocked while your function runs, so keep it far below a tenth of a second. That is why the text has a limit here. Prepare everything before the call, and work with the result after it.
- An exception in the function is raised in `run`, so the user hears about it.
- Do not wait in the function: no `time.sleep`, no web request, no reading of a large file.
- Several workflows can run at the same time, and they all use the same instance of your action. So do not store anything in `self`. Keep what belongs to one run in local variables. If runs have to share something, change it on the main thread only, or use a lock.

## Reading the screen without freezing NVDA

NVDA's objects belong to the main thread as well. Each question to an object, such as its name, is also a question to another program, and a window can have thousands of objects. Going through all of them in one call would silence NVDA for seconds.

So look at a few objects, let NVDA work, and go on. This action lists the names of all buttons in the window. `ButtonSearch` keeps track of what is still to do, and each call of `go_on` works for at most 30 milliseconds:

```python
import time

import api
import controlTypes


class ButtonSearch:
	"""Goes through the window in front, a moment at a time. Main thread only."""

	def __init__(self):
		self.names = []
		self._pending = None

	def go_on(self):
		"""Look at some more objects. Returns True when there are none left."""
		if self._pending is None:
			self._pending = [api.getForegroundObject().firstChild]
		until = time.monotonic() + 0.03
		while self._pending and time.monotonic() < until:
			obj = self._pending.pop()
			if not obj:
				continue
			try:
				self._pending += [obj.next, obj.firstChild]
				if obj.role == controlTypes.Role.BUTTON and obj.name:
					self.names.append(obj.name)
			except Exception:
				pass  # The object has just disappeared.
		return not self._pending

	def forget(self):
		self._pending = []


class ListButtons(keycubes.KeycubesAction):
	id = "myAddon.listButtons"
	displayName = _("Names of the buttons")
	category = _("My add-on")
	producesOutput = True

	def run(self, ctx, params, input):
		search = ButtonSearch()
		deadline = time.monotonic() + 20
		try:
			while not ctx.call_on_main(search.go_on):
				if time.monotonic() > deadline:
					raise RuntimeError(_("The window has too many controls."))
				ctx.sleep(0.01)
		finally:
			ctx.run_on_main(search.forget)
		return "\n".join(search.names)
```

- `ctx.sleep` gives NVDA time between two calls. It also ends the action at once if the user stops the workflow.
- The objects never leave the main thread. `run` gets only texts, and `forget` lets go of the objects on the main thread too. An object that is released in another thread can bring NVDA down.
- An object can disappear at any time. That is not an error, so the search goes on with the next one.
- A program that hangs can hold up even a single question. Ask only for what you need.

In a web page or another document in browse mode, the user is at the browse mode cursor. It is not at the focus and not at NVDA's navigator object. The document is `api.getFocusObject().treeInterceptor`, if that is not `None` and its attribute `passThrough` is false. Users expect "the current item" to be the one there.

For the text of a window, a control with a certain name or a picture of the screen, there are actions in Keycubes. Users can put them before yours and pass on the result. Often that is better than reading the screen yourself.

## Asking the user something

Ask only for what the user cannot say beforehand. What is the same each time belongs in a field, and Keycubes has an action **Ask a question** that users can put before yours. It asks for a text, an item of a list, yes or no, a file, a folder or a password.

If your action itself needs an answer, use `ctx.show_dialog`. It takes two functions. The first makes the dialog, the second reads the answer. This action lets the user choose one line of a text:

```python
import wx


class PickLine(keycubes.KeycubesAction):
	id = "myAddon.pickLine"
	displayName = _("Pick a line")
	category = _("My add-on")
	fields = [keycubes.Field("text", _("&Text"), "multiline", optional=False)]
	mainField = "text"
	consumesInput = True
	producesOutput = True

	def takes_focus(self, params):
		return True

	def run(self, ctx, params, input):
		lines = (input or ctx.interpolate(params["text"])).splitlines()
		if not lines:
			raise ValueError(_("There is no text to choose from."))

		def create(parent):
			return wx.SingleChoiceDialog(parent, _("Lines:"), ctx.workflow_name, lines)

		def read(dialog, result):
			return lines[dialog.GetSelection()] if result == wx.ID_OK else None

		line = ctx.show_dialog(create, read)
		if line is None:
			ctx.cancel()
		return line
```

- Both functions run on the main thread. `create` gets the parent for the dialog. `read` gets the dialog and what `ShowModal` returned.
- `ctx.show_dialog` brings the dialog to the front, waits while the user answers, destroys it, and waits until the focus is back in the window from before. If the user stops the workflow, it closes the dialog.
- `ctx.cancel()` ends the whole workflow without an error. Do this if the user cancels, because the actions after yours have nothing to work with.
- Never call `ShowModal` in a function that you pass to `ctx.call_on_main`. NVDA would not speak until the dialog is closed.

- `takes_focus` says that the action needs the user. Keycubes then refuses it in the block **Meanwhile** of **Do something meanwhile**, where a second window could open while the user is busy with the first one. Do the same if your action brings a window to the front in another way. See [takes_focus](../API.md#takes_focus).

A dialog has to work with the keyboard and with NVDA alone. The dialogs of wx do. If you make your own, use `gui.guiHelper` of NVDA, which puts a label before each control, and let Enter and Escape work. The title is what the user hears first, so make it say what the dialog is about.

### Before something that cannot be undone

This action asks before it deletes a file. The default button is No, so a hasty Enter does no harm, and Escape means No as well:

```python
import os

from gui.message import DefaultButton, DialogType, MessageDialog, ReturnCode


def is_sure(ctx, question):
	"""Ask a question with Yes and No. Returns whether the answer is Yes."""
	no = DefaultButton.NO.value._replace(defaultFocus=True, fallbackAction=True)

	def create(parent):
		buttons = (DefaultButton.YES, no)
		return MessageDialog(parent, question, ctx.workflow_name, DialogType.WARNING, buttons=buttons)

	return ctx.show_dialog(create, lambda dialog, result: result == ReturnCode.YES)


class DeleteFile(keycubes.KeycubesAction):
	id = "myAddon.deleteFile"
	displayName = _("Delete a file after asking")
	category = _("My add-on")
	fields = [keycubes.Field("path", _("&File"), "path", optional=False)]

	def run(self, ctx, params, input):
		path = ctx.interpolate(params["path"])
		if not os.path.isfile(path):
			raise ValueError(_("There is no such file."))
		question = _("Do you want to delete {name}? This cannot be undone.")
		if not is_sure(ctx, question.format(name=os.path.basename(path))):
			ctx.cancel()
		try:
			os.remove(path)
		except OSError as e:
			raise RuntimeError(_("The file cannot be deleted: {reason}").format(reason=e.strerror)) from None
```

## Working with files

A field of the kind `"path"` has a button **Browse for** after it. `pathMode` says what the button is for: `"open"` for a file that exists, `"save"` for one that may not exist yet, or `"folder"`. The user can still type anything, also a placeholder.

`run` is not on the main thread, so it can read and write files directly. This action writes a copy of an old text file in UTF-8:

```python
import os


class ConvertToUtf8(keycubes.KeycubesAction):
	id = "myAddon.convertToUtf8"
	displayName = _("Convert a text file to UTF-8")
	category = _("My add-on")
	fields = [
		keycubes.Field("path", _("&File"), "path", optional=False),
		keycubes.Field(
			"encoding",
			_("&Encoding of the file"),
			"choice",
			choices=[("cp1252", _("Western")), ("cp1256", _("Arabic")), ("cp1251", _("Cyrillic"))],
			default="cp1252",
		),
	]
	mainField = "path"
	consumesInput = True
	producesOutput = True

	def run(self, ctx, params, input):
		path = (input or ctx.interpolate(params["path"])).strip().strip('"')
		if not (os.path.isabs(path) and os.path.isfile(path)):
			raise ValueError(_("There is no such file. Give its full path."))
		name, ending = os.path.splitext(path)
		target = name + " (UTF-8)" + ending
		try:
			with open(path, encoding=params["encoding"], newline="") as file:
				text = file.read()
			with open(target, "x", encoding="utf-8", newline="") as file:
				file.write(text)
		except FileExistsError:
			raise RuntimeError(_("There is a converted copy already.")) from None
		except UnicodeDecodeError:
			raise RuntimeError(_("The file does not have this encoding.")) from None
		except OSError as e:
			raise RuntimeError(_("The file cannot be converted: {reason}").format(reason=e.strerror)) from None
		return target
```

- Accept only full paths. A path such as `notes.txt` would mean the folder in which NVDA happens to be.
- Users copy paths with the command "Copy as path" in File Explorer, which puts quotation marks around them. Remove them.
- The mode `"x"` creates a file and fails if there is one with this name. So nothing is overwritten.
- `e.strerror` is the reason without the path, such as "Permission denied". After `open` it is in English, and after most functions of `os` in the language of Windows. `str(e)` would have the path too.
- Return the path of what you have made, so that the next action can work with it.

If you have to replace a file, write the content to another file in the same folder first, and rename that one. Then nobody finds half a file, whatever happens:

```python
import os
import tempfile


def replace_file(path, content):
	"""Replace the content of a file with some bytes, completely or not at all."""
	handle, temporary = tempfile.mkstemp(dir=os.path.dirname(path))
	try:
		with open(handle, "wb") as file:
			file.write(content)
		os.replace(temporary, path)
	except BaseException:
		os.remove(temporary)
		raise
```

## Long work that can be stopped

Users can stop all running workflows with a command. They expect that it works at once. Keycubes checks for it between two actions, but it cannot interrupt your code. If your action can take longer than a second, it has to help. There are three cases.

### A loop

Call `ctx.check_cancelled()` in each round. If the user has asked to stop, it ends the workflow by raising an exception:

```python
import hashlib


class Checksum(keycubes.KeycubesAction):
	id = "myAddon.checksum"
	displayName = _("Checksum of a file (SHA-256)")
	category = _("My add-on")
	fields = [keycubes.Field("path", _("&File"), "path", optional=False)]
	mainField = "path"
	consumesInput = True
	producesOutput = True

	def run(self, ctx, params, input):
		found = hashlib.sha256()
		try:
			with open(input or ctx.interpolate(params["path"]), "rb") as file:
				while part := file.read(1024 * 1024):
					ctx.check_cancelled()
					found.update(part)
		except OSError as e:
			raise RuntimeError(_("The file cannot be read: {reason}").format(reason=e.strerror)) from None
		return found.hexdigest()
```

### Waiting for a program

Never wait with `time.sleep` or `subprocess.run`. Ask again and again whether the program is done, and wait with `ctx.sleep` in between. This action copies a folder with a program of Windows:

```python
import os
import subprocess

ROBOCOPY = os.path.join(os.environ["SystemRoot"], "System32", "Robocopy.exe")


class CopyFolder(keycubes.KeycubesAction):
	id = "myAddon.copyFolder"
	displayName = _("Copy a folder")
	category = _("My add-on")
	fields = [
		keycubes.Field("source", _("&Folder"), "path", pathMode="folder", optional=False),
		keycubes.Field("target", _("&Copy to"), "path", pathMode="folder", optional=False),
	]

	def run(self, ctx, params, input):
		source, target = (os.path.normpath(ctx.interpolate(params[name])) for name in ("source", "target"))
		if not (os.path.isabs(source) and os.path.isdir(source) and os.path.isabs(target)):
			raise ValueError(_("Give the full paths of two folders. The first one has to exist."))
		process = subprocess.Popen(
			[ROBOCOPY, source, target, "/E", "/XO", "/R:1", "/W:1"],
			stdin=subprocess.DEVNULL,
			stdout=subprocess.DEVNULL,
			stderr=subprocess.DEVNULL,
			creationflags=subprocess.CREATE_NO_WINDOW,
		)
		try:
			while process.poll() is None:
				ctx.sleep(0.1)
		finally:
			process.kill()  # Does nothing if the program has ended.
		if process.returncode >= 8:
			raise RuntimeError(_("Some files could not be copied."))
```

- The program is started with its full path and with a list of arguments. A path with a space or an `&` in it can do no harm this way.
- Every program has its own way to report an error. Robocopy reports one with a number of 8 or more.
- `CREATE_NO_WINDOW` keeps a console window from taking the focus.
- `finally` ends the program if the user stops the workflow.
- If you read the output of a program, read it all the time with `process.communicate(timeout=0.2)`, and call `ctx.check_cancelled()` whenever that raises `TimeoutExpired`. A program whose output nobody reads stops after a while.

If something like this can take long, tell the user how far it is with [ctx.set_status](../API.md#ctxset_status), for example with `ctx.set_status(percent=40)`. They hear it when they ask which workflows are running, and with `{progress}` in **Do something meanwhile** they can have it spoken every few seconds.

### A call that cannot be interrupted

Some calls return when they are done, and not before: finding the address of a computer, or a function of another library. Put such a call in a thread of its own, and wait for that with `ctx.wait_for`:

```python
import socket
import threading


def in_helper_thread(ctx, work, timeout):
	"""Return ``work()``. The user can stop waiting for it. After ``timeout`` seconds, it is an error."""
	done = threading.Event()
	box = {}

	def call():
		try:
			box["result"] = work()
		except Exception as e:
			box["error"] = e
		finally:
			done.set()

	threading.Thread(target=call, daemon=True).start()
	if not ctx.wait_for(done, timeout):
		raise RuntimeError(_("It took too long."))
	if "error" in box:
		raise box["error"]
	return box["result"]


class FindAddress(keycubes.KeycubesAction):
	id = "myAddon.findAddress"
	displayName = _("Address of a computer")
	category = _("My add-on")
	fields = [keycubes.Field("name", _("&Name of the computer"), optional=False)]
	producesOutput = True

	def run(self, ctx, params, input):
		name = ctx.interpolate(params["name"])
		try:
			return in_helper_thread(ctx, lambda: socket.gethostbyname(name), 10)
		except (OSError, UnicodeError):
			raise RuntimeError(_("There is no computer with this name.")) from None
```

The helper thread goes on after the user has stopped waiting, so it must not change anything then. For web requests you do not need this: `keycubes.fetch` does it for you.

The exception that ends a workflow is not derived from `Exception`. So `except Exception` does not catch it, and you can handle errors as usual. Do not catch `BaseException` without raising it again, and do not write `except:`. Use `finally` to clean up.

## A web service with a key

Use `keycubes.fetch` for web requests. It has a limit for the time and the size of the answer, it stops when the user stops the workflow, and it does not repeat keys in its errors.

If few people use the service, or everyone uses another one, let the user write the key in a field. They store the key as a secret once, and write `{secret:notes}` in the field. `ctx.interpolate` puts in the key. This action sends a note to a service that takes JSON:

```python
import json

ADDRESS = "https://notes.example/api/notes"


class SendNote(keycubes.KeycubesAction):
	id = "myAddon.sendNote"
	displayName = _("Send a note")
	category = _("My add-on")
	fields = [
		keycubes.Field("note", _("&Note"), "multiline", optional=False),
		keycubes.Field("key", _("&Key (a secret, such as {secret:notes})"), optional=False),
	]
	producesOutput = True
	summaryTemplate = "{note}"

	def run(self, ctx, params, input):
		note = ctx.interpolate(params["note"])
		key = ctx.interpolate(params["key"])
		response = keycubes.fetch(
			ctx,
			ADDRESS,
			method="POST",
			headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
			body=json.dumps({"text": note}).encode("utf-8"),
			private=[note],
		)
		try:
			return json.loads(response.text())["link"]
		except (ValueError, KeyError, TypeError):
			raise RuntimeError(_("The answer of the service could not be read.")) from None
```

- `private` is what must not appear in an error. Many servers repeat what they were sent when they refuse it. The values of the headers are left out in any case.
- If the server answers with an error, `fetch` raises `keycubes.WebError`. Its message is a sentence for the user, so you do not have to catch it. Catch it if you can explain an error better: `error.status` is the number, such as 404.
- The action has no `mainField`. A note goes to a place where others may read it, so the user has to say what is in it.
- The label says that the field takes a secret. Never set such a field by default, and never show it in `summaryTemplate`.
- If there is no secret with this name, `ctx.interpolate` raises an error that offers to set it up. So call it before your action has any effect.

## A kind of service

If your add-on is about one service, let Keycubes manage it. You describe the service. Users then find it in the window **Services**, next to Google Gemini and the others. They type the key once, choose a model if there are any, and test it. Your actions have a field **Service** and get the connection. You never have to deal with storing the key.

This example is a service that translates texts. It has three parts:

```python
import json

TRANSLATE = keycubes.Capability("myAddon.translate", _("translating texts"), hasModels=True)


class TranslationService(keycubes.ServiceKind):
	id = "myAddon.service"
	displayName = _("Example Translations")
	capabilities = [TRANSLATE]
	address = "https://translations.example/v1"
	defaultModels = {TRANSLATE.id: "small"}

	def list_models(self, ctx, connection, capability):
		response = keycubes.fetch(ctx, connection.address + "/models", headers=connection.headers)
		return [model["name"] for model in json.loads(response.text())]

	def test(self, ctx, connection):
		keycubes.fetch(ctx, connection.address + "/account", headers=connection.headers)


class Translate(keycubes.KeycubesAction):
	id = "myAddon.translateText"
	displayName = _("Translate with Example Translations")
	category = _("My add-on")
	fields = [
		keycubes.Field("text", _("&Text"), "multiline", optional=False),
		keycubes.Field("language", _("Translate &to (such as en or ar)"), default="en"),
		keycubes.service_field(TRANSLATE),
	]
	mainField = "text"
	consumesInput = True
	producesOutput = True

	def run(self, ctx, params, input):
		connection = ctx.get_connection(TRANSLATE, params["service"])
		text = input or ctx.interpolate(params["text"])
		question = {"model": connection.model, "text": text, "to": ctx.interpolate(params["language"])}
		response = keycubes.fetch(
			ctx,
			connection.address + "/translate",
			method="POST",
			headers={**connection.headers, "Content-Type": "application/json"},
			body=json.dumps(question).encode("utf-8"),
			private=[text],
		)
		try:
			return json.loads(response.text())["translation"]
		except (ValueError, KeyError, TypeError):
			raise RuntimeError(_("The answer of the service could not be read.")) from None
```

- The **capability** says what a service is needed for. It joins the action with the services that can do it. Its label stands after "for", as in "This needs a service for translating texts".
- The **kind of service** has what all services of this kind have in common. `list_models` and `test` are optional. Keycubes calls them in a thread of its own, so they can use `fetch`.
- The **action** asks for a connection with `ctx.get_connection`. If the user has not set up a service yet, Keycubes asks them to do so, and then calls `run` again.

By default, the key goes in the header `Authorization` as `Bearer` and the key. `keyHeader` and `keyValue` change that.

An action gets connections only for kinds of services from the same add-on. Keycubes recognizes them by the name in front of the dot, so all your ids have to begin with the same one.

Register the kind as well as the action. In `actions.py`, that is:

```python
def register():
	keycubes.register_service_kind(TranslationService)
	keycubes.register_action(Translate)


def unregister():
	keycubes.unregister_action(Translate)
	keycubes.unregister_service_kind(TranslationService)
```

The [reference](../API.md#services) has all the details and a complete add-on, which is also in [examples/weatherly](../examples/weatherly/README.md).

Sending texts to a service has a price for the user: money, and their privacy. Say in the description of your add-on which service gets what.

## A block of nested actions

An action can have other actions inside it, as **Repeat** and **If condition** do. The user adds them in the tree: directly to your action if it has one block, and to an item for each block if it has several. Your action decides when and how often they run. This one runs its block once for each paragraph of a text:

```python
class ForEachParagraph(keycubes.KeycubesAction):
	id = "myAddon.forEachParagraph"
	displayName = _("Repeat for each paragraph")
	category = _("My add-on")
	fields = [keycubes.Field("text", _("&Text"), "multiline", optional=False)]
	mainField = "text"
	consumesInput = True
	blocks = [("body", _("Repeat"))]
	isLoop = True
	summaryTemplate = "{text}"

	def produced_vars(self, params):
		return ["paragraph"]

	def run(self, ctx, params, input):
		text = input or ctx.interpolate(params["text"])
		for paragraph in text.split("\n\n"):
			ctx.check_cancelled()
			ctx.set_var("paragraph", paragraph.strip())
			ctx.run_children("body")
```

- `blocks` has a pair of an id and a label for each block. The id is stored in workflows, so it never changes.
- `ctx.run_children` runs the actions of a block. They share the variables of the workflow.
- `isLoop` says that this is a repetition. The user can then end a round or all of them with the action **Stop or go back**, and you do not have to do anything for it. For an action that is a menu, there is [isMenu](../API.md#ismenu).
- `ctx.set_var` sets a variable. `produced_vars` tells the editor about it, so that the user finds `{paragraph}` under **Insert variable...**.
- `ctx.check_cancelled` is necessary, because the block can be empty. Then nothing else would notice that the user wants to stop.
- If an action in the block fails and is set to stop the workflow, the workflow ends. You do not have to do anything for it.

A block can also hold data, as in **Ask several questions (one dialog)**. The items can even have blocks themselves, as the choices in **Choose from a menu** do. See [blockTypes](../API.md#blocktypes) in the reference.

If your action runs at most one of its blocks, and only once, set `runsOneBlock = True`. See [blocks](../API.md#blocks).

A block can also run at the same time as another one, as in **Do something meanwhile**. Name it in `meanwhileBlock`, and start both with `ctx.run_children("steps", meanwhile=True)`. See [meanwhileBlock](../API.md#meanwhileblock).

## Suggestions in a field

If the right value is hard to remember but easy to find out, offer a list. With `suggestions=True`, a text field becomes a list in which the user can also type. This action inserts a text file from a folder of templates, and offers the names of the files:

```python
import os


class UseTemplate(keycubes.KeycubesAction):
	id = "myAddon.useTemplate"
	displayName = _("Use a template")
	category = _("My add-on")
	fields = [
		keycubes.Field("folder", _("&Folder with the templates"), "path", pathMode="folder", optional=False),
		keycubes.Field("name", _("&Template"), optional=False, suggestions=True),
	]
	producesOutput = True
	summaryTemplate = "{name}"

	def suggestions(self, name, values):
		if name != "name" or not os.path.isdir(values["folder"]):
			return []
		files = [os.path.splitext(file) for file in os.listdir(values["folder"])]
		return sorted(stem for stem, ending in files if ending.lower() == ".txt")

	def run(self, ctx, params, input):
		name = ctx.interpolate(params["name"])
		path = os.path.join(ctx.interpolate(params["folder"]), name + ".txt")
		if name != os.path.basename(name) or not os.path.isfile(path):
			raise ValueError(_("There is no such template."))
		with open(path, encoding="utf-8") as file:
			return file.read()
```

- `suggestions` is called when the user comes to the field, and again after another value has changed. `values` has what is in the other fields at that moment, so the list always fits the folder.
- It is called on the main thread. It can use NVDA, but the user waits for it: do not use the internet, and do not read large files.
- The user can type something else, also a placeholder. So `run` checks the name as if there were no list. The first condition refuses a name such as `..\secret`.

## Changing something for a while

Some actions change something only until the workflow is done, such as a setting. It has to be put back in any case: if an action after yours fails, if the user stops the workflow, and if NVDA closes. `ctx.at_end` does this. You give it the function that puts things back:

```python
import ctypes

KEEP, SYSTEM = 0x80000000, 0x00000001
_kernel32 = ctypes.WinDLL("kernel32")
_users = 0  # How many workflows need it. Changed on the main thread only.


def keep_awake(ctx):
	"""Main thread only."""
	global _users
	ctx.at_end(let_sleep)
	_users += 1
	_kernel32.SetThreadExecutionState(ctypes.c_uint(KEEP | SYSTEM))


def let_sleep():
	global _users
	_users -= 1
	if _users == 0:
		_kernel32.SetThreadExecutionState(ctypes.c_uint(KEEP))


class StayAwake(keycubes.KeycubesAction):
	id = "myAddon.stayAwake"
	displayName = _("Keep the computer awake until the workflow ends")
	category = _("My add-on")

	def run(self, ctx, params, input):
		ctx.call_on_main(keep_awake, ctx)
```

- Call `ctx.at_end` on the main thread, right before the change. If nothing can be put back any more, because Keycubes is closing, it ends the workflow, and nothing is changed.
- The function is called on the main thread too. Several are called in reverse order.
- Two workflows can run at the same time. If the first one put things back while the second one still needs them, the second one would fail. So this example counts.
- Load a library with `ctypes.WinDLL`, not through `ctypes.windll`. All add-ons share that one, so a change to its functions affects them all.

For settings of NVDA you do not need this. The action **NVDA setting** can change them until the end of a workflow.

## Offering to set up what is missing

If your action needs something that the user has to set up once, do not only say that it is missing. Offer to do it at once, with `keycubes.SetupNeeded`:

```python
import config
import wx

config.conf.spec["myAddon"] = {"city": 'string(default="")'}


def read_city():
	return config.conf["myAddon"]["city"]


def choose_city(parent):
	"""Ask for the city and save it. Returns whether there is one."""
	with wx.TextEntryDialog(parent, _("City:"), _("Your home city")) as dialog:
		if dialog.ShowModal() != wx.ID_OK:
			return False
		config.conf["myAddon"]["city"] = dialog.GetValue().strip()
	return bool(read_city())


class HomeCity(keycubes.KeycubesAction):
	id = "myAddon.homeCity"
	displayName = _("Home city")
	category = _("My add-on")
	producesOutput = True

	def run(self, ctx, params, input):
		city = ctx.call_on_main(read_city)
		if not city:
			raise keycubes.SetupNeeded(
				_("There is no home city yet."),
				_("There is no home city yet. Do you want to type it?"),
				choose_city,
			)
		return city
```

`SetupNeeded` takes an error message, a question, and the function that opens your window. Keycubes asks the question. If the answer is Yes, it calls the function on the main thread, brings the user back to where they were, and calls `run` again from the start.

- Raise it before your action has any effect, because everything before it happens twice.
- You do not need this for secrets and services. Keycubes asks for them itself.
- The [reference](../API.md#setupneeded) says what happens in every other case, for example if a trigger started the workflow.

## Testing

### In NVDA

**Run now** in the manager runs a workflow without closing the window. The manager has the focus then, so for an action that reads the screen or the selection, save the workflow and start it from the Keycubes menu.

The run history, under **More...** in the manager, has the errors that ended a workflow. The NVDA log has all errors, and where in your code they happened. NVDA+F1 opens it.

Try at least this with every action:

- Leave the main field blank, once as the first action of a workflow and once after an action with a result.
- Give it an empty text, a very long one, one with several lines, and one in another script such as Arabic.
- Run it twice at the same time.
- Stop it in the middle, with the command **Stop all running Keycubes workflows**. You assign a gesture to it in NVDA's dialog Input Gestures.
- Make it fail, and listen to the error. Would you know what to do?
- Go through its editor with Tab only.
- Disable Keycubes in the Add-on Store and restart NVDA. The rest of your add-on has to work, and the log must have no error.

### Without NVDA

You find mistakes faster with tests that run in a second, without NVDA. The modules of NVDA exist only inside NVDA, but your action needs few of them. Put small stand-ins in their place before you import your module.

This is the file `tests/test_actions.py` in the folder of the add-on **Reading time**:

```python
import builtins
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

# Stand-ins for what the module needs from NVDA and from Keycubes.
builtins._ = lambda text: text
builtins.ngettext = lambda one, many, n: one if n == 1 else many
sys.modules["addonHandler"] = mock.Mock(AddonError=Exception)
interface = types.SimpleNamespace(KeycubesAction=object, Field=mock.Mock())
sys.modules["globalPlugins.keycubes"] = types.SimpleNamespace(api=interface)

FOLDER = Path(__file__).parent.parent / "addon" / "globalPlugins" / "readingTime"
sys.path.insert(0, str(FOLDER))
import actions  # noqa: E402


def result(text="", speed=200, input=""):
	ctx = mock.Mock()
	ctx.interpolate = lambda text: text.replace("{clipboard}", "copied text")
	return actions.ReadingTime().run(ctx, {"text": text, "speed": speed}, input)


class ReadingTimeTest(unittest.TestCase):
	def test_rounds_up(self):
		self.assertEqual(result("one two three", speed=2), "2 minutes")

	def test_the_input_comes_first(self):
		self.assertEqual(result("one two", speed=1, input="one"), "1 minute")

	def test_placeholders(self):
		self.assertEqual(result("{clipboard}", speed=1), "2 minutes")

	def test_a_wrong_speed(self):
		with self.assertRaises(ValueError):
			result("one", speed=0)
```

It needs only Python, in the version that NVDA has, which is 3.13. Run it in the folder `readingTime`:

```bat
py -3.13 -m unittest discover tests
```

- `mock.Mock()` stands in for `ctx`. Give it the members that your action uses.
- Put what your action works out in functions of their own, without `ctx` and without NVDA. They are the easiest to test.
- What the stand-ins do is only what you believe that NVDA does. So also test in NVDA, with the oldest and the latest version that you support.

## Translating

NVDA is used in more than fifty languages. Even if you speak only one, prepare your add-on for the others from the beginning.

- Put every text that a user can hear or see in `_("...")`. This includes labels, errors and results.
- Call `addonHandler.initTranslation()` at the top of every module that has such texts. It defines `_` for that module only. Without it, the module uses the translations of NVDA, which do not have your texts.
- Write a comment that starts with `# Translators:` directly above each text. Say where it appears, and what the placeholders in it stand for. The translator sees only the text and this comment.
- Do not put sentences together from parts. Write one text with names in braces, and fill them in afterwards: `_("Saved {name}").format(name=name)`. Other languages need another order. Never use an f-string in `_`, because then the text is not found.
- For numbers, use `ngettext`, as the action **Reading time** does. Some languages have more than two forms.
- Do not translate ids, names of fields and values of choices. They are stored in workflows.

The [template for NVDA add-ons](https://github.com/nvaccess/AddonTemplate) collects the texts in a file for translators, with the command `scons pot`. A translation is a file `addon/locale/<language>/LC_MESSAGES/nvda.po`. The template turns it into the form that NVDA reads, and translates the name and description of the add-on too.

Listen to your add-on in a language other than English, at least once. If you see English texts there, `_` or `initTranslation` is missing somewhere.

## Publishing

### Building with the template

The two commands from the first chapter are enough for a small add-on. For one that you publish, use the [template for NVDA add-ons](https://github.com/nvaccess/AddonTemplate). It builds the package, the translations and the help page, and it can do so on GitHub.

1. Copy the files of the template to the folder of your add-on, as its readme describes.
2. Put your code in its folder `addon`. Leave out your `manifest.ini`: the template makes it from `buildVars.py`.
3. Fill in `addon_info` in `buildVars.py` with the values from your manifest, and add your license and the address of your repository.
4. Set `pythonSources` in the same file to `["addon/globalPlugins/readingTime/*.py"]`, with the name of your add-on. Otherwise your texts are not found for translation.
5. Run `scons`.

### Saying that Keycubes is needed

An add-on for NVDA cannot demand another one. If somebody installs yours without Keycubes, nothing happens, and they do not know why. So write in the first sentence of the description that it needs Keycubes. Set `minimumNVDAVersion` to 2026.1 or later, because Keycubes needs that as well.

If a later version of Keycubes changes the interface in an incompatible way, `API_VERSION` changes. The file `__init__.py` from the first chapter then leaves your actions out, instead of letting them fail in front of the user. Within one version, things are only added. To use something that was added later, check for it with `hasattr`.

### The Add-on Store

NV Access describes the steps in its [guide for submitters](https://github.com/nvaccess/addon-datastore/blob/master/docs/submitters/submissionGuide.md). In short:

1. Publish the file at an address that starts with https and ends with `.nvda-addon`, for example as a release on GitHub.
2. Fill in the form for registering an add-on.
3. Wait. The first time you publish an add-on, a person has to approve you as its publisher, which can take two weeks. Later versions go through by themselves.

`lastTestedNVDAVersion` has to be a version of NVDA that exists and that you have tested.

### What never changes after the first release

Workflows store these names. If you change one, all workflows of your users that have it stop working:

- The `id` of an action, of a kind of service and of a capability.
- The names of fields, the values of choices, and the ids of blocks.
- The names of the variables that an action sets.

You can change every label, the group, the order of the fields and the default values. You can add fields, too: an older workflow gets the default, so choose one with which the action does what it did before. If an action needs an entirely different form, write a second one with an id of its own, and keep the first one.

A default value also counts for workflows that were saved before the field existed. So change a default only if both values do no harm there.

### Showing it to others

Write about your add-on in the [form for developers](https://github.com/a2hsh/keycubes/issues/new/choose).

## Offering an action to be built in

If your action is useful to most users, it can become a part of Keycubes. Use the [form for developers](https://github.com/a2hsh/keycubes/issues/new/choose) and choose "I offer an action to be built in". These things have to be right:

- You wrote it, and it can be published under the GNU General Public License, version 2.
- It works with the keyboard and with NVDA, and it does not block NVDA.
- Keys and private texts do not appear in errors or in the log.
- It needs no other libraries.

The action keeps its id, with the name of your add-on in front. So the workflows of your users go on working, and nobody has to change anything. If your add-on and a Keycubes with the action are both installed, the first registration counts, and that is the one of Keycubes. You can remove the action from your add-on when most users have the later Keycubes.

This is another reason to choose the id well at the beginning. It may be there for many years.

## The mistakes that cost the most

- **Using NVDA in `run` directly.** `ui.message`, `api.getFocusObject` or `config.conf` in `run` seem to work, and fail on another computer. Use `ctx`, or `ctx.call_on_main`.
- **Waiting on the main thread.** A web request or `time.sleep` in a function for `ctx.call_on_main`, in `suggestions` or in `form_state` silences NVDA for everybody.
- **Changing an id after the release.** All workflows with the action stop working, and users find out one by one.
- **Private text in an error.** `raise RuntimeError(str(e))` looks harmless, and puts the path of a file, a part of a letter or a key in the log.
- **`except:` around everything.** It also catches the exception that ends a workflow, so the user cannot stop your action.
- **Keeping something in `self`.** All runs share one instance. It works until two workflows run at the same time.
- **Importing from other modules of Keycubes.** They have useful functions, and they change without notice. Only `globalPlugins.keycubes.api` stays the same.
- **Importing Keycubes without `try`.** If the user removes Keycubes, your whole add-on stops loading, also the parts that have nothing to do with it.
- **Naming a module like one of NVDA.** If a file `gui.py` is in your package, then after `from . import gui` the name `gui` is yours, not the one of NVDA. The same is true for `api`, `config`, `ui` and others.
- **A main field for something dangerous.** If an action deletes the previous result, or sends it to somebody, it will one day be the wrong one.
- **Testing only in English, and only with Keycubes installed.**
