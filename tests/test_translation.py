"""What depends on the language of NVDA: key names, lists, and the wording of catalogues."""

import re
from pathlib import Path

import pytest

LOCALE = Path(__file__).resolve().parent.parent / "addon" / "locale"


@pytest.fixture
def arabic(nvda):
	nvda.language = "ar"
	nvda.key_labels.update({"control": "مفتاح التحكُّم ctrl", "shift": "مفتاح التبديل shift", "pageup": "صفحة لأعلى page up"})
	return nvda


def test_key_names_stay_in_english(nvda):
	from keycubes import keys

	nvda.key_labels["control"] = "ctrl"
	assert keys.display_gesture("kb:a+control+shift") == "control+shift+a"
	assert keys.display_shortcut("shift+pageUp") == "shift+pageUp"


def test_key_names_follow_nvda_in_other_languages(arabic):
	from keycubes import keys

	assert keys.display_gesture("kb:control+f5") == "مفتاح التحكُّم ctrl+f5"
	assert keys.display_shortcut("shift+pageUp") == "مفتاح التبديل shift+صفحة لأعلى page up"
	assert [keys.display_shortcut(s) for s in ("a", "shift+a", None)] == ["a", "A", ""]


def test_lists_use_the_separator_of_the_language(nvda, monkeypatch):
	from keycubes import translation

	assert translation.join_list(iter(["a", "b"])) == "a, b"
	monkeypatch.setattr(translation, "_", {", ": "، "}.get)
	assert translation.join_list(["a", "b"]) == "a، b"


def test_arabic_access_keys_can_be_typed():
	"""An alef with a hamza or madda needs Shift, and a Latin letter another keyboard layout."""
	catalogue = (LOCALE / "ar" / "LC_MESSAGES" / "nvda.po").read_text(encoding="utf-8")
	_header, *translations = re.findall(r'^msgstr(?:\[\d\])? ((?:".*"\n)+)', catalogue, re.MULTILINE)
	assert translations
	keys = {key for text in translations for key in re.findall(r"&(.)", text.replace("Keycubes", ""))}
	assert keys and not keys & set("أإآ")
	assert not [key for key in keys if key.isascii() and key not in ". "]  # with a space, it is only a character


def test_the_button_that_adds_has_one_access_key():
	"""Its name says what it adds, and the hand of the user must not have to know that."""
	for path in [None, *LOCALE.glob("*/LC_MESSAGES/nvda.po")]:
		names = ["&Add workflow...", "&Add action...", "&Add choice...", "&Add question...", "&Add: {type}..."]
		if path is not None:
			entries = dict(re.findall(r'^msgid "(.+)"\nmsgstr "(.+)"$', path.read_text(encoding="utf-8"), re.MULTILINE))
			names = [entries[name] for name in names if name in entries]  # a translation may be unfinished
		assert len({re.search("&(.)", name)[1] for name in names}) <= 1, path
