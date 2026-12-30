# Keycubes: workflows for NVDA

Small cubes. One key. Build what you need.

<p lang="ar" dir="rtl"><a href="https://github.com/a2hsh/keycubes/releases/latest/download/keycubes.nvda-addon">تنزيل Keycubes</a>، ثم <a href="addon/doc/ar/readme.md">دليلها بالعربية، وفيه طريقة التثبيت</a></p>

## Download

**[Download Keycubes](https://github.com/a2hsh/keycubes/releases/latest/download/keycubes.nvda-addon)** (free beta, for NVDA 2026.1 or later)

Open the downloaded file, confirm the installation, and restart NVDA when it asks. Then open the NVDA menu, go to Tools, and choose **Keycubes...**. You are asked whether to add some ready-made workflows to start with.

To ask an AI model, you also need a service such as Google Gemini, or the program Ollama on your own computer. A service may charge you. Everything else works without one.

## What you can do with it

Keycubes is an add-on for the NVDA screen reader that runs several steps with one key. You put the steps, called actions, together into a workflow. You start it with a key, or let it start by itself. You do not need to know programming, and those who do can use scripts and web services.

Some examples:

- Hear the time, the date and the battery level with one key.
- Have an AI service describe the picture you are on, and ask it more about the picture.
- Translate the selected text and hear the result in a voice for that language.
- Take a picture of the window and paste it into a chat.
- Press a button on a web page by its name, as soon as the page has loaded.
- Read a line with all punctuation, and return to your usual setting by itself.
- Move all selected files to a folder, and hear when it is done.
- Be reminded of a break at a fixed time on workdays.

Workflows are grouped in categories. NVDA+Shift+K opens a spoken menu of them, and the focus stays in your app. A category can be limited to certain apps, so the same key can do one thing in Word and another in your browser.

## This is a beta

Keycubes is ready to try, and few people have used it so far. Things can still change, and some may not work on your computer. [Make a backup](docs/user-guide.md#backing-up-or-moving-to-another-computer) from time to time. If something goes wrong, or is hard to understand, please [tell us in a form](https://github.com/a2hsh/keycubes/issues/new/choose).

## The guide

The [user guide](docs/user-guide.md) explains everything, from the first workflow to every action. If you are a beginner, start with the [quick start](docs/user-guide.md#a-quick-start-in-two-minutes): in two minutes, you hear what a ready-made workflow does. Then build [your first workflow](docs/user-guide.md#your-first-workflow-in-five-minutes) yourself. Before you import a workflow from someone else, read [before you trust a workflow](docs/user-guide.md#before-you-trust-a-workflow).

The guide is also part of the add-on. To open it, press F1 in the Keycubes window.

## Privacy

Keycubes collects nothing. Only workflows and the services you set up connect to the internet. The user guide says [what they contact](docs/user-guide.md#security-and-privacy). Keys that you store as secrets are kept in Windows Credential Manager and are never part of an export.

## Problems and ideas

[Open a form](https://github.com/a2hsh/keycubes/issues/new/choose) to report a problem, suggest an action, offer a translation, or report a security problem privately. You can write in English or Arabic.

## Translations

Keycubes is available in English and Arabic. [Translating Keycubes](TRANSLATING.md) explains how to add your language, without programming.

## For developers

- Other add-ons can add actions of their own. The [developer guide](docs/developer-guide.md) shows how, and the [API reference](API.md) has all the details.
- [Developing Keycubes](DEVELOPING.md) explains how to build and test the add-on.

## License

Keycubes is free software under the [GNU General Public License, version 2](COPYING.txt).
