# Keycubes design

This document records the decisions behind Keycubes and the reasons for them. The user guide in `docs/user-guide.md` describes what the add-on does, `DEVELOPING.md` the modules, and `API.md` the interface for other add-ons.

## Goal

Screen reader users work from the keyboard. Keycubes gives them automations that they can build without programming, and start without remembering dozens of gestures. The menu is spoken, so it also teaches what is available.

## Starting workflows

- **The leader menu does not take the focus.** Many actions work on the current app: they type, press keys or read the selection. A normal dialog would change what they work on. The menu therefore captures keys and speaks, and no window opens.
- **Combinations with command keys pass through the menu.** NVDA commands keep working, and there is always a way out.
- **The menu closes when the window in front changes or the computer is locked.** Plain keys then belong to something else.
- **A shortcut is a physical key, with or without Shift.** It works the same in every keyboard layout.
- **The same letter can be used for different apps.** In an app, its own category takes priority over one shown everywhere. A clash is settled with a question, never silently.
- **NVDA's profiles stay responsible for settings per app.** Profiles already detect the app and change settings. Keycubes adds actions through the profile trigger, and does not detect apps a second time.

## Running workflows

- **One background thread for each run.** NVDA must not wait for a workflow.
- **The selection and the focus are read when the workflow starts.** This has to happen on the main thread, and later actions may move the focus. Conditions are the exception: they read the app and the window title at the moment of the check, so that a loop can wait for a window.
- **All data is text.** This keeps the model simple for users who do not program.
- **Placeholders are replaced in one pass.** Text from the clipboard or a secret is never expanded again. A single unknown word becomes empty, and other braces stay, so that JSON can be typed as it is.
- **`{name.path}` gives a value from a JSON text.** Without it, every value from a web service needs an action of its own. A list has one item per line, because that is what Repeat goes through, and an object stays JSON, so that `{item.name}` works in the loop. `{input.path}` does not exist, because scripts contain such texts.
- **Fields shown as unavailable have no effect.** What the user hears in the editor is what happens.
- **A failure is always spoken, and never followed by "done".**
- **Cancelling a question ends the workflow quietly.** Going on would use whatever result was there before.
- **An error about something missing offers to set it up.** The action then runs again, so the user does not have to find the right window and start over. Workflows that run by themselves never ask: the user may be typing somewhere else.
- **After such a window, the workflow only goes on in the window where it was.** The user may have been in a browser to copy a key. What was on the clipboard, such as copied files, is put back too, so that the key does not get into the workflow.
- **The failure workflow of a failure workflow is not run.** Two workflows can never keep each other going.
- **Triggers skip a workflow that is still running.** Slow workflows do not pile up.
- **Loops, delays and nesting have limits.** A typing mistake must not keep a workflow running forever.
- **The history is kept in memory only.** Names and errors say a lot about the user.

## Programs

- **Commands have a default timeout.** A hanging command would otherwise block the workflow without a sign.
- **A console program is ended with everything it started.** Ending only the first process would leave the others running.
- **A program with a window is left running** when the user stops the workflow or the default timeout is over, because it may hold unsaved work. A timeout set by the user is a clear instruction, so it applies to every program.
- **Nothing is ended because NVDA exits.** A backup in a console should survive a restart of NVDA.

## Security

Workflows can run programs, and they can be shared. The design assumes that inserted text and imported files may be hostile.

- **The add-on does nothing on secure screens.** NVDA runs with system rights there.
- **Values inserted in a command are refused if they contain shell syntax.** Quoting is not reliable in the command prompt. Text goes through standard input instead.
- **A workflow can only read secrets that the user added or linked.** Otherwise an imported workflow could read any saved token of any application. Links are made only in the manager, after a question.
- **The name of a secret is never put together at run time.** An import can then tell which secrets the workflows use.
- **Imported workflows have no keys, and those with a trigger arrive disabled.** Nothing from a file runs before the user has looked at it.
- **Export refuses to write a file that still contains a value the user chose to leave out.** The finished text is checked, instead of trusting that each place was replaced.
- **Private values of up to three characters are only replaced as whole words.** Replacing a single letter everywhere would ruin the texts and hide nothing.
- **A service is its address, not its name.** An imported workflow uses a service of the user only if the address is the same. For any other address the import names it and asks, and a stored key goes to an address where it has not been used only after a question.
- **Another add-on gets the key only of a service that it has added itself.** Keycubes reads the key and builds the headers, and removes the key from error messages and the log.
- **A file never says which key a service uses.** An export leaves the name of the secret out, and an import ignores it.
- **The starter workflows skip the warning about trust,** because the file is part of the add-on.
- **Web requests drop credentials and special headers when they are redirected to another host.**
- **Unsupported cURL options are errors.** Ignoring one would send a different request than the user expects.
- **Error messages do not contain values.** They are spoken, and the log is often shared.

## Data

- **The workflows are in their own JSON file.** They are nested, which NVDA's configuration format does not support, and they do not depend on profiles.
- **A file is replaced in one step, and never written before it was read.** A crash or a backup program that holds the file must not cost the user their workflows.
- **A damaged file is copied before the list starts empty.**
- **Items refer to each other by id.** Renaming or moving a workflow breaks nothing.
- **The manager edits a copy.** Cancel therefore drops everything. Secrets are the exception, because they are not part of the file.
- **Services have kinds, and kinds have capabilities.** An action asks for a capability, such as answering questions, and each capability has its own main service. So a service that does something else needs no change to the stored form.
- **A service of an unknown kind stays in the file as it is.** It works again when whatever provides the kind returns.
- **An unknown action keeps its parameters.** It works again when the add-on that provides it returns.

## Extensibility

Actions are a public interface, and the built-in actions use the same base class. An action declares its fields, and the editor builds the form. This way every action has the same, accessible editor, and other add-ons do not need any code for it.

The engine hands each action a context object with everything that is safe on a background thread. Authors do not have to know the thread rules of NVDA to write a correct action.
