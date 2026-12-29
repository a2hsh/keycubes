"""Access keys are unique within a dialog, whatever the labels say."""

import pytest


@pytest.fixture
def make_unique(nvda):
	from keycubes.access_keys import make_unique

	return make_unique


@pytest.mark.parametrize(
	("labels", "expected"),
	[
		(["&Name", "&Edit"], ["&Name", "&Edit"]),
		(["&Text", "&Type"], ["&Text", "T&ype"]),
		(["&Path", "&Path to file"], ["&Path", "Path &to file"]),
		(["&a", "&A"], ["&a", "A"]),
		(["Cut && &paste", "&Print && go"], ["Cut && &paste", "Print && &go"]),
		(["No key", "OK"], ["No key", "OK"]),
		(["ا&سم", "&سر"], ["ا&سم", "س&ر"]),
		# Typing أ takes Shift, and a Latin letter takes another keyboard layout.
		(["ا&سم", "&سأل"], ["ا&سم", "سأ&ل"]),
		(["&نص", "&ن JSON ص و"], ["&نص", "ن JSON &ص و"]),
		(["&Paramètre", "&Page è"], ["&Paramètre", "Page &è"]),
	],
)
def test_make_unique(make_unique, labels, expected):
	assert make_unique(labels) == expected


def test_a_reassigned_key_does_not_take_a_later_one(make_unique):
	assert make_unique(["&ab", "&abc", "&bd"]) == ["&ab", "ab&c", "&bd"]
