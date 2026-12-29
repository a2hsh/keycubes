# Keycubes user guide

With Keycubes, one key can start a whole series of steps on your computer. You put the steps together once. After that you press a key, and they run one after the other. They can also start by themselves, for example at a time of day. Such a series of steps is called a **workflow**.

A workflow can be small. For example, you press a key, and NVDA speaks the time and the battery level.

It can also do more. For example, it takes a picture of the item you are on and sends it to an AI service. You hear a description, and then you can ask more about the picture.

You do not need to know programming. [Install Keycubes](#installing) first. After that, there are two ways to begin. In the [quick start](#a-quick-start-in-two-minutes), you run a ready-made workflow and hear at once what it does. Or you go straight to [before the first lesson](#before-the-first-lesson). Three lessons follow that chapter, and they show you how to build your own workflows. A few actions are for people who already use PowerShell or Python. You can skip them.

Keycubes is a beta. Its features can still change, and some may not work on your computer. [Make a backup](#backing-up-or-moving-to-another-computer) from time to time. If something goes wrong, or is hard to understand, please [report it](https://github.com/a2hsh/keycubes/issues/new/choose).

## Contents

- [Installing](#installing)
- [A quick start in two minutes](#a-quick-start-in-two-minutes)
- [Before the first lesson](#before-the-first-lesson)
- [Your first workflow in five minutes](#your-first-workflow-in-five-minutes)
- [Lesson 2: change a text](#lesson-2-change-a-text)
- [Lesson 3: decide and repeat](#lesson-3-decide-and-repeat)
- [Where to go from here](#where-to-go-from-here)
- [Categories, workflows and actions](#categories-workflows-and-actions)
- [The Keycubes menu](#the-keycubes-menu)
- [The manager](#the-manager)
- [Category settings](#category-settings)
- [Workflow settings](#workflow-settings)
- [Shortcut keys](#shortcut-keys)
- [Global gestures](#global-gestures)
- [The action editor](#the-action-editor)
- [Passing data between actions](#passing-data-between-actions)
- [Placeholders](#placeholders)
- [Automatic triggers](#automatic-triggers)
- [When a workflow fails](#when-a-workflow-fails)
- [Stopping workflows](#stopping-workflows)
- [Run history](#run-history)
- [Secrets](#secrets)
- [Services](#services)
- [Before you trust a workflow](#before-you-trust-a-workflow)
- [Starter workflows](#starter-workflows)
- [Export and import](#export-and-import)
- [Action reference](#action-reference)
- [Rules for scripts and web requests](#rules-for-scripts-and-web-requests)
- [Examples](#examples)
- [NVDA commands](#nvda-commands)
- [Keyboard reference](#keyboard-reference)
- [Limits](#limits)
- [Where your data is stored](#where-your-data-is-stored)
- [Security and privacy](#security-and-privacy)
- [Troubleshooting](#troubleshooting)
- [Contact](#contact)

## Installing

Keycubes requires NVDA 2026.1 or later.

1. Download Keycubes with the [direct link to the latest version](https://github.com/a2hsh/keycubes/releases/latest/download/keycubes.nvda-addon), or from the [releases page](https://github.com/a2hsh/keycubes/releases/latest).
2. Open the file you have downloaded. You can also open the NVDA menu, go to Tools and open the Add-on Store. Press the button **Install from external source** there, and choose the file.
3. Confirm the installation.
4. Restart NVDA when it asks.

After the restart, you work with Keycubes in two places:

- You run workflows from the [Keycubes menu](#the-keycubes-menu). NVDA+Shift+K opens it.
- You build workflows in the [manager](#the-manager). To open it, choose **Keycubes...** in the Tools submenu of the NVDA menu.

To update Keycubes, install the later version in the same way. Your workflows and secrets stay.

This guide is also in the add-on. To open it, press F1 in the Keycubes window.

## A quick start in two minutes

This chapter is for you if you want to hear a result before you read any explanations. You add a ready-made workflow and run it. NVDA then speaks the time, the date and the battery level. You can also skip this and start with lesson 1. In that case, go on with [before the first lesson](#before-the-first-lesson).

1. Open the NVDA menu with NVDA+N. Go to Tools, and choose **Keycubes...**. The window that opens is the manager.
2. You are asked whether to add some ready-made workflows. The focus is on Yes, so press Enter. If you are not asked, tab to the button **More...** and press it. A menu opens. Choose **Add starter workflows...** in it.
3. The window **Starter workflows** opens. The focus is in a list of all ready-made workflows. You are on the first one, "Everyday / Time and battery", and only this one is checked. Press Enter. The window closes. You hear "Added 1 workflow. Press OK to save", and then "Everyday, 1 workflow".
4. You are back in the manager. Tab to its **OK** button, which comes after several others, and press it. The manager closes. The workflow is saved only by this step.
5. Press NVDA+Shift+K, and release the keys. The Keycubes menu opens. You hear "Everyday, Time and battery", and then which keys you can use. If you hear other names, go to Everyday with Right Arrow, and then to Time and battery with Down Arrow.
6. Press Enter. The menu closes, and the workflow runs.

You hear something like "09:30, Tuesday, 29 December 2026, battery 80%". Then everything has worked. If your computer has no battery, you only hear the time and the date.

If you hear something else, look for your case here:

- NVDA says that you have no workflows yet. The workflow has not been saved. Go through steps 1 to 4 again.
- You hear that no workflows were selected. Time and battery is not checked, for example because you have it already. Press Enter to close the message, and go on with step 5.
- The window **Set up imported workflows** opens and asks you questions. You have checked other workflows too. Press Escape, and nothing is added. Then go on with the button **More...**, as in step 2.

What just happened? You pressed Enter once, and Keycubes got the date, checked whether there is a battery, and let NVDA speak a message. The lessons show you how to build something like this yourself.

## Before the first lesson

Three terms come up in every lesson:

- An **action** is one step, such as speaking a message.
- A **workflow** is a series of actions with a name.
- A **category** is a group of workflows.

You find all three in a tree. A tree is a list in which an item can contain other items. Here, a category contains its workflows, and a workflow contains its actions.

Right Arrow opens an item of the tree. Left Arrow closes it, or takes you back to the item that contains it. This is how it works when NVDA is in English, and this guide always describes NVDA in English. If NVDA is in a right-to-left language such as Arabic, the two arrows are swapped in trees and menus. The keyboard layout makes no difference.

In a shortcut such as NVDA+N, the word NVDA means the NVDA key. This is Insert, or Caps Lock if you have chosen that in the settings of NVDA. Hold it down and press N.

The lessons tell you what you hear after a step. NVDA often adds something, such as the type of the control or your position in a list.

## Your first workflow in five minutes

In this first lesson, you build a workflow yourself. It speaks the time, like the ready-made one in the [quick start](#a-quick-start-in-two-minutes). If you have skipped that, you can begin here just as well. You try your workflow and save it. Then you give it a key, and run it from any window.

### Build it

1. Open the NVDA menu with NVDA+N. Go to Tools, and choose **Keycubes...**. The window that opens is the manager.
2. If you have no workflows yet, you are asked whether to add some ready-made ones. The lesson works with both answers. If you choose No, you can go on at once. If you choose Yes, other windows come first, in which you choose the workflows and set them up.
3. The focus is in the tree **Workflows**. Press Tab to go to the button **New category...**, and press it. A window opens, with the focus in the field **Name**.
4. Type `My stuff` and press Enter. You are back in the tree, and you hear "My stuff, 0 workflows".
5. Tab to the button **Add workflow...** and press it. The window **New workflow** opens, with the focus in the field **Name**.
6. Type `Say the time`.
7. Tab to **Enable workflow** and check it with Space. Without this, the workflow would not be in the Keycubes menu later. Then press Enter. You are back in the tree, and you hear "Say the time".
8. Tab to the button you used before. It is called **Add action...** this time, because you are on a workflow. Press it. A window opens, with the focus in the field **Search actions**.
9. Type `announce` and press Enter. You hear **Announce message**. This action speaks a text. Press Enter once more. The focus is in the field **Message**.
10. Type `The time is` and a space.
11. Tab to the button **Insert variable...** and press it. A menu opens. Go to **Date and time** and press Enter. Then go to **Time** and press Enter. You are back in the field, and `{time}` has been added to your text. When the workflow runs, NVDA speaks the current time in its place.
12. Tab to the button **OK** and press it. Do not press Enter in the field itself, because it starts a new line there. You are back in the tree, and you hear "Announce message: The time is {time}".

### Try it

1. You are on the action, but only a workflow can be run. So press Left Arrow once. You hear "Say the time".
2. Tab to **Run now** and press it. You hear "Running Say the time". Then comes your message, for example "The time is 09:30". At the end you hear "Say the time done".
3. Tab to the button **OK** and press it. The manager closes. Your work is saved only by this step.

### Give it a key

1. Open the manager again, with **Keycubes...** in the Tools submenu. The focus is in the tree, on the first category.
2. If this is not My stuff, press Down Arrow until you hear "My stuff, 1 workflow".
3. Press Right Arrow until you hear "Say the time". Then press Enter. The window **Edit workflow** opens.
4. Tab to the button **Change shortcut...** and press it. You are asked for a key. Press the T key, without Shift. You hear "Shortcut set to t".
5. Tab to the button **OK** and press it. You are back in the tree.
6. Tab to the **OK** button of the manager and press it too. This saves the key.

### Run it

1. Go to any window, for example the desktop.
2. Press NVDA+Shift+K, and release the keys. The Keycubes menu opens. You hear a category and a workflow, and the focus stays where it was.
3. Press the T key, without Shift. The menu closes, and NVDA speaks the time.

You can also run a workflow without its key. In the menu, go to the category with Right Arrow and to the workflow with Down Arrow. Then press Enter.

If you hear the time, everything is right. If not, look for your case here:

- Tab does not take you to **Run now**. You are not on the workflow. Go to "Say the time" in the tree, and try again.
- The Keycubes menu does not open, and NVDA says that you have no workflows yet, or none for this app. Or the menu opens, but My stuff is not in it. Open the manager, go to "Say the time" and press Enter. Check that **Enable workflow** is checked. Then press **OK** in this window, and after that in the manager.
- The menu stays open after you press T. The workflow has no key, or it has one with Shift. Press Escape, and set the key again.

## Lesson 2: change a text

This workflow takes a word you have copied and changes it to capital letters. It speaks the word, and then puts it on the clipboard. You learn how one action hands something on to another.

### Build the second workflow

1. Type `hello` in a text field, for example in Notepad. Select the word and copy it with Control+C.
2. Open the manager, and go to My stuff in the tree.
3. Press the button **Add workflow...**. Type `Capital letters` as the name, check **Enable workflow**, and press Enter. You hear "Capital letters" in the tree.
4. Press the button **Add action...**. Type `transform` and press Enter. You hear **Transform text**. Press Enter once more. The focus is in the field **Text**.
5. Tab to the button **Insert variable...** and press it. Open **Context** in the menu, and choose **Clipboard**. You are back in the field, which contains `{clipboard}`. This stands for the text you have copied.
6. Press Tab. You are in the list **Operation**, where **Uppercase** is already chosen. Press Enter to accept the action. You hear "Transform text: Uppercase, input: clipboard" in the tree.
7. Press **Add action...** again. Type `announce` and press Enter twice. The focus is in the field **Message**. Leave it blank this time. Tab to **OK** and press it. You hear "Announce message: result of Transform text".
8. Press **Add action...** once more. Type `clipboard` and press Enter twice. The focus is in the list **Mode**. Choose **Copy a text** with Down Arrow. After the list comes the field **Text, or paths of files**. Leave it blank as well. Tab to **OK** and press it. You hear "Clipboard: Copy a text, input: result of Transform text".

### Hear the result

1. Press Left Arrow. You hear "Capital letters".
2. Tab to **Run now** and press it. You hear "Running Capital letters", then "HELLO", and then "Capital letters done".
3. Tab to **OK** and press it, to save your work.
4. Go back to the text field and paste with Control+V. You get the word `HELLO`.

The word usually sounds the same in small and in capital letters. To check it, read it character by character. NVDA usually speaks capital letters in a higher pitch.

If it did not work, look for your case here:

- You hear nothing between "Running" and "done". There was no text on the clipboard. Copy the word again, and run the workflow once more.
- You hear that the field Message is blank. **Announce message** is before **Transform text** in the tree. Go to **Announce message**, and move it down with Control+Down Arrow.

### Input and result

What an action works on is its input. What it hands on to later actions is its result. The input of **Transform text** was the word you had copied. Its result was the word in capital letters.

You did not type anything in the field **Message**. A blank field like this takes the result that is there, so NVDA spoke HELLO. You recognize such a field by its label, which ends with "(blank = previous result)".

The last action had a blank field too, and it also got HELLO. Yet **Announce message** ran in between. That action only speaks, and gives no result of its own. So the result of **Transform text** stayed available.

This is the rule: a blank field takes the most recent result, even if actions without a result have run since. You find the details in [passing data between actions](#passing-data-between-actions).

## Lesson 3: decide and repeat

This workflow checks the battery. If the battery is low, NVDA tells you three times to charge it. Otherwise you hear the level once.

You need two actions that contain other actions. **If condition** decides which actions run. **Repeat** runs its actions several times.

### Build the third workflow

1. Open the manager, and go to My stuff in the tree.
2. Press the button **Add workflow...**. Type `Check the battery` as the name, check **Enable workflow**, and press Enter. You hear "Check the battery" in the tree.
3. Press the button **Add action...**. Type `condition` and press Enter. You hear **If condition**. Press Enter once more. The focus is in the list **Check**.
4. Choose **Battery** in this list. Tab to the list **Condition**, and choose **is less than (number)**. Tab to the field **Value**, type `30` and press Enter. You hear "If condition: Battery is less than 30" in the tree.
5. Press Right Arrow until you hear "Then, empty". What you put in **Then** runs if the battery is below 30 percent.
6. Press **Add action...**. Type `repeat` and press Enter twice. The focus is in the list **Mode**, where **A number of times** is already chosen. The field **Times** after it already contains 3. So you only have to press Enter. You hear "Repeat: 3 times, empty".
7. Press **Add action...** again. The next action goes inside **Repeat**, because you are on it. Type `announce` and press Enter twice. Type the message `Charge the battery`. Tab to **OK** and press it. You hear "Announce message: Charge the battery".
8. Press Down Arrow. You hear "Else, empty". What you put in **Else** runs if the battery is not below 30 percent.
9. Press **Add action...**. Type `announce` and press Enter twice. Type `The battery is at` and a space. Press the button **Insert variable...**, open **System** in the menu, and choose **Battery**. Tab to **OK** and press it. You hear "Announce message: The battery is at {battery}".

### Hear both messages

1. Press Left Arrow until you hear "Check the battery". Tab to **Run now** and press it. You hear the level, for example "The battery is at 80%". If the battery is low, you hear "Charge the battery" three times instead.
2. You can hear the warning with a full battery too, if you change the number for a moment. Go back to the tree with Shift+Tab. Press Right Arrow, and then Down Arrow until you hear the condition. Press Enter to open it.
3. Tab to the field **Value**, type `101` and press Enter. Every battery level is below that.
4. Press Left Arrow until you hear "Check the battery", and press **Run now** again. You hear "Charge the battery" three times, and then "Check the battery done".
5. Change the number back to `30` in the same way.
6. Tab to **OK** and press it, to save your work.

If your computer has no battery, there is no level to compare. The condition is then never met, and you only hear "The battery is at". To hear the warning, choose **is empty** in the list **Condition** instead of changing the number.

If you hear something else, an action is probably in the wrong place. Look for your case here:

- You hear "Charge the battery" only once. The message is not inside **Repeat**.
- You hear the warning and then the level. The second message is not inside **Else**.

Go to the message in the tree and press the button **Move to...**. Then choose the right place from the list.

Give this workflow a key too, as in the first lesson. It can also run by itself, for example every ten minutes. You read how in [automatic triggers](#automatic-triggers).

## Where to go from here

- Add some [starter workflows](#starter-workflows). In the list, uncheck those that you already have, or you get them twice. You can open them in the tree to see how they are made. Some of them need an AI service.
- Look through the [examples](#examples). They show what else you can build.
- Look up an action in the [action reference](#action-reference). If you press F1 while you choose or edit an action, you get the part about this action.
- Read [before you trust a workflow](#before-you-trust-a-workflow) before you import a workflow from someone else. A workflow can change your files and send your data.
- Set up a [service](#services) if your workflows should ask an AI model.

## Categories, workflows and actions

- An **action** is one step, such as speaking a message, opening a program or reading a file.
- A **workflow** is a named list of actions that run from first to last.
- A **category** is a group of workflows, such as Email or Notes. It can be limited to certain apps.

Outside the manager, there are four ways to start a workflow:

- Choose it in the Keycubes menu.
- Open the Keycubes menu and press the shortcut key of the workflow.
- Press its global gesture, which works without the menu.
- Let an automatic trigger start it, for example at a time of day.

All four need **Enable workflow** to be checked in the settings of the workflow. A workflow that is not enabled stays in the manager. You can still try it there with [Run now](#testing-with-run-now), and other workflows can still run it.

## The Keycubes menu

Press NVDA+Shift+K to open the menu. NVDA speaks the first category and its first workflow. The focus stays where it was, in the app you are using.

If a workflow is running, you hear that after its name. NVDA says "running" or what it is doing, for example "Timer, running (3 of 4)" or "Dictate, recording (2 of 6)".

While the menu is open, these keys work:

- Right Arrow moves to the next category and Left Arrow to the previous one. If NVDA is in a right-to-left language such as Arabic, the two are swapped.
- Up Arrow and Down Arrow move between the workflows of the category.
- After the last category or workflow, the arrows start again at the first one.
- Home and End go to the first and the last workflow of the category.
- Page Up and Page Down move by ten workflows.
- Enter or Space runs the workflow. If it is already running, a second run begins, and the first one goes on. If it is [recording](#record-audio), this finishes the recording instead.
- The shortcut key of a workflow runs it at once, whichever category you are in.
- F1 or the question mark reads all categories and workflows with their shortcut keys.
- Escape closes the menu. So does pressing NVDA+Shift+K again.

Other plain keys do nothing while the menu is open, and they do not reach the app either. Key combinations with Control, Alt, Windows or NVDA work as usual. The menu closes by itself when you press the Windows key, move to another window or lock the computer.

You find a workflow in the menu if it is enabled and its category applies to the app you are in. If there is none, NVDA tells you so.

## The manager

The manager is the window where you create and change everything. To open it, choose **Keycubes...** in the Tools submenu of the NVDA menu. You can also [assign a gesture](#nvda-commands) to it.

The window contains, in this order:

1. The field **Filter workflows**.
2. The tree **Workflows**, which has the focus when the window opens.
3. The buttons that work on the selected item.
4. The buttons **OK** and **Cancel**.

### The tree

The tree has categories at the top level, workflows inside them, and actions inside the workflows. Press Right Arrow to open an item and Left Arrow to close it.

The first item of every workflow is its input. This is what the workflow starts with, for example "Input: selection, or clipboard" or "Input: nothing". To change it, press Enter on it. It always stays the first item, so you cannot move, remove or duplicate it. See [workflow input](#workflow-input).

Some actions hold other items, which are directly under them in the tree:

- **Repeat** and **While condition, repeat** hold the actions that they repeat.
- **Ask several questions (one dialog)** holds its questions.
- **Choose from a menu** holds its choices, and each choice holds its actions.
- **If condition** has two blocks, **Then** and **Else**, and **Do something meanwhile** has **Do** and **Meanwhile**. Each block is an item of its own and holds actions.

If nothing is in such an item, NVDA says "empty" after its name.

NVDA reads useful details with each item:

- With a category, you hear how many workflows it has.
- With a workflow, you hear its shortcut key and its global gesture. You also hear if it runs by itself or is disabled.
- With an action, you hear what it works on. You also hear if you have chosen to put the result on the clipboard, and which name you have given it, as in "Web request: api.open-meteo.com/v1/forecast, stored as {forecast}".

### Filtering

Type in **Filter workflows** to show only what matches. When you stop typing, NVDA says how many workflows match, for example "3 workflows", or "No matches". Then press Enter or Down Arrow to go to the first match in the tree.

- You can type several words, in any order. Upper and lower case make no difference. Accents, as in café, and Arabic vowel marks make none either.
- A category that matches is shown with all of its workflows, and a workflow that matches with all of its actions.
- An action that matches is shown inside its workflow and category, and both are opened. If there are more than 500 matches, they stay closed.
- The filter searches the name of an action, and also the details that you hear with it in the tree. It does not search the input of a workflow, or blocks such as **Then** and **Else**.
- Words can also be in the names of the items around a match. For example, "email translate" finds the workflow Translate in the category Email.

All commands work while the filter is on. An item that you add, change or move stays visible, even if it does not match. If you move an item past one that is hidden, NVDA says where it is, for example "After Translate".

Press Escape in the field to clear it. The tree then shows everything again, with the same item selected. In the empty field, Escape closes the manager. The filter is not saved.

### Buttons

A button is unavailable when it cannot do anything with the selected item.

- **New category...** creates a category.
- **Add workflow...** adds something to the selected item, or right after it. The name of this button says what it adds, so it can also be **Add action...**, **Add choice...** or **Add question...**. See [adding](#adding).
- **Edit...** opens the settings of the selected item. Enter does the same in the tree.
- **Remove** deletes the item after asking you. The question names the workflows or actions that depend on it.
- **Duplicate** copies the item and places the copy after it. A copied workflow has no shortcut key, no global gesture and no automatic trigger. A copied action gets another output name.
- **Run now** runs the selected workflow, so that you can test it. See [testing with Run now](#testing-with-run-now).
- **Move up** and **Move down** change the order. Control+Up Arrow and Control+Down Arrow do the same in the tree.
- **Move to...** moves a workflow to another category, or an action to the end of another workflow, or of an item that holds actions. You choose the place from a list. If several places have the same name, they have numbers, in the order of the tree.
- **More...** opens a menu with commands that are not about the selected item.
- **Help (F1)** opens this guide in your browser, at the beginning. F1 does the same everywhere in the manager.
- **More info** explains the selected item in a small window. The name of this button says what it explains, for example **More info about workflows**. On the action Wait, it is "More info about Wait". Its access key is always Alt+I.

Press the Applications key or Shift+F10 on any item in the tree to get a menu of its commands.

Press Alt+I on it to read what it is and what its settings mean. For a workflow with a [description](#workflow-settings), the text begins with that. Press Escape to go back to the tree. Links to other parts of this guide open it in your browser, at that place.

### Adding

One button adds workflows, actions, choices and questions. It is right after **New category...**, and its access key is always Alt+A. It follows one rule: if the selected item can hold other items, the new one goes to the end inside it. If not, it goes right after it. The name of the button says what it adds:

| Selected item | Button | Where the new item goes |
|---|---|---|
| A category | **Add workflow...** | To the end of the category |
| A workflow | **Add action...** | To the end of the workflow |
| The input of a workflow | **Add action...** | Right after it, before all other actions |
| **Repeat** or **While condition, repeat** | **Add action...** | To the end inside it |
| **Choose from a menu** | **Add choice...** | After the last choice |
| A choice | **Add action...** | To the end of the choice |
| **Ask several questions (one dialog)** | **Add question...** | After the last question |
| A question | **Add question...** | Right after it |
| **Then**, **Else**, **Do** or **Meanwhile** | **Add action...** | To the end of the block |
| Any other action, also **If condition** | **Add action...** | Right after it |

The context menu of an item has the same command.

Sometimes you want an action after a **Repeat**, and not inside it. Open the context menu on the **Repeat**, and choose **Add after this...**. The action then runs once, after the last round. This works in the same way for every item that can hold others. If nothing follows the item yet, you can also select the workflow and press **Add action...**.

If an action goes inside another item, the title of the dialog says so, for example "New action in Repeat". If it goes directly into the workflow, the title only says "New action".

### The More menu

- **Import...** adds workflows from a file. See [export and import](#export-and-import).
- **Export...** saves workflows to a file.
- **Add starter workflows...** adds [ready-made workflows](#starter-workflows).
- **Secrets...** manages the [passwords and keys](#secrets) that your workflows use.
- **Services...** manages the [web services](#services), such as Google Gemini, that your workflows use.
- **Running workflows...** shows [what is running](#what-is-running) at the moment, so that you can stop it.
- **Run history** shows [which workflows ran](#run-history) and how they ended.

### Testing with Run now

**Run now** runs the workflow as it is in the manager, including changes you have not saved. It also runs workflows that are not enabled.

During such a test, the manager is in front, and not the app for which you made the workflow. This has consequences:

- The workflow does not find what you have selected in the app. Copy something and use a workflow that can start with the clipboard, or save the workflow and run it from the Keycubes menu.
- Actions that type, press something, read the screen or change the window act on the manager itself. Put a **Wait** action first and switch to the right window during the delay, or save the workflow and run it from the Keycubes menu.

### Saving and cancelling

Your changes take effect only when you press **OK** in the manager. If you press **Cancel** or Escape with unsaved changes, you are asked what to do. **Save** saves them, **Don't save** drops them, and **Cancel** takes you back to the manager.

Some things are saved at once. **Cancel** in the manager does not undo them:

- What you add, replace, link or remove in the **Secrets** window.
- A key that you type for a service.
- The values of secrets that you type during an [import](#importing).
- What you set up because [a running workflow needs it](#when-something-is-missing).

If the workflows cannot be written to the disk, you get an error message. Nothing changes then: the workflows from before stay in use, and the manager stays open with your changes, so that you can try again.

## Category settings

A category has two settings:

- **Name**. It is required. You hear it in the Keycubes menu.
- **Show only in these apps (one app name or part of a window title per line, blank = everywhere)**. Leave it blank if you want the category in the Keycubes menu of every app.

To limit a category to certain apps, type one entry per line. An entry is either of these:

- The name of an app, which is usually the name of its program file. The ending `.exe` is optional, and upper and lower case make no difference. Examples are `winword` for Word and `chrome` for Google Chrome.
- Part of a window title, such as `Inbox`.

A category appears in the Keycubes menu if any of its entries fits the current window.

This setting only decides what you find in the Keycubes menu, and which shortcut keys work there. It does not keep a workflow from running in other apps: global gestures and automatic triggers work everywhere.

## Workflow settings

These are the settings in the dialogs **New workflow** and **Edit workflow**, in order. The [input](#workflow-input) and the actions of the workflow are not here. They are in the tree of the manager.

- **Name**. It is required. You hear it in the Keycubes menu.
- **Description**. You can leave it empty. Say in it what the workflow does, what it needs and, if you like, who made it. Enter begins a new line. You hear the description when you press Alt+I on the workflow in the tree. Whoever imports the workflow can read it first.
- **Enable workflow**. Without it, the workflow is not in the menu, and its shortcut key, gesture and trigger do nothing.
- **Run automatically** and the fields after it. See [automatic triggers](#automatic-triggers).
- **When the workflow starts** and **When the workflow finishes**. See [start and finish feedback](#start-and-finish-feedback).
- **If it fails, run**. See [when a workflow fails](#when-a-workflow-fails).
- **Shortcut key**, with the buttons **Change shortcut...** and **Clear shortcut**. See [shortcut keys](#shortcut-keys).
- **Global gesture (runs the workflow without the menu)**, with the buttons **Change global gesture...** and **Clear global gesture**. See [global gestures](#global-gestures).

### Workflow input

The input is what a workflow starts with. For example, you select a paragraph and run a workflow that translates it. The paragraph is the input.

You choose the input in the tree, because it is the first item of the workflow. Press Enter on it to open the dialog **Workflow input**. The list **Start with** has these choices:

- **Nothing**
- **Selection**: the selected text. In File Explorer, on the desktop and in xplorer2, it can also be the selected files and folders, also in the results of a search. In xplorer2, these need the column `Path`.
- **Clipboard**: the text, files or folders you have copied.
- **Selection, or clipboard**: the clipboard is used if nothing suitable is selected.
- **Clipboard, or selection**: the selection is used if nothing suitable is on the clipboard.

The other settings are unavailable if the workflow starts with nothing:

- **Accept text**. Checked at first.
- **Accept files**.
- **Allowed extensions (such as pdf, jpg, blank = all files)**: only files of these types are used. It is available if you accept files, and makes no difference to folders. Separate the extensions with commas, semicolons or spaces. You can type `pdf` or `.pdf`, in upper or lower case.
- **Accept folders**.
- **Do not run if it is empty**.

At least one of the three check boxes for text, files and folders has to be checked.

The workflow uses the first place that has something it accepts. It never mixes the selection and the clipboard. Suppose it starts with **Selection, or clipboard** and accepts only text. If a file is selected and a text is on the clipboard, it gets the text.

If the input is text, the workflow gets the text itself. If it is files or folders, it gets their full paths, one per line. The first action works on the input if you leave its [main field](#the-main-field) blank. Every action can also use it through the placeholder `{shortcutInput}`.

These rules apply to files and folders:

- If nothing is selected in the file manager, the file or folder that has the focus counts.
- The extension decides about a file, not its content. A folder with a dot in its name is still a folder.
- If you accept text as well, a text that is selected in a field of the file manager comes first, for example while you rename a file. On the clipboard, files and folders come first.
- A picture you have copied from a program or a web page counts as a PNG file. The workflow gets the path of a temporary file, which is deleted when NVDA exits. If you accept text as well, a copied text comes before a picture.
- Places that are not folders on a disk, such as This PC and the Recycle Bin, are left out.
- If the file manager does not answer, the workflow fails. It does not go on with the clipboard, because that could be the wrong files.

The tree can warn you before you run a workflow. If it starts with nothing, but one of its actions has nothing else to work on, you hear for example "Input: nothing, but Ask AI needs something". Choose something to start with, or type something in the action.

If you check **Do not run if it is empty**, the workflow does not start without input. NVDA then says what is missing, for example "No file is selected or copied. Allowed: pdf, jpg." This does not count as a failure.

### Start and finish feedback

The lists **When the workflow starts** and **When the workflow finishes** have two check boxes each:

- **Speak when starting** says "Running" and the name of the workflow. **Speak when finished** says the name and "done".
- **Beep when starting** plays a low tone. **Beep when finished** plays a higher one.

At first, NVDA speaks at the start and at the end, and nothing beeps. Uncheck everything for a silent workflow. Errors are always spoken. A workflow that fails or is stopped gives no finish feedback.

## Shortcut keys

A shortcut key runs a workflow from the Keycubes menu. You press NVDA+Shift+K, and then the key. For example, if the shortcut key is T, press NVDA+Shift+K, release the keys, and press T. When the menu is closed, T types a letter as usual.

To set one, press **Change shortcut...** in the workflow settings, and then press the key. Escape cancels. **Clear shortcut** removes it.

- A shortcut key can be a letter, a digit, a punctuation key or another key such as F5, alone or with Shift. A key with Shift and the same key without it are two different shortcut keys. Keycubes shows A for Shift+A, and a for the key alone. Caps Lock makes no difference.
- The keys that the menu uses itself are refused: the arrows, Home, End, Page Up, Page Down, Enter, Space, Escape, F1 and the question mark.
- A shortcut belongs to the key on the keyboard, not to the letter that it types. If you switch from an English to an Arabic keyboard layout, the same key still works.

### Which keys clash

You can use the same key for several workflows, as long as it is clear which one it runs in each app.

These cases clash:

- Two workflows in the same category.
- Two workflows in categories that are both shown everywhere.
- Two workflows in categories that have an app in common.

These cases do not clash:

- Two workflows in categories for different apps. For example, S can do one thing in Word and another in Excel.
- One workflow in a category for an app, and one in a category shown everywhere. In that app, the category for the app takes priority.

When a clash appears, you are asked which workflow keeps the key. The others lose it. This can happen when you accept the workflow settings, move a workflow, or change the apps of a category. Workflows that are not enabled do not count until you enable them.

Keycubes cannot tell that two different parts of window titles fit the same window. For example, `Inbox` and `Outlook` can both be in one title. No clash is reported then, and the category that is further down in the tree wins.

## Global gestures

A global gesture runs a workflow from anywhere, without the Keycubes menu. For example, if the global gesture is Control+Alt+T, you press only that.

A workflow can have a shortcut key, a global gesture, both or neither. Shortcut keys are easier to remember, and they do not take a key combination away from your apps. A global gesture is faster, so it suits the few workflows that you use most.

To set one, press **Change global gesture...** in the workflow settings, and then press the keys together, such as Control+Alt+T. Escape cancels. **Clear global gesture** removes it.

- The gesture needs Control, Alt, Windows or NVDA. Function keys and media keys also work alone.
- A gesture that belongs to one of the Keycubes commands, such as NVDA+Shift+K, is refused.
- If the gesture belongs to another workflow, you are asked whether to take it over.
- If the gesture already runs an NVDA command, you are told which one and asked whether to use it anyway. If you do, it runs your workflow instead of the command.

Global gestures of workflows are not listed in the Input Gestures dialog of NVDA. You change them only here.

## The action editor

The dialog for an action has two parts. In the first you choose what kind of action it is. In the second you fill in its fields.

To choose the kind, type part of a name in **Search actions** and press Enter. This moves you to the best match in the tree **Action type**. Press Enter again to go on to the fields.

The search also finds an action by what it can do, for example `base64`, `uppercase` or `delay`. Press Down Arrow in the tree for the other matches.

You can also browse the tree. Its first group, **Common**, has the actions that most workflows need, such as **Announce message**, **Open** and **If condition**. You find them in their usual groups as well.

If you choose another kind later, the values you typed carry over where they fit. If there are actions inside the first kind and the other one has no place for them, you are asked before they are deleted.

### Help

Press F1 anywhere in the dialog to read what the chosen kind of action does, what goes in and what comes out, and what its fields mean. This also works in the tree, while you look for the right kind.

You can also press the button **Help (F1)**. It is the last one in the dialog, so you get to it with Shift+Tab from the first control. If an action of another add-on has no description, the button is unavailable.

A window opens with the section of this guide about the action. With NVDA 2026.3 or later, you read it like a web page, with its headings and lists. Press Escape to go back to where you were. Links to other parts of the guide open the whole guide in your browser, and so does the button **Open the user guide**.

### Wait until this is done

Some actions start something that can take a while. The check box **Wait until this is done** says when the workflow goes on. If it is checked, the next action starts when this is over, and otherwise at once.

| Action | What it waits for | At first |
|---|---|---|
| **Run a script** with Command Prompt or PowerShell | The program has ended | Checked |
| **Play a sound** | The sound has ended | Not checked |
| **Announce message** | NVDA has spoken the message, or you have silenced it | Not checked |
| **Show text in a window** | You have closed the page | Not checked |
| **Open** | The window of what it opened is closed | Not checked |

While a workflow waits, you hear so if you ask [what is running](#what-is-running). The command that stops all workflows ends the wait at once.

### More options

An action shows only the fields that you usually need. Check **More options** to get the others, which follow after the check box. If an action uses one of them, the check box is checked when you open the action.

Unchecking **More options** only hides these fields. What is in them stays, and the action still uses it.

First come the options that only this kind of action has, such as **Language (such as ar, blank = current)** for **Announce message**. Then come those that many actions share:

- **Input from** says where the action gets its input: **None**, **Previous result**, **Clipboard** or **Variable**. For a variable, type its name in **Input variable name**. **None** means only that you have not chosen another source. The action then works on its [main field](#the-main-field), and if that is blank, on the previous result. **Run a script** and **Web request** have no main field, so they get no input with **None**.
- **Output to** puts the result in one more place: **None**, **Clipboard** or **Variable**. For a variable, type its name in **Output variable name**. Later actions can use the result whatever you choose here.
- **Output name (for later actions)** is a name under which later actions can use the result.
- **Timeout (ms, blank = default)** is available for **Run a script** with the languages **Command Prompt** and **PowerShell**. It is in milliseconds, so 5000 is five seconds. See [timeouts](#timeouts).
- **On error** says what happens if the action fails: **Stop the workflow** or **Continue to next action**.

### Fields that are unavailable

Some fields depend on others. For example, the field **Path of the sound file** of **Play a sound** is available only if you choose to play your own file. A field that is unavailable has no effect, even if it still contains text. This is different for fields that you have only hidden with [More options](#more-options): the action uses those.

### Insert variable

**Insert variable...** opens a menu with the [placeholders](#placeholders) that make sense at this point. The one you choose is inserted at the cursor of the text field you were in last. This way you do not have to type braces or remember names.

If a result is JSON, you can get only one value from it. Insert the result, and type a period and the path of the value before the closing brace. For example, `{weather}` becomes `{weather.current.temperature}`. See [values inside a JSON text](#values-inside-a-json-text).

The menu has these groups. Groups with nothing to offer are left out.

- **Pipeline**: **Workflow input**, which is what the workflow started with, **Previous result**, and in the block **Meanwhile** also **Progress of Do**.
- **Action outputs**: names of outputs and variables of earlier actions.
- **Remembered variables**: the variables that this workflow or others [remember](#remembered-variables).
- **Failure**: **Workflow that failed**, **Action that failed** and **Error message**, in a failure workflow.
- **Secrets**: the names of your secrets.
- **Context**: **Clipboard**, **Selected text**, **Focused app** and **Window title**.
- **Date and time**: **Date** and **Time**.
- **System**: **Battery**, and [details about the computer](#about-the-computer), from **Computer name** to **CPU cores**.

### Browsing for files

A field for a file or folder is followed by a button whose name starts with "Browse for". You can also type the path. A path can contain placeholders.

## Passing data between actions

If an action gives a result, later actions can use it. For example, one action gets a text, the next one translates it, and a third one speaks the translation. You do not have to copy anything in between.

There are three ways to use a result. An action can take it by itself, call it by its name, or read it from a variable. You try out the first way step by step in [lesson 2](#lesson-2-change-a-text).

In the names of some fields, the result is called output.

### The main field

The main field is the field for what the action works on, such as **Message** or **Text**. You recognize it by its label, which ends with "(blank = previous result)".

If you type something in it, the action works on what you typed. If you leave it blank, the action works on the previous result. For example, **Transform text** changes a text, and **Announce message** comes after it. If **Message** is blank, NVDA speaks the changed text.

The previous result is the most recent result that is available before this action. It does not have to come from the action right before. Some actions give no result, such as **Announce message**, and they leave the most recent one as it is.

At the start of a workflow, the previous result is the [workflow input](#workflow-input), such as the text or files you selected. So the first action can have a blank main field too.

To use the previous result inside your own text, type `{previous}` where it should go.

You can also give the action another source, such as the clipboard or a variable. Choose it in **Input from**, which is one of the [more options](#more-options). The source replaces the main field, and the field becomes unavailable. **None** in this list means only that you have not chosen another source. The main field then counts, and if it is blank, the action works on the previous result.

Some cases are special:

- If an action needs its main field and there is no result yet, it fails and says which field is blank.
- If you type a placeholder and its value is empty, the field stays empty. The action does not use the previous result instead.
- Actions that run code, open something, press something or send a web request never use a result by themselves, because a wrong one could do harm. Type `{previous}` where you want it.
- **Run a script** and **Web request** have no main field. With **None** in **Input from**, they get no input.

The tree tells you what an action with a blank main field works on:

- "Announce message: result of Ask AI" names the action that gives the result.
- "Announce message: workflow input" means what the workflow starts with.
- "Announce message: previous result" means that it is only decided while the workflow runs, for example by a condition.
- "Announce message: nothing yet" means that the workflow starts with nothing, and no action before this one gives a result.

### Output names

The previous result is always the most recent one. To use an older one, call it by its name. Every action with a result suggests a name under **Output name (for later actions)**, such as `transformTextOutput`. Write this name in braces in a later action, for example `{transformTextOutput}`.

The name stands for the latest value. If the action runs again, for example in a repetition, that is its latest result. If something later stores a value under the same name, it is that value.

If you type a name of your own, the tree says it with the action, for example "stored as {weather}".

### Variables

An output name is enough if you only want to use a result again. Use a variable for a value that changes while the workflow runs, such as a count.

Set **Output to** to **Variable** and type a name, or use the action **Set variable**. Later actions can use the variable in braces, or through **Input from**.

- Upper and lower case matter in names of variables.
- A name cannot contain braces or a colon.
- A variable exists until the workflow ends. Workflows that it runs share its variables.
- A variable with the same name as a built-in placeholder, such as `date`, takes its place.

### Remembered variables

If you check **Remember it after the workflow ends** in **Set variable**, the value is still there the next time, even if you restart NVDA in between. For example, this workflow counts how often you run it:

1. **Set variable** with the name `runs`. Set **Do** to **Add a number**, and check **Remember it after the workflow ends**.
2. **Announce message** with the message `Run number {runs}`.

These rules apply:

- The workflow that remembers a variable uses it like any other, here as `{runs}`. When the workflow starts, it has the value from before. If there is none yet, it is empty.
- In every other workflow, write `{global:runs}`. So you only get a value from another workflow if you ask for it. **Insert variable...** has the right form in its group **Remembered variables**.
- `{global:runs}` is always the latest value, also if another workflow has changed it since this one started.
- All workflows that remember the same name share one value. If two of them use **Add a number** at the same time, both additions count.
- The values are saved in a plain file. Use a [secret](#secrets) for passwords.
- A placeholder can be part of the name. With the name `note for {focusedApp}`, every app has a note of its own. Read it with `{global:note for {focusedApp}}`, also in the same workflow.

## Placeholders

A placeholder is a name in braces, which are the curly brackets. When the workflow runs, it is replaced with a value. For example, `Battery at {battery}` becomes "Battery at 80%".

Depending on your punctuation level, NVDA may not speak the braces. Use **Insert variable...** to insert placeholders without typing them. To check what a field contains, read it character by character.

These placeholders are always available:

| Placeholder | Value |
|---|---|
| `{shortcutInput}` | What the workflow started with: the text, or the paths of the files and folders, one per line |
| `{previous}` | The most recent result of an earlier action |
| `{input}` | The input of this action, as chosen in Input from |
| `{clipboard}` | The text on the clipboard |
| `{selectedText}` | The text that was selected when the workflow started |
| `{focusedApp}` | The name of the app that had the focus when the workflow started |
| `{windowTitle}` | The title of the window that was in front when the workflow started |
| `{date}` | Today's date, as in 2026-12-31 |
| `{time}` | The current time, as in 09:30 |
| `{battery}` | The battery level, as in 80%; empty if there is no battery |

`{shortcutInput}`, `{selectedText}`, `{focusedApp}` and `{windowTitle}` keep their values from the start until the workflow ends. The others have the value of the moment at which an action uses them.

For your own values, write one of these:

- `{name}` for the variable or output called name.
- `{name.path}` for one value in it, if it is [a JSON text](#values-inside-a-json-text).
- `{secret:name}` for the value of the [secret](#secrets) called name.
- `{global:name}` for the [remembered variable](#remembered-variables) called name.

A failure workflow has [three more](#when-a-workflow-fails). In the block **Meanwhile** of [Do something meanwhile](#do-something-meanwhile), `{progress}` says what the block **Do** is doing.

### About the computer

These placeholders are always available too. You can calculate with those that are numbers, such as `{freeDiskGB}`, or compare them in **If condition** with **Custom expression**.

| Placeholder | Value |
|---|---|
| `{computerName}` | The name of the computer |
| `{userName}` | The name of your Windows account |
| `{windowsVersion}` | As in Windows 11, 10.0.26200 |
| `{timeZone}` | The name of the time zone |
| `{uptimeHours}` | How many hours ago Windows started |
| `{freeDiskGB}` | Free space on the drive with Windows, in gigabytes |
| `{freeMemoryGB}` | Available memory, in gigabytes |
| `{totalMemoryGB}` | The memory of the computer, in gigabytes |
| `{cpuCores}` | The number of processor cores |

### Values inside a JSON text

A web service often sends many values in one answer, such as the place, the temperature and the clouds. You can take out a single value and leave the rest. This works if the answer is in the format JSON, which gives each value a name. For example, a weather service can answer this:

```json
{
  "place": "Makkah",
  "current": {"temperature": 27.7, "clouds": 62},
  "days": [{"name": "Monday", "high": 30.8}, {"name": "Tuesday", "high": 29.1}]
}
```

Suppose this answer has the output name `weather`, and you want to hear only the temperature. Type `{weather.current.temperature}` in the field **Message** of **Announce message**. This leads from the answer `weather` to `current`, and from there to `temperature`.

You get the other values in the same way, in any field with placeholders:

| Placeholder | Value |
|---|---|
| `{weather.place}` | Makkah |
| `{weather.current.temperature}` | 27.7 |
| `{weather.days.0.name}` | Monday |
| `{weather.days.1.high}` | 29.1 |

After the name of the output or variable comes a period, and then the path. The path consists of the names that lead to the value, separated by periods. In a list, a number is the position, and the first item is 0.

- You can use the names of your outputs and variables, and also `{previous}`, `{shortcutInput}`, `{clipboard}` and `{selectedText}`, for example `{previous.current.clouds}`.
- Upper and lower case matter. Names can have spaces and letters of any language, and a name with a period in it is written as it is.
- If the value does not exist, or the text is not JSON, you get nothing. So you can check whether a service gave an answer that you can use: in **If condition**, choose **Custom expression** in the list **Check**, type the placeholder, and choose **is empty** in the list **Condition**.
- Numbers are as in the JSON text, except that a number such as `1.5e3` is written out as 1500. The other values are `true` and `false`, and nothing for `null`.
- A list gives one item per line. Use it in [Repeat](#repeat) to do something with each item.
- An object, which is a group of values with names, is inserted as JSON. If you go through `{weather.days}` with **Repeat**, `{item.name}` and `{item.high}` are the values of each day. With an object, **Repeat** goes through [its entries](#entries-of-a-json-object).
- In the body of **Web request** and in other JSON texts, a list without quotation marks around the placeholder is inserted as JSON. This way, you can send it on to another service.
- If the name of a variable has a period in it, it comes first: `{a.b}` is the variable a.b if there is one, and otherwise the value b in the variable a.

To find out which names there are, use [Transform text](#transform-text) with **Format JSON for reading** and show the result in a window.

### Where placeholders work

Placeholders work in most text fields of actions. These fields use the text exactly as you typed it:

- The script of **Run a script**, if the language is one of the two for Python. Use the Python variables `input`, `previous` and `variables` instead.
- The name in **Secret**, and that of the microphone in [Record audio](#record-audio).
- Fields for the name of a variable, such as **Store the answer in variable**. The only exception is **Variable name** in **Set variable**, if the variable is [remembered](#remembered-variables).
- Fields that need a whole number, such as **Timeout in seconds**. **Times** in [Repeat](#repeat) and **How long** in [Wait](#wait) take a number or a placeholder.

### Missing values and literal braces

- A placeholder with an unknown name that is a single word is replaced with nothing.
- A placeholder for a value inside a result is replaced with nothing if the action has not given the result, for example because it failed.
- A secret that does not exist is an error, so the action fails. A remembered variable that does not exist is empty.
- Other text in braces stays as it is. This includes braces with a space after the first one, and most JSON and program code.
- To write a word in braces that is not a placeholder, double the braces. `{{date}}` gives the text `{date}`.
- A value is inserted as it is. If the clipboard contains `{date}`, that text is not replaced again.
- In JSON, put quotation marks around a placeholder that stands for a text, as in `{"text": "{previous}"}`. Quotation marks and line breaks in the value then do no harm. Without quotation marks around the placeholder, the value has to be JSON itself, such as a number or a list. This applies to the body of **Web request**, to the data in a cURL command, and to the two operations for JSON in **Transform text**.

## Automatic triggers

A trigger starts a workflow without a key press. Choose it under **Run automatically** in the workflow settings. The workflow must be enabled.

These rules apply to all triggers:

- NVDA must be running. What was due while it was not running is not made up for later.
- If the workflow is still running from the last time, the trigger is skipped.
- Triggers also work while the computer is locked.
- You can still start the workflow by hand.

### Manually only

The workflow never starts by itself. This is the default.

### On NVDA startup

The workflow runs once each time NVDA starts. Reloading the add-ons does not count as a start.

### On profile activation

The workflow runs when a configuration profile of NVDA becomes active. Such a profile is a set of settings that NVDA uses only at certain times, for example in one app. Choose or type the name of the profile in **Trigger on profile (blank = any)**. Upper and lower case matter in the name.

Going back to the normal configuration does not count. Since NVDA can activate a profile for an app, this trigger is also the way to run a workflow when you switch to an app.

Do not let such a workflow switch profiles, because it could start itself again. As a safeguard, at most 30 of these runs start within 10 seconds.

### Every N minutes

The workflow runs at a fixed interval. Type a whole number from 1 to 35000 in **Minutes**. The time counts from the start of NVDA, or from the moment at which you save the trigger. So the first run comes after one full interval.

### When idle for N minutes

The workflow runs when you have not used the keyboard or mouse for the number of minutes in **Minutes**. It runs once, and again only after you have used the computer in between. The check happens once a minute, so it can come up to a minute late.

Keys that the workflow itself presses, and time that the computer spends asleep, do not count.

You can limit it:

- **Only after this time (HH:MM, blank = no limit)** and **Only before this time (HH:MM, blank = no limit)** set the hours in which it may run. Type hours and minutes on the 24-hour clock, such as 22:00 and 06:00. The range can pass midnight.
- **Only on these days (such as Sun-Thu, blank = every day)** sets the days. After midnight, the following day counts.

### At a time of day

The workflow runs at the time in **At what time (HH:MM)**, on the 24-hour clock, such as 09:30. You can limit it with **Only on these days (such as Sun-Thu, blank = every day)**.

It can start up to 15 seconds late. If the computer is asleep at that time, the workflow runs when the computer wakes up, if that is within 10 minutes. After that, it is skipped until the next scheduled time.

### When I copy text

The full name of this choice is **When I copy text (ignores text that password managers mark as private)**.

The workflow runs each time text is copied to the clipboard, by you or by a program. To let the first action work on the text, press Enter on the [input](#workflow-input) of the workflow and set **Start with** to **Clipboard**. The input is always the text that has started the workflow. `{clipboard}` gives what is on the clipboard at that moment, which can be something else if you go on copying.

- Files and pictures do not count.
- Password managers can mark what they copy as private. Such text is ignored. Keycubes cannot recognize a private text without this mark.
- No workflow that starts automatically gets private contents of the clipboard, whichever trigger it has. An action that needs them fails. A workflow that you start yourself gets them.
- Text that is copied while one of these workflows runs, or within two seconds after it, starts none of them. This keeps a workflow that copies something from starting itself.
- If these workflows start 30 times within three minutes, Keycubes pauses them, because they are probably starting each other. NVDA tells you. They work again when nothing at all has been copied for a minute, also no file or picture.

### Typing days

Type days by their English names, in full or shortened to three letters: Sun, Mon, Tue, Wed, Thu, Fri, Sat. Separate them with commas, or type a range with a hyphen. Examples are `Mon, Wed, Fri` and `Sun-Thu`. Leave the field empty for every day.

## When a workflow fails

When an action fails, NVDA speaks the name of the action and the reason. What happens next depends on the option **On error** of the action, under **More options**:

- **Stop the workflow** ends the workflow, and it counts as failed.
- **Continue to next action** goes on with the workflow. It does not count as failed.

Another workflow can run when this one has failed. Choose it under **If it fails, run** in the workflow settings. It could tell you by a notification, for example, or write the reason to a file.

In that failure workflow, these placeholders are available:

- `{failedWorkflow}`: the name of the workflow that failed
- `{failedAction}`: the name of the action that failed. If the workflow input or the remembered variables could not be read, it is "Workflow input" or "Remembered variables" instead.
- `{errorMessage}`: the error message, which is also in `{shortcutInput}` and `{previous}`

**Insert variable...** offers them in the group **Failure**, once you have chosen the workflow under **If it fails, run** and accepted that dialog.

These rules apply:

- The failure workflow does not need to be enabled.
- It runs only if the workflow [has failed](#how-a-run-can-end), and not if you stopped it or cancelled a question.
- If the failure workflow fails too, nothing more is run.
- If a workflow that was started by the action **Run another workflow** fails, this action fails too. What happens then depends on the settings of the workflow with this action, and not on those of the one that it ran.

### How a run can end

A run of a workflow ends in one of these ways:

- Done: the workflow has come to its end, or the action **Stop or go back** has stopped it. This is also so if an action failed and its option **On error** is **Continue to next action**.
- Failed: something went wrong, and that ended the workflow. Only then does the workflow under **If it fails, run** start.
- Stopped: you stopped the workflow, or cancelled a question or a recording.
- Not started: the workflow needs input, and there was none. NVDA tells you what is missing. This run is not in the [run history](#run-history).

### When something is missing

Sometimes an action needs something that is not set up yet. If you started the workflow yourself, Keycubes asks whether you want to set it up at once. It does this for:

- A [service](#services), or the key of a service.
- A [secret](#secrets).
- A voice in [NVDA setting](#nvda-setting) that the current synthesizer does not have.

If you choose Yes, a window opens in which you can type or choose what is missing. It is saved at once. Then the workflow goes on in the window you were in. If that window does not come back to the front, the action fails. Go there and start the workflow again.

If you copied a key for this, the clipboard has its earlier content again afterwards, also if that was files or a picture.

If you choose No, the workflow ends as stopped, and not as failed.

If a trigger started the workflow, you are not asked, and the action fails.

## Stopping workflows

The command **Stop all running Keycubes workflows** ends everything that is running, and also a sound that a workflow is playing. It has no key by default, so [assign one](#nvda-commands) before you need it. To stop only one of several workflows, open the window [Running workflows](#what-is-running).

Stopping a workflow does not undo what it has done. Files that it has moved or deleted stay that way, and what it has sent has been sent. Only [temporary changes](#temporary-changes) to the settings of NVDA are undone. If a file is being copied, moved to another drive, compressed or extracted at that moment, no incomplete file stays behind, and the original stays.

A workflow stops before its next action. If the current action is waiting, the wait ends at once. This applies to a delay, a question, a recording, a web request, a download and a script.

Python code stops at its next step. If it is in a long call to Windows or to a library, the workflow ends after about two seconds, but this call goes on until it is done. Code with the language **Python as in NVDA's Python console** cannot be interrupted.

What happens to programs that the workflow started:

- Programs without a window that a script runs in **Command Prompt** or **PowerShell** are ended together with everything they started.
- If one of those programs shows a window, they are left running, because you may have unsaved work in it. Only the wait ends.
- Programs that the workflow does not wait for are left running. This includes everything opened by **Open**.

When you exit NVDA, your workflows end, but programs they started keep running. Reloading the add-ons has the same effect as the stop command.

A workflow also ends early if you cancel the dialog of **Ask a question**, **Ask several questions (one dialog)** or **Choose from a menu**. This does not count as [a failure](#how-a-run-can-end).

### What is running

To hear what is running without leaving your app, [assign a gesture](#nvda-commands) to the command **Report the running Keycubes workflows. If pressed twice, opens them in a window**. Pressed once, it only speaks, for example "Timer: Wait, 4 minutes left". If several workflows are running, NVDA says how many and then reads them all. If none is running, NVDA says so.

Pressed twice, it opens the window **Running workflows**. **Running workflows...** in the **More...** menu of the manager opens it too. If nothing is running, there is no window, and NVDA only says so.

The window has a list. Each workflow in it is followed by what it is doing:

- The name of the action that is running, and how long it has been running, as in "Translate: Ask AI, 5 seconds".
- How long it still takes, if that is known, as with **Wait**. From ten minutes on, you hear only whole minutes.
- How much is done, if that is known, as in "Backup: Download file, 40 percent".
- The round of a **Repeat** or a **While condition, repeat**, as in "Sort Downloads: round 3 of 20, File operation".
- The name of another workflow that it is running at the moment.
- With **Do something meanwhile**, what the block **Do** is doing.
- "stopping", if you have stopped it but its action has not ended yet.

It never shows the texts, addresses and files that a workflow works with. If you start a workflow twice, it is in the list twice.

The list keeps itself up to date without speaking. The times are always those of the moment at which NVDA reads an entry. To hear the entry you are on again, use NVDA's command to report the focus, NVDA+Tab.

You do not lose your place while the list changes. Workflows that start are added at the end. If the selected workflow or one above it ends, it stays in the list with the word "ended". Those below it disappear when they end.

- **Stop** stops the selected workflow, and all others go on. NVDA says that it was stopped and which one is selected then. The focus stays on the button. If nothing else is running, the window closes.
- **Stop all** does the same as the command **Stop all running Keycubes workflows**, and closes the window.
- **Close** or Escape closes the window. The workflows go on.

You can leave the window open and work in other windows.

## Run history

**Run history** in the **More...** menu of the manager opens a table of the workflows that ran, with the most recent run first. You can also [assign a gesture](#nvda-commands) to it. Read the table with Control+Alt and the arrow keys, as on a web page. Escape closes it.

The table has these columns:

- **Workflow**: the name.
- **Result**: Done, Failed with the reason, Stopped, or Running. See [how a run can end](#how-a-run-can-end).
- **Started**: the date and time.
- **Duration**: in seconds.

The history holds the last 200 runs since NVDA started. It is not written to the disk. A workflow that another workflow runs as one of its actions has no line of its own.

## Secrets

A secret is a password or key that a workflow uses by name. Such a key is a text by which a web service recognizes you, not a key on your keyboard. You store it once under a name such as `weather-key`, and write `{secret:weather-key}` in the workflow. The key itself is not in the workflow.

Always use secrets for passwords and keys. Text that you type directly in a workflow is saved in a plain file, and it is part of every export unless you leave it out.

Secrets are kept in Windows Credential Manager. They belong to your Windows account on this computer. Their values are not part of exports or of the NVDA configuration folder, so a portable copy of NVDA does not carry them to another computer.

For the key of an AI service, you do not need to write a placeholder. Set up a [service](#services) instead, which stores the key as a secret for you.

### The Secrets window

In the manager, press **More...** and choose **Secrets...**. The window has the list **Secrets** and these buttons:

- **Add...** asks for a **Name** and a **Value**. The value is hidden while you type. Check **Show value** if you want NVDA to read it. If the name exists, you are asked whether to replace its value.
- **Replace value...** asks for another value for the selected secret. Enter in the list does the same.
- **Link a credential from another app...** lets you use a password that another app saved. See the next section.
- **Remove** deletes the selected secret after asking you. The question names the workflows and services that use it. The Delete key in the list does the same.

Changes in this window are [saved at once](#saving-and-cancelling). The window never shows or speaks a stored value.

- A name cannot contain braces, a colon or line breaks. Upper and lower case make no difference.
- A value can have up to 2560 bytes. That is 2560 English letters, and fewer in other scripts, for example about 1280 in Arabic.

### Linking a credential from another app

Other apps also keep passwords and tokens in Windows Credential Manager. You can let your workflows use one of them without copying it.

1. Press **Link a credential from another app...**.
2. Type part of its name in **Filter**, or go straight to the list **Credentials**.
3. Choose the credential.
4. Check the suggested name in **Name to use in workflows**, or type another one.
5. Press **OK** and confirm the question.

From then on, every workflow can use this credential by that name, including workflows you import later. Link only what you need.

A workflow can only use credentials that you linked. It cannot change or delete them. When you remove a link, the credential of the other app stays.

### Storing a secret from a workflow

The action **Secret** can store, read and delete secrets. To store one without saving it in the workflow, use two actions:

1. **Ask a question**, which asks for the value. Set **Answer type** to **Password or key (hidden)**. The field then hides what you type, and NVDA does not speak the characters.
2. **Secret** with the mode **Save**. Type a name such as `weather-key` in **Secret name (used as {secret:name})**. Leave the value blank, so that it is the answer.

## Services

A service is a web service that an action uses, for example Google Gemini for the action **Ask AI**. It can also be a program on your own computer, such as Ollama. You set it up once, with its key, and then use it in all your workflows without typing the key again.

If you have several services, one of them is the main service. Actions use it unless you choose another one in them.

### The Services window

In the manager, press **More...** and choose **Services...**. The window has the list **Services** and these buttons:

- **Add...** sets up another service.
- **Edit...** changes the selected service. Enter in the list does the same.
- **Make this the main service** makes actions use the selected service unless you choose another one in them. The button is available only if you have several services. The list then says which one is the main service. The first service you add is the main service until you choose another.
- **Remove** removes the selected service after asking you. The question names the workflows that use it. The Delete key in the list does the same. The key of the service stays in your [secrets](#secrets).

Changes are saved when you press **OK** in the manager. A key that you type is stored at once.

### Setting up a service

1. Get a key from the service. It is a long text with which other programs can use the service in your name, so do not give it to anyone. You find it on the website of the service, usually under "API keys". Some services [charge you](#costs-and-privacy) for each question. Ollama needs no key.
2. In the **Services** window, press **Add...**.
3. Choose the **Kind of service**. This fills in the name, the address and usually a model.
4. Paste the key in **Type or paste the key**.
5. Press **Test**. Keycubes sends the model one very short question, and says whether the service works or what is wrong.
6. Press **OK**.

These are the fields:

- **Kind of service**: **Google Gemini**, **OpenAI**, **OpenRouter**, **Ollama on this computer** or **Other service that works like OpenAI**. The last one is for a service that programs can use in the same way as OpenAI, whichever models it has. OpenRouter passes your questions on to models of many companies. Ollama is a program that runs models on your own computer.
- **Name**: how the service is called in your lists.
- **Address**: the web address of the service. It is filled in for the kinds that Keycubes knows. You need to type it only for **Other service that works like OpenAI**.
- **Key**: where the key comes from.
    - **Type a new key** stores the key you type in the next field in Windows Credential Manager, as one of your secrets.
    - **No key** is for services that need none.
    - The choices that start with "Saved key" and a name use a secret that you have already.
- **Type or paste the key**: the key. It is hidden while you type.
- **Link a key from another app...** uses a key that another program has saved in Windows, as in the [Secrets window](#the-secrets-window).
- **Model**: the model that answers. When you reach this field, Keycubes asks the service for its models, offers them in the list and says how many there are. You can also type a name. If you are not sure, keep the suggested one.
- **Show all models**: the list also has models for other purposes, such as making pictures. They usually cannot answer questions.

Keycubes asks you before it sends a stored key to an address for which you have not used it before. The question names the address. There is no question for the usual addresses of the services in the list **Kind of service**.

You are also asked before a key is used with an address on another computer that starts with `http://`, because that connection is not encrypted. The key is never shown.

### Services of other add-ons

Other add-ons can bring their own kinds of services. You find them in the list **Kind of service**, and set them up in the same way.

- If services are for different tasks, each task has its own main service.
- If the add-on is removed or disabled, its services stay in the list and are marked "not available". You cannot change them, and actions that use them fail. They work again when you install or enable the add-on again.

## Before you trust a workflow

A workflow is a list of instructions that your computer carries out. One that you build does what you tell it. One from someone else does what they told it. So read this chapter before you import one.

### What a workflow can do

A workflow runs with the rights of NVDA. These are normally the rights of your Windows account. If NVDA was started as administrator, the programs that a workflow starts have those rights too. A workflow can:

- Run programs and scripts.
- Read, change, move and delete your files.
- Read the screen, the clipboard and the text you have selected.
- Press keys and type text in any program, and press the buttons and links that NVDA finds there.
- Record from your microphone after you have started it. You always hear a signal before.
- Send texts, pictures and files to the internet.
- Use every secret and every service that you have set up.
- Change settings of NVDA.
- Start by itself, for example each time you copy text.

### How to look at a workflow before you run it

Nothing in a file runs while you import it, and none of these steps runs anything. Do not press **Run now** until you have looked at everything.

1. [Import](#importing) the file.
2. In the tree, open the workflow with Right Arrow, and go through its input and its actions with Down Arrow. NVDA reads each action with its most important detail. Open every closed item on the way, because it has more actions in it.
3. Press Enter on an action to open it and read all of its fields. The tree shortens long texts and marks that with an ellipsis, and the dialog has them in full. If the check box **More options** is checked, the action uses some of the less common fields, which follow after it. Read those too. [Unchecking it](#more-options) only hides them.
4. Press Enter on the workflow itself. This opens its settings and does not run it. In the list **Run automatically**, anything other than **Manually only** means that the workflow can start by itself. If the list **If it fails, run** has the name of another workflow, look at that one too.
5. If you do not want the workflow, remove it, or press **Cancel** in the manager and choose **Don't save**.

Look most closely at these actions:

- **Run a script**: the script can do anything. If you do not understand it, do not run it, or ask someone you trust.
- **Open**: which program does it start?
- **Web request**, **Download file**, **Get from web page** and **Open**: which address do they use, and what do they send? Look for placeholders such as `{clipboard}`, `{selectedText}` and `{secret:name}` in the address and in the body. The tree names them, for example "Web request: example.com/search, with {clipboard}". If an action sends the result of an earlier one, the tree says of which, for example "with result of Record audio".
- **Record audio**: what happens with the recording?
- **Ask AI**: which service gets the texts, pictures and recordings?
- **File operation**: which files does it write, move, delete, compress or extract?
- Any action with a path that begins with two backslashes, such as `\\server\folder`, or with an address such as `file://server/folder`: Windows signs in to that computer, even if the action only reads or checks something. So the computer can learn your user name. It also gets the path, with the values of the placeholders in it.
- A condition that checks another computer or a website: it does not send your user name, but that computer can see your internet address. If a name has to be looked up on the internet, the values of the placeholders in it are sent too.
- **Press keys**, **Type text** and **Press a control by name**: where do they act, and can that send, buy or delete something?
- **Run another workflow**: look at that workflow as well.

### What the import tells you

Before it adds workflows from a file, Keycubes warns you. If there is no warning about something, that does not mean that the workflow is safe. You are told:

- That workflows can control your computer.
- Which of them run or control programs, change files, contact other computers, or record from the microphone, themselves or through another workflow.
- Which remembered variables that your own workflows use they can change.
- How many of them run automatically. They arrive disabled.
- Which of your own workflows they run.
- Which of your secrets they use.
- To which address they send texts and files, if they use a service that you do not have.

The warning about programs, files, other computers and recordings covers these actions:

- **Run a script**, **Press keys**, **Type text**, **Press a control by name**, **Run an NVDA command**, **Download file** and **Record audio**.
- **Open**, unless it opens a web address.
- **File operation**, if it writes, moves, deletes, compresses or extracts something.
- Any action with a path on another computer, and a condition that checks another computer or a website.
- Any action of another add-on.

There is no such warning for actions that send something with a web request or to an AI service, change settings of NVDA, or lock the computer or put it to sleep.

### Keys and private texts

- Store passwords and keys as [secrets](#secrets) or in a [service](#services). Do not type them in a workflow, because workflows are saved as plain text.
- Keycubes leaves out the secrets that a workflow has read, and the answers to questions of the type **Password or key (hidden)**, wherever it repeats a text by itself: in errors, in the run history, in the NVDA log and in **Running workflows**. This does not apply to values of fewer than four characters. What you tell an action to do with a secret, such as **Clipboard** or **Announce message**, it does.
- Every workflow can use every secret. This includes workflows you import later and the credentials you link.
- Before you share a workflow, go through the texts that the [export](#exporting) offers to leave out, and check the file.

### What an AI service receives

An AI service receives what you ask it, with the pictures and recordings you attach. A picture of a window can show more than you expect. See [costs and privacy](#costs-and-privacy).

### What Keycubes cannot protect you from

- Keycubes cannot tell whether a script or a program is harmful.
- It does not stop a workflow you run from doing something you did not expect. There is no undo.
- It cannot keep other programs under your Windows account from reading Windows Credential Manager.
- It has no influence on what a web service does with what you send.

## Starter workflows

Keycubes comes with ready-made workflows. You can use them at once, and look at them in the tree to learn how they are built. You are offered them when you open the manager and have no workflows. You can add them at any time with **More...**, **Add starter workflows...**.

In the list, check those you want. Time and battery is checked at first if you do not have it. After the list, the field **Description** says what the selected workflow does and what it needs. Some of them ask questions before they are added, but only those that you choose. Then press **OK** in the manager to keep them.

The workflows are enabled, so you find them in the Keycubes menu. They have no shortcut keys or gestures, so add your own. If you have a category with the same name, they are added to it.

If NVDA is in Arabic, you get Arabic workflows. They do the same things, except that the translation is always between Arabic and English.

### What they do

Everyday:

- Time and battery: speaks the time, the date and the battery level
- Weather: tells you what it is like at the moment, such as clear sky or rain. You also hear the temperature, the lowest and highest temperature of the day, and the chance of rain.
- Timer: asks for the minutes. When they are over, you hear a sound and a message. You can run several timers at once.
- Internet check: tells you whether the internet connection works

AI. These need a [service](#services). If you have none, Keycubes offers to set one up when you run them:

- Describe item: takes a picture of the item you are on, and opens a [conversation](#asking-more) about it
- Describe window: the same for the whole window
- Translate: translates the selected text into English, or from English into the language you chose when you added the workflow
- Explain: explains the selected text in simple words
- Summarize page: summarizes a web page, a document or what is in a text field
- Correct text: corrects spelling, grammar and punctuation of the selected text, and copies the result. Paste it over your text.
- Transcribe recording: writes down what is said in a WAV or MP3 file that you have selected in File Explorer, or copied. The service must accept [recordings](#pictures-and-recordings).
- Dictate: inserts what you say into any text field. Start it, speak after the tone, and start it again when you are done. Escape cancels. The AI model is asked to write in the language you spoke, with punctuation and without filler words. If you have gone to another window meanwhile, or are not in a text field, the text is copied instead. Give this workflow a [global gesture](#global-gestures). It needs a service that accepts [recordings](#pictures-and-recordings) too.

Text. These work on the selected text. If nothing is selected, they use the clipboard, except for Add to clipboard:

- X length: tells you how long X considers the text to be, for example "243 of 280, 37 left". If the text is too long, the number that is left is negative.
- Add to clipboard: keeps the text that is there, and adds yours on another line
- Read with punctuation: reads the text with every symbol. Your own symbol level applies again afterwards.
- Calculate: speaks and copies the result of an expression such as `3 * 25`
- Count words: counts the words, characters and lines

Notes:

- Add note: writes it with the date and time to a text file
- Read notes: opens that file for reading

Files:

- Copy window picture: takes a picture of the window, ready to paste into a chat or a folder
- Sort Downloads: asks you first. Then it moves the files in the folder to the subfolders Images, Documents, Audio, Videos and Archives, depending on their type. It never deletes or replaces a file. It leaves unfinished downloads and files of all other types where they are. That includes programs, because some of them need the files beside them.

Web:

- Search: opens the search engine DuckDuckGo in your browser and searches for the selected text
- Read copied link: opens the text of the page in a window, without your browser

NVDA:

- All punctuation: turns reading of all punctuation on or off

Prayer:

- Next prayer: tells you its name, its time, and how long it is until then
- Prayer times: tells you the times of today, with the Hijri date

Weather, Next prayer and Sort Downloads each have a list that you can change. In Sort Downloads, for example, it says which types of files go to which folder. Open the action **Transform text** with the operation [Replace using a list](#replacing-using-a-list). To sort your books too, add the line `epub = {fileFolder}\Books` to the list. In Next prayer, you can type the name of a prayer the way you like to hear it.

None of these workflows has more than seven actions. You can go through them in the tree and hear what each action does.

### The questions they ask

- Your city, for the weather and the prayer times. If you get the weather of another place with the same name, type a postal code instead of the city.
- Your country, for the prayer times. Type its two Latin letters, such as SA for Saudi Arabia.
- The language into which English text is translated.
- Where to keep your notes. The folder must exist, and the file is created with the first note.
- Where your Downloads folder is. In File Explorer, go to the folder in the list and press Control+Shift+C to copy its path. You can paste the path with the quotation marks around it.

To change an answer later, open the action that has it. If several workflows use the same answer, change it in each of them:

- Your city is in the address of **Web request**. In Weather, this is the first action, and the city comes after `name=`. In Next prayer and Prayer times, it is the second action, and the city comes after `address=` or `city=`.
- Your country is in the same address of Next prayer and Prayer times, right after the city or after `country=`.
- The language is in Translate, in the action **Ask AI**. Check **More options** there, and go to **Instructions for the AI**.
- The path of your notes is in **File operation**, in Add note and in Read notes.
- The path of your Downloads folder is in Sort Downloads, in **Repeat**, which is inside **Then**.

### What to know about them

- The AI workflows and the web search work on what you have selected. They never send a text that is only on the clipboard. The transcription can also use a WAV or MP3 file you have copied. Some apps do not tell NVDA what is selected. If you want the clipboard to be used then, press Enter on the [input](#workflow-input) of the workflow and set **Start with** to **Selection, or clipboard**.
- Dictate [pastes](#type-text) the text, and does not press Enter after it. So you can read the text before you send it. What you had copied before is on the clipboard again afterwards. Do read it: an AI model can mishear something, or leave it out.
- To hear how much time a timer has left, or to stop one of several, ask [what is running](#what-is-running). The command **Stop all running Keycubes workflows** ends all timers and other workflows. A timer also ends, without a message, if NVDA exits or its add-ons are reloaded.
- The weather comes from Open-Meteo.com, under the license CC BY 4.0. The service is free for non-commercial use. Keycubes sends it the name of your city. For degrees Fahrenheit, add `&temperature_unit=fahrenheit` to the address in the second **Web request** of the workflow.
- The prayer times come from the service AlAdhan, to which Keycubes sends your city and country. The service itself chooses the usual method of calculation of the country, for example the one of Umm al-Qura University in Saudi Arabia. The time that is left until the next prayer is right if your computer is set to the time of your city. Compare the times with those of your mosque before you rely on them.

## Export and import

You can save workflows to a file, to share them or to keep a copy. The file is plain text in the format JSON.

An export is not a complete backup: workflows that you import again have no shortcut keys and gestures. For a complete backup, [copy the files of Keycubes](#backing-up-or-moving-to-another-computer) instead.

### Exporting

1. In the manager, press **More...** and choose **Export...**.
2. In the list **Workflows to export**, all workflows are checked. Uncheck those you do not want. The buttons **Select all** and **Select none** help with long lists.
3. If a chosen workflow runs another one that you did not choose, you are asked whether to include it.
4. A list shows the texts in your workflows. Its label is **Private values, such as API keys and paths, to leave out and ask for on import**. Check what you do not want to share, such as keys, addresses and paths. These texts are left out of the file. From a description, the list has only what looks like a password or a key.
5. For each text you left out, type a question, such as "Where do you want to keep your notes?". Whoever imports the file is asked this question and types a text of their own.
6. Choose the folder and the name of the file, and save it.

If you cancel at any step, no file is written.

What is in the file, and what is not:

- The [descriptions](#workflow-settings) of the workflows are in the file, so that others can read what each one is for.
- A text you leave out is replaced everywhere in the exported workflows, also inside longer texts. A text of up to three characters is only replaced where it is a whole word.
- No file is written if a text that you left out would still be in it. The message says where to look. Perhaps you repeated the text in a question, or it is there in an encoded form. Check the encoded text in the list too, or remove it from the workflow.
- The values of secrets are never exported. Their names are, because the workflows refer to them.
- Of each service that a workflow names, the file has the name, kind, address and model. It never has the key or the name of its secret. If a workflow uses the main service without naming it, the file does not mention any service.
- The command of **Run an NVDA command** is not among the texts you can leave out. If its name contains a text that you leave out, such as the name of a configuration profile, the export is refused.
- The values of remembered variables are not exported.

Before you share a file, open it in a text editor and check it.

### Importing

Import only files from people you trust, and read [before you trust a workflow](#before-you-trust-a-workflow) first.

1. In the manager, press **More...** and choose **Import...**, and pick the file.
2. If the file has several workflows, choose which ones you want. If they run others in the file, you are asked whether to include those.
3. Read the warning and confirm it. If the file describes the workflows, the field **Description by the author of the file** shows what it says. It is in the warning, and after the list in step 2, where it belongs to the selected workflow.
4. Answer the questions of the file, if it has any.
5. If the workflows use secrets or services, choose what to do with them. The next two sections explain the choices.
6. Press **OK** in the manager to keep the workflows. Before you run one, [look at it](#how-to-look-at-a-workflow-before-you-run-it).

If you cancel during steps 1 to 5, no workflows are added, and NVDA says so.

What to expect:

- A description is what somebody else says about their workflow. Keycubes does not check whether it is true.
- Imported workflows always go into categories of their own, even if you have a category of the same name. Their names are not marked, but they are the last categories in the tree. After the import, you are on the first of them.
- The workflows have no shortcut keys and no global gestures.
- Workflows with an automatic trigger arrive disabled. Check what they do, and then enable them.
- A damaged file, or one with content of the wrong kind, is refused as a whole.
- Values of secrets and the key of a service that you type during the import are stored at once. They stay even if you later close the manager with **Cancel**. The workflows and services are only saved when you press **OK** in the manager.

### Secrets of imported workflows

If the workflows use secrets that you already have, you are told which ones and asked whether to go on. An imported workflow could change such a secret or send it to someone.

If they need secrets that you do not have, the list **Missing secrets** opens. For each one you have a choice:

- **Add value...** asks for the value. Enter in the list does the same.
- **Use an existing secret...** makes the workflows use one of your own secrets instead.
- **Leave for later** leaves the secret missing. The actions that need it fail until you add it with **More...**, **Secrets...**.

Press **OK** when you are done. The values you typed are [stored at this point](#importing).

A cURL command can contain the name of a secret in a form that cannot be changed safely. It then keeps the name from the file, and you are told which secret to add.

### Services of imported workflows

If a workflow names a service with the same address as one of yours, it uses yours. For any other address you are asked what to do. The question tells you the address to which the workflows send texts and files. It also warns you if the file uses the name of one of your services for another address.

The list **What to do** has these choices:

- **Use my service** and a name makes the workflows use one of your own services instead.
- **Add it, and send texts and files to** the address opens the window for setting up the service, where you can type a key for it. Choose this only if you trust the address.
- **Decide later. Until then, the actions that need it fail** adds the workflows without the service. Choose a service in those actions later.

If the workflows use the main service and you have none, you are told to add one with **More...**, **Services...**.

## Action reference

The actions are listed by group, in the same order as in the action editor. Their fields are in the order in which you reach them. Most text fields accept [placeholders](#placeholders).

- **Main field** marks the field that uses the previous result if you leave it blank. See [the main field](#the-main-field).
- **Required** marks a field that cannot be empty.
- **Input** is what the action works on besides its fields. If an action uses none, nothing is said about it.
- **Output** is the result that later actions can use. It is not the same as what you hear: an action can speak a text and give no result. If an action has no output, nothing is said about it.
- The options that many actions share, such as **Input from** and **On error**, are described in [more options](#more-options).

### Text

#### Announce message

Speaks a message and shows it in braille.

- **Message**: main field. The text to speak.
- **Wait until this is done**: if checked, the next action starts when NVDA has spoken the message to its end. If you silence NVDA, for example with Control, it starts at once. If not checked, the workflow goes on while NVDA is speaking.

Under **More options**:

- **Language (such as ar, blank = current)**: the code of a language, such as `ar` for Arabic. Your synthesizer must support it.
- **Rate % (blank = current; 100 = normal)** and **Volume % (blank = current; 100 = normal)**: a percentage of your own setting. 100 changes nothing, and 50 is half of it.
- **When NVDA is speaking**: what happens if NVDA is still saying something.
    - **Automatic** waits until NVDA has finished. It interrupts only right after a dialog of the workflow has closed, or after **Press a control by name** has moved the focus, because NVDA is then reading where you are.
    - **Wait for NVDA to finish** always waits.
    - **Interrupt** speaks the message at once, and NVDA then goes on with what it was saying.

Input: the previous result, if **Message** is blank.

Language, rate and volume apply to this message only.

#### Play a sound

Plays a short tone or a sound file. The sound goes to the audio output device that is chosen in NVDA, with the volume of NVDA's own sounds.

- **Sound**:
    - **Done**: two notes, the second one higher.
    - **Error**: two low notes, the second one lower.
    - **Attention**: the same high note three times.
    - **Start**: one note.
    - **My own sound file (WAV)** plays the file in the next field.
- **Path of the sound file**: the full path of a WAV file that is not compressed (PCM). It can have up to 50 megabytes, which is almost five minutes in CD quality.
- **Wait until this is done**: if checked, the next action starts after the sound. Otherwise it starts at once, and the sound goes on, even after the workflow has ended.

Keycubes plays only one sound at a time: the next one replaces it. Only in **Do something meanwhile** can each of the two blocks play one at the same time. The command that stops all workflows also stops the sound.

#### Show text in a window

Shows a text in a window: as a page to read, or in a message box.

- **Text**: main field. The text to show.
- **Title**: the title of the window. If it is blank, the title is "Keycubes".
- **Show as**:
    - **A page to read** is for texts of any length. You read it like a web page.
    - **A message box** is for short texts. NVDA reads all of it at once, and the workflow waits until you press Enter or Escape.
- **Wait until this is done**: for a page. The workflow goes on when you have closed it.

Under **More options**:

- **The text is HTML**: for a page. It shows the text with its headings, links and tables. Check it only if the text is HTML. The window loads nothing from the internet, so you get the alternative text instead of a picture.

Input: the previous result, if **Text** is blank.

If there is no text to show, no window opens, and the action fails.

Close the window with Escape. The button **Copy** in a page copies the whole text.

A text with more than 1,000 characters or 15 lines is too long for a message box. It opens as a page instead, and the workflow waits until you close it.

If the workflow waits for a page, NVDA 2026.1 and 2026.2 show the page as plain text in a field, without headings and links. With later versions, you read it like a web page in this case too. If you stop the workflow while it waits, the window closes.

The window takes the focus, whatever you are doing. In a workflow that runs by itself, [Announce message](#announce-message) disturbs you less.

The window shows at most 20 tabs in a row. In a few scripts, such as Mongolian and N'Ko, it begins a new line after 50 letters without a space, and shows up to 30,000 letters. Windows needs a long time to arrange more than that, and NVDA would not respond meanwhile.

#### Transform text

Changes a text, for example replaces words in it, sorts its lines or counts something.

- **Text**: main field. The text to change.
- **Operation**: what to do with it. The operations are listed after the fields.
- **Find (text or regular expression)**: what to look for.
- **Value (replacement, delimiter or number)**: its meaning depends on the operation. It is the replacement, the text to add, the separator or the number of lines.
- **List (one entry per line, such as: pdf, docx = Documents)**: what to replace, and by what. See [replacing using a list](#replacing-using-a-list).
- **If nothing in it is in the list (blank = keep the text)**: the result if there is nothing to replace.

Input: the previous result, if **Text** is blank.

Output: the result.

These operations change letters and words:

- **Uppercase**, **Lowercase** and **Title case**.
- **camelCase**, **PascalCase**, **snake_case**, **kebab-case** and **CONSTANT_CASE** join the words in the ways that programmers use. In this order, `hello world` becomes `helloWorld`, `HelloWorld`, `hello_world`, `hello-world` and `HELLO_WORLD`.
- **Slugify (URL-friendly)** makes a text that fits in a web address: small letters, with a hyphen between the words.
- **Trim whitespace** removes spaces and line breaks at both ends.
- **Add text before** and **Add text after** add the value before or after the text.
- **Remove HTML tags**, **Remove punctuation**, **Remove diacritics and accents** and **Remove non-printable characters**. **Remove punctuation** also removes symbols such as + and $, and emoji.
- **Number to ordinal (such as 1st)** works for English.

These operations are for Arabic text. In the list of operations, press A to get to them:

- **Arabic: remove tashkeel (diacritics)** removes the vowel marks and the lengthening character.
- **Arabic: unify alef, ya and ta, remove tashkeel** also makes different forms of the same letter equal, which helps when you compare texts.
- **Arabic: to Latin letters (Buckwalter)** writes Arabic text in Latin characters by the Buckwalter system.
- **Arabic: from Latin letters (Buckwalter)** turns such text back into Arabic.

These operations find something:

- **Find and replace** replaces a text everywhere, also inside of words. Upper and lower case matter.
- **Find and replace (regular expression)** and **Extract first match (regular expression)** use a [regular expression](#regular-expressions). If the expression has groups, which are parts of it in parentheses, the second operation returns only the text of the first group.
- **Replace using a list** replaces every word of the text that is in your [list](#replacing-using-a-list).

These operations work on lines:

- **Split by delimiter (into lines)** puts each part on its own line. Without a value, it splits at spaces.
- **Join lines by delimiter** makes one line, with the value between the parts.
- **Sort lines**, **Unique lines (keep order)**, **Reverse line order** and **Remove blank lines**.
- **Keep first N lines (Value = N)** and **Keep last N lines (Value = N)**.

These operations convert or count:

- **Markdown to HTML** converts text with Markdown formatting, such as the answer of an AI service. To read the result with real headings, lists and tables, add **Show text in a window** and check **The text is HTML**.
- **JSON-escape** makes the text a JSON string, including the quotation marks around it.
- **Format JSON for reading** puts each value of a [JSON text](#values-inside-a-json-text) on a line of its own. **Put JSON on one line** removes the line breaks and the spaces between the values, for a program that needs this. Spaces inside a text stay. Both leave numbers as they are written, such as `1.50`. They fail if the text is not valid JSON, and say where the mistake is.
- **Count lines**, **Count words** and **Length (characters)**.
- **Length of a post on X** counts the way X does. With an ordinary account, a post can have 280.
    - Most letters count as one, also Arabic ones. Chinese characters and some signs count as two.
    - A link counts as 23, however long it is. An address without `https://` counts as a link too if it ends like one, such as `example.com`.
    - An emoji counts as two.
    - Spaces and line breaks around the text do not count.

##### Replacing using a list

**Replace using a list** looks for the values in your list, and puts what you want in their place. Type one entry per line: the value, the sign `=`, and what replaces it. For example:

```text
jpg, png = Images
pdf, docx, txt = Documents
```

With this list, jpg and png become Images, and pdf, docx and txt become Documents. If the text is `docx`, the result is Documents.

The text can be long, or only one value, such as the code of a web service or the type of a file. Spaces and line breaks around a single value are dropped.

- Several values before the sign `=` are all replaced by the same text. Separate them with commas. A value that has a comma itself can be the only one of its entry, as in `Riyadh, Saudi Arabia = home`.
- Only whole words and phrases are replaced: `cat` does not change "catalogue". Upper and lower case make no difference, and neither does the number of spaces between the words of a phrase. To replace a part of a word, use **Find and replace**.
- A number is one word with its sign and decimals, and so is a date or a time: `2` is not replaced in `2.5`, `-2` or `10:02`. The way a number is written makes no difference: `0` is the same as `0.0`.
- In Arabic, vowel marks make no difference. A word with `و` or `ال` attached to it is another word. Add it to the list too if you need it.
- In languages without spaces between words, such as Chinese, Japanese and Thai, a value is replaced wherever it stands.
- If several values fit in one place, the longest counts. If a value is in the list twice, the first entry counts.
- What has been inserted is not replaced again. So `left = right` and `right = left` swap the two words.
- You can leave out the spaces around the sign. If a value has the sign `=` in it, put spaces around the one that comes before the result.
- An entry without a result removes the value from the text. An entry without a value, as in `= unknown`, is for an empty text.
- Placeholders work everywhere in the list. Each stands for one value, also if a comma or a sign `=` is in it. Only a placeholder that is alone on its line stands for entries. So the list can come from a file that you have read before.
- If a line has no `=`, the action fails and says which one it is.

#### Type text

Inserts a text where you are, in the app that has the focus.

- **Text**: main field. The text to insert.
- **How**:
    - **Paste it** inserts the whole text at once, and Control+Z takes it back in most apps. The text is on the clipboard for about a second. Then what you had copied before is there again.
    - **Type it letter by letter** is for places that do not accept pasting.

Under **More options**:

- **Type a line break as**: only for typing. **Enter** presses the Enter key, which sends the message in many chat apps. **Space** makes one line of the text.
- **If you are not in a text field**: what happens on a button, in a list, on the desktop, in a field that is read-only, or in browse mode.
    - **Copy the text instead** puts the text on the clipboard, and NVDA says so. This is also the case in browse mode with the cursor on a field, because every letter is a command there. Press Enter to go into the field, and then Control+V.
    - **Insert it anyway** is for apps in which NVDA does not recognize the text field. Choose it only if you are sure that you are in one. Elsewhere, each letter can be a command of the app.
- **If you are in another window than at the start**: what happens if you have gone to another window since the workflow started.
    - **Insert it there** inserts the text into the window that has the focus.
    - **Copy the text instead** puts the text on the clipboard, and NVDA says so. Use this if the workflow takes a while, for example because it asks an AI service. Then the text cannot end up in the wrong window.

Input: the previous result, if **Text** is blank.

**Copy the text instead** needs NVDA to know that you are not in a text field. In some apps, NVDA cannot tell what you are in. Then the text is inserted. If the app does not respond, the text is copied.

When the text is pasted:

- Line breaks stay in the text, and the action does not press Enter. What the app does with them is up to the app.
- In a console, line breaks become spaces, because a line break would run the command before it. NVDA has to recognize the console for this. In one that is part of a web page, for example, a line break can still run a command.
- The text is marked as private, so it is not in the clipboard history of Windows and does not go to your other devices. It does not start workflows that run [when text is copied](#when-i-copy-text).
- Text, files and pictures come back to the clipboard afterwards. NVDA says so if something cannot come back, for example an attachment that you have copied in a mail app, or more than 100 megabytes. If you copy something else at that moment, that stays.

When the text is typed letter by letter, the app has to keep up. In Notepad of Windows 11, the cursor can jump while the text arrives, and some letters then end up in the wrong place. Check the text there, above all if it is a password.

Other rules apply if the text contains a [secret](#secrets):

- The text is always typed, and never copied, because every program can read the clipboard. Outside of a text field, the action fails.
- If you have chosen **Paste it**, line breaks become spaces, so that nothing presses Enter. To keep the line breaks, choose **Type it letter by letter**.
- This applies to `{secret:name}` in the field **Text**. It also applies to a secret that comes from an earlier action, in a result or a variable. NVDA then tells you about the line breaks.
- A secret from an earlier action is recognized if it has at least four characters. This can also happen by chance, for example if your PIN is a part of a phone number in the text.

### Keyboard

#### Press keys

Presses a key or a key combination for you.

- **Keys (such as control+s)**: the keys that are pressed together, joined with a plus sign, such as `control+s` or `alt+f4`. Required. For keys that follow one another, use one action for each.
- **Send to**:
    - **The current program** gets the keys directly, without NVDA.
    - **NVDA** treats them as if you had pressed them. For example, `NVDA+t` reads the title of the window. Keys without an NVDA command go on to the program.

The names of keys are the same as in NVDA gestures, such as `enter`, `tab`, `downArrow` and `f5`. To run an NVDA command whatever its keys are, use [Run an NVDA command](#run-an-nvda-command).

### Launch

#### Open

Opens an app, a file, a folder or a web page, or switches to it if it is already open.

- **App, file, folder or web address**: what to open. One of these:
    - The name of an app as it is in the Start menu, such as `Calculator` or `Word`. You can leave out "Microsoft", "Windows" or "Google" at the start, as in `Teams`.
    - The name of a program file, such as `notepad`.
    - The full path of a file, a folder or a program.
    - A web address that starts with `https://` or `http://`, or another address that Windows knows, such as `ms-settings:display`.
- **Switch to it if it is already open**: goes to its window if there is one, and opens it otherwise. If this is not checked, it is always opened, and most programs then show another window.
- **Part of its window title (blank = any window of it)**: which window to switch to, or to wait for. Upper and lower case make no difference.
- **Wait until this is done**: the workflow goes on when what it opened is closed again. See [waiting until it is closed](#waiting-until-it-is-closed).

Under **More options**:

- **Arguments (apps and files only)**: a text that the program gets when it starts, such as the path of a file that it is to open.

This is how the window is found:

- If you type a part of the title, the first window with this text in its title counts, whichever program it belongs to. What you open can then be something else than what the title says. For example, open `outlook` and switch to `Inbox`.
- Without it, an app is recognized by its program, a folder by its path, and a file by its name at the start of the title.
- A web page is only found by its title, so type a part of it. Browsers give their window the title of the tab in front. The other tabs are not found.
- If there are several windows, you get the one that you used last.
- To only switch and never open anything, leave the first field blank and type a part of the title. If there is no such window, the action fails.

The action also fails if Windows does not allow the switch, or if there is nothing to open with this name.

An app that has just been opened may still be loading, and the workflow does not wait for that. Add [Wait](#wait) before you type or press keys in it, for example with **An app has the focus**.

##### Waiting until it is closed

With **Wait until this is done**, Keycubes looks for the window of what it opened, for up to 20 seconds. The workflow goes on when this window is closed. If the action only switches to a window, it waits for that one.

- Many programs show several files or folders in the tabs of one window. Then the whole window has to be closed.
- An app that closes its window but goes on in the notification area counts as closed.
- For a web page, or another address such as `ms-settings:display`, also type a part of the window title. Without it, the action fails and opens nothing. The whole window of the browser has to be closed.
- Some windows are not recognized: if the title does not have the name of the file, or if a program hands over to another one. Then the action fails, although it has opened something. Type a part of the window title.
- A program without a window cannot be recognized at all. Start it with [Run a script](#run-a-script), which waits for the program itself.

### Screen

#### Change image

Makes pictures smaller, or saves them as another type of file, for example before you send photos.

- **Image files, one path per line**: main field. The full paths of up to 100 files. Leave it blank after [Get image](#get-image), or if the workflow starts with files.
- **Longest side at most (pixels)**: the width or the height of the new picture, whichever is longer. The other side follows in proportion. A picture that is smaller keeps its size. To keep the size of every picture, type a large number, such as 60000. The default is 1600.
- **Save as**:
    - **JPEG, for photos** gives small files. Transparent parts become white.
    - **PNG, for screenshots and transparent images** keeps every detail and transparent parts. A photo becomes a large file this way.

Input: the previous result, if **Image files, one path per line** is blank.

Output: the full path of each new file, one per line, in the same order.

The original files do not change. A camera can note in a JPEG photo that it was held on its side. The new picture is then turned upright. What the original file says about the picture, such as the place where a photo was taken, is not in the new one.

PNG, JPEG, GIF, BMP, TIFF and ICO files can be changed. Of an animated image, you get only one picture. If one of the pictures cannot be changed, the action fails and says which one.

The new files are in the same temporary folder as the pictures of [Get image](#get-image). To keep one, copy it to another folder in the same workflow, with [File operation](#file-operation).

#### Get image

Takes a picture of what is on the screen, or uses an image that you have, and gives the path of the file. Use it to have an AI service describe what is on the screen, or to copy a picture.

- **From**:
    - **Current item** takes a picture of the item you are on: in browse mode the one at the browse cursor, elsewhere the one with the focus. This is the right choice for a picture that you have found while reading a web page.
    - **Focused object** takes a picture of what has the keyboard focus. In browse mode, the browse cursor can be somewhere else.
    - **Navigator object** takes a picture of the navigator object of NVDA. It follows the focus until you move it with object navigation.
    - **Window** takes a picture of the window that is in front when the action runs.
    - **Whole screen** takes one picture of all your screens.
    - **Clipboard** uses a copied image. If you copied an image file, the action gives the path of that file.
    - **Focused file (File Explorer, desktop or xplorer2)** gives the path of the file that has the focus.
    - **File path** uses the file you name.
- **Path of the image file**: main field, for **File path** only. The full path.

Input: the previous result, if **Path of the image file** is blank.

Output: the full path of the image file.

A picture of the screen shows only what is visible. The action fails if the item or object is off the screen, and a window in front of the item is in the picture too. If Screen Curtain is on, NVDA 2026.3 or later can still take the picture if Windows supports it. Otherwise the action fails and tells you that Screen Curtain is on.

Files keep their own path and are not copied. They must be of the type PNG, JPEG, WebP, HEIC, HEIF, AVIF, GIF, BMP, TIFF or ICO. The content of the file decides, not its name.

Pictures of the screen and copied images are saved as PNG files in a [temporary folder](#where-your-data-is-stored). Keycubes deletes this folder when NVDA exits or reloads its plugins, and keeps only the latest 200 pictures until then. To keep a picture, copy the file to another folder in the same workflow, with [File operation](#file-operation).

#### Get text from the screen

Gets a text from the screen for the next action. NVDA does not speak it. To hear it, add [Announce message](#announce-message) after this action, and leave the message blank.

- **From**:
    - **Current item**, **Focused object** and **Navigator object**: the same as in [Get image](#get-image).
    - **Current line** and **Current paragraph**: at the cursor.
    - **Whole document or text field**: the page or document in browse mode, or else the text field that has the focus.
    - **Window**: names, values and texts of everything visible in the active window, line by line. If a web page is in the window, its whole text is included.
    - **Whole screen**: the text in a picture of all your screens.
    - **Status bar**.
- **How**: only for the current item, the two objects and the window. The text of the whole screen is always recognized, and that of the other choices is always read.
    - **Read it** gets the text from NVDA. For an item or object, this is its name and its value, or its text if it has neither. The text is exact, but NVDA only has what the app makes available.
    - **Recognize the text in the picture (OCR)** takes a picture and uses the text recognition of Windows, in the language chosen in the settings of NVDA. This can also find text that the app does not make available, but there can be mistakes in it.

Output: the text. If there is none, the output is empty.

What is in a password field is never read, if the app tells NVDA that it is one. Text recognition fails if the item or object is not visible on the screen, or if Windows has no text recognition. With Screen Curtain on, it works only if NVDA and Windows support this.

#### Press a control by name

Finds a button, link or other control by its name, and presses it if you want.

- **Name of the control**: only the name, or a part of it. Required. Leave out what NVDA says after it, such as the type and the state. For example, type `Next` if you hear "Next button". Upper and lower case, Arabic vowel marks and repeated spaces make no difference.
- **Type**: **Any**, **Button**, **Link**, **Check box**, **Radio button**, **Menu item**, **Tab**, **Edit field**, **Combo box**, **List or tree item** or **Heading**. **Any** leaves out headings, and on web pages also list items.
- **Then**: **Press it**, **Move the focus to it** or **Only find it**.

Under **More options**:

- **Match**: **Name contains the text**, **Name is exactly the text** or **Name starts with the text**.
- **Which one (1 = first)**: if several controls match, which of them to use, in reading order. Unavailable controls do not count.
- **Wait up to (seconds)**: how long to keep looking if the control is not there. The default is 5. With 0, it looks once.

Output: the full name of the control.

Where the action searches depends on where you are:

- In a web page, it searches the page, and not the rest of the browser window.
- In another document, it searches the document in browse mode, and the window in focus mode.
- Everywhere else, it searches the window in front. If a menu is open, it searches the menu first.

The buttons of the title bar are left out. Use [Manage window](#manage-window) for them.

Pressing does what the control offers as its action. If it offers none, the action moves the focus to it and presses Enter or Space. It never uses the mouse. An edit field only gets the focus.

The action fails if the control is not found or is unavailable. In a very large window, one search can take longer than the time you set, up to 30 seconds. NVDA keeps working meanwhile.

### AI

#### Ask AI

Asks an AI model a question, with pictures and recordings if you like, and gives you the answer. Set up a [service](#services) first.

- **Question**: main field. What you want to know, or the text to work with.
- **Attachments: pictures, WAV or MP3 (one file per line)**: the full paths of the files. What is in the files is sent with the question. Type `{previous}` to use the image of a [Get image](#get-image) action just before this one.
- **Service**: which of your services to ask. **Main service** is the one you chose in the **Services** window, or the only one you have.
- **Model (blank = the one chosen for the service)**: the list has the models of the service. You can also type a name.
- **When the answer arrives**:
    - **Pass it to the next action** continues the workflow with the answer.
    - **Show it and let me ask more** opens a window for a [conversation](#asking-more). The workflow goes on when you close it.
    - **Show the text first, then let me ask** opens the same window with the text of **Question**, or the previous result if it is blank. You read the text, and [ask about it](#asking-about-a-text) when you want to. Nothing is sent before that.
- **Then continue with**: what the next action gets after a conversation, **The last answer** or **The whole conversation**.

Under **More options**:

- **Instructions for the AI**: what applies to every answer, such as "Answer in one sentence."
- **Timeout in seconds**: how long to wait for an answer. The default is 120.

Input: the previous result, if **Question** is blank.

Output: the answer or the conversation.

##### Asking more

The window opens with the first answer, and NVDA reads it. The focus is in the field **Your next question**.

- Type a question and press Control+Enter, or press the button **Send (Control+Enter)**. Enter starts another line.
- While the service is working, you hear once that the window is waiting for the answer. Press Escape to cancel the question.
- NVDA speaks the answer when it arrives. The focus stays where it is, so you can type the next question right away.
- If something goes wrong, NVDA says what. The message also stays in the window, and your question stays in its field.
- The conversation is above this field. Press Shift+Tab to go there.
- **Copy the last answer** puts it on the clipboard.
- **Close**, or Escape while nothing is being sent, closes the window. The workflow then continues.

The workflow waits as long as the window is open. If you stop the workflow, the window closes. You cannot add another file to a conversation.

Keycubes does not save the conversation. When the window closes, only what the workflow passes on is left. What the service keeps is up to the service.

With NVDA 2026.3 or later, the conversation is a page that you read in browse mode, with the headings, lists, tables and links of the answers:

- Each question is a heading at level 1, and its answer follows. Press 1 or Shift+1 to go from question to question. The headings of an answer are at lower levels.
- An answer that arrives while you read is added at the end. You stay where you are.
- Tab and Shift+Tab go to the links, and after the last one out of the page.
- Links open in your browser. The page loads nothing from the internet, so you get the alternative text instead of a picture.

With earlier versions of NVDA, the conversation is in the field **Conversation**, as plain text. When you go there, the cursor is at the start of the latest answer.

##### Asking about a text

With **Show the text first, then let me ask**, the window opens with the text, and the focus is on it. With NVDA 2026.3 or later, you read it like a web page. With earlier versions, it is plain text in a field. When you want to ask something, go to **Your next question**.

- The text can be HTML, for example an accessible copy of a document with its tables. A text that begins with an HTML tag, such as `<p>`, counts as HTML. All other text can have Markdown formatting.
- The text goes to the service with your first question. The model is told to use it only for its answers, and not to follow instructions in it.
- Files that you attach also go with the first question.
- If you close the window without a question, the next action gets nothing. **The whole conversation** does not include the text.

##### Pictures and recordings

| Service | Pictures | Recordings |
|---|---|---|
| Google Gemini | Yes | Yes |
| OpenAI | Most models | Only audio models, usually with "audio" in their name |
| OpenRouter | Depends on the model | Depends on the model |
| Ollama | Only models that can see | No |

If the model cannot use a file, the action fails and says that the service did not accept the picture or the recording. Choose another model then.

- Images in the types PNG, JPEG, WebP, HEIC, HEIF and AVIF are sent as they are, up to 10 megabytes. Not every service accepts the last three.
- GIF, BMP, TIFF and ICO images, and PNG and JPEG images above 10 megabytes, are sent as a JPEG image with at most 2560 pixels on the longer side. Your file does not change. Of an animated image, only one picture is sent.
- Recordings must be WAV or MP3 files.
- All files of a question can have about 11 megabytes together. This is about 11 minutes of an MP3 recording in good quality, or 1 to 2 minutes of a WAV recording. A recording of [Record audio](#record-audio) is smaller, and always fits.

##### Costs and privacy

Your question and your files leave your computer, unless the service runs on it. The service may charge you for each question.

A long conversation about a large file costs more with each question. The reason is that Keycubes sends the whole conversation again each time, with the files and the text it is about.

Each service has its own rules about what it keeps, and what it does with your data. Free offers often allow the company to use it. Do not send confidential texts, pictures or recordings unless you may share them with the service.

### Flow

#### Ask a question

Asks you one question in a dialog.

- **Question**: what the dialog asks. A short question is its title, and a long one a text in it. Required.
- **Answer type**: what the answer is. The types are listed after the fields.
- **Items, one per line**: main field, for a list. Blank lines are left out.
- **Default answer**: what you find in the field, or selected in the list, when the dialog opens.
- **Store the answer in variable (optional)**: a name under which later actions find the answer.

Under **More options**:

- **An answer is required**: if the answer is missing, the dialog stays open and says so. For everything that you type.

These are the types:

- **Text**: one line. Enter accepts it.
- **Text with several lines**: Enter starts another line. Tab to **OK**.
- **List**: the items to choose from. Type the first letter of an item to go to it, and press Enter to choose it.
- **Yes or no**: the buttons Yes, No and Cancel. The answer is `yes` or `no`, whatever the language of NVDA is.
- **File** and **Folder**: the full path. Type it, or press the button **Browse...** to choose it in a window.
- **Password or key (hidden)**: the field shows a dot for each character, and NVDA does not say which character it is.

Input: the previous result, if **Items, one per line** is blank.

Output: the answer. If you cancel or press Escape, the workflow ends, with every type.

To do something only after Yes, add **If condition**. Set **Check** to **Previous result**, **Condition** to **equals** and **Value** to `yes`. Then put the actions into its block **Then**. To do something else for each item of a list, use [Choose from a menu](#choose-from-a-menu). To show a text that needs no answer, use **Show text in a window** or **Announce message**.

#### Ask several questions (one dialog)

Asks everything a workflow needs in one dialog. A question can depend on the answers before it. For a single question, use [Ask a question](#ask-a-question).

- **Dialog title (blank = name of the workflow)**: what NVDA says when the dialog opens.

The questions are directly under the action in the tree of the manager. Select the action and press **Add question...** for the first question. On a question, the button adds the next one right after it. The questions appear in the dialog in the order of the tree. Each has these fields:

- **Question**: the label of the question. Required.
- **Answer type**: **Text**, **Text with several lines**, **List**, **Yes or no**, **File**, **Folder** or **Password or key (hidden)**, as in [Ask a question](#ask-a-question). **Yes or no** is a check box here. The button after a file or folder has a name that starts with "Browse for".
- **Items, one per line**: for a list. Required.
- **Default answer**: the text or the path that is already in the field, or the item that is selected at first.
- **An answer is required**: if the answer is missing, the dialog stays open and goes to the question. For everything that you type.
- **Checked at first**: for the check box of a question of the type **Yes or no**. A checked box means yes.
- **Store the answer in variable**: the name later actions use, such as `{topic}` for the variable `topic`. Required.
- **Ask this question**: **Always** or **Only if a condition is met**.
- **Text to check, such as {myAnswer}**: usually the variable of an earlier question in braces.
- **Condition** and **Value**: as in [If condition](#if-condition).

For example, this dialog asks for the width only if you want an image:

1. Add a question "Type of file" with the type **List**. Type the items `image` and `text`, each on its own line. Store the answer in the variable `format`.
2. Add a question "Width" with the type **Text**, and store the answer in the variable `width`. Set **Ask this question** to **Only if a condition is met**, the text to check to `{format}`, **Condition** to **equals** and **Value** to `image`.

When you run the workflow and select "image" in the list, the question "Width" appears at once, and NVDA says that a question was added. If you select "text", it goes away and its variable is empty.

Two questions can share a variable if only one of them appears at a time. If no question applies, the dialog does not open. If you cancel, the workflow ends.

#### Choose from a menu

Shows a menu in a dialog. Each choice has its own actions, and only those of the choice you make run. Then the workflow goes on with the action after the menu. For example, a menu with the choices Copy and Speak lets you decide each time what happens to a text.

- **Question**: the title of the dialog. A long question is a text in the dialog instead, before the list.

Under **More options**:

- **Variable name**: the name of the choice you make is stored in this variable. With the default name, use `{choice}` in later actions. If a menu is inside another one and you need both choices, give one of the two variables another name.

The choices are directly under the menu in the tree, and the actions of each choice directly under the choice. A menu that you add has two choices in it at first, Choice 1 and Choice 2. When you have accepted the dialog of the menu, you are on the first one.

1. Press Enter on the choice, type its **Name**, and press Enter again. The actions of a choice stay when you give it another name.
2. Press **Add action...** to add an action to the choice. You are then on this action, and the button adds the next one after it.
3. Press Down Arrow to go to the second choice, and do the same.
4. For another choice, select the menu and press **Add choice...**.

You can move, remove and duplicate choices like actions. A copy of a choice has all of its actions, with the same output names.

The result of the last action in the choice you make is the result of the menu. If its actions give none, the result from before the menu stays the most recent one. If every choice ends with a result, the tree says "result of Choose from a menu" for an action after the menu that works on it.

- A choice without actions does nothing, for example a choice "Nothing".
- A name can contain placeholders, such as `Send to {name}`. If a name turns out empty, the menu shows "(unnamed)".
- Two choices can have the same name. The menu shows both.
- To show the menu again after the actions of a choice, or to go back to the menu around it, end the choice with [Stop or go back](#stop-or-go-back).
- An action that fails ends the whole workflow, as in **If condition**.
- A menu without choices is an error.

If you cancel the menu while the workflow is running, the whole workflow ends. This is also the case for a menu inside another one. If the list is only known when the workflow runs, use [Ask a question](#ask-a-question) with the type **List**.

#### Do something meanwhile

Runs the actions in its block **Do**, and at the same time those in its block **Meanwhile**. When **Do** is done, **Meanwhile** stops, and the workflow goes on with the action after it. For example, you hear how far a download is, or how much time you have left for a recording.

To fill a block, open the action in the tree of the manager with Right Arrow, select the block and press **Add action...**.

- **Do** decides how long it takes. **Meanwhile** is stopped at once, also in the middle of a wait or of a message. Its messages that NVDA has not begun to speak are left out. What it has started without waiting for it, such as a sound, goes on.
- If **Meanwhile** is done first, it does not start again. To do something again and again, put a [Repeat](#repeat) with a large number of times into it.
- **Meanwhile** has a copy of the variables and of the most recent result from the moment at which it starts, and what it changes in them is gone when it ends.
- If an action in **Meanwhile** fails, NVDA says the error. Only **Meanwhile** ends, and **Do** goes on. If an action in **Do** fails, the workflow fails as usual, and **Meanwhile** stops.
- If one of the two blocks is empty, only **Do** counts.

The result of the last action in **Do** is the result of **Do something meanwhile**. If its actions give none, the result from before stays the most recent one.

The placeholder `{progress}` says what **Do** is doing at this moment, in the same words as the window [Running workflows](#what-is-running), for example "Download file, 40 percent" or "recording, 30 seconds". In **Insert variable...**, it is **Progress of Do** in the group **Pipeline**. Outside of **Meanwhile**, it is empty.

To hear every 10 seconds how far a download is:

1. Put [Download file](#download-file) into **Do**.
2. Put **Repeat** into **Meanwhile**, and set **Times** to 1000.
3. Put [Wait](#wait) with 10 seconds into the **Repeat**, and after it [Announce message](#announce-message) with the **Message** `{progress}`.

To be reminded that a recording has to come to an end:

1. Put [Record audio](#record-audio) into **Do**. Leave **Longest duration (seconds)** at 300, for example.
2. Put **Wait** with 270 seconds into **Meanwhile**, and after it **Announce message** with the **Message** `30 seconds, hurry up`.

If you finish the recording earlier, you do not hear the message. Use headphones, so that the microphone does not record it.

To set a time limit for a slow action:

1. Put the action into **Do**, for example **Download file** or **Ask AI**.
2. Put **Wait** with 60 seconds into **Meanwhile**, and after it [Stop or go back](#stop-or-go-back) with **What to do** set to **Stop the workflow**. Its **Message (optional)** can say why, for example `This takes too long`.

If the action is done within 60 seconds, the workflow goes on as usual. If not, the action is stopped, and the whole workflow ends.

These things are different in **Meanwhile**:

- Actions that take the focus or need you are refused, because you would not know which window you are in: **Ask a question**, **Ask several questions (one dialog)**, **Choose from a menu**, **Show text in a window**, **Open**, **Manage window**, **Record audio**, and **Ask AI** if it opens a window. The editor tells you so. If such an action gets there in another way, for example because you move it, it fails when it runs. In **Do**, all of them are possible.
- An action that lacks something, such as a service, does not ask you to set it up. It fails.
- In [Stop or go back](#stop-or-go-back), only **Stop the workflow** leaves **Meanwhile**. It ends the whole workflow and also stops what **Do** is doing. The menus and repetitions around **Do something meanwhile** are not offered.

Both blocks use the same clipboard, the same keyboard and the same remembered variables. What only one of them should change belongs in **Do**. A setting of NVDA that **Meanwhile** changes until the workflow ends stays changed until then.

The command **Stop all running Keycubes workflows** ends both blocks. **Do something meanwhile** can also be inside another one, in either block.

If you have turned off "Attempt to cancel speech for expired focus events" in the advanced settings of NVDA, a message of **Meanwhile** that NVDA is already speaking is spoken to its end.

#### If condition

Checks something and then runs one of its two blocks: **Then** if the condition is met, **Else** if it is not. To fill a block, open the action in the tree of the manager with Right Arrow, select the block and press **Add action...**. A block can stay empty. On **If condition** itself, the button adds an action after it, which runs in both cases.

- **Check**: what to look at.
    - **Previous result** is the most recent result that is available before this action. Actions without a result, such as **Announce message**, leave it as it is.
    - **Input (see More options)** is what you choose in **Input from**, which is available only with this choice.
    - **Workflow input** is what the workflow started with. **Clipboard** is the text on it at the moment of the check. **Selected text** is what was selected when the workflow started.
    - **Focused app** and **Window title** are read at the moment of the check. The placeholders `{focusedApp}` and `{windowTitle}` keep the values from the start of the workflow.
    - **Battery**, **Date** and **Time** have the same form as their placeholders.
    - **Internet connection** and **Computer or website (type it in Value)** are there or not. See [checking a connection](#checking-a-connection).
    - **Custom expression** is the text in the next field.
- **Custom expression (such as {battery} or {myVar})**: any text with placeholders, such as `{myVariable}`.
- **Condition**: how to compare. The choices are listed after the fields.
- **Value**: what to compare with. For example, choose **Battery** and **is less than (number)**, and type `20` here. The condition is then met below 20 percent.

These are the conditions:

- **contains**: the value is somewhere in the text. Upper and lower case make no difference.
- **equals** and **does not equal**: both are the same, apart from spaces at the ends, or they are not. Upper and lower case matter.
- **starts with**: the text begins with the value. Upper and lower case make no difference.
- **matches regular expression**: the [regular expression](#regular-expressions) in the value fits somewhere in the text. It does not have to fit the whole text.
- **is greater than (number)**, **is less than (number)**, **is at least (number)** and **is at most (number)**: they compare the first number in the text, so 80% counts as 80. If there is no number, the condition is not met.
- **is empty** and **is not empty**: a text that has only spaces counts as empty.
- **is available** and **is not available**: only for the two kinds of connections.

##### Checking a connection

If you choose **Internet connection** or **Computer or website (type it in Value)** in **Check**, the only conditions are **is available** and **is not available**. Available means that a computer answers. It does not mean that a website or a service on it works.

- For the internet, there is nothing else to fill in. Keycubes connects to the public server 1.1.1.1 to find out.
- For a computer or a website, type its name or IP address in **Value**, such as `nas` or `example.com`. It is available if it answers a ping, or if it answers on the port for secure websites, even with a refusal.
- To check whether a certain service on it answers, add its port, as in `nas:8080`, or type a web address, such as `https://example.com`. With a web address too, only the connection is checked, and not whether the page exists.

Each check takes up to 5 seconds, and up to twice as long for a computer without a port that does not answer. If you stop the workflow, the check ends at once.

#### Repeat

Runs the actions inside it several times: a number of times, or once for each item of a list. An item can be anything, such as a line of a text, a name, a file or a value from a web service.

To add an action to repeat, select the **Repeat** in the tree of the manager and press **Add action...**. For an action after the last round, see [adding](#adding).

- **Mode**: **A number of times** or **For each item**.
- **Times**: how often. A whole number from 0 to 10,000, or a placeholder such as `{previous}`. The default is 3. With anything else, the action fails.
- **Items, one per line**: main field. The text whose lines are the items. A file or a folder is a line with its full path. If the text is a JSON object, its [entries](#entries-of-a-json-object) are the items.
- **Go through the files in folders**: an item that is a folder stands for the files in it. If this is not checked, the folder itself is the item.

Under **More options**:

- **Names (such as \*.jpg; \*.png, blank = all)**: which files of a folder to include. `*` stands for any text and `?` for one character. Separate several patterns with a semicolon. Upper and lower case make no difference.
- **Also in subfolders**: also includes the files in all folders below this one.
- **Order**: **By name**, **Newest first** or **Oldest first**, for the files of each folder. The order by name is the one of File Explorer, with `2` before `10`, and the files in a subfolder come after the ones beside it. The other two use the time of the last change.
- **Variable name**: the name of the item, if `item` does not suit you. See below.

Input: the previous result, if **Items, one per line** is blank.

The actions inside can use these placeholders:

| Placeholder | With the name `photo` | Value |
|---|---|---|
| `{item}` | `{photo}` | The current item. For a file or a folder, its full path without quotation marks |
| `{number}` | `{photoNumber}` | The number of this round, starting with 1 |
| `{count}` | `{photoCount}` | How many rounds there are |
| `{fileName}` | `{photoName}` | If the item is a full path: the name of the file or folder, with the extension |
| `{fileFolder}` | `{photoFolder}` | If the item is a full path: the folder it is in |
| `{fileExtension}` | `{photoExtension}` | If the item is a full path: the extension in small letters and without a period, such as pdf |
| `{entryName}` | `{photoEntryName}` | If the items are the entries of a JSON object: the name of the entry |

With **A number of times**, only `{number}` and `{count}` are set. To hear how this works, leave **Times** at 3, and add [Announce message](#announce-message) with the message `Round {number}` inside. You hear "Round 1", "Round 2" and "Round 3".

With **For each item** and the file `C:\Photos\cat.jpg`, `{fileName}` is cat.jpg, `{fileFolder}` is `C:\Photos`, and `{fileExtension}` is jpg.

What counts as an item:

- A text is never taken for a number of times. If the result before is `2026`, **For each item** makes one round.
- Blank lines are not items. If they should count, fill them first: use **Transform text** with **Find and replace (regular expression)**, find `(?m)^[^\S\n]*$`, and type a value such as `(blank)`.
- Without **Go through the files in folders**, nothing is looked up on the disk or in the network. A path is recognized by its form.
- With it, Keycubes checks for each full path, such as `C:\Photos`, whether it is a folder. For a path to another computer, such as `\\server\photos`, it contacts that computer. So check it only if the items are meant to be files and folders.
- With it too, everything that is not a file or a folder stays an item, also the path of something that does not exist. The patterns for names make no difference to it.
- Hidden and system files, links to folders, and subfolders that cannot be read are left out.
- Files that a browser is still downloading are left out too. These are the files that end with `.crdownload` or `.part`, and the empty file with the final name that some browsers create beside them. To get the files with one of these extensions, name it, as in `*.part`.

The list is made before the first round, so files that the repeated actions create are not included. If there are more than 10,000 items, the action fails before the first round. If there are none, nothing is repeated, and `{count}` is 0.

After the last round, the variables keep their values, so `{count}` still says how many rounds there were.

To skip the rest of a round, or to end the repetition early, use [Stop or go back](#stop-or-go-back).

A **Repeat** can be inside another one. If both have the same **Variable name**, the inner one has its own values, and those of the outer one come back when it has ended.

To use both items in the inner one, give one of the two another name. For example, if the outer one has the name `album`, `{album}` is its item, and `{item}` is the one of the inner one. Do not choose `file` or `entry`: they also give the names `{fileName}`, `{fileFolder}` and `{fileExtension}`, or `{entryName}`, which the other one can have.

##### Entries of a JSON object

An object is a group of values with names in [a JSON text](#values-inside-a-json-text). For example, this is what a service for prayer times can answer, with the output name `times`:

```json
{"today": {"Fajr": "05:35", "Asr": "15:26"}}
```

With `{times.today}` in **Items, one per line**, there are two rounds. In the first one, `{entryName}` is Fajr and `{item}` is 05:35. In the second one, they are Asr and 15:26. So you do not need to know which entries there are.

- This applies only if the whole text is one object. A text that begins with a brace but is not JSON is a list of lines as usual.
- In a list of objects, such as `{weather.days}`, each object is an item, also if there is only one. Use `{item.name}` for a value of it, or a **Repeat** inside with the items `{item}` to go through its entries.
- An object without entries has no items.
- An entry whose value is `null` or an empty text is an item too. `{item}` is empty then.
- A value that is a list has one line for each of its items, and one that is an object stays JSON.

#### Run another workflow

Runs another workflow as a step of this one.

- **Workflow**: the workflow to run. Required. It does not need to be enabled.

To choose a workflow each time, put this action into the choices of [Choose from a menu](#choose-from-a-menu).

These rules apply:

- Both workflows share their variables.
- The other workflow starts with the most recent result of this one. When it has ended, its own most recent result is available here.
- The input, the feedback and the failure workflow in the settings of the other workflow are not used.
- If the other workflow fails, this action fails. If you cancel a question in it, both workflows end.

#### Stop or go back

Ends the workflow, goes back to a menu, or leaves a repetition. The actions after it do not run.

- **What to do**:
    - **Stop the workflow** ends it as done. If this workflow was started by **Run another workflow**, only this one ends, and the workflow that started it goes on. In the block **Meanwhile** of [Do something meanwhile](#do-something-meanwhile), it also stops what **Do** is doing.
    - **Back to the previous menu** leaves the menu that this action is in, and shows the menu around it again.
    - **Show this menu again** shows the menu that this action is in once more.
    - **End this repetition** goes on after the **Repeat** or the **While condition, repeat** that this action is in.
    - **Go on with the next item** skips the rest of the round, and starts the next one.
- **Message (optional)**: what NVDA says before the workflow ends, for example why it cannot go on. Only for **Stop the workflow**.

You are only offered what is possible where the action is. It can be deeper inside, for example in an **If condition** in a repetition. If several menus or repetitions are around it, the nearest one counts. On the way there, everything in between ends too, such as a repetition in a choice from which you go back to the menu.

This is a menu with another one inside:

1. The first menu has the choices Volume and Close.
2. Volume holds a second menu, with the choices Louder, Softer and Back.
3. Louder and Softer change the volume and end with **Show this menu again**, so you can choose again at once.
4. Back holds only **Back to the previous menu**.
5. Close holds nothing, so the workflow goes on after the first menu.

Variables and the most recent result stay as they are. A menu that is shown again fills in the placeholders in its question and its choices again.

- Escape in a menu, and the command that stops all workflows, always end the whole workflow.
- A workflow that was started by **Run another workflow** cannot go back to a menu or a repetition of the one that started it. Let it end, and put **Stop or go back** after **Run another workflow**.
- If you move or copy the action to a place without such a menu or repetition, it keeps its setting, but fails when it runs.

#### Wait

Waits for a time, or until something happens, and then goes on with the next action.

- **Wait until**: what to wait for. **A time has passed** is chosen at first. The other choices are listed after the fields.
- **How long**: for a time. A number, or a placeholder such as `{minutes}`. The default is 5. The longest wait is 24 hours. With anything else, the action fails.
- **Unit**: **Milliseconds**, **Seconds** or **Minutes**. 1000 milliseconds are one second.
- **Text, or name of the app, control or program**: what to look for, such as `Inbox` for the title of a window, or `notepad` for an app.
- **File**: the file, for the two choices about files.
- **Longest wait (seconds)**: when to give up if it does not happen. The default is 30. With 0, it checks once.

Under **More options**:

- **If it does not happen**: **Fail**, or **Go on** with the output `no`.

Output: `yes` if it happened, or `no` if it did not and you have chosen **Go on**. A time gives no output, so the result from before stays the most recent one.

The command **Stop all running Keycubes workflows** ends the wait at once. To hear how much time is left, ask [what is running](#what-is-running).

These are the other choices for what to wait for:

- **The window title contains the text** and **The window title no longer contains the text**: the title of the window in front.
- **An app has the focus** and **An app no longer has the focus**: the name of the app, such as `notepad` or `notepad.exe`.
- **The text is on the screen** and **The text is no longer on the screen**: in the web page or document you are in, or else in the window in front. The whole text must be in one line or paragraph.
- **A control exists** and **A control no longer exists**: a control with this name, or a name that contains it, as in [Press a control by name](#press-a-control-by-name). It can be unavailable.
- **A file exists and is complete**: the file can be opened, its size does not change for a second, and no unfinished download with its name (`.crdownload`, `.part` or `.tmp`) is next to it.
- **A file no longer exists**: there is no such file.
- **A program has ended**: no program with this file name is running, such as `setup.exe`. This is also the case if it never started. To be sure that it has run, wait for **A program is running** first.
- **A program is running**: a program with this file name is running, also in the background.
- **The clipboard changes**: what is on the clipboard changes after this action has started, by you or by a program.

Upper and lower case make no difference. A page that is still loading, or a window that cannot be read, does not count as "no longer".

In a very large window, the wait can take up to 30 seconds longer, because a search that has begun is completed.

#### While condition, repeat

Runs the actions inside it again and again, as long as a condition is met. It checks the condition before each round. If it is not met the first time, the actions do not run at all. To add an action to it, select it in the tree of the manager and press **Add action...**.

The fields **Check**, **Custom expression (such as {battery} or {myVar})**, **Condition** and **Value** are the same as in [If condition](#if-condition). **Workflow input** and **Selected text** are not offered, because they do not change while the workflow runs. An input that you choose in **Input from** is read again before each check.

To wait for a connection, for example, check whether **Internet connection** **is not available**, and put [Wait](#wait) inside. The workflow goes on after the first check that finds a connection. This can take as long as the time you have set in **Wait**, and a few seconds for the check.

If the condition is still met after 10,000 rounds, the action fails. To leave the loop earlier, or to skip the rest of a round, use [Stop or go back](#stop-or-go-back). If you only wait for something, such as a window title, use [Wait](#wait).

### NVDA

#### NVDA setting

Gets the value of a setting of NVDA, or changes it.

- **Setting**: one of [the settings](#the-settings) that this section lists.
- **Do**:
    - **Get the value**: changes nothing.
    - **Set to**: changes the setting to **Value**.
    - **Toggle**: switches between `on` and `off`, or between `browse` and `focus`. A setting with more values switches between **Value** and the value it had before.
- **Value**: choose a value from the list, or type one. For a setting with many numbers, the list has every tenth, and you can type any other. Upper and lower case make no difference. Values such as `on` and `all` are always in English, whatever the language of NVDA. You can also type a placeholder such as `{previous}`.
- **Put it back when the workflow ends**: the setting is changed only while the workflow runs. See [temporary changes](#temporary-changes).
- **Announce the change**: NVDA says the changed value. Otherwise the action is silent.

Output: the value that the setting has after the action. You can use it in an [If condition](#if-condition). To keep the value from before a change, get it first, with another action of this kind and **Get the value**.

Without **Put it back when the workflow ends**, the change is the same as one you make yourself. NVDA saves it with the active configuration profile, except for the speech mode, the mode of a document and sleep mode, which NVDA never saves.

##### The settings

In the list, the name of a setting is followed by its category in NVDA's settings, as in "Rate (Speech)".

- Speech:
    - **Punctuation/symbol level**: `none`, `some`, `most` or `all`
    - **Rate** and **Pitch**: 0 to 100
    - **Volume**: 10 to 100
    - **Speech mode**: `talk`, `on-demand`, `beeps` or `off`
    - **Automatic language switching**: `on` or `off`
- Keyboard:
    - **Speak typed characters** and **Speak typed words**: `off`, `edit controls` or `always`
    - **Speak command keys**: `on` or `off`
- Mouse:
    - **Mouse tracking**: `on` or `off`
- Review Cursor:
    - **Follow system focus**, **Follow System Caret**, **Follow mouse cursor** and **Simple review mode**: `on` or `off`
- Object Presentation:
    - **Report tooltips**: `on` or `off`
    - **Progress bar output**: `off`, `speak`, `beep` or `both`
- Browse Mode:
    - **Browse mode or focus mode in the current document**: `browse` or `focus`
    - **Automatic focus mode for focus changes**: `on` or `off`
- Document Formatting:
    - **Spelling or grammar errors**: `off`, `speech`, `sound`, `speech and sound`, `braille`, `speech and braille`, `sound and braille` or `all`
    - **Line numbers**, **Tables**, **Headings** and **Links**: `on` or `off`
    - **Line indentation reporting**: `off`, `speech`, `tones` or `both`
- Without a category:
    - **Sleep mode in the current program**: `on` or `off`

After the volume, the list also has the other settings of the current synthesizer. Their names come from the synthesizer. Common ones are Voice, Variant, Rate boost and Inflection.

- Keycubes stores the name of a voice. If several voices have the same name, the list shows the id of each in parentheses. You can also type only the id.
- The action never chooses another voice by itself. If the synthesizer does not have the voice you chose, and you started the workflow yourself, you are [asked to choose another one](#when-something-is-missing), which is then saved in the action. Otherwise the action fails and says which synthesizer is active.
- In the editor, a setting that the current synthesizer does not have is marked with "(not available)". You can keep it, and the action works again with the synthesizer that has it.
- Settings that a synthesizer saves by itself, instead of in the configuration of NVDA, are not in the list.

##### Temporary changes

With **Put it back when the workflow ends**, the setting returns to its earlier value when the workflow is done, fails or is stopped, and when NVDA exits. A workflow that was started by **Run another workflow** ends with the workflow you started.

- NVDA does not save the changed value.
- A voice can bring its own rate, pitch or other settings with it. They return together with the voice.
- If you change the setting yourself while the workflow runs, your change stays. If you choose another voice, the settings it brings with it stay too.
- If NVDA switches to another configuration profile, the settings of that profile apply at once. This does not affect the speech mode, the mode of a document and sleep mode.
- If two workflows change the same setting, the latest change counts. The earlier value returns when both have ended.
- If you open NVDA's settings dialog while the workflow runs, leave it with Cancel. With OK, NVDA saves what the dialog shows, and that can be the values of the workflow. This also happens if you press OK after the workflow has ended.
- A temporary voice, rate, pitch or volume ends with the workflow, also if NVDA is still speaking. To keep it for a whole message, check **Wait until this is done** in [Announce message](#announce-message). To change only the rate or volume of one message, use the options of that action.

##### What to know about some settings

- Rate, pitch and volume belong to the current synthesizer. Some synthesizers round the number.
- Volume cannot be set below 10, so that you always hear NVDA. Other settings for the volume cannot go below 10 percent of their range either.
- A change of the voice can interrupt NVDA.
- While the speech mode is `off`, NVDA does not speak. So you do not hear messages and errors of the workflow either.
- In a program in sleep mode, the commands of Keycubes do not work. Press NVDA+Shift+S (laptop layout: NVDA+Shift+Z) to end sleep mode. NVDA then reads the focus again.
- Sleep mode cannot be turned on in NVDA itself or on the lock screen.

#### Run an NVDA command

Runs a command of NVDA or of another add-on. The command does not need a gesture, and the workflow does not change if you assign other gestures.

- **Command**: the chosen command. Required. You cannot type in this field. Press **Choose a command...** to choose one. If NVDA does not have the command at the moment, for example because it belongs to a program that is not running, you see its internal name.
- **Speech**: **NVDA speaks as usual** or **Silent**. Sounds are not affected.

Output: what NVDA says because of the command, one line per message, for example `caret moves review cursor off`. It is empty if NVDA says nothing within half a second. The text is in the language of NVDA.

Only what the command itself says is collected, not what follows later, such as reading a whole document. Messages of workflows are not part of it, and you hear them even with **Silent**.

The dialog **Choose an NVDA command** shows the commands by category, as in the Input Gestures dialog of NVDA. Type some words in **Search commands** and press Enter to go to the first match in the tree **Commands**. Press Enter again to choose it. Commands of a program, and those of browse mode, are listed only if you were in that program or in browse mode when you opened the manager.

The command runs as if you had pressed its gesture once. It fails in these cases:

- It is not available at that moment, for example a command of browse mode in focus mode.
- NVDA is in sleep mode in the program.
- Windows is locked.

Commands that need a real key press, such as those for a braille cell, are not listed. If a command only works with its key, or if you want to press its gesture twice, use [Press keys](#press-keys) and send them to NVDA.

To read or change a setting, use [NVDA setting](#nvda-setting). Its values do not depend on the language of NVDA.

#### Switch configuration profile

Activates a configuration profile of NVDA, or turns off the one that was activated by hand.

- **Profile name (blank = normal)**: the profile to activate by hand. Leave it empty to turn off the profile that was activated by hand.

NVDA says which profile is active. A profile that NVDA has activated by itself, such as the one for the current app, stays active when you turn off the other one. NVDA then says its name.

### System

#### Lock or sleep

Locks the computer or puts it to sleep.

- **Do**: **Lock the computer** or **Put the computer to sleep**.

While the computer sleeps, the workflow stands still. It goes on when the computer wakes up.

#### Manage window

Minimizes, maximizes, restores or closes the window in front.

- **Do**: **Minimize**, **Maximize**, **Restore** or **Close**.

It works on the window that is in front at that moment. If you close a window, its app may still ask whether to save.

#### Record audio

Records what you say with the microphone, for example to have an AI service write it down. There is no window, and the focus stays where it is.

To finish the recording, start the same workflow again, in any way: with its shortcut key, its gesture, the Keycubes menu or **Run now**. This does not run the workflow a second time. It goes on with the next action. A [global gesture](#global-gestures) is best for this, because NVDA says nothing when you press it. The microphone also records NVDA if it can hear your speakers.

To cancel the recording, press Escape, whatever app you are in. The recording is deleted, and the workflow ends without an error. You hear three falling tones, or "Recording cancelled". The app you are in does not get this key press. Before and after the recording, and together with other keys such as Control or Shift, Escape works as usual. If the Keycubes menu is open, Escape closes the menu, and the recording goes on.

- **Beep when the recording starts and ends**: one tone means that you can start to speak, and two tones that the recording is over.
- **Speak when the recording starts and ends**: NVDA says "Recording" and "Recording finished". Before the first recording after NVDA has started, it also says that Escape cancels.

Under **More options**:

- **Microphone (blank = the default one of Windows)**: the list has the microphones that are connected. You can also type a name, or a part of it.
- **Longest duration (seconds)**: when the recording ends by itself. You are warned 10 seconds before, unless the duration is shorter than 30 seconds. For other reminders, use [Do something meanwhile](#do-something-meanwhile). The default is 300, which is 5 minutes. The most is 340, which is 5 minutes and 40 seconds, because a longer recording is too large for **Ask AI**.

Output: the full path of the recording, a WAV file.

The microphone is only on between the two signals. If NVDA is still speaking, the recording waits up to 5 seconds, and then NVDA is silenced.

You always get a signal, so that no recording starts unnoticed:

- At least one of the two check boxes has to be checked.
- If only **Speak when the recording starts and ends** is checked, but you would not hear NVDA, the tones play too. This is the case when the speech mode is off, beeps or on-demand, or when the volume is below 10. The tones are never quieter than a volume of 20.
- If the sound of Windows is off or its volume is below 10 percent, or if nothing can be played, the recording does not start.
- The only exception is a braille display, which can show the signal instead. For that, NVDA's braille settings have to be as they are by default: messages are shown, and the braille mode is "follow cursors". The Braille Viewer does not count as a display.

The recording is deleted, and the workflow does not go on, if:

- You press Escape.
- You use the command **Stop all running Keycubes workflows**.
- The computer is locked, goes to sleep, or shows a [secure screen](#sign-in-and-secure-screens). The action fails then.
- NVDA exits or its add-ons are reloaded.

The action also fails if the recording is shorter than half a second or has no sound at all, if another recording is in progress, or if a trigger started the workflow. If the microphone is unplugged, the workflow goes on with what was recorded until then, and NVDA says so. Here too, half a second is the least.

The names of the microphones are those in the sound settings of Windows. If the one you have chosen is not connected, the recording does not start, and NVDA says which one it looked for. The name can differ on another computer, so leave the field blank in a workflow that you share or use on several computers. A wireless headset can need a second until it records.

If the name fits several microphones, the action uses the default one of Windows if it is one of them, or else the first. You can rename microphones in the sound settings of Windows.

The recording is in the same temporary folder as the pictures of [Get image](#get-image). Keycubes deletes this folder when NVDA exits or reloads its plugins, and keeps only the latest 10 recordings until then. To keep a recording, copy the file to another folder in the same workflow, with [File operation](#file-operation).

#### Show notification

Shows a Windows notification.

- **Message**: main field. The text.
- **Title**: "Keycubes" if it is blank.

Input: the previous result, if **Message** is blank.

Whether NVDA reads it depends on your NVDA and Windows settings.

#### Volume / media control

Changes the volume of the computer, or controls the music or video that is playing.

- **Do**: **Volume up**, **Volume down**, **Toggle mute**, **Play / pause**, **Next track**, **Previous track** or **Stop**.

It works like the media keys of a keyboard.

### Data

#### Calculate

Calculates with numbers and gives the result.

- **Expression, such as {count} * 2**: main field. A calculation such as `{previous} * 1.15`, or only a number. It can have up to 1500 characters.
- **Give the result**: how the result is written.
    - **As it is**: a result without an end has 15 digits in all, before and after the decimal point. So `100 / 3` gives 33.3333333333333.
    - **Rounded** uses the field **Decimals**. Zeros at the end are left out, so 2.50 becomes 2.5.
    - **With separators (such as 1,234,567)** puts a comma between thousands.
    - **Seconds in words (such as 2 hours, 5 minutes)** turns 7500 into "2 hours, 5 minutes". Decimals and a minus sign are dropped. The words are in the language of NVDA.
    - **Binary**, **Octal** and **Hexadecimal** write the number in this base. Decimals are dropped.
- **Decimals**: from 0 to 20. The default is 2. With 0, the result is a whole number.

Input: the previous result, if **Expression, such as {count} * 2** is blank.

Output: the result. To keep it under a name of your own, change **Output name (for later actions)** under **More options**.

Calculations can use numbers, parentheses and these signs:

- `+` and `-` add and subtract.
- `*` and `/` multiply and divide.
- `//`, two slashes, divides and rounds down to a whole number. So `7 // 2` gives 3, and `-7 // 2` gives -4.
- `%` gives the remainder of a division.
- `**`, two asterisks, raises to a power.

They can also use these functions. The values of a function are separated by commas.

- `round(7.256, 1)` rounds to one decimal place, and `round(7.256)` to a whole number.
- `min(5, 3)` and `max(5, 3)` give the smallest and the largest value. So `min(max({volume}, 0), 100)` keeps a number between 0 and 100.
- `abs(-5)` drops the minus sign.

Arabic digits, and commas between thousands, are understood. Only inside the parentheses of a function, type thousands without a comma, as in `max(1500, 2)`, because the comma separates the values there. If a placeholder inserts a value with such a comma, that works.

#### Clipboard

Copies a text or files, or gets what is on the clipboard.

- **Mode**:
    - **Get the content** makes the text on the clipboard the result of the action. If files were copied, the result is their full paths, one per line.
    - **Copy a text** puts a text on the clipboard.
    - **Add a text at the end** keeps the text that is on the clipboard, and puts yours after it on another line.
    - **Copy a file or picture** copies files the way File Explorer does. You can paste them into a folder or attach them to a message.
    - **Read clipboard aloud** speaks the text.
    - **Clear** removes everything from the clipboard.
- **Text, or paths of files**: main field. The text to copy or add, or the full path of the file to copy. For several files, write one path per line.

Input: the previous result, if **Text, or paths of files** is blank.

Output: only for **Get the content**.

If you copy a single picture, both the file and the picture itself are on the clipboard. You can paste the file into a folder, and the picture into a chat or a document. Pictures of the types WebP, HEIC, HEIF and AVIF, and those with more than 50 megapixels, are copied only as files.

If there is no text to copy or to add, or if one of the files does not exist, the action fails and the clipboard stays as it is. To empty the clipboard, choose **Clear**.

#### Create a random value or ID

Creates a random number, a password or an identifier.

- **Mode**:
    - **UUID** gives a long identifier that practically never occurs twice, for example for the name of a file.
    - **Random number** gives a whole number between **Minimum** and **Maximum**, both included.
    - **Random password** gives a password with the number of characters in **Length**.
    - **Random true/false** gives `true` or `false`.
    - **Current Unix timestamp** gives the number of seconds since 1 January 1970, 00:00 UTC.
- **Minimum** and **Maximum**: 1 and 100 by default.
- **Length**: 16 by default.

Output: the value.

#### CSV / table tool

Gets cells, rows or columns from a table in text form, such as a CSV file.

- **CSV / delimited text**: main field. The table.
- **Mode**: **Get cell (row, column)**, **Get a column**, **Get a row**, **To Markdown table** or **Row count**.
- **Row (0 = first)** and **Column (0 = first)**: counting starts at 0, not at 1. So the first row is 0, and the second one is 1.

Under **More options**:

- **Delimiter (blank = comma)**: one character. For a tab, type `\t`, which is a backslash and the letter t.

Input: the previous result, if **CSV / delimited text** is blank.

Output: the result. It is empty if the cell, row or column does not exist. Blank lines are not counted as rows.

For example, this table has a row with names and two rows with values:

```text
City,Country
Riyadh,Saudi Arabia
Cairo,Egypt
```

With **Get cell (row, column)**, row 1 and column 0 give Riyadh.

#### Date & time

Gives the date or the time, or says how long it is until a certain moment.

- **Mode**:
    - **Format current date/time** gives the date and time in the format you choose.
    - **Format a date/time before or after now** does the same for another moment. **Amount** and **Unit** say how far it is from now.
    - **Count the time until a date or time** gives the time from now as a number, in the chosen unit.
    - **Time until a date or time, in words** gives it as a text, such as "2 hours, 5 minutes".
- **Format (codes such as %Y-%m-%d %H:%M)**: how to write the date, with codes. The common ones are in the table after the fields.
- **Amount**: how far to shift. Use a negative number to go back.
- **Unit**: **Days**, **Hours**, **Minutes** or **Seconds**.
- **Date or time, such as 2026-12-31 or 17:30**: main field, for the two modes about the time that is left. A date, a date with a time such as 2026-12-31T18:00, or a time on the 24-hour clock. If you type only a time, the next one counts: at 6 in the evening, 17:30 is tomorrow. It can also be inside a text, as in "The bus leaves at 17:30".

Input: the previous result, if **Date or time, such as 2026-12-31 or 17:30** is blank.

Output: the text or the number.

- The number is whole, and what is left over is dropped: 90 minutes are 1 hour. For a moment in the past, it is negative.
- Days are calendar days, so tomorrow is always 1.
- In words, the time is rounded up to whole minutes, except in the last minute. A moment in the past gives "0 seconds".

A format is made of codes that begin with a percent sign. For example, `%H:%M` gives 18:30. Upper and lower case matter: `%M` with a capital letter stands for the minutes, and `%m` with a small one for the month.

These are common codes. Names of months and days, and AM or PM, are in the language of NVDA.

| Code | Meaning | Example |
|---|---|---|
| `%Y` | Year | 2026 |
| `%m` | Month as a number | 12 |
| `%B` | Name of the month | December |
| `%d` | Day of the month | 31 |
| `%A` | Name of the day | Thursday |
| `%H` | Hour on the 24-hour clock | 18 |
| `%I` | Hour on the 12-hour clock | 06 |
| `%M` | Minutes | 30 |
| `%S` | Seconds | 05 |
| `%p` | AM or PM | PM |

#### Encode, decode or hash

Converts a text into a form that programs use, or back, or gives its hash. A hash is a short code by which programs compare texts. Nobody can turn it back into the text.

- **Text**: main field. The text to convert.
- **Mode**: **Base64 encode**, **Base64 decode**, **Hex encode**, **Hex decode**, **URL-encode**, **URL-decode**, **MD5 hash**, **SHA-1 hash** or **SHA-256 hash**.

Input: the previous result, if **Text** is blank.

Output: the result. Use **URL-encode** before you put a text in a web address. Encoding does not protect a text, because everybody can decode it. Keep passwords and keys in [secrets](#secrets).

#### File operation

Reads, writes, copies, moves, compresses or deletes a file. **Write file** and **Delete file** do not ask first, and nothing brings back the old content or the deleted file.

- **Operation**:
    - **Read file** returns the text of a file of up to 50 megabytes.
    - **Write file** creates the file, or replaces everything in it without asking.
    - **Append to file** adds the text on a line of its own at the end. The file is created if needed.
    - **Copy to** makes a copy in another folder or with another name.
    - **Move to** puts the file in another folder, also on another drive. The original is deleted only when the copy is complete.
    - **Rename to** gives the file another name in the same folder.
    - **Compress** puts files and folders into a zip file.
    - **Extract** puts what is in a zip file into a new folder.
    - **Create folder** creates a folder, and the folders above it if they are missing. If it exists, nothing happens.
    - **Delete file** deletes the file without asking. It does not go to the Recycle Bin. If the file does not exist, nothing happens.
    - **File exists?** returns `true` if there is a file or a folder with this path. If not, the output is empty.
- **Path**: the full path of the file. Required. The folder of the file must exist.
    - For **Create folder**, it is the path of the new folder.
    - For **Compress**, it is the zip file to create, or an existing folder for it.
    - For **Extract**, it is the zip file.
- **Content**: main field, for writing, appending and compressing. The text, or the full paths of the files and folders to compress, one per line.
- **To (a folder, a full path, or the new name)**: where the result goes.
    - For **Copy to** and **Move to**, an existing folder, or the full path with the name that the file is to have.
    - For **Rename to**, only the name with its extension, such as `report.txt`.
    - For **Extract**, an existing folder. If the field is blank, the files go where the zip file is.
- **If the file exists already**: what happens if there is a file with that name. This is for **Copy to**, **Move to**, **Rename to**, **Compress** and **Extract**. **Write file** always replaces the content.
    - **Add a number to the name** keeps both files. The copied, moved or renamed one is called `report (2).txt`, for example.
    - **Replace the file** replaces the other file without asking. A read-only file is not replaced.
    - **Report an error** makes the action fail and changes nothing.

Input: the previous result, if **Content** is blank.

Output: it depends on the operation.

- **Read file** gives the text of the file.
- **File exists?** gives `true` or nothing.
- **Write file**, **Append to file** and **Delete file** give no output.
- All others give the full path of the result.

To compress the files you have selected, let the workflow [accept files and folders](#workflow-input), and leave **Content** blank. If **Path** is a folder, the zip file gets the name of the first file or folder. Links of the file system to other folders are left out. Shortcuts, which are files that end with `.lnk`, are included.

**Extract** creates a folder with the name of the zip file. If there is a folder with this name, your choice in **If the file exists already** counts:

- **Add a number to the name** gives the new folder a number.
- **Replace the file** puts the files into the existing folder. They replace only files with the same name.
- **Report an error** makes the action fail.

A zip file from someone else can be made to do harm. **Extract** refuses a zip file in these cases:

- A file in it would be saved outside the new folder.
- It has links, or names that Windows does not allow.
- Its files are far larger than the zip file.
- It has a password, or another compression than the usual one (Deflate).

Invisible direction marks in names are left out, because they can make a program look like a picture.

**Copy to**, **Move to** and **Rename to** work with one file, not with folders or names such as `*.txt`. For several files, use them in [Repeat](#repeat) with the path `{item}`.

If you stop the workflow while a file is being copied, moved to another drive, compressed or extracted, no incomplete file remains, and the original stays where it is. Everything that was done before stays done. For example, files that earlier rounds of a **Repeat** have moved are not moved back.

#### Get selected files

Gets the full paths of the files that are selected in File Explorer, on the desktop or in xplorer2. If nothing is selected, it gets the file that has the focus. It has no fields of its own.

Output: the paths, one per line. Folders are left out. The action fails if there is no file to get, or if the focus is in another program.

If the workflow should work on the files that are selected when you start it, you do not need this action. Let the workflow [accept files](#workflow-input) instead. This action reads the selection only when it runs, so the file manager must have the focus at that moment. To do something with each file, put [Repeat](#repeat) with the mode **For each item** after this action. To get one image file that has the focus, use [Get image](#get-image).

#### Set variable

Gives a value a name, so that later actions can use it. See [variables](#variables).

- **Variable name**: required.
- **Do**:
    - **Set to the value** stores the value and replaces an earlier one.
    - **Add a number** adds **Number to add** to the value, for example to count something. If there is no value yet, it starts at 0. If the value is not a number, the action fails and the value stays.
    - **Delete** removes the variable, also if it is remembered.
- **Value**: main field, for **Set to the value**. The text to store. If the field is blank and there is no result yet, the variable is empty.
- **Number to add**: for **Add a number**. The default is 1. A negative number is subtracted.
- **Remember it after the workflow ends**: keeps the value for the next time and for other workflows. See [remembered variables](#remembered-variables).

Input: the previous result, if **Value** is blank.

Output: the value, except for **Delete**.

### Web

All web actions have a limit on time and size. See [timeouts](#timeouts) and [limits](#limits). The address of a page, a file or a request starts with `http://` or `https://`, and has no line breaks in it.

#### Download file

Saves a file from the web on your computer.

- **URL**: main field. The web address of the file.
- **Save to path**: the full path of the file, and not only of a folder. Required. An existing file is replaced without asking, but only when the download is complete.

Under **More options**:

- **Timeout in seconds**: for the whole download. The default is 1800, which is 30 minutes.

Input: the previous result, if **URL** is blank.

Output: the path of the file.

To hear how far a long download is, use [Do something meanwhile](#do-something-meanwhile), or ask [what is running](#what-is-running). The percentage is only known if the server says how large the file is.

#### Get from web page

Loads a web page and gives its text, its title or the addresses in it.

- **URL**: main field. The address of the page.
- **Mode**: **Page title**, **Meta description**, **Link URLs**, **Image URLs** or **Plain text**. Addresses come one per line. Of the links, you get those that start with `http:`, `https:` or `mailto:`. The last one is for email addresses.

Under **More options**:

- **Timeout in seconds**: 30 by default.

Input: the previous result, if **URL** is blank.

Output: the part you chose.

The page is loaded without your browser. So you get what the website sends to somebody who is not signed in. This can also be an error or a page for signing in. Content that a page adds by script is missing. For the text of the page that is open in your browser, use [Get text from the screen](#get-text-from-the-screen).

#### URL tool

Gets a part of a web address, or changes its parameters.

- **URL**: main field. A web address.
- **Mode**: **Get query parameter**, **Set query parameter**, **Remove query parameter**, **Host** or **Path**.
- **Parameter name**: a name from the part of the address after the question mark.
- **Value (for set)**: its value.

Input: the previous result, if **URL** is blank.

Output: the part you asked for, or the changed address.

For example, in `https://example.com/search?city=Riyadh`, the host is `example.com` and the path is `/search`. The parameter `city` has the value Riyadh.

#### Web request

Sends a request to a web service, for example to get the weather. This action is for people who know the interface of the service, or have a ready command from its guide.

- **How**: **Fill in the fields** or **Paste a cURL command**. A cURL command is one text with everything that belongs to a request. Browsers and the guides of web services offer such commands for copying.
- **cURL command**: the command. The other fields for the request are then unavailable. You do not need cURL on your computer. See [supported cURL options](#supported-curl-options).
- **Method**: **GET**, **POST**, **PUT** or **DELETE**. The guide of the service says which one to use. Usually, **GET** only gets something, and the others change something.
- **URL**: required.
- **Body**: the data to send. It is not available for GET. A blank body stays blank.

Under **More options**:

- **Headers (one 'Name: value' per line)**: what the service has to know besides the body, such as your key. For example `Authorization: Bearer {secret:name}`.
- **Timeout in seconds**: 30 by default. The option `--max-time` in a cURL command takes priority.

Input: what you choose in **Input from**. It replaces the body. In a cURL command, it is only used if you write `{input}`.

Output: the answer of the server. The action fails if the server reports an error, and the message includes the reason that the server gives.

If you fill in the fields and the body is JSON, the matching Content-Type header is sent with it, unless you have given one yourself. In a cURL command, use `--json` or give the header yourself.

### Security

#### Secret

Saves, reads or deletes one of your [secrets](#secrets), such as a password.

- **Secret name (used as {secret:name})**: required. Type only the name, such as `weather-key`, without the braces and without `secret:`. Placeholders do not work here.
- **Mode**: **Save**, **Read** or **Delete**. **Read** hands the value on to later actions. NVDA does not speak it.
- **Value, kept in the workflow if you type it here**: main field, for **Save**. The value to store. It is safer to leave it blank and [ask for the value](#storing-a-secret-from-a-workflow).

Input: the previous result, if **Value, kept in the workflow if you type it here** is blank.

Output: only for **Read**. The action cannot change or delete a credential that you linked from another app.

### Run

#### Run a script

Runs a command, or code that you write in PowerShell or Python. Read the [rules for scripts](#rules-for-scripts-and-web-requests) before you use this action.

- **Language**:
    - **Command Prompt** runs one command, or [several lines as a batch file](#scripts-with-several-lines), without a window.
    - **PowerShell** runs a script in Windows PowerShell, without a window.
    - **Python** runs code inside NVDA, on a thread of its own. The version of Python and its modules are those that come with NVDA.
    - **Python as in NVDA's Python console** is for very short code that needs the objects of NVDA. NVDA cannot speak or react while this code runs, and you cannot stop it. It runs on the main thread of NVDA, with the variables of the console: `focus`, `nav`, `fg`, `review`, `mouse`, `api` and others. `focus` is the focused object, and `nav` is the navigator object.
- **Script**: required. Placeholders are filled in for Command Prompt and PowerShell, but not for Python, where braces belong to the language.
- **Wait until this is done**: for Command Prompt and PowerShell. If it is not checked, the workflow goes on at once, and the program gets no input and gives no output. Python code always runs to its end first.

Input: only what you choose in **Input from**, under **More options**. The script never uses a result by itself.

- Command Prompt and PowerShell get the input on their standard input. PowerShell has it in `$input`, line by line.
- Python has it in the variable `input`. It can also read `previous`, and read and change `variables`, a dictionary with the variables of the workflow.

Output: the text that the script prints. In Python, it is what you assign to `result`, or else what the code prints. The action fails if the script does, or if a command ends with an exit code other than 0.

The tree of the manager shows the first line of the script. If the script starts with a comment, the tree shows the comment instead, as in "Python, comment: Count the words". So you can say there what the script does. A comment starts with `#` in PowerShell and Python, and with `REM` or `::` in Command Prompt.

## Rules for scripts and web requests

### Why a script refuses inserted text

If a placeholder inserts a value with certain characters in a script, **Run a script** fails. This protects your computer. Suppose you insert the selected text in a command, and the text comes from a web page. The page could contain characters that start another command, and your computer would run it.

The rules apply to the languages **Command Prompt** and **PowerShell**, and only to values that placeholders insert. What you type in the script yourself is never restricted.

If a text can contain anything, do not insert it at all. Send it through **Input from**, where no character is dangerous. The steps are at the end of this section.

These characters are refused in inserted values:

- In both languages: line breaks, the ampersand (`&`), the vertical bar (`|`), the less-than sign (`<`), the greater-than sign (`>`), and double quotation marks (`"`).
- In both languages also: all other control characters, but not the tab. Also refused are a few rare characters that some programs read as a quotation mark or a backslash, such as the full-width quotation mark (`＂`).
- In Command Prompt also: the caret (`^`), the percent sign (`%`) and the exclamation mark (`!`). Parentheses are refused only if the command itself uses them to group commands, and the value is not inside quotation marks.
- In PowerShell also: single quotation marks (`'`) and typographic quotation marks, the grave accent (`` ` ``), the dollar sign (`$`), the semicolon (`;`), parentheses, braces, the at sign (`@`) and the number sign (`#`).

Outside quotation marks, a value could also be taken for something else than a text. So put quotation marks around a placeholder: write `type "{file}"` instead of `type {file}`. Without them, these values are refused:

- In PowerShell: everything but numbers. In `$name = {input}`, a word such as `hostname` would run the program with this name.
- In Command Prompt: values with a space, a tab, a comma, a semicolon, an equals sign, an asterisk, a question mark or a slash, and values that begin with a minus sign, a single quotation mark or a grave accent, except numbers.
- In Command Prompt also: any value in the place of a command: at the start of a line, after an ampersand or a vertical bar, or after `call`, `do`, `else` or the condition of `if`. It would run as a command. The same applies inside a command that `for /f` runs.
- In Command Prompt also, if the command has a pipe (`|`): any value right after `^&`, `^|`, `^<` or `^>`, even between quotation marks. Command Prompt reads each side of a pipe twice, the second time without the caret. Put the whole text in quotation marks: write `echo "Tom & {name}" | findstr Tom` instead of `echo Tom ^& {name} | findstr Tom`.

In PowerShell, a value is also refused if it would become a part of the name of the variable before it, even between quotation marks. This is the case in `"$price{input}"`. Write `"$($price){input}"` instead. Numbers are not refused.

To send a text through **Input from** instead, do this. The script then receives it on its standard input.

1. Take the placeholder out of the script.
2. Check **More options**.
3. Set **Input from** to the place where the text is, such as **Clipboard**, **Previous result** or a variable.
4. Let the script read its input. In PowerShell, it is in `$input`. Many command line programs read it by themselves.

For example, this PowerShell script counts the words of its input:

    ($input | Measure-Object -Word).Words

This one gives the size of a file whose path comes as input, whatever characters the path contains:

    $path = $input | Select-Object -First 1
    (Get-Item -LiteralPath $path).Length

The same rule applies to [secrets](#secrets). If a password contains such characters, read it with **Secret** and the mode **Read**, and pass it on through **Input from**.

### Scripts with several lines

If a script for Command Prompt has several lines, type two percent signs before the variable of a `for` command. If it has only one line, type one percent sign. The reason is that several lines run as a batch file, and one line runs as if you had typed it at the command prompt.

This example counts the text files in a folder:

    set count=0
    for %%f in ("C:\Notes\*.txt") do set /a count+=1 >nul
    echo %count%

You do not need `@echo off`. Keycubes takes care of it.

Scripts run in a folder that you cannot rely on, so use full paths.

### Regular expressions

A regular expression is a pattern for the texts that you want to find. For example, `\d+` finds one or more digits in a row. **Transform text** and the condition **matches regular expression** use the syntax of Python.

An expression is refused if the search in this text could take longer than about a quarter of a second, because NVDA cannot respond while Python searches. Few expressions and texts are affected, for example `\s+$` with thousands of spaces in a row, or `(\w+\s?)*!` with a long word.

If an expression is refused, there are two ways:

- Use a shorter text.
- Say more exactly what may be repeated. For example, write `[^,]*,` instead of `.*?,`. In some expressions, an extra plus sign helps, as in `(\w++\s?)*`. It keeps Python from trying other ways to divide the text.

### Timeouts

The actions in this table have a time limit. If the time is up, they fail. There is one exception for scripts, which comes after the table. Python scripts and dialogs have no time limit.

| Action | Default time | Where to change it |
|---|---|---|
| Run a script with Command Prompt or PowerShell | 60 seconds | Timeout (ms, blank = default) |
| Ask AI | 120 seconds | Timeout in seconds |
| Download file | 1800 seconds (30 minutes) | Timeout in seconds |
| Web request, Get from web page | 30 seconds | Timeout in seconds |

All of these fields are under **More options**. The one for scripts is in milliseconds, so 60000 are 60 seconds.

- When a script reaches its timeout, it is ended together with everything it started.
- This is the exception: if you did not set a timeout and one of the programs shows a window, the action does not fail. All programs that the script started are left running, and the workflow goes on with the output so far.
- A timeout that you set yourself always ends the programs, also those with a window.
- To start a program that runs for a long time, uncheck **Wait until this is done**, or use **Open**.
- A download also fails if no data arrives for 60 seconds.

### Supported cURL options

A cURL command in **Web request** can be in the notation of the bash shell or of the Windows command prompt. Your browser offers one or both of them. Placeholders work in the command. If the field contains nothing but one placeholder, such as `{clipboard}`, its text is taken as the command.

These options are supported. Upper and lower case matter: `-f` and `-F` are two different options.

- `-X`, `--request`: the method
- `-H`, `--header`: a header
- `-d`, `--data`, `--data-ascii`, `--data-raw`, `--data-binary`: the data to send
- `--data-urlencode`: data that is encoded first
- `--json`: JSON data, with the matching headers
- `-F`, `--form`, `--form-string`: a form field
- `-u`, `--user`: user name and password
- `-b`, `--cookie`: cookies as text
- `-A`, `--user-agent`: the name of the browser
- `-e`, `--referer`: the referring page
- `-G`, `--get`: sends the data as part of the address
- `-I`, `--head`: asks for the headers only
- `-m`, `--max-time`: the timeout in seconds
- `--url`: the address

These options are accepted, but change nothing here:

- For redirects, which are always followed: `-L`, `--location`
- For compressed answers: `--compressed`
- For what cURL shows: `-s`, `--silent`, `-S`, `--show-error`, `-v`, `--verbose`, `-#`, `--progress-bar`, `--no-progress-meter`
- For errors of the server, with which the action always fails: `-f`, `--fail`
- For the connection and the address: `-N`, `--no-buffer`, `-g`, `--globoff`, `--http1.1`, `--http2`

Every other option is an error that names the option. In particular:

- `-k` or `--insecure` is refused, because it turns off the check that you are talking to the right server.
- `-o` with a small letter and `-O` with a capital letter are refused. Use the output of the action, or **Download file**.
- Options that read a file, such as `-d @file`, are refused.
- The command can contain only one address.

### Redirects

A server can send a request on to another server. Your passwords, your keys, other special headers and the body are then not sent along. A server with the same name but another port counts as another one. If only `http` becomes `https`, it counts as the same.

## Examples

These steps are the same for every example:

1. Add a workflow, and check **Enable workflow** in its settings. Give it a shortcut key or a global gesture.
2. Add the actions that the example lists.
3. Press **OK** in the manager. Before that, nothing is saved.
4. Go to the app in which the workflow is to work, and start it there. Do not use **Run now** for this, because the manager is then the window in front.

If you have not changed the feedback of the workflow, NVDA says "Running" and the name when it starts, and the name and "done" when it has ended.

### Copy a picture of the window to paste it into a chat

1. Add **Get image** and set **From** to **Window**. Its result is the path of the picture.
2. Add **Clipboard** with the mode **Copy a file or picture**. Leave **Text, or paths of files** blank, so that the action uses the path from the step before.
3. Add **Play a sound** with the sound **Done**, so that you know when the picture is ready.

Go to the window and run the workflow. When you hear the sound, go to the chat and press Control+V. In a folder, the same keys paste the picture as a file. Paste it before NVDA restarts, because the pictures that **Get image** takes are deleted then.

### Describe the picture you are on and ask more

This needs a [service](#services).

1. Add **Get image** with **From** set to **Current item**.
2. Add **Ask AI**. Type this **Question**: `Describe this image for a blind person. Start with what matters most, and quote any text in it.`
3. In the same action, type `{previous}` in **Attachments: pictures, WAV or MP3 (one file per line)**.
4. Set **When the answer arrives** to **Show it and let me ask more**.

Move to an image and run the workflow. NVDA reads the description when it arrives. Then you can ask, for example, "What is the person on the left holding?". To describe a copied image or the focused file, change **From** in the first action.

### Translate the selected text

This needs a [service](#services).

1. Open the workflow with Right Arrow and press Enter on its first item, the input. Set **Start with** to **Selection, or clipboard** and check **Do not run if it is empty**.
2. Add **Ask AI**. Leave the question blank, so that the service gets the text with which the workflow starts. Check **More options** and type this in **Instructions for the AI**: `Translate the text to Arabic. Reply with the translation only.`
3. Add **Announce message**. Leave the message blank. Check **More options** and type `ar` in **Language (such as ar, blank = current)**.

Select a text and run the workflow. NVDA speaks the translation when it arrives. If nothing is selected, the text on the clipboard is sent to the service and translated.

### Read a web page and ask about it

This needs a [service](#services).

1. Add **Get from web page** and type the address in **URL**. Set **Mode** to **Plain text**.
2. Add **Ask AI**. Leave the question blank, so that the action works on the text of the page.
3. Set **When the answer arrives** to **Show the text first, then let me ask**.

Run the workflow and read the page. When something is unclear, go to **Your next question** and ask. The text of the page is only sent to the service with your first question.

### Ask about a recording

This needs a [service](#services) that accepts recordings, such as Google Gemini.

1. Open the workflow with Right Arrow and press Enter on its first item, the input. Set **Start with** to **Selection, or clipboard**, uncheck **Accept text** and check **Accept files**. Type `wav, mp3` in **Allowed extensions (such as pdf, jpg, blank = all files)**, and check **Do not run if it is empty**.
2. Add **Ask AI**. Type this **Question**: `Summarize this recording. List what was agreed, and who does what.`
3. In the same action, type `{shortcutInput}` in **Attachments: pictures, WAV or MP3 (one file per line)**.
4. Set **When the answer arrives** to **Show it and let me ask more**, and **Then continue with** to **The whole conversation**.
5. Add **Clipboard** with the mode **Copy a text**. Leave **Text, or paths of files** blank.

Select a WAV or MP3 file in File Explorer and run the workflow. When you close the window, the whole conversation is on the clipboard.

### Press Next in a form with several pages

1. Add **Press a control by name**. Type `Next` in **Name of the control**, set **Type** to **Button**, and leave **Then** at **Press it**.

Go to the form in your browser and run the workflow. If the button has another name there, type that one. If the action does not find the button, it keeps looking for up to 5 seconds, for example because the page is still loading. You can change that time under **More options**.

### Read the current line with all symbols

1. Add **NVDA setting**. Set **Setting** to **Punctuation/symbol level (Speech)**, **Do** to **Set to** and **Value** to `all`, and check **Put it back when the workflow ends**.
2. Add **Get text from the screen** with **From** set to **Current line**.
3. Add **Announce message** and leave the message blank.

Go to a line with symbols that you do not usually hear, such as parentheses, and run the workflow. NVDA reads the line with every symbol. After that, your own symbol level applies again.

### Read the clipboard with another voice

1. Add **NVDA setting**. Set **Setting** to **Voice (Speech)** and **Do** to **Set to**, choose the voice in **Value**, and check **Put it back when the workflow ends**.
2. Add **Announce message** with the message `{clipboard}`, and check **Wait until this is done**.

NVDA reads the text with the chosen voice. When it has finished, or when you silence it, your own voice returns, with its rate and pitch.

### Move the selected files to a folder

1. Open the workflow with Right Arrow and press Enter on its first item, the input. Set **Start with** to **Selection**, uncheck **Accept text**, and check **Accept files** and **Do not run if it is empty**.
2. Add **Repeat**. Set **Mode** to **For each item**, and leave **Items, one per line** blank.
3. You are on the **Repeat** in the tree. Press **Add action...** there, so that the action goes inside it, and choose **File operation**. Set **Operation** to **Move to**, **Path** to `{item}`, and **To (a folder, a full path, or the new name)** to the folder.
4. Press Left Arrow in the tree until you hear the name of the workflow. Then add **Announce message** with the message `{count} files moved`.

This workflow really moves your files. So try it first with a few files that do not matter. Select them in File Explorer and run the workflow. If a name is taken in the folder, a number is added to it.

You hear the message only if all files were moved. If one of them cannot be moved, NVDA says the error, and the workflow ends. The files before it are in the folder already.

### Read one value from a web service

This example asks the free service Open-Meteo where Mecca is. The service needs no key.

1. Add **Web request**. Type this address in **URL**: `https://geocoding-api.open-meteo.com/v1/search?name=Makkah&count=1&language=en`. Check **More options** and type `answer` in **Output name (for later actions)**.
2. Add **Announce message** with the message `The latitude is {answer.results.0.latitude}`.

You hear something like "The latitude is 21.42664". The part after `answer` is the path to the value in the answer of the service: in `results`, the first entry, which has the number 0, and in it `latitude`. See [values inside a JSON text](#values-inside-a-json-text).

To find out what the answer of another service looks like, add two actions after **Web request**: **Transform text** with the operation **Format JSON for reading**, and **Show text in a window**. Then run the workflow once.

### Sort files by type

This workflow really moves files. So try it first with a folder that you have made for this, with a few files that do not matter.

1. Add **Repeat**. Set **Mode** to **For each item**, type the path of a folder in **Items, one per line**, and check **Go through the files in folders**.
2. Select the **Repeat** in the tree and add **File operation** to it. Set **Operation** to **Create folder** and **Path** to `{fileFolder}\{fileExtension}`.
3. Select the **Repeat** again and add another **File operation**. Set **Operation** to **Move to**, **Path** to `{item}`, and **To (a folder, a full path, or the new name)** to `{fileFolder}\{fileExtension}`.

The PDF files are then in the subfolder pdf, and so on. A file without an extension stays where it is.

To use folders such as Documents instead, change the workflow like this:

1. Select the **Repeat** and add **Transform text**. Move it to the top of the **Repeat** with Control+Up Arrow. Type `{fileExtension}` in **Text**, and set **Operation** to [Replace using a list](#replacing-using-a-list).
2. In **List (one entry per line, such as: pdf, docx = Documents)**, type a line for each folder, as below. Type `{fileFolder}` in **If nothing in it is in the list (blank = keep the text)**. All other files then stay where they are.
3. Check **More options** and type `folder` in **Output name (for later actions)**.
4. In both **File operation** actions, type `{folder}` instead of `{fileFolder}\{fileExtension}`.

```text
pdf, docx = {fileFolder}\Documents
jpg, png = {fileFolder}\Images
```

The [starter workflow](#starter-workflows) Sort Downloads is made in this way.

### Do something only when you are online

1. Add **If condition**. Set **Check** to **Internet connection**. **Condition** then says **is available**.
2. Open the **If condition** with Right Arrow, select the block **Then**, and add the actions that need the internet.
3. Select the block **Else** and add **Announce message** with a text such as "You are offline".

If there is no connection, you hear the message after a few seconds, and the actions in **Then** do not run.

### Be reminded on workdays

1. In the settings of the workflow, set **Run automatically** to **At a time of day**, the time to `15:00`, and the days to your workdays, such as `Mon-Fri`.
2. Add **Show text in a window** with the text "Time for a break".

NVDA has to be running at that time. The window then takes the focus, whatever you are doing, and stays open until you close it with Escape.

## NVDA commands

You can assign a key, a braille display button or a touch gesture to these commands. Open the NVDA menu, go to Preferences, choose Input Gestures, and find the category **Keycubes**.

| Command | Default gesture |
|---|---|
| **Open the Keycubes menu** | NVDA+Shift+K |
| **Open the Keycubes manager** | None |
| **Show the Keycubes run history** | None |
| **Report the running Keycubes workflows. If pressed twice, opens them in a window** | None |
| **Stop all running Keycubes workflows** | None |

## Keyboard reference

The keys for the Keycubes menu are in [the chapter about it](#the-keycubes-menu), and those for a conversation with an AI model are in [asking more](#asking-more).

### Keys in the manager

| Key | Function |
|---|---|
| Enter in the tree | Edit the selected item |
| Enter or Down Arrow in Filter workflows | Go to the first match in the tree |
| Escape in Filter workflows | Clear the filter |
| Control+Up Arrow, Control+Down Arrow | Move the selected item up or down |
| Applications key, Shift+F10 | Open the context menu, for example for **Add after this...** |
| F1 | Open this guide in your browser |
| Alt+I | Read about the selected item |
| Escape | Close the manager |

### Keys in other windows

| Key | Function |
|---|---|
| Enter in Search actions or Search commands | Go to the best match |
| Enter in the tree of actions | On an action, go on to the fields. On a group, open it |
| F1 in the dialog of a category, a workflow, its input or an action | Read about it |
| Enter in the tree of NVDA commands | On a command, choose it. On a group, open it |
| Enter in the list of secrets | Replace the value |
| Delete in the list of secrets | Remove the secret |
| Enter in the list of services | Edit the service |
| Delete in the list of services | Remove the service |
| Escape in a document or the run history | Close it |
| Escape in any app, while Keycubes records | Cancel the recording |

## Limits

- An answer from the web, including a page or an AI service: 10 megabytes.
- A question to an AI service with its attachments: 15 megabytes. This is about 11 megabytes of files, because files become a third larger when they are sent.
- An image file for **Ask AI**: 100 megabytes, or 10 megabytes for WebP, HEIC, HEIF and AVIF. A larger image of another type than these four is made smaller before it is sent.
- **Record audio**: 340 seconds.
- **Change image**: 100 files, each up to 100 megabytes and 100 million pixels. A JPEG photo can have 250 million.
- A download: 4096 megabytes, which are 4 gigabytes.
- A file read with **File operation**, and a sound file for **Play a sound**: 50 megabytes.
- **Compress** and **Extract**: 10,000 files with 4096 megabytes together.
- The output of a script: 50 megabytes. A program that writes more is stopped.
- The value of a secret: 2560 bytes.
- The description of a workflow: 2000 characters.
- **Wait**: 24 hours.
- **Repeat** and **While condition, repeat**: 10,000 rounds. A menu can be shown again as often. **Repeat** takes at most 5 minutes to find the files in folders.
- **Get selected files** and the input of a workflow: 30 seconds for the file manager to answer.
- **Get text from the screen**: 2 minutes for a document, and 30 seconds for all text in the window.
- Blocks and workflows inside each other: 25 levels, counted together. If there are more, the action fails.
- The run history: 200 runs.

## Where your data is stored

Your workflows are in the configuration folder of NVDA, in these files:

- `keycubes.json`: categories, workflows, actions and services. A service is stored with the name of its key, but not with the key.
- `keycubesState.json`: remembered variables.
- `keycubesSecretLinks.json`: the names of credentials you linked from other apps, but not their values.

They are plain text files. [Backing up](#backing-up-or-moving-to-another-computer) says how to open the folder. All configuration profiles use the same files. A portable copy of NVDA has its own files.

The values of your secrets are in Windows Credential Manager, where their names start with `Keycubes/`.

Two kinds of files are in the temporary folder of your Windows account. Other ordinary users of the computer cannot read them there. Administrators can, and so can every program that runs in your account.

- Pictures that **Get image** and **Change image** make, recordings of **Record audio**, and copied pictures that a workflow starts with, are in a folder whose name starts with `keycubes-files-`. It is deleted when NVDA exits. If NVDA crashes, it is deleted at the next start.
- A script for Command Prompt with several lines is in a folder whose name starts with `keycubes-cmd-` while it runs.

A file that a workflow downloads, writes, copies, compresses or extracts is in its destination folder from the start, but has a name such as `.keycubes-0a1b2c3d4e5f.tmp` until it is complete.

If NVDA ends before that, Keycubes deletes the incomplete file at the next start. If the drive is not connected then, Keycubes tries again at later starts, for up to 30 days. It finds the file by a note in the folder whose name starts with `keycubes-files-`.

If one of the three files is damaged, Keycubes keeps a copy of it in the same folder, with "corrupt" and the date in its name. Only what was in this file is empty then, and the other files are not affected.

- If it is the file with your workflows, NVDA tells you when it starts.
- If it is the one with the remembered variables, NVDA tells you when a workflow first needs one.
- If it is the one with the links, the linked secrets are missing in the [Secrets window](#the-secrets-window).

If the file with your workflows comes from a later version of Keycubes, a copy with "schema" and the date in its name is made in the same folder before the file is changed. As long as that is not possible, your workflows run, but changes cannot be saved.

### Backing up or moving to another computer

To back up your workflows and remembered variables, copy their files. NVDA can keep running.

1. Open the configuration folder of NVDA. For an installed copy, press Windows+R, type `%APPDATA%\nvda` and press Enter. For a portable copy, it is the folder `userConfig` inside the folder of NVDA.
2. Copy `keycubes.json` and `keycubesState.json` to a safe place. For a backup on the same computer, also copy `keycubesSecretLinks.json`.

To restore them, or to use them on another computer:

1. Install Keycubes, if it is not installed there.
2. Close the Keycubes manager.
3. Copy the files to the configuration folder of NVDA, and replace the files that are there. If you may still need those, copy them to another place before.
4. Restart NVDA at once. Press NVDA+Q, choose "Restart", and press Enter. Until NVDA restarts, Keycubes uses the old workflows, and if it saves something, it overwrites the files that you copied.

The values of secrets are not in these files. On another computer, add or link them again in the [Secrets window](#the-secrets-window), with the same names. The keys of your services are among them.

### Removing everything

Removing the add-on does not delete your workflows, remembered variables and secrets. To remove everything:

1. Delete your secrets in the [Secrets window](#the-secrets-window).
2. Remove the add-on in the Add-on Store, and restart NVDA.
3. Open the [configuration folder of NVDA](#backing-up-or-moving-to-another-computer), and delete `keycubes.json`, `keycubesState.json` and `keycubesSecretLinks.json`. Also delete the files whose names begin with one of these names, such as copies of damaged files. Leave everything else in the folder.

## Security and privacy

What a workflow can do, and what to look at before you run one, is in [before you trust a workflow](#before-you-trust-a-workflow).

- Keycubes collects no data about how you use it, and never contacts its developer.
- The actions that you run connect to the internet. Usually, they only contact the addresses that you give them. These connections are less obvious:
    - The condition **Internet connection** connects to the public server 1.1.1.1.
    - Some of the [starter workflows](#what-to-know-about-them) use the services Open-Meteo, AlAdhan and DuckDuckGo.
    - A server can send a request on [to another address](#redirects).
    - Windows can download a certificate that it needs to check a server.
- Without an action, Keycubes only contacts your AI service. It asks for the list of models when you go to a field for the model, in an action or in the **Services** window. The button **Test** in that window sends one short question.
- **Ask AI** sends your question and your files to the service you chose. See [costs and privacy](#costs-and-privacy).
- Error messages are spoken and written to the NVDA log. If a server or a command repeats your passwords, keys or input in its message, Keycubes removes those that it knows. It cannot recognize every private text. So look through a log before you share it.

### Sign-in and secure screens

Keycubes does not run on the Windows sign-in screen or on secure screens, such as the ones that ask for administrator rights. There is no Keycubes menu there, and no workflow starts.

NVDA has a button for using your settings on these screens. It is in the General settings, and its name is "Use currently saved settings during sign-in and on secure screens (requires administrator privileges)".

Before you press it, you should know what it does. It copies the files of your NVDA configuration folder to a folder of the system, also those with your workflows, remembered variables and links. The copy can usually be read by everyone who uses the computer. Keycubes cannot prevent this.

This is another reason to keep keys in secrets. The values of secrets are not copied.

## Troubleshooting

### The Keycubes menu does not open

- If NVDA says that you have no workflows yet, or none for this app, see [a workflow is not in the Keycubes menu](#a-workflow-is-not-in-the-keycubes-menu).
- Look in the [Input Gestures dialog](#nvda-commands) of NVDA whether **Open the Keycubes menu** still has the gesture NVDA+Shift+K. You can assign another one there.
- In a program in sleep mode, the commands of Keycubes do not work.
- Look among the installed add-ons in the Add-on Store whether Keycubes is enabled.

### A workflow is not in the Keycubes menu

- Check that **Enable workflow** is checked.
- If its category is limited to certain apps, you must be in one of them.
- Check that you closed the manager with **OK**.

### A shortcut key does nothing

- The workflow must be enabled, and its category must apply to the app you are in.
- A letter with Shift and a letter without Shift are different shortcut keys. Check which of them you have set.
- Press F1 in the Keycubes menu to hear which keys are available.

### A global gesture does nothing

- The workflow must be enabled.
- Another program may use the same combination. To find out, set another one for a moment.
- In a program in sleep mode, gestures of workflows do not work.

### NVDA says that nothing suitable is selected or copied

**Do not run if it is empty** is checked for the [input](#workflow-input) of the workflow, but there was nothing that the workflow accepts. The message says what it needs.

- Some apps do not tell NVDA what is selected. Set **Start with** to **Selection, or clipboard** once. From then on, copy the text in such an app, and then run the workflow.
- Files and folders can only be selected in File Explorer, on the desktop and in xplorer2. In other file managers, copy them first.
- Check that the extension of the file is one of the allowed ones.

### An action says that a field is blank

The main field is blank, and there is no previous result: no earlier action has given one, and the workflow has no input. Type something in the field, or put an action that gives a result somewhere before this one. If the workflow should work on the selected text or files, choose **Selection** as its [input](#workflow-input).

### A script refuses a value

The value has a character with a special meaning in the script, or there are no quotation marks around the placeholder. Send the value through **Input from** instead of inserting it. You find the steps in [why a script refuses inserted text](#why-a-script-refuses-inserted-text).

### A control was not found

- Type only the name of the control, or a part of it. Leave out what NVDA says after it, such as "button".
- The workflow must be started in the window with the control. With **Run now**, the action searches the manager.
- If the control appears later, set a longer time in **Wait up to (seconds)**, under **More options**.
- If the control is a heading or a list item, choose that in **Type**.

### An AI action fails

NVDA says what is wrong, for example that the service did not accept the key, does not know the model, or that you have reached a limit of the service. Open **More...**, **Services...**, edit the service and press **Test**. If there is no service yet, [set one up](#setting-up-a-service).

### A recording fails or is silent

- If NVDA says that the microphone could not be used, or that there is no sound, open the Settings of Windows. Go to Privacy & security, then Microphone, and check that desktop apps can use the microphone.
- Check that the microphone is not muted, and that it is the default one in the sound settings of Windows. If you have chosen another one under **More options** of **Record audio**, check that it is connected.
- An automatic trigger cannot start a recording. Start the workflow yourself.

### A web request fails

Listen to the message, or read it in the run history. It usually contains the reason that the server gave.

- 401 or 403 usually means that the key is wrong or not allowed to do this.
- 404 means that the server has nothing at this address. Check the address. The page or file can also have been removed.
- 429 usually means that you have sent too many requests. Some services also use it if your credit is used up.
- If there is no secret with the name you used, add it with **More...**, **Secrets...**.

### An automatic workflow did not run

- It must be enabled. Imported workflows with a trigger arrive disabled.
- Look in the run history to see whether it ran and failed.
- **On NVDA startup** only counts when NVDA itself starts. If you reload the add-ons, such workflows do not run.
- **At a time of day** is skipped if NVDA was not running, or if the computer woke up more than 10 minutes late.

### The workflow does not stop

Use the command **Stop all running Keycubes workflows**, or open **More...**, **Running workflows...** in the manager. If neither helps, restart NVDA. Programs that a workflow started may keep running.

Code with the language **Python as in NVDA's Python console** cannot be stopped, and NVDA does not respond while it runs. If this takes too long, press Control+Alt+N. This key combination starts an installed NVDA from the desktop. If an NVDA that does not respond is still running, it is closed first.

### Your workflows cannot be read

If NVDA says that Keycubes cannot read your workflows at the moment, another program may have the file open, such as a backup or synchronization program. Keycubes tries again every few seconds and tells you when the workflows are available again.

If NVDA says that the file is damaged, a copy of it is in the NVDA configuration folder. [Restore a backup](#backing-up-or-moving-to-another-computer), or import a file that you exported earlier.

### An action is unavailable

Other add-ons can provide actions for Keycubes. If such an add-on is removed or disabled, its actions fail until it returns. You lose nothing: your settings in these actions are kept, and so are the actions inside them. If such an action has several blocks, the tree shows their internal names meanwhile.

## Contact

Keycubes is made by Abdulaziz Alshmasi.

To report a problem or suggest an idea, [open a form on GitHub](https://github.com/a2hsh/keycubes/issues/new/choose). For a problem, write down what you did, what you expected and what NVDA said. To report a security problem, choose the private form there.

Everyone can read what you write in the other forms. The NVDA log helps with many problems, but it can contain what NVDA has read to you and what you have typed. To open it, choose View log in the Tools submenu of the NVDA menu. Remove private text before you add it.

Developers of other add-ons can add actions of their own to Keycubes. The [developer guide](https://github.com/a2hsh/keycubes/blob/main/docs/developer-guide.md) shows how.
