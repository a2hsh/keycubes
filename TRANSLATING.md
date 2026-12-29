# Translating Keycubes

You can translate Keycubes without programming. You need a text file, a free program to edit it, and a good knowledge of NVDA in your language.

## Before you start

[Open the form for translations](https://github.com/a2hsh/keycubes/issues/new/choose) and write which language you want to translate. That way two people do not do the same work, and you hear about it if texts are about to change.

## What there is to translate

| Part | Size | If it is not translated |
|---|---|---|
| The texts of the program | About 1,400 short texts | They stay in English |
| The starter workflows | One file with the names and texts of 25 workflows | Users get the English workflows |
| The user guide | About 40,000 words | F1 opens the English guide |

Begin with the texts of the program. They help the most, and you do not have to finish them: a text without a translation stays in English, so you can send a part and go on later. The other two parts are optional.

## Translate the texts of the program

1. Install [Poedit](https://poedit.com/). Many translators of NVDA use it with a screen reader.
2. Download [keycubes.pot](https://github.com/a2hsh/keycubes/releases/latest/download/keycubes.pot), the file with all texts of the latest version. If your language exists already, download `nvda.po` from its folder in [addon/locale](addon/locale) instead.
3. Open the file in Poedit. For a new language, choose to create a translation, and select the language.
4. Translate, and save the file as `nvda.po`. Poedit also creates `nvda.mo`, which you need to try it out.

Most texts have a note that says where the text appears and what its placeholders mean. Read it, because a word such as "Open" can be a command or a state.

### Rules

- **Placeholders** such as `{name}` stay exactly as they are, also the word in the braces. You can move them to another place in the sentence.
- **Access keys.** The character after `&` is the one that is pressed together with Alt, as in `&Save`. Choose a letter that is in the word and that can be typed on the keyboard of your language without Shift. If two controls of a dialog have the same one, Keycubes changes one of them by itself.
- **Terms of NVDA.** Use the same words as NVDA in your language, for example for browse mode, or for the names of its settings.
- **Names** such as Keycubes, NVDA and PowerShell are not translated.
- **Keep it short.** Users hear these texts many times a day.
- **Punctuation.** If the English text ends with a period, a colon or three periods, the translation does too, in the way of your language.
- **Plurals.** Poedit shows a field for each plural form of your language. Fill in all of them.

## Try it out

1. Install Keycubes, and set NVDA to your language.
2. Press Windows+R, type `%APPDATA%\nvda\addons\keycubes\locale` and press Enter.
3. Create a folder with the code of your language, for example `fr` or `pt_BR`, and in it a folder `LC_MESSAGES`. Copy `nvda.mo` there.
4. Restart NVDA and open Keycubes from the Tools menu.

An update of Keycubes replaces this folder, so keep your files somewhere else.

## Send it

Put `nvda.po` in a zip file, because GitHub does not accept it otherwise, and attach it to the form you opened. If you know Git, you can open a pull request with the file in `addon/locale/<language>/LC_MESSAGES/`.

Everything you send is public. Poedit writes the name and email address from its settings into the file. If you do not want that, change them there first, or say so in the form **before** you attach the file.

Your translation becomes a part of Keycubes, under the same [license](COPYING.txt).

## When a new version comes out

Download the new `keycubes.pot`. Open your `nvda.po` in Poedit and update it from the POT file, which is a command in the Translation menu. Your translations stay, and the new texts are empty. Texts that Poedit marks as needing work have changed in English: read them again.

## The starter workflows and the guide

- **Starter workflows:** copy [starter.json](addon/globalPlugins/keycubes/starter.json) to `starter.<language>.json`, and translate only what a user reads or hears: names, descriptions, messages, questions, and instructions for the AI. Leave the words before the colons and all placeholders as they are. [starter.ar.json](addon/globalPlugins/keycubes/starter.ar.json) shows what that looks like.
- **User guide:** copy [user-guide.md](docs/user-guide.md) to `addon/doc/<language>/readme.md`. Keep the order of the headings, and the links. Ask in the form before you begin, because the guide changes often during the beta.

The section Translations in [Developing Keycubes](DEVELOPING.md#translations) has the details for both.
