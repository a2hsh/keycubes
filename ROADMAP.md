# Ideas for Keycubes

These ideas are not implemented. They are in no particular order, and none of them is a promise. The [user guide](docs/user-guide.md) describes what the add-on can do.

## Starting workflows

- Shortcuts of more than one key in the Keycubes menu, for users with many workflows.
- An automatic trigger for a window that appears, for example a certain dialog. Within a workflow, the action Wait can wait for one.

## Actions

- Change any setting that NVDA stores, by its internal name.
- Attach another picture or recording to a follow-up question in Ask AI.
- Create and change pictures with an AI service.
- Calendar, email and reminders, for example with Outlook.
- Switch Bluetooth, Wi-Fi or dark mode on or off.
- Combine and split PDF files.
- Recognize the text in a chosen part of the screen.
- Speak a message with another synthesizer. Another voice of the current synthesizer is possible with the actions NVDA setting and Announce message. The difficulty is to restore the user's synthesizer reliably when speech is interrupted.
- Turn a text into an audio file, with a voice of the computer or an AI service.
- Move a window to another monitor or virtual desktop, or to one side of the screen.
- Attach PDF files in Ask AI, for services that read them.
- Make an accessible copy of a document: headings, tables and descriptions, with the numbers read twice and compared.
- Slower typing in **Type text**, for apps that mix up letters that arrive at once, such as Notepad in Windows 11. It has to check before each part that the focus is still in the same field, because the text can be a password.

## Data

- Lists and other structured values as variables. Variables hold text. Repeat goes through its lines or the entries of a JSON object, and placeholders can take single values out of JSON.

## Finding mistakes

- What went into each action of a run and what came out, without secrets, so that the author of a workflow can find a mistake without help.
- Run a single action, with a warning if it changes something.
- Undo in the manager.

## Sharing

- Version, required add-ons and the lowest version of Keycubes in a shared workflow, and an update that keeps what the user has changed in it.
- A command that makes a complete backup and restores it, with shortcut keys and remembered variables.
- A public collection of workflows, with a review before something is listed.
- A setting that turns off the actions that run commands and code.

## Translations

- Take part in the [Crowdin project of the NVDA community](https://crowdin.com/project/nvdaaddons), where many translators of add-ons work already. It covers the texts of the program and the guide, but not the starter workflows.

## What does not belong here

Changing NVDA settings for an app when it gets the focus. NVDA's configuration profiles do this already. A workflow can be attached to a profile with the automatic trigger for a profile.
