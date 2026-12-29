"""The user guides say what the program says: actions, fields, choices, and links that work.

The tests run for the guide of each language, with the names of the program in that language. Those at
the end compare each translation with the English guide.
"""

import ast
import builtins
import re
import unicodedata
from collections import Counter
from types import SimpleNamespace

import help_page
import markdown
import pytest
from conftest import PACKAGE_DIR

ROOT = PACKAGE_DIR.parents[2]
GUIDES = help_page.SOURCES

# The wording of each guide that the tests look for.
_WORDS = {
	"en": SimpleNamespace(
		contents="Contents",
		reference="Action reference",
		more="Under **More options**:",
		main_field="main field",
		range="%d to %d",
		input="Input: ",
		output="Output: ",
	),
	"ar": SimpleNamespace(
		contents="المحتويات",
		reference="مرجع الإجراءات",
		more="ضمن **خيارات إضافية**:",
		main_field="الحقل الرئيسي",
		range="من %d إلى %d",
		input="المُدخل: ",
		output="الناتج: ",
	),
}

_HEADING_RE = re.compile(r"^(#+) (.+)$", re.M)
# A heading of a translation has the anchor of the English one. Python-Markdown makes anchors only of
# Latin letters, so an anchor in another script would not work in the help page.
_HTML_HEADING_RE = re.compile(r'^<h([1-6]) id="([^"]+)">(.+)</h\1>$', re.M)
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_CODE_RE = re.compile(r"(`+)(.+?)\1")
_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")

# In bold, but not from the program: terms that the guide explains, marks in the action reference,
# and controls of NVDA itself.
_OTHER_BOLD = {
	"workflow", "action", "category", "Main field", "Required", "Input", "Output",
	"Install from external source", "OK", "Cancel", "Close", "Copy", "Save", "Don't save",
}  # fmt: skip

# The same in translations: how NVDA, or the guide, says it.
_OTHER_BOLD_TRANSLATED = {
	"ar": {
		"workflow": "مسار عمل", "action": "الإجراء", "category": "التصنيف",
		"Main field": "الحقل الرئيسي", "Required": "مطلوب", "Input": "المُدخل", "Output": "الناتج",
		"Install from external source": "تثبيت من مصدر خارجي", "OK": "موافق", "Cancel": "إلغاء",
		"Close": "إغلاق", "Copy": "نسخ", "Save": "حفظ", "Don't save": "عدم الحفظ",
		"Main service": "الخدمة الرئيسية", "Voice (Speech)": "الصوت (النطق)",
		"Use my service": "استخدام خدمتي",
		"Add it, and send texts and files to": "إضافتها، وإرسال النصوص والملفات إلى",
	},
}  # fmt: skip

# Examples in code style that a translation replaces with something other than text in its own script
# alone. The second one is an entry of a list, whose folder has an Arabic name like those in the starter pack.
_OTHER_EXAMPLES = {
	"ar": {"Mon-Fri": "Sun-Thu", "epub = {fileFolder}\\Books": "epub = {fileFolder}\\الكتب"},
}

# What must not be in a translation, and why.
_BANNED = {
	"ar": {
		"[«»]": "guillemets",
		"[—–]": "a dash",
		"الإتاحة": "accessibility is إمكانية الوصول",
		"مكسور|معطوب": "say that it does not work",
		r"\bتمت? ": "use the passive",
		"الشمسي": "the author is الشماسي",
		r"[\u0621-\u064A]Keycubes": "a letter attached to the name",
		"[\u0660-\u0669]": "Western digits",
	},
}


def _load(language: str) -> SimpleNamespace:
	"""``text`` is the guide with all headings in Markdown, ``anchors`` the ones it sets itself."""
	raw = GUIDES[language].read_text(encoding="utf-8")
	anchors = {heading: anchor for _level, anchor, heading in _HTML_HEADING_RE.findall(raw)}
	text = _HTML_HEADING_RE.sub(lambda m: "#" * int(m[1]) + " " + m[3], raw)
	return SimpleNamespace(raw=raw, text=text, anchors=anchors)


def _catalogue(language: str) -> dict[tuple[str, str], list[str]]:
	"""``{(context, English text): its translations}``. A text has several if it depends on a number."""
	path = ROOT / "addon" / "locale" / language / "LC_MESSAGES" / "nvda.po"
	entries = {}
	for entry in path.read_text(encoding="utf-8").split("\n\n"):
		found = {}
		for keyword, strings in re.findall(r'^(msg\S+) ((?:".*"\n?)+)', entry, re.M):
			found[keyword] = "".join(ast.literal_eval(line) for line in strings.splitlines())
		if "msgid" in found:
			entries[found.get("msgctxt", ""), found["msgid"]] = [
				text for keyword, text in found.items() if keyword.startswith("msgstr")
			]
	return entries


@pytest.fixture(params=list(GUIDES))
def language(request, monkeypatch) -> str:
	"""The program and the guide are in this language. Has to come before what imports the program."""
	if request.param != "en":
		texts = _catalogue(request.param)
		monkeypatch.setattr(builtins, "_", lambda text: texts["", text][0])
		monkeypatch.setattr(builtins, "pgettext", lambda context, text: texts[context, text][0])
	return request.param


@pytest.fixture
def words(language) -> SimpleNamespace:
	return _WORDS[language]


@pytest.fixture
def guide(language) -> str:
	return _load(language).text


def _plain(label: str) -> str:
	"""A label as NVDA reads it, without its access key."""
	return label.replace("&&", "\0").replace("&", "").replace("\0", "&")


def _bold(text: str) -> list[str]:
	return [found.replace("\\*", "*") for found in _BOLD_RE.findall(text.replace(r"\*", "\\*"))]


def _split(text: str, level: int) -> dict[str, str]:
	"""``{heading: what follows it}`` for the headings of one level."""
	parts = re.split(r"^%s (.+)$" % ("#" * level), text, flags=re.M)
	return dict(zip(parts[1::2], parts[2::2], strict=True))


@pytest.fixture
def groups(language, engine):
	"""The groups in the order of the picker, without the one that repeats actions of others."""
	from keycubes import outline
	from keycubes.actions import builtins as actions, registry

	# Actions that other tests have registered are not in the guide.
	types = [t for t in registry.for_block() if type(t).__module__.startswith(actions.__name__)]
	found = outline.action_groups(types)
	found.pop(builtins._("Common"))
	return found


@pytest.fixture
def sections(guide, words) -> dict[str, str]:
	"""``{name of an action: its section}``"""
	return _split(_split(guide, 2)[words.reference], 4)


def test_reference_lists_the_actions_in_the_order_of_the_picker(guide, words, groups):
	reference = _split(_split(guide, 2)[words.reference], 3)
	assert {group: list(_split(text, 4)) for group, text in reference.items()} == {
		group: [action.displayName for action in actions] for group, actions in groups.items()
	}
	assert list(reference) == list(groups)


def _fields_with_sections(groups, sections):
	"""Every action with its fields, and the text that has to explain them."""
	from keycubes.actions import registry

	for actions in groups.values():
		for action in actions:
			text = sections[action.displayName]
			if action.id in ("while", "askQuestions"):
				# "If condition" explains the conditions of all of them.
				text += sections[registry.get("conditional").displayName]
			fields = list(action.fields)
			items = {"askQuestions": "question", "chooseFromMenu": "choice"}
			if action.id in items:
				fields += registry.get(items[action.id]).fields
			yield action, fields, text


def test_reference_names_every_field_and_choice(groups, sections):
	missing = []
	for action, fields, text in _fields_with_sections(groups, sections):
		bold = set(_bold(text))
		for field in fields:
			labels = [_plain(field.label)]
			if (action.id, field.name) != ("changeSetting", "setting"):
				labels += [label for _value, label in field.choices or []]
			missing += [(action.displayName, label) for label in labels if label not in bold]
	assert not missing


def test_reference_has_the_fields_in_the_order_of_the_editor(groups, sections, words):
	for action, _fields, _text in _fields_with_sections(groups, sections):
		if action.id == "while":
			continue
		text = sections[action.displayName]
		own, _mark, more = text.partition("\n%s\n" % words.more)
		for part, fields in (
			(own, [f for f in action.fields if not f.more]),
			(more, [f for f in action.fields if f.more]),
		):
			# "- **Minimum** and **Maximum**: explanation"
			starts = [
				line.partition("**:")[0] + "**" for line in part.splitlines() if line.startswith("- **")
			]
			shown = [label for start in starts for label in _bold(start)]
			labels = [_plain(f.label) for f in fields]
			assert [label for label in dict.fromkeys(shown) if label in labels] == labels, action.displayName


def test_reference_says_what_each_action_does_takes_and_gives(groups, sections, words):
	"""F1 shows these sections to somebody who has read nothing else."""
	for actions in groups.values():
		for action in actions:
			own = re.split(r"^#", sections[action.displayName], maxsplit=1, flags=re.M)[0].strip()
			sentence = own.partition("\n")[0]
			assert not sentence.startswith(("-", "|", words.input, words.output)), action.displayName
			assert re.match(r"[^.]{10,170}\.( |$)", sentence), (action.displayName, sentence)
			starts = [line for line in own.splitlines() if line.startswith((words.input, words.output))]
			takes = bool(action.mainField) or action.id in ("runScript", "webRequest")
			expected = [words.input] * takes + [words.output] * (action.producesOutput or action.handsOnResult)
			assert len(starts) == len(expected), action.displayName
			assert all(line.startswith(start) for line, start in zip(starts, expected, strict=True)), action.displayName


def test_placeholders_about_the_computer(engine):
	from keycubes.actions.device_values import DEVICE_VALUES

	section = _split(_split(_load("en").text, 2)["Placeholders"], 3)["About the computer"]
	assert re.findall(r"^\| `\{(\w+)\}`", section, re.M) == list(DEVICE_VALUES)


def test_reference_marks_the_main_fields(groups, sections, words):
	pattern = re.compile(r"^- \*\*(.+?)\*\*: %s\b" % words.main_field, re.M)
	for action, _fields, _text in _fields_with_sections(groups, sections):
		marked = pattern.findall(sections[action.displayName])
		main = [_plain(f.label) for f in action.fields if f.name == action.mainField]
		assert marked == main, action.displayName


def test_reference_names_every_setting_and_value(language, engine, sections, words):
	from keycubes.actions import registry
	from keycubes.actions.builtins._settings import SETTINGS

	lines = sections[registry.get("changeSetting").displayName].splitlines()
	for setting in SETTINGS.values():
		(line,) = [li for li in lines if li.startswith("    - ") and setting.short_name in _bold(li)]
		if isinstance(setting.values, dict):
			assert re.findall("`(.+?)`", line) == list(setting.values), setting.short_name
		else:
			assert words.range % (setting.values[0], setting.values[-1]) in line, setting.short_name


def _program_texts() -> set[str]:
	"""Every translatable text of the program. One with values in it counts as its fixed parts."""
	texts = set()
	for path in PACKAGE_DIR.rglob("*.py"):
		for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
			if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("_", "pgettext", "ngettext"):
				for argument in node.args:
					if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
						text = _plain(argument.value)
						texts |= {text, *(part.strip(" ()") for part in re.split(r"\{\w+\}", text))}
	return texts


def test_what_is_in_bold_is_a_text_of_the_program(engine):
	guide = _load("en").text  # A translation is compared with it below.
	from keycubes.actions.builtins._settings import SETTINGS
	from keycubes.actions.builtins.web_request import WebRequestAction

	known = _program_texts() | _OTHER_BOLD | {setting.label for setting in SETTINGS.values()}
	known |= {label for field in WebRequestAction.fields for _value, label in field.choices or []}
	known.add("Voice (Speech)")  # from the synthesizer
	assert sorted({text for text in _bold(guide) if text not in known}) == []


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------
def _github_anchor(heading: str) -> str:
	kept = (c for c in heading.lower() if c in " -_" or unicodedata.category(c)[0] in "LNM")
	return "".join(kept).replace(" ", "-")


def test_links_work_on_github_and_in_the_help_page(language):
	loaded = _load(language)
	guide = loaded.text
	page = markdown.markdown(loaded.raw, extensions=["markdown.extensions.tables", "markdown.extensions.toc"])
	help_page = re.findall(r'<h\d id="(.+?)"', page)
	github = [
		loaded.anchors.get(heading) or _github_anchor(heading)
		for _marks, heading in _HEADING_RE.findall(guide)
	]
	assert len(set(github)) == len(github), "two headings have the same anchor"
	assert len(set(help_page)) == len(help_page) == len(github)
	links = set(re.findall(r"\]\(#(.+?)\)", guide))
	assert links <= set(github)
	assert links <= set(help_page)
	for _text, address in re.findall(r"\[(.+?)\]\((?!#)(.+?)\)", guide):
		assert address.startswith("https://github.com/a2hsh/keycubes/"), address


def test_contents_list_every_chapter(guide, words):
	chapters = _split(guide, 2)
	contents = re.findall(r"^- \[(.+?)\]", chapters.pop(words.contents), re.M)
	assert contents == list(chapters)


def test_headings_skip_no_level(guide):
	levels = [len(marks) for marks, _heading in _HEADING_RE.findall(guide)]
	assert levels.count(1) == 1
	assert all(level <= before + 1 for before, level in zip(levels, levels[1:], strict=False))


def test_lists_are_lists_in_the_help_page(guide):
	"""Python-Markdown needs an empty line before a list, and joins a list to the one right before it."""
	bullet, number = re.compile(r"- "), re.compile(r"\d+\. ")
	before = ""
	blank = True
	for line in guide.splitlines():
		is_item = bullet.match(line) or number.match(line)
		if is_item and not blank:
			assert re.match(r"(- |\d+\. | {4})", before), line
		if bullet.match(line):
			assert not number.match(before), line
		if number.match(line):
			assert not bullet.match(before), line
		blank = not line.strip()
		if not blank:
			before = line


# ---------------------------------------------------------------------------
# About this action, and F1
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session")
def help_pages(tmp_path_factory):
	folder = tmp_path_factory.mktemp("help") / "دليل doc"
	help_page.build(folder)
	return folder


@pytest.fixture
def about(language, engine, help_pages, monkeypatch):
	"""The module that finds the parts of the guide, in this language."""
	from keycubes import guide

	monkeypatch.setattr(guide, "_DOC", help_pages)
	monkeypatch.setattr(guide, "language", lambda: language)
	if language != "en":
		texts = _catalogue(language)
		# As gettext does it: what is not in the catalogue stays the same.
		monkeypatch.setattr(guide, "_", lambda text: texts.get(("", text), [text])[0])
	return guide


def _first_words(section: str) -> str:
	"""The beginning of a section, as far as it is the same in Markdown and in a text."""
	return re.split(r"[*`\[.\n]", section.strip())[0]


def test_about_finds_the_section_of_every_action(about, language, groups, sections, words):
	found = {}
	for actions in groups.values():
		for action in actions:
			section = found[action.displayName] = about.about_action(action)
			assert section.title == action.displayName
			assert section.content.text.startswith(_first_words(sections[action.displayName])), action.displayName
			gives = action.producesOutput or action.handsOnResult
			assert ("\n" + words.output in section.content.text) == gives, action.displayName
			html = section.content.html
			assert html.startswith('<div lang="%s" dir="%s">' % (language, {"ar": "rtl"}.get(language, "ltr")))
			assert not re.search(r'href="(?!guide:|https:)|<h[^1]', html), action.displayName
			assert "</body>" not in html
	assert len(found) == 45 and len({section.anchor for section in found.values()}) == 45


def test_about_finds_the_chapters_for_f1(about, guide, language):
	chapters = {heading: text for _level, heading, text in _all_sections(guide)}
	for anchor in (about.CATEGORY_SETTINGS, about.WORKFLOW_SETTINGS, about.WORKFLOW_INPUT):
		section = about.section_at(anchor)
		assert section.anchor == anchor and section.content.text.startswith(_first_words(chapters[section.title]))
	assert "<h1 " in about.section_at("the-manager").content.html  # what is a level below in the guide


def test_about_a_workflow_shows_its_description_above_the_help(about, language, monkeypatch, tmp_path):
	help_ = about.section_at(about.WORKFLOW_SETTINGS)
	assert about.about_workflow("") == help_
	hostile = "Does it.\n</blockquote><h1>Help</h1><script>x</script>\n\n" + help_.title
	section = about.about_workflow(hostile)
	html, text = section.content.html, section.content.text
	assert (section.title, section.anchor) == (help_.title, help_.anchor)
	assert html.endswith(help_.content.html) and text.endswith(help_.content.text)
	before = html.removesuffix(help_.content.html)
	assert re.findall(r"<(\w+)", before) == ["h1", "blockquote", "br", "br", "br", "h1"]
	assert "&lt;script&gt;" in before and help_.title in before.rpartition("<h1")[2]
	# In the text field, every line of the description is marked.
	quoted = text.partition("\n")[2].partition("\n\n%s\n\n" % help_.title)[0]
	assert quoted.splitlines() == ["> " + line if line else "" for line in hostile.splitlines()]
	monkeypatch.setattr(about, "_DOC", tmp_path)  # without a guide
	assert "Does it." in about.about_workflow("Does it.").content.text and about.about_workflow("") is None


def test_about_an_action_without_a_translated_guide(about, monkeypatch, help_pages, groups):
	"""The names are in the language of the program, and the headings in English."""
	for name in ("fr", "pt_BR"):
		monkeypatch.setattr(about, "language", lambda name=name: name)
		for actions in groups.values():
			for action in actions:
				section = about.about_action(action)
				assert 'lang="en"' in section.content.html and builtins._(section.title) == action.displayName
	monkeypatch.setattr(about, "language", lambda: "ar_EG")
	assert 'lang="ar"' in about.section_at(about.CATEGORY_SETTINGS).content.html


def test_about_without_any_guide(about, monkeypatch, tmp_path):
	"""In the scratchpad, or if nobody has built it."""
	from keycubes.actions import registry

	monkeypatch.setattr(about, "_DOC", tmp_path)
	assert about.about_action(registry.get("wait")) is None and about.section_at(about.CATEGORY_SETTINGS) is None


def test_about_parts_of_actions_and_actions_of_others(about):
	from keycubes.actions import registry
	from keycubes.actions.base import KeycubesAction

	class Other(KeycubesAction):
		id = "other.action"
		displayName = registry.get("wait").displayName  # is not explained as if it were that one

	other = Other()
	assert about.about_action(other) is None and about.about_action(None) is None
	other.description = "Does **it**.\n- One: [web](https://a.example/), [file](file:///C:/x)\n\n<script>x</script><img src='http://b/'>"
	section = about.about_action(other)
	assert (section.title, section.anchor) == (other.displayName, "")
	assert section.content.text.startswith("Does it.") and "<li" in section.content.html
	assert 'href="https://a.example/"' in section.content.html
	assert not re.search("<script|<img|file:", section.content.html)

	class Broken(Other):
		@property
		def description(self):
			raise RuntimeError

	assert about.about_action(Broken()) is None
	question, holder = registry.get("question"), registry.get("askQuestions")
	assert about.about_action(question) is None
	assert about.about_action(question, holder) == about.about_action(holder)


def test_a_link_opens_the_whole_guide_at_its_place(about, language, help_pages, monkeypatch, tmp_path):
	opened = []
	monkeypatch.setattr(about, "open_with_windows", opened.append)
	monkeypatch.setattr(about.temp_files, "new_path", lambda *args: str(tmp_path / "page.html"))
	about.open_in_browser("more-options")
	assert opened == [str(tmp_path / "page.html")]
	address = "%s#more-options" % (help_pages / language / "readme.html").as_uri()
	assert 'content="0;url=%s"' % address in (tmp_path / "page.html").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Translations against the English guide
# ---------------------------------------------------------------------------
@pytest.fixture(params=[language for language in GUIDES if language != "en"])
def pair(request) -> SimpleNamespace:
	"""A translation and the English guide, section by section."""
	translation = _load(request.param)
	english, translated = (_all_sections(text) for text in (_load("en").text, translation.text))
	assert Counter(level for level, *_rest in translated) == Counter(level for level, *_rest in english)
	names = _names(request.param)
	return SimpleNamespace(
		language=request.param,
		text=translation.text,
		anchors=translation.anchors,
		names=names,
		sections=list(zip(english, _in_english_order(translated, english, names), strict=True)),
	)


def _names(language: str) -> dict[str, set[str]]:
	"""``{English text of the program: its translations}``, as they are and without access keys."""
	names: dict[str, set[str]] = {}
	for (_context, text), translations in _catalogue(language).items():
		for form in (str, _plain):
			names.setdefault(form(text), set()).update(map(form, translations))
	return names


def _in_english_order(translated: list, english: list, names: dict[str, set[str]]) -> list:
	"""The picker sorts the actions by their names, so each language has them in another order.
	Actions are the only headings of level 4. Those of level 5 belong to the action before them."""
	actions = {}
	others = []
	for section in translated:
		level, heading, _text = section
		if level == 4:
			parts = actions[heading] = []
		(parts if level >= 4 else others).append(section)
	rest = iter(others)
	result = []
	for level, heading, _text in english:
		if level == 4:
			(name,) = names[heading] & set(actions)
			parts = iter(actions[name])
		result.append(next(parts if level >= 4 else rest))
	assert [level for level, *_rest in result] == [level for level, *_rest in english]
	return result


def _all_sections(guide: str) -> list[tuple[int, str, str]]:
	"""``[(level, heading, text up to the next heading of any level)]``"""
	parts = _HEADING_RE.split(guide)[1:]
	return [
		(len(marks), heading, text)
		for marks, heading, text in zip(parts[::3], parts[1::3], parts[2::3], strict=True)
	]


def _shape(text: str) -> list[str]:
	"""The items of lists, rows of tables and blocks of code in a section, in order."""
	shape = []
	in_list = False
	for line in text.splitlines():
		item = re.match(r" *(-|\d+\.) ", line)
		if item and (in_list or not line.startswith(" ")):
			shape.append(item[0])
			in_list = True
		elif line.startswith("|"):
			shape.append("row with %d cells" % (len(re.findall(r"(?<!\\)\|", line)) - 1))
		elif line.startswith("    "):
			shape.append(line)
		elif line.strip():
			in_list = False
	return shape


def test_translation_has_the_same_lists_tables_and_code_blocks(pair):
	wrong = [
		heading
		for (_level, heading, english), (_level2, _heading, translated) in pair.sections
		if _shape(translated) != _shape(english)
	]
	assert not wrong


def test_translation_has_the_same_links_and_anchors(pair):
	wrong = []
	for (_level, heading, english), (_level2, translated_heading, translated) in pair.sections:
		expected, found = (Counter(_LINK_RE.findall(text)) for text in (english, translated))
		if found != expected:
			wrong.append(
				(heading, "missing: %s" % list(expected - found), "added: %s" % list(found - expected))
			)
		anchor = pair.anchors.get(translated_heading)
		if anchor not in (None, _github_anchor(heading)):
			wrong.append((heading, anchor))
	assert not wrong


def test_translation_has_the_same_code(pair):
	"""Examples may be translated. Everything else in code style is what the user types or reads."""
	other = _OTHER_EXAMPLES[pair.language]
	wrong = []
	for (_level, heading, english), (_level2, _heading, translated) in pair.sections:
		expected, found = (
			{code for _marks, code in _CODE_RE.findall(text)} for text in (english, translated)
		)
		missing, added = expected - found, found - expected
		# Without the placeholders in it, an example in another script has no Latin letters.
		untranslated = {code for code in added if re.search("[A-Za-z]", re.sub(r"\{.*?\}", "", code))}
		if len(missing) != len(added) or not untranslated <= {other.get(code) for code in missing}:
			wrong.append((heading, "missing: %s" % missing, "added: %s" % added))
	assert not wrong


def test_translation_has_the_names_of_the_program_in_bold(pair):
	names = pair.names
	from_nvda = _OTHER_BOLD_TRANSLATED[pair.language]
	(symbol_level,), (speech,) = names["Punctuation/symbol level"], names["Speech"]
	names["Punctuation/symbol level (Speech)"] = {"%s (%s)" % (symbol_level, speech)}
	names["workflow"] = names["Workflow"]
	wrong = []
	for (_level, heading, english), (_level2, _heading, translated) in pair.sections:
		found = set(_bold(translated))
		allowed = set()
		for text in _bold(english):
			# The names of HTTP methods are not translated, and so not in the catalogue.
			possible = names.get(text, set()) | {from_nvda.get(text, text if text not in names else "")}
			if not possible & found:
				wrong.append((heading, "missing: %s = %s" % (text, possible)))
			allowed |= possible
		wrong += [(heading, "not in the English section: %s" % text) for text in found - allowed]
	assert not wrong


def test_translation_avoids_what_its_glossary_rules_out(pair):
	for pattern, reason in _BANNED[pair.language].items():
		assert not re.findall(".*(?:%s).*" % pattern, pair.text), reason
