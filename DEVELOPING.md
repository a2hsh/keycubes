# Developing Keycubes

Keycubes is an NVDA global plugin. Users build workflows from actions and run them from a menu, with a gesture or by a trigger.

Other documents:

- `docs/user-guide.md`: the user guide. The build turns it into the help page of the add-on. `tests/test_guide.py` compares it with the labels in the code.
- `readme.md`: the short introduction on GitHub.
- `API.md`: the reference of the public interface, for add-ons that provide actions or kinds of services.
- `docs/developer-guide.md`: the guide for the developers of such add-ons. `examples/` has the add-ons in it. `tests/test_developer_docs.py` compares both documents with the code and runs all of their examples, so an example that cannot run there does not belong in them.
- `SPEC.md`: design decisions and their reasons.
- `ROADMAP.md`: ideas that are not implemented.

## Requirements

- Windows, and Git Bash for the commands below.
- [uv](https://docs.astral.sh/uv/), which installs Python 3.13 and the packages.
- GNU gettext for the build. `msgfmt` and `xgettext` must be on the PATH. One way to install it is `winget install MLocati.GetText`.
- NVDA 2026.1 or later for live tests.

Run all commands in the root folder of the repository.

## Setup

```sh
uv venv --python 3.13
uv pip install scons==4.10.1 Markdown==3.10
```

## Test

```sh
uv run -q --no-project --python 3.13 --with pytest --with pytest-xdist --with markdown --with nh3 pytest -q -p no:cacheprovider -n 4 tests
```

NVDA's modules exist only inside NVDA. The tests run the real code against small stand-ins in `tests/conftest.py`. The thread of the test plays the main thread of NVDA, and queued calls run while the test calls `nvda.pump_until(...)`.

- Some tests start real programs, and use a web server that runs on the same computer.
- The tests for Windows Credential Manager store credentials with unique names and delete them afterwards.
- Dialogs are not covered here. Keep logic out of them, in the modules without wx, and test it there. `bash tests/dialogs/run.sh` builds the real dialogs without showing them. It needs a clone of nvaccess/nvda with the release tags next to this folder, or its path in the environment variable `NVDA_CLONE`. `check_settings.py` runs the action NVDA setting with the configuration code of every supported release: add new releases there.

Run one file while you work, for example:

```sh
uv run -q --no-project --python 3.13 --with pytest --with markdown --with nh3 pytest -q -p no:cacheprovider tests/test_engine.py
```

## Lint

```sh
uvx -q ruff@0.14.5 check --no-cache addon/globalPlugins/keycubes tests examples
```

## Build

```sh
.venv/Scripts/scons.exe
```

This creates `keycubes-<version>.nvda-addon` in the root folder, and the help page `addon/doc/en/readme.html`. If gettext is installed but not on the PATH, add its `bin` folder first.

The name, version and supported NVDA versions are in `buildVars.py`. `.venv/Scripts/scons.exe pot` creates the template for translators.

## Automated builds

`.github/workflows/build.yml` runs on GitHub for every push to `main` and every pull request. It runs the lint and the tests on Windows, checks the translations and builds the package. The package is under "Artifacts" on the page of the run, so a change can be tried before it is merged. Limits of time in the tests go through `at_most` in `tests/keycubes_helpers.py`, because the computers of GitHub are much slower at times. The checks of the dialogs need a clone of NVDA and are not included: run them yourself, at least before a release.

## Branches and versions

- `main` is the only permanent branch, and it always builds. A change gets a short-lived branch and a pull request.
- Beta or stable is a property of a release, not of a branch. Versions before 1.0.0 are betas.
- A version consists of three numbers, without a suffix such as `-beta`: the NVDA Add-on Store accepts nothing else. A tag is the version alone, for example `0.0.1`.
- The Add-on Store does not let a beta and a stable version share a number. If a beta turns out well, the stable release gets the next number.
- If a published version needs a fix while `main` already contains unfinished work, create a branch from its tag, release from there, and bring the fix to `main`.

## Releases

1. Set `addon_version` and `addon_changelog` in `buildVars.py`, update the translations, and run the checks of the dialogs.
2. When the commit has passed on `main`, push a tag with the version. The tests do not run again. The workflow stops if the commit has not passed, or if the tag and `addon_version` differ.
3. The workflow creates a draft of the release with the package under two names: with the version for the Add-on Store, and as `keycubes.nvda-addon` for the direct link to the latest version. It also has `keycubes.pot`, the file that translators start from. Install the package from the draft, write the notes, and publish it.
4. Before 1.0.0, do not mark a release as a pre-release on GitHub, because the direct link leaves those out. After 1.0.0, mark betas as pre-releases, so that the link leads to the latest stable version.
5. Submit the version to the [NVDA Add-on Store](https://github.com/nvaccess/addon-datastore/blob/master/docs/submitters/submissionGuide.md), in the channel beta or stable, with the link to the file that has the version in its name.

Never replace the file of a published release. The Add-on Store compares its checksum, so a correction needs a new version.

## Translations

[Translating Keycubes](TRANSLATING.md) is the guide for translators. This section is for those who work in the repository.

- The strings of a language are in `addon/locale/<language>/LC_MESSAGES/nvda.po`. The build compiles them and creates the translated manifest.
- After a change to the English strings, create the template, then update the catalogue: `msgmerge --update --no-fuzzy-matching --backup=none addon/locale/ar/LC_MESSAGES/nvda.po keycubes.pot`. `msgfmt --check --statistics` shows what is left to translate.
- After a change to `starter.json`, change its translations too. A test fails if they differ in anything but texts and the order of the categories. Every starter workflow needs a scenario in `tests/test_actions_starter.py`. They are the examples that users learn from, so a workflow has at most seven actions, without regular expressions and scripts, and every action is understandable from its line in the tree.
- `docs/arabic-glossary.md` lists the Arabic terms and the style.
- The user guide in a language is `addon/doc/<language>/readme.md`, for example `addon/doc/ar/readme.md`. After a change to `docs/user-guide.md`, change the translations too. `tests/test_guide.py` compares them section by section: headings, lists, tables, code, links, and the names of the program in bold. The actions stay in the order of the action editor, which sorts them by their names in the language.
- If something links to a heading of a translated guide, or if F1 opens it (see `guide.py`), write it as HTML with the anchor of the English heading, such as `<h3 id="more-options">`. The help page makes anchors only of Latin letters.
- When the same English text needs two translations, use `pgettext` with a short context.

## Deploy for a live test

```sh
bash dev.sh
```

If Keycubes is installed in the NVDA of this computer, this replaces its files, including the translations and the help. Build once before, and again after a change to the translations or the help, because the script copies the built files. About this action shows the built help too. Then press NVDA+Control+F3 to reload the plugins. A restart is not needed, except to test workflows that run at startup.

If it is not installed, the plugin goes to the scratchpad. Turn on "Enable loading custom code from Developer Scratchpad directory" in the category Advanced of NVDA's settings once. Code in the scratchpad is not an add-on, so its strings stay in English.

Install a built package when the manifest has changed, and always before a release.

The NVDA log is `%TEMP%\nvda.log`, and `nvda-old.log` is the one of the previous session. The Python console opens with NVDA+Control+Z.

## Modules

Everything is in `addon/globalPlugins/keycubes/`.

### Plugin and data

| Module | Purpose |
|---|---|
| `__init__.py` | The global plugin: menu item, commands, and the global gestures of workflows. Does nothing on secure screens. |
| `api.py` | The public interface. |
| `model.py` | Categories, workflows and actions as dataclasses, and their conversion to and from JSON. Imports nothing from NVDA or the package. |
| `config.py` | Loads and saves the workflows, and tells listeners about changes. Changes something at once in every copy that is in use, also in that of the open manager. |
| `state.py` | The variables that workflows remember for later runs. |
| `services.py` | The web services the user has set up: the kinds and what each can do, the main service, addresses and keys. Also the kinds that other add-ons register. |
| `setup_needed.py` | Asks the user to set up what an action lacks, and lets the action go on afterwards. |
| `service_models.py` | The names of the models that a service offers, asked for in the background. |
| `background.py` | Runs slow work of a dialog in a thread, and hands over the result on the main thread. |
| `secret_store.py` | Named secrets and links. Decides what a workflow may read. |
| `credential_manager.py` | Wrapper for Windows Credential Manager. Only `secret_store.py` may use it. |
| `normalization.py` | Unicode: normalization in a time that grows only with the length of the text, and the direction marks. |
| `migration.py` | Brings stored and imported workflows of earlier versions to the current schema. |
| `storage.py` | Reading and writing JSON files safely. |
| `nvda_commands.py` | The commands of NVDA and other add-ons: the list, the stored form, and running one by name. |
| `running.py` | What is running at the moment: the texts about it, the rows of the list, and stopping. |
| `running_dialog.py` | The window Running workflows. |
| `history.py` | The list of runs, in memory only. |
| `conversation_dialog.py` | The window of Ask AI in which the user asks more. |
| `conversation_view.py` | The part of a window that shows something to read, such as this conversation: a page, or a text field where NVDA cannot show pages. Explains how the keys work in the page. |
| `conversation_page.py` | What the page shows, without wx: questions, answers and texts as clean HTML. |
| `questions_dialog.py` | The dialog that asks one or several questions, for Ask a question, Ask several questions and Choose from a menu. |
| `reading_dialog.py` | The window for a text to read, for Show text in a window if the workflow waits for it. |
| `passing_speech.py` | Speech that is cut off as soon as nobody needs it any more, for the block Meanwhile. |
| `escape_key.py` | Lets Escape end what an action is waiting for, whatever app has the focus. |
| `focus_settling.py` | Knows when NVDA has caught up with the focus after a window closes. |
| `sounds.py` | Plays tones and WAV files through NVDA's audio output, one at a time in each block that runs. |
| `temp_files.py` | The private folder for pictures and recordings that workflows make, and for small pages for the browser. It is deleted when the plugin ends. Also notes which files are not complete yet, such as a download, so that the next start can delete them after a crash. |
| `translation.py` | `_`, `ngettext` and `pgettext` for this add-on, the language of NVDA, and lists within a sentence. |

### Running workflows

| Module | Purpose |
|---|---|
| `layer.py` | The Keycubes menu. |
| `keys.py` | Names of shortcuts and gestures. |
| `triggers.py` | Automatic triggers. |
| `clipboard_watch.py` | Notices copied text for the clipboard trigger, but not what a workflow puts there for a moment. |
| `actions/engine.py` | Runs workflows: threads, input and output, placeholders, errors, stopping. Defines `ActionContext`. |
| `actions/workflow_input.py` | What a workflow starts with: the selected or copied text, files and folders. |
| `actions/known_secrets.py` | The secrets that a run has read, recognized by their value. |
| `actions/json_values.py` | Values inside a JSON text, for placeholders such as `{forecast.current.time}` and for Repeat. |
| `actions/device_values.py` | The placeholders about the computer, such as `{computerName}`. |
| `actions/base.py` | `KeycubesAction`, `Field` and `FormState`. |
| `actions/registry.py` | The registered actions. |
| `actions/builtins/` | The built-in actions, one module each. |

### Manager

| Module | Purpose |
|---|---|
| `manager.py` | The main dialog: the tree, its commands, import, export and saving. |
| `workflow_editor.py` | The dialogs for a category, the settings of a workflow, and its input. |
| `action_editor.py` | The dialog for an action, with its fields and "More options". |
| `guide.py` | Parts of the user guide for About this action and F1, without wx. Reads them from the help page that the build makes, `doc/<language>/readme.html`. |
| `guide_dialog.py` | The window that shows such a part. |
| `command_dialog.py` | The dialog for choosing an NVDA command. |
| `secrets_dialog.py` | The dialogs for secrets, also during an import. |
| `services_dialog.py` | The dialogs for services, also during an import. |
| `dialogs.py` | Base classes and helpers for dialogs. Open every modal window of the manager through it. |
| `key_capture.py` | Captures a shortcut or a gesture. |
| `outline.py` | The tree without wx: labels, moving, filter, references, variables, shortcut clashes. Also the groups and their order in the list of actions. |
| `transfer.py` | Duplicate, export and import without wx. |
| `private_values.py` | Finds and replaces private values in exports, and secrets in messages, in any usual encoding. |
| `action_draft.py` | The values of an action while the user looks through the types. |
| `form_checks.py` | Checks of names, numbers, times, days and minutes. |
| `access_keys.py` | Makes the access keys of a dialog unique. |
| `starter.json` | The starter workflows, in the format of an export. `starter.<language>.json` is a translation of it, for example `starter.ar.json`. |

### Helpers of the built-in actions

These modules in `actions/builtins/` are not actions:

| Module | Purpose |
|---|---|
| `_ai.py` | Asks AI models, explains the errors of their services, and holds a conversation. |
| `_apps.py` | The apps in the Start menu, and whether a window shows an app, a program, a file or a folder. |
| `_arabic.py` | The operations of Transform text for Arabic. |
| `_attachments.py` | Recognizes the files for a question to an AI model and puts them in the request. |
| `_capture.py` | Takes a picture of an object, the window or the screen the way NVDA does. |
| `_clipboard_files.py` | Puts files and pictures on the clipboard, and reads the copied files. |
| `_condition.py` | The conditions of If and While. |
| `_controls.py` | Finds a control by its name, presses it or moves the focus to it. |
| `_curl.py` | Reads cURL commands. |
| `_dialogs.py` | Shows a dialog on the main thread while the workflow waits. |
| `_expression.py` | Calculates the value of an expression, without running anything as code. |
| `_file_list.py` | The items of a text and the files in folders, for Repeat. Also tells paths, files and folders apart. |
| `_file_manager.py` | The selected or focused files and folders in File Explorer, on the desktop and in xplorer2. |
| `_file_transfer.py` | Copies, moves and renames a file without overwriting another one or leaving half of it. |
| `_html.py` | Cleans HTML from others before a window shows it, and converts Markdown to HTML. |
| `_html_layout.py` | Leaves out of HTML and texts what would end or stall NVDA when Internet Explorer lays them out. |
| `_images.py` | Recognizes image files, prepares them for an AI request, and saves pictures. |
| `_keystrokes.py` | Turns names of keys into gestures, and waits until the user has let go of the keys. |
| `_microphone.py` | Lists the microphones and records from one, through the waveIn functions of Windows. |
| `_network.py` | Whether there is an internet connection, and whether a computer answers, for conditions. |
| `_numbers.py` | Reads, rounds and writes numbers in different notations, and says durations in words. |
| `_pasting.py` | Inserts a text by pasting it, and brings back what was on the clipboard. Also brings it back after the user has copied a key to set something up. |
| `_post_length.py` | Counts the length of a post the way X does. |
| `_process.py` | Starts programs, collects their output, and ends them. |
| `_questions.py` | The types of questions and their fields, for Ask a question and Ask several questions. Which questions apply, and where the answers go. |
| `_reading.py` | Collects the text of documents and windows. |
| `_regex.py` | Uses the regular expressions of users, and refuses those that would make NVDA stand still. |
| `_screen.py` | Where the user is, which object an action works on, and how to visit many NVDA objects without blocking NVDA. |
| `_setting_base.py` | The base class of a setting of NVDA, and of a loan: a setting that is changed until a workflow ends. |
| `_settings.py` | The NVDA settings that workflows can read and change: names, values, and where NVDA keeps them. |
| `_replacement_list.py` | Replaces everything in a text that is in a list such as `pdf, docx = Documents`. |
| `_script_command.py`, `_script_powershell.py`, `_script_python.py`, `_script_nvda_python.py` | The languages of Run a script. |
| `_shell.py` | Refuses dangerous values in scripts of the Command Prompt and PowerShell. |
| `_speaking.py` | Says something and waits until NVDA is silent again. |
| `_synthesizer.py` | The settings of the current synthesizer. Its loan covers all of them, because a voice can bring other values with it. |
| `_temporary.py` | Settings that are changed only until a workflow ends, also by several workflows at once. |
| `_uia.py` | Searches and presses through UI Automation in a helper thread. |
| `_util.py` | Text encodings, JSON, files, hiding private values in messages, and errors that many actions share. |
| `_web.py` | The web client. |
| `_windows.py` | Finds an open window by its title or program, switches to it, and waits until it is closed. |
| `_zip_files.py` | Compresses files and folders, and extracts a zip file without letting it write anywhere else. |

## Threads

A blocked main thread means that NVDA does not speak or react. These rules matter more than any other.

- **Main thread.** NVDA's speech, configuration, objects and all of wx belong here. Never wait or do slow work on it.
- **Workflow threads.** Each run has a background thread, on which the actions run. They reach NVDA only through `ActionContext`. The block Meanwhile of Do something meanwhile has a thread of its own. It works on a copy of the variables, and has its own signal to stop, so nothing in `_RunState` needs a lock. If it stops the workflow, it gives a signal to the thread of the block Do, which leaves what it is doing and then ends the workflow.
- **Input thread.** The capture functions in `layer.py` and `key_capture.py` run on NVDA's keyboard hook thread. They must be fast. They queue speech and use `wx.CallAfter` for everything else. A direct `ui.message` is lost there.

What follows from this:

- `run_workflow` is called on the main thread. It reads the focus and the selected text there, because this is not reliable from another thread. The selected files and the clipboard are read on the thread of the workflow, before its first action, because that can take time.
- An action that asks the user shows its dialog with `wx.CallAfter`, never from the event queue. A modal dialog started from the queue would hold back all later speech.
- Every wait has to end when the user stops the workflow. Use `ctx.sleep` and `ctx.wait_for`.
- Anything that visits many NVDA objects is a generator that `in_slices` in `_screen.py` advances on the main thread, at most 30 milliseconds at a time. NVDA objects never leave the main thread, not even to be released.
- A call that cannot be interrupted, such as a connection, runs in a helper thread. See `call_in_thread` in `_util.py`.
- Several workflows can run at once. Shared data needs a lock.
- The exceptions that end a workflow are derived from `StopWorkflow`, which is a `BaseException`, so `except Exception` does not catch them. Code that has to clean up on every way out uses `finally` or `except BaseException`.
- An action that goes on until the user has had enough, such as a recording, uses `ctx._finished_by_next_start`. Starting the workflow again then ends the action instead of beginning another run. `run_workflow` takes care of it, for every way to start a workflow.
- If Escape should end such an action, use `escape_key.pressed`. The app does not get the key then, so do this only as long as the user knows that there is something to cancel.
- An action that can take long and knows more than its name, such as when it is done, says so with `ctx.set_status`. The texts must hold nothing private, because the window Running workflows shows them.
- An action that opens a window, or needs the user in another way, says so with `takes_focus`. It is then refused in the block Meanwhile.
- What an action changes only for the time of the workflow is undone with `ctx.at_end`. Call it on the main thread, right before the change. It also covers a stop, a reload and the exit of NVDA.

### Capturing keys

NVDA has one capture slot. A capture function that stays installed blocks the keyboard. So:

- Create the bound method once and keep it. Each access to `self._capture` creates another object, and the comparison before removal would fail.
- Let combinations with Control, Alt, Windows or NVDA through in the Keycubes menu, so that NVDA+Control+F3 always works.
- On any error, remove the capture function.

## Adding a built-in action

1. Create a module in `actions/builtins/` with a subclass of `KeycubesAction`. `API.md` describes the class. A short action such as `run_sub_workflow.py` is a good model. If users could look for it under another name, put that in `searchWords`.
2. End it with `register(YourAction)`.
3. Add the module to the import list in `actions/builtins/__init__.py`.
4. Add tests, and a section to the action reference in `docs/user-guide.md`. `tests/test_guide.py` says what the guide lacks. The section is also what **About this action** shows, so it begins with a sentence that says what the action does. After the fields, a line that starts with "Input" and one that starts with "Output" say what goes in and what comes out.

Built-in actions follow these conventions:

- The id has no prefix, unless the action comes from another add-on. Then it keeps the one it had. It is stored in workflows and never changes. The same is true for the names of fields and the values of choices.
- If the input can replace a field, name that field in `mainField` and use `input if input else ctx.interpolate(...)`. The engine then passes the previous result if the user left the field blank, and the editor says so in its label. `optional=False` makes it an error if there is no result yet. An action whose main field is blank by mistake must do no harm, so actions that run code, start programs, press something or send data have none. `tests/test_main_field.py` lists every action without a main field and the reason.
- If `run` returns a value for the next action without the options "Output to" and "Output name", as in Set variable, set `handsOnResult`. The tree then names the right source for the action after it.
- If the action starts something and can go on without it, set `supportsWait`, and `waitsByDefault` to what most users want. The check box has the same words everywhere. While `run` waits, it says so with `ctx.set_status`.
- Put fields that few users need under "More options" with `more=True`. Every other field costs all users time, because they hear it. Put the main field first where the action has no choice that changes its meaning.
- Keep labels short, and put the hint for the main field in no label: the editor adds it.
- The actions in the group Common are in `COMMON_TYPES` in `outline.py`, and the order of the groups is in `_GROUP_ORDER` there.
- Error messages are sentences for the user that end with a period, without the values that were involved. Short confirmations such as `Copied` have no period. For an empty field and an unknown choice, use `empty_field` and `unknown_choice` from `_util.py`.
- `params` has a value for every field: the default, if the workflow was saved before the field existed.
- Everything in `api.py`, and every member of its classes without an underscore, is public and stays the same for one `API_VERSION`. Begin the name of anything else with an underscore. A public name that is not in `API.md` fails a test.
- HTML that somebody else wrote goes through `without_loaded_content` in `_html.py` before a window shows it.
- Actions that use the web go through `_web.py`, and actions that start a program and wait for it go through `_process.py`. Both take care of timeouts, stopping and private values.

## Adding a kind of service

Add an entry to `KINDS` in `services.py`: its address, the header for the key, what it can do, and optionally methods that list its models and test it. `API.md` describes the class `ServiceKind`. The stored form, the Services window, export and import need no change.

An action asks for a capability, not for a kind: `service_field(CHAT)` in its fields, and `connect_for` in `run`. Other add-ons use `ctx.get_connection` instead, which gives them a key only for a service of their own kind.

## When something is missing

An action that lacks something the user can set up raises `SetupNeeded`, or a more specific class such as `ServiceMissing` and `SecretMissing`. It carries the question and the function that opens the window. Raise it before the action has any effect, because the action runs again from the start. The engine asks only if the user started the workflow.

What is set up in such a window is saved with `config.amend`. It changes the saved workflows, the copy in the manager and the copies of running workflows, so none of them overwrites another.

## Conventions

- Indent with tabs. Code, comments and file names are in English.
- Import `_` from `translation.py`. The built-in `_` only knows the strings of NVDA.
- Join names within a sentence with `join_list` from `translation.py`, not with `", "`.
- Put a `# Translators:` comment directly above every translatable string.
- Never give a module the name of an NVDA module, such as `gui` or `ui`, if the same file imports both. `config.py` is an exception: a file that needs NVDA's `config` as well imports it under another name.
- Do not set argument types on `ctypes.windll`, which all add-ons share. Create a private `ctypes.WinDLL` object.
- Look up the NVDA functions you use in the source code of the oldest supported release.

## Secrets, the clipboard and the main thread

- Whatever Keycubes does with a text by itself, such as copying it as a way out, asks `ctx.contains_secret` first. Errors that go through the engine, and `ctx.set_status`, are cleaned there. An action that logs or shows an error in another way has to do it itself.
- Check whether the contents of the clipboard are private while it is open to read them (`clipboard_watch.refuse_private`), never before. Workflows that start automatically do not get private contents.
- `ctx.call_on_main` waits as long as a call takes that has begun. So nothing on the main thread may wait for the thread of a workflow without a limit: no lock that is held during such a call, no `join`, no event. If the main thread has to wait, as at the end of a recording, it gives up after a few seconds.

## Files in the configuration folder

- `keycubes.json`: the workflows and services, with a `schemaVersion`. If a change gives something that is stored another meaning, raise `SCHEMA_VERSION` in `model.py` and add a step to `migration.py`. Set the number in the starter files too.
- `keycubesState.json`: the variables that Set variable remembers.
- `keycubesSecretLinks.json`: names of linked credentials.

The files are in NVDA's configuration folder, so portable copies have their own.

## License

GNU General Public License, version 2. See `COPYING.txt`.
