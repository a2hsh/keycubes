"""Text, data, condition, dialog and keyboard actions."""

import datetime
import re
import sys
import threading
import time
import types

import pytest

from keycubes_helpers import action, at_most


@pytest.fixture
def output(nvda, engine):
	"""Run one action with piped input; returns its output, raising its errors."""
	from keycubes.actions import registry

	def _output(type_, piped="", **params):
		state = engine._RunState(engine.read_focus())
		ctx = engine.ActionContext(state, action(type_, **params), piped, 0)
		_output.variables = state.variables
		return registry.get(type_).run(ctx, params, piped)

	return _output


@pytest.mark.parametrize(
	("operation", "text", "expected"),
	[
		("slug", "Crème Brûlée 2", "creme-brulee-2"),
		("slug", "إمكانية الوصول", "إمكانية-الوصول"),
		("snake", "helloWorld again", "hello_world_again"),
		("title", "don't STOP", "Don't Stop"),
		("stripPunct", "مَرْحَبًا، world!", "مَرْحَبًا world"),
		("stripDiacritics", "أَحْمَد é", "أحمد e"),
		("stripHtml", "<p>a &amp; b</p>", "a & b"),
		("arabicTashkeel", "مَرْحَبًــا أَهْلًا", "مرحبا أهلا"),
		("arabicUnify", "إلى مَدْرَسَةٍ", "الي مدرسه"),
		("arabicToLatin", "سَلام 1", "salAm 1"),
		("arabicFromLatin", "salAm 1", "سَلام 1"),
		("stripNonPrint", "100\u00a0SAR\u200f می\u200cخواهم\x07", "100 SAR می\u200cخواهم"),
		("jsonEscape", 'قال "نعم"', '"قال \\"نعم\\""'),
	],
)
def test_transform(output, operation, text, expected):
	assert output("transformText", text, operation=operation) == expected


@pytest.mark.parametrize(
	("text", "expected"),
	[
		("", 0),
		("a" * 280, 280),
		("مرحبًا بكم", 10),  # Arabic letters and vowel marks count once
		("e\u0301", 1),  # as é
		("a\r\nb", 3),
		("\u201cHi\u201d \u2013 ok\u2026", 11),  # quotation marks and dash once, but the ellipsis twice
		("日本", 4),
		("€", 2),
		("see https://example.com/a/long/path?with=a&query=1#and-more.", 28),  # not the last period
		("http://example.com", 23),
		("example.com and sub.example.co.uk/x", 23 + 5 + 23),
		("(https://example.com/a_(b))", 25),
		("https://موقع.السعودية", 23),
		("me@example.com", 14),
		("#example.com", 12),
		("e.g. this, 3.14, setup.exe", 26),
		("https://example.com/صفحة", 23 + 4),  # X ends the link at the Arabic letters
		("https://localhost", 17),
	],
)
def test_length_of_a_post(output, text, expected):
	assert output("transformText", text, operation="postLength") == str(expected)


@pytest.mark.parametrize(
	"emoji",
	[
		"\U0001f600",
		"\u2764",
		"\u2764\ufe0f",  # heart with a variation selector
		"\u260e\ufe0e",
		"\U0001f44d\U0001f3fd",  # with a skin tone
		"\U0001f1f8\U0001f1e6",  # a flag
		"\U0001f3f4\U000e0067\U000e0062\U000e0073\U000e0063\U000e0074\U000e007f",  # Scotland
		"1\ufe0f\u20e3",
		"\U0001f468\u200d\U0001f469\u200d\U0001f467\u200d\U0001f466",  # a family
		"\U0001f469\U0001f3fd\u200d\U0001f4bb",
		"\U0001f3f3\ufe0f\u200d\U0001f308",
		"\U0001f937\U0001f3fb\u200d\u2640\ufe0f",
		"\u00a9\ufe0f",
	],
)
def test_an_emoji_counts_two_in_a_post(output, emoji):
	assert output("transformText", emoji, operation="postLength") == "2"
	assert output("transformText", "a" + emoji * 3 + "b", operation="postLength") == "8"


def test_length_of_a_post_for_other_signs(output):
	assert output("transformText", "\u00a9 1", operation="postLength") == "3"  # not an emoji by itself
	assert output("transformText", "\U0001f1f8", operation="postLength") == "2"  # half a flag


@pytest.mark.parametrize("part", ["a", "a-", "\u00e9a", "a.", "http://a.", "a.com/(", "a.com/.", "\u200d\u2764", "?&"])
def test_a_long_text_is_measured_quickly(output, part):
	started = time.monotonic()
	output("transformText", part * 50000, operation="postLength")
	assert time.monotonic() - started < at_most(2)


def test_keep_last_lines(output):
	assert output("transformText", "a\nb\nc", operation="lastLines", value="2") == "b\nc"
	assert output("transformText", "a\nb\nc", operation="lastLines", value="0") == ""
	assert output("transformText", "a", operation="lastLines", value="5") == "a"


@pytest.mark.parametrize("operation", ["regex", "extract"])
def test_bad_pattern_is_an_error(output, operation):
	with pytest.raises(ValueError, match="regular expression is not valid"):
		output("transformText", "x", operation=operation, find="(")


def test_days_until_counts_calendar_days(output):
	tomorrow = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
	assert output("dateTime", tomorrow, mode="until", unit="days") == "1"
	assert int(output("dateTime", "2020-01-01T00:00:00Z", mode="until", unit="hours")) < 0


def test_time_until_a_time_of_day(output):
	"""It is the next one, found in a text too, and the time zone of a date counts."""
	now = datetime.datetime.now()

	def until(moment, mode="untilInWords", **params):
		return output("dateTime", moment, mode=mode, **params)

	soon, earlier = now + datetime.timedelta(minutes=90), now - datetime.timedelta(minutes=90)
	assert until("Asr {:%H:%M}".format(soon)) in ("1 hour, 29 minutes", "1 hour, 30 minutes")
	assert until("{:%H:%M}:59".format(soon)[:5], "until", unit="minutes") in ("88", "89", "90")
	assert re.fullmatch("22 hours, (29|30|31) minutes", until("{:%H:%M}".format(earlier)))
	assert until("{:%H:%M}".format(datetime.datetime.now())) in ("0 seconds", "23 hours, 59 minutes", "1 day")
	utc = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=3, hours=1, seconds=5)
	assert until(utc.isoformat()) == "3 days, 1 hour, 1 minute"
	assert until("2020-01-01") == "0 seconds"
	assert re.fullmatch(r"(\d|1[01]) seconds?", until((now + datetime.timedelta(seconds=11)).isoformat()))


@pytest.mark.parametrize("text", ["tomorrow", "", "25:00", "12:75", "17", "1:234"])
def test_no_date(output, text):
	for mode in ("until", "untilInWords"):
		with pytest.raises(ValueError, match="not a date such as"):
			output("dateTime", text, mode=mode)


# -- waiting and stopping -----------------------------------------------------
@pytest.mark.parametrize(
	("params", "seconds"),
	[
		({}, 5),
		({"length": 1500, "unit": "milliseconds"}, 1.5),
		({"length": "2", "unit": "seconds"}, 2),
		({"length": "{length}", "unit": "minutes"}, 90),
		({"length": 24 * 60, "unit": "minutes"}, 86400),
	],
)
def test_wait(engine, monkeypatch, params, seconds):
	from keycubes.actions import registry
	from keycubes.actions.base import all_params
	from keycubes.model import Action

	waited = []
	monkeypatch.setattr(engine.ActionContext, "sleep", lambda ctx, length: waited.append(length))
	state = engine._RunState()
	state.variables["length"] = "١٫٥"
	wait = registry.get("wait")
	wait.run(engine.ActionContext(state, Action(type="wait"), "", 0), all_params(wait, params), "")
	assert waited == [pytest.approx(seconds)]


@pytest.mark.parametrize("length", ["", "ten", "-1", "1441", "{nothing}"])
def test_no_time_to_wait(output, length):
	with pytest.raises(ValueError, match="at most 24 hours"):
		output("wait", length=length, unit="minutes")


def test_stopping_with_a_message(run):
	stop = action("stopWorkflow", message="{previous}, enough")
	assert run([action("setVariable", name="x", value="One"), stop, action("announce", message="never")])[1:] == [
		"One, enough",
		"Test done",
	]
	assert run([action("setVariable", name="x", value="One"), action("stopWorkflow")])[-1] == "Test done"





def test_adding_to_the_clipboard(output, nvda):
	for there, result in (("old", "old\nnew"), ("old\r\n", "old\r\nnew"), ("", "new")):
		nvda.clipboard = there
		assert output("clipboard", "new", mode="append") is None and nvda.clipboard == result


@pytest.mark.parametrize("mode", ["set", "append"])
@pytest.mark.parametrize("text", ["", "{nothing}"])
def test_nothing_to_copy_leaves_the_clipboard_alone(output, nvda, monkeypatch, engine, mode, text):
	"""Files or a picture may be there."""
	monkeypatch.setattr(engine, "_write_clipboard", lambda text: pytest.fail("it was changed"))
	nvda.clipboard = "old"
	with pytest.raises(RuntimeError, match="There is no text to copy"):
		output("clipboard", "", mode=mode, text=text and "{selectedText}")
	assert nvda.clipboard == "old"


def test_an_empty_result_is_nothing_to_copy(run, nvda):
	nvda.clipboard = "old"
	empty = action("transformText", text="{selectedText}", operation="upper")
	spoken = run([empty, action("clipboard", mode="set", text=""), action("announce", message="after")])
	assert "There is no text to copy" in spoken[-1] and nvda.clipboard == "old"


def test_counting_words(output):
	assert output("transformText", " one two\nثلاثة ", operation="countWords") == "3"
	assert output("transformText", "", operation="countWords") == "0"


def test_clearing_the_clipboard(output, nvda):
	from keycubes.actions import registry

	nvda.clipboard = "old"
	assert output("clipboard", "", mode="clear", text="ignored") is None
	assert nvda.clipboard == ""
	assert registry.get("clipboard").form_state({"mode": "clear"}).disabled == {"text", "inputFrom", "outputTo"}


def test_replace_needs_something_to_find(output):
	with pytest.raises(ValueError, match='"Find" is empty'):
		output("transformText", "abc", operation="replace", find="{unknown}", value="-")


def test_url_safe_base64(output):
	import base64

	encoded = base64.urlsafe_b64encode("سؤال؟>>".encode()).decode().rstrip("=")
	assert output("encode", encoded, mode="b64dec") == "سؤال؟>>"
	with pytest.raises(ValueError):
		output("encode", "not base64!", mode="b64dec")


def test_decode_error_is_understandable(output):
	with pytest.raises(ValueError, match="not valid for this kind of decoding"):
		output("encode", "zz", mode="hexdec")


# -- conditions -------------------------------------------------------------


def _branch(run, nvda, piped="", **condition):
	"""Which branch an If takes, seen through a global variable."""
	from keycubes import state

	check = action("conditional", **condition)
	check.inputFrom = "clipboard"
	nvda.clipboard = piped
	check.children = {
		"then": [action("setVariable", name="b", remember=True, value="then")],
		"else": [action("setVariable", name="b", remember=True, value="else")],
	}
	run([check])
	return state.get("b")


@pytest.mark.parametrize(
	("piped", "op", "value", "branch"),
	[
		("hello", "contains", "ell", "then"),
		("1,500", "gt", "1000", "then"),
		("85%", "lt", "90", "then"),
		("x", "gt", "1", "else"),
		("", "isEmpty", "", "then"),
	],
)
def test_if_on_pipe_input(run, nvda, piped, op, value, branch):
	assert _branch(run, nvda, piped, subject="input", op=op, value=value) == branch


def test_if_sees_the_current_window(run, nvda):
	from keycubes import state

	pause = action("wait", length=50, unit="milliseconds")
	check = action("conditional", subject="focusedApp", op="equals", value="winword")
	check.children = {"then": [action("setVariable", name="seen", remember=True, value="yes")]}
	nvda.queue.put((lambda: setattr(nvda, "app", "winword"), (), {}))
	run([pause, check])
	assert state.get("seen") == "yes"


def test_while_sees_its_input_change(run, nvda):
	from keycubes import state

	loop = action("while", subject="input", op="isNotEmpty")
	loop.inputFrom = "clipboard"
	nvda.clipboard = "text"
	clear = action("clipboard", mode="clear")  # a blank field would mean the previous result
	loop.children = {"body": [action("setVariable", name="passes", remember=True, operation="add"), clear]}
	run([loop])
	assert state.get("passes") == "1"


@pytest.mark.parametrize(("ends_after", "spoken"), [(3, "after"), (4, "Error in While condition, repeat: ")])
def test_a_condition_that_stays_true(run, nvda, monkeypatch, ends_after, spoken):
	"""The last round may be the one that changes the condition."""
	from keycubes.actions.builtins import while_loop

	monkeypatch.setattr(while_loop, "MAX_ROUNDS", 3)
	loop = action("while", subject="custom", expr="{n}", op="notEquals", value=str(ends_after))
	loop.children = {"body": [action("setVariable", name="n", operation="add", value="1")]}
	run([loop, action("announce", message="after")], onStart=[], onFinish=[])
	assert len(nvda.spoken) == 1 and nvda.spoken[0].startswith(spoken)
	assert spoken == "after" or nvda.spoken[0].endswith("still true after 3 rounds.")


def test_disabled_fields_have_no_effect(run, nvda):
	announce = action("announce", message="stale text")
	announce.inputFrom = "previous"  # and the pipe is empty
	assert "stale text" not in run([announce])


# -- dialogs ----------------------------------------------------------------


def test_prompt_feeds_the_pipe(run, dialogs):
	later = action("announce")
	later.inputFrom = "previous"
	assert "typed" in run([action("askQuestion", question="?"), later])
	assert dialogs.events == ["pre", "shown", "post", "destroyed"]


@pytest.mark.parametrize("kind", ["text", "multiline", "list", "yesNo", "file", "folder", "password"])
def test_cancelling_a_question_ends_the_workflow_quietly(run, dialogs, kind):
	dialogs.answer = 5101
	asked = action("askQuestion", question="?", kind=kind, items="a\nb")
	assert run([asked, action("announce", message="after")]) == ["Running Test"]
	assert dialogs.events[-1] == "destroyed"


def test_choosing_from_a_list(run, dialogs):
	asked = action("askQuestion", question="?", kind="list", items="a\n\nb", default="b", varName="x")
	assert "b, b" in run([asked, action("announce", message="{previous}, {x}")])
	assert dialogs.question.default == "b"


def test_the_items_can_be_the_previous_result(run, nvda, dialogs):
	made = action("setVariable", name="x", value="{date}\nfound")
	nvda.clipboard = "{x}"
	copied = action("askQuestion", question="Which {x}?", kind="list")
	copied.inputFrom = "clipboard"
	dialogs.index = 0
	assert "{x}" in run([made, copied, action("announce")])  # what comes from elsewhere is not filled in again
	dialogs.index = 1
	assert "found" in run([made, action("askQuestion", question="?", kind="list"), action("announce")])


def test_a_result_is_never_taken_for_the_question(run, dialogs):
	"""Only a list works on the previous result."""
	made = action("setVariable", name="x", value="a\nb")
	assert "typed" in run([made, action("askQuestion", question="?", items="old"), action("announce")])
	assert dialogs.question.items == [] and dialogs.texts == ("", "?")


@pytest.mark.parametrize(
	("params", "message"),
	[
		({"question": "{nothing}"}, 'The field "Question" is empty.'),
		({"question": "?", "kind": "list"}, 'The field "Items, one per line" is blank'),
		({"question": "?", "kind": "list", "items": "{nothing}"}, "The question ? has no items to choose from."),
		({"question": "?", "kind": "color"}, "unknown option: color"),
	],
)
def test_questions_that_cannot_be_asked(run, dialogs, params, message):
	assert message in run([action("askQuestion", **params)])[-1]
	assert not dialogs.events


@pytest.mark.parametrize("kind", ["text", "list"])
def test_the_question_is_the_title(run, dialogs, kind):
	run([action("askQuestion", question="What now?", kind=kind, items="a\nb")])
	assert dialogs.texts == ("", "What now?")


@pytest.mark.parametrize("question", ["One\ntwo", "long " * 30])
def test_a_long_question_stays_in_the_dialog(run, dialogs, question):
	run([action("askQuestion", question=question)])
	assert dialogs.texts == (question.strip(), "Test")


def test_yes_or_no(run, dialogs):
	asked = action("askQuestion", question="Move?", kind="yesNo", varName="x", default="old")
	check = action("conditional", subject="previous", op="equals", value="yes")
	check.children = {"then": [action("announce", message="moved, {x}")], "else": [action("announce", message="kept, {x}")]}
	dialogs.answer = 5103
	assert "moved, yes" in run([asked, check])
	assert dialogs.texts == ("Move?", "Test")  # the question is the text, and the workflow the title
	dialogs.answer = 5104
	assert "kept, no" in run([asked, check])


def test_a_message_after_a_dialog_waits_for_the_focus_and_interrupts(run, nvda, dialogs):
	"""NVDA stops speaking when it notices the focus, a moment after Windows moved it."""
	import eventHandler

	pending = iter([True] * 5)
	eventHandler.isPendingEvents = lambda name: next(pending, None) is not None and not nvda.interrupting
	run([action("askQuestion", question="?"), action("announce", message="first"), action("announce", message="second")])
	assert next(pending, None) is None  # it did wait
	assert nvda.interrupting == ["first"]


def test_a_message_without_a_dialog_does_not_interrupt(run, nvda):
	run([action("announce", message="hello")])
	assert nvda.interrupting == []


def test_when_a_message_interrupts_nvda(run, nvda, dialogs):
	"""A message that waits after a dialog must not be overtaken by the next one."""
	question = action("askQuestion", question="?")
	messages = [action("announce", message=str(n)) for n in range(4)]
	messages[0].params["whenSpeaking"] = "wait"
	messages[2].params["whenSpeaking"] = "interrupt"
	spoken = run([question, *messages])
	assert [text for text in spoken if text.isdigit()] == ["0", "1", "2", "3"]
	assert nvda.interrupting == ["2"]


@pytest.mark.parametrize(
	("mode", "alone", "after_dialog"),
	[(None, "normal", "now"), ("auto", "normal", "now"), ("wait", "normal", "normal"), ("interrupt", "now", "now")],
)
def test_when_a_message_with_a_rate_interrupts_nvda(run, nvda, dialogs, monkeypatch, mode, alone, after_dialog):
	"""Such a message goes to speech.speak and not to ui.message."""
	priorities = []
	speech = sys.modules["speech"]
	speech.speak = lambda sequence, priority: priorities.append(priority)
	sys.modules["speech.priorities"].Spri.NORMAL = "normal"
	commands = {name: lambda *args, **kwargs: None for name in ("LangChangeCommand", "RateCommand", "VolumeCommand")}
	monkeypatch.setitem(sys.modules, "speech.commands", types.SimpleNamespace(**commands))
	braille = types.SimpleNamespace(handler=types.SimpleNamespace(message=lambda text: None))
	monkeypatch.setitem(sys.modules, "braille", braille)
	monkeypatch.setattr(sys.modules["config"], "conf", {"speech": {}})
	message = action("announce", message="hello", rate="150")
	if mode:
		message.params["whenSpeaking"] = mode
	run([message])
	run([action("askQuestion", question="?"), message])
	assert priorities == [alone, after_dialog]


def test_stopping_closes_an_open_dialog(nvda, engine, dialogs):
	from keycubes.model import Workflow

	dialogs.answer = None
	workflow = Workflow(name="W", actions=[action("askQuestion", question="?")])

	def stop():
		while "shown" not in dialogs.events and engine.is_running(workflow.id):
			time.sleep(0.002)
		engine.cancel_all()

	engine.run_workflow(workflow)
	threading.Thread(target=stop).start()
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	nvda.pump_until(lambda: "destroyed" in dialogs.events)


# -- NVDA and keyboard ------------------------------------------------------


def test_unknown_profile_leaves_the_current_one(output, nvda):
	import config

	activated = []
	config.conf = types.SimpleNamespace(
		listProfiles=lambda: ["Word"], manualActivateProfile=activated.append
	)
	with pytest.raises(ValueError, match="Wrod"):
		output("switchProfile", profile="Wrod")
	assert activated == []
	output("switchProfile", profile="Word")
	assert activated == ["Word"]


@pytest.mark.parametrize(
	("active", "message"),
	[
		([], "Normal configuration"),
		(["Word"], "Profile still active: Word"),
		(["Word", "Say all"], "Profile still active: Word, Say all"),
	],
)
def test_turning_off_a_profile_says_what_is_active(run, nvda, active, message):
	"""NVDA goes on with the profiles that it has activated itself, such as the one of an app."""
	import config

	profiles = [types.SimpleNamespace(name=name) for name in (None, *active, "by hand")]
	config.conf = types.SimpleNamespace(profiles=profiles, manualActivateProfile=lambda name: profiles.pop())
	assert run([action("switchProfile", profile=" ")], onStart=[], onFinish=[]) == [message]


@pytest.mark.parametrize(
	("type_id", "field", "message"),
	[
		("open", "title", "There is no window for {x}."),
		("switchProfile", "profile", "There is no configuration profile named {x}."),
	],
)
def test_messages_do_not_repeat_what_a_placeholder_stood_for(run, monkeypatch, type_id, field, message):
	import config
	from keycubes.actions.builtins import open_item

	config.conf = types.SimpleNamespace(listProfiles=list)
	monkeypatch.setattr(open_item, "find_window", lambda matches: 0)
	spoken = run([action("setVariable", name="x", value="private"), action(type_id, switch=True, **{field: "{x}"})])
	assert spoken[-1].endswith(message) and "private" not in " ".join(spoken)


def test_keystroke_does_not_depend_on_the_layout(nvda):
	import keyboardHandler
	from keycubes.actions.builtins._keystrokes import gesture_from_name

	class Gesture:
		def __init__(self, modifiers, vk, scan, extended):
			self.modifiers, self.vkCode, self.isExtended = modifiers, vk, extended

		@classmethod
		def fromName(cls, name):
			if name != "control":
				raise LookupError(name)  # what an Arabic layout does with "s"
			return cls([], 0x11, 0, False)

	keyboardHandler.KeyboardInputGesture = Gesture
	gesture = gesture_from_name("control+s")
	assert (gesture.modifiers, gesture.vkCode) == ([(0x11, False)], 0x53)
	with pytest.raises(ValueError, match="does not know these keys"):
		gesture_from_name("control+nonsense")


def test_markdown_tables_and_nested_lists(output):
	pytest.importorskip("markdown")
	assert "<table>" in output("transformText", "|a|b|\n|-|-|\n|1|2|", operation="markdownToHtml")
	assert output("transformText", "- a\n    - b", operation="markdownToHtml").count("<ul>") == 2


def test_every_action_declares_a_usable_form(nvda, engine):
	"""form_state must cope with every choice, and choices must have a valid default."""
	from keycubes.actions import registry
	from keycubes.actions.base import effective_state

	for item in registry.all():
		values = {f.name: f.default for f in item.fields}
		values.update(inputFrom="none", outputTo="none", waitUntilFinished=True)
		names = {*values, "timeout"}
		for field in item.fields:
			if field.kind == "choice":
				assert field.default in [v for v, _label in field.choices], (item.id, field.name)
			for value, _label in field.choices or [(field.default, "")]:
				state = effective_state(item, {**values, field.name: value})
				assert state.disabled <= names and state.literal <= names, item.id


# -- Transform text: Replace using a list -----------------------------------
_TYPES = "pdf, docx = Documents\n\n  JPG,png=Images  \npdf = Never\n"


@pytest.mark.parametrize(
	("text", "entries", "expected"),
	[
		("docx", _TYPES, "Documents"),
		(" PDF\n", _TYPES, "Documents"),  # the first entry counts
		("jpg", _TYPES, "Images"),
		("mp3", _TYPES, "mp3"),
		("pdf, docx", _TYPES, "Documents"),
		("", _TYPES, ""),
		("61", "0 = clear\n61,63 , 65 = rain", "rain"),
		("0.0", "0 = clear", "clear"),
		("0", "0.0 = clear", "clear"),
		("٦١", "61 = rain", "rain"),
		("10", "0, 1 = clear", "10"),
		("mp3", "wav، mp3 = صوت", "صوت"),
		("Riyadh, Saudi Arabia", "Riyadh, Saudi Arabia = home", "home"),
		("a=b", "a=b = sum", "sum"),
		("x", "x = a=b", "a=b"),
		("x", "x=a=b", "a=b"),
		("x", "x = a = b", "a = b"),
		("x", "x =", ""),
		("", " = nothing", "nothing"),
		("", "a, = nothing", ""),  # a comma too many is not the empty text
		("\u200fabc\u200e", "abc = found", "found"),
		("*", "* = star", "star"),  # not a pattern
		("jpg", "* = star", "jpg"),
	],
)
def test_replace_a_text_that_is_one_value(output, text, entries, expected):
	assert output("transformText", text, operation="replaceList", list=entries) == expected


@pytest.mark.parametrize(
	("text", "entries", "expected"),
	[
		# whole words, whatever is around them
		("I have a cat, a CAT and a catalogue (cat).", "cat = dog", "I have a dog, a dog and a catalogue (dog)."),
		("photo.jpg, my_jpg", "jpg = picture", "photo.picture, my_jpg"),
		("Straße, STRASSE; ΟΔΟΣ οδός", "strasse = street\nοδος = way", "street, street; way οδός"),
		("don’t say Omar's", "Omar = Ali", "don’t say Ali's"),
		("key: a=b, a = b", "a=b = sum", "key: sum, a = b"),
		("AT&T, C++ and C", "C = see\nC++ = plus\n& = and", "ATandT, plus and see"),
		# phrases, with any space between the words, and the longest first
		("New  York,\nnew\nyork and York", "York = Y\nNew York = NY", "NY,\nNY and Y"),
		("a b c d", "a b = 1\na b c x = 2\nb c d = 3", "1 c d"),
		("a b c d", "a b x = 1\nb c = 2\nc d = 3", "a 2 d"),
		("from Riyadh, Saudi Arabia", "Riyadh, Saudi Arabia = home", "from home"),
		("Riyadh or Jeddah", "Riyadh, Jeddah = city", "city or city"),
		# one pass
		("a b, b a", "a = b\nb = a", "b a, a b"),
		("a a", "a = a a", "a a a a"),
		# numbers
		("2, 2.5, -2, +2, (2), 2.0 and 2.", "2 = two", "two, 2.5, -2, two, (two), two and two."),
		("-2 and 5-2, x-2, \u22122", "-2 = minus", "minus and 5-2, x-2, minus"),
		("2% of 1,002 or 2,000 at 10:02 on 2026-02-02, v2, 2nd, .2", "2 = X", "X% of 1,002 or 2,000 at 10:02 on 2026-02-02, v2, 2nd, .2"),
		("1,500 and ١٥٠٠", "1500 = many", "many and many"),
		("61,63 و 61،63", "61 = rain\n63 = snow", "rain,snow و rain،snow"),
		# Arabic: marks make no difference, and a word with a letter attached to it is another word
		("مَرْحَبًا، يا سَـلام", "مرحبا = أهلا\nسَلام = أمان", "أهلا، يا أمان"),
		("الرياض، والرياض (الرّياض)", "الرياض = العاصمة", "العاصمة، والرياض (العاصمة)"),
		("المملكة العربية السعودية والأردن", "المملكة العربية السعودية = السعودية", "السعودية والأردن"),
		("\u200fالرياض\u200e،\u200f جدة", "الرياض، جدة = مدن", "مدن"),
		("سأل عن أحمد وآخر", "سال = x\nاحمد = y\nاخر = z", "سأل عن أحمد وآخر"),
		# languages without spaces between words
		("我爱北京大学", "北京 = Beijing\n北京大学 = PKU", "我爱PKU"),
		("東京タワー", "東京 = Tokyo ", "Tokyoタワー"),
		("ไปเชียงใหม่พรุ่งนี้ ๒๕", "เชียงใหม่ = Chiang Mai\n2 = X", "ไปChiang Maiพรุ่งนี้ ๒๕"),
		("e\u0301te\u0301 été ete", "été = summer", "summer summer ete"),
		("मेरा नाम", "नाम = name", "मेरा name"),
		# nothing in it is in the list
		("concatenate", "cat = dog", "concatenate"),
		("  \n", "a = b", "  \n"),
	],
)
def test_replace_in_a_text(output, text, entries, expected):
	assert output("transformText", text, operation="replaceList", list=entries) == expected


def test_replace_in_a_long_text(engine):
	"""In a time that grows with the length of the text and of the list, also where many values nearly fit."""
	import time

	from keycubes.actions.builtins._replacement_list import replace_by_list

	names = "\n".join("word%d, phrase number %d = r%d" % (i, i, i) for i in range(5000))
	nearly = "a " * 3000 + "b = x\n" + "a " * 2000 + "c = y"
	for text, entries, expected in (
		("The word7 and phrase number 77. " * 20_000, names, "The r7 and r77. " * 20_000),
		("a " * 300_000, nearly, None),
		("a " * 300_000 + "c", nearly, "a " * 298_000 + "y"),
	):
		looks = []
		start = time.perf_counter()
		assert replace_by_list(text, entries, str, lambda: looks.append(1)) == expected
		assert time.perf_counter() - start < at_most(15) and len(looks) > 10


def test_replace_can_be_stopped(engine):
	from keycubes.actions.builtins._replacement_list import replace_by_list

	def stopped():
		raise engine.WorkflowCancelled()

	with pytest.raises(engine.WorkflowCancelled):
		replace_by_list("a", "a = b", str, stopped)


def test_replace_if_nothing_is_in_the_list(output):
	assert output("transformText", "mp3", operation="replaceList", list=_TYPES, otherwise="Other") == "Other"
	assert output("transformText", "mp3", operation="replaceList", list=_TYPES, otherwise="{nothing}") == ""


def test_replace_using_a_list_with_placeholders(run):
	def value(name, text):
		return action("setVariable", name=name, value=text)

	def look(text, entries, otherwise=""):
		found = action("transformText", text=text, operation="replaceList", list=entries, otherwise=otherwise)
		found.outputName = "found"
		return found

	say = action("announce", message="{found}")
	names = [value("place", "Riyadh, SA = {{date}}"), value("list", "a = {{date}}\nb, c = 2")]
	spoken = run(
		[
			*names,
			look("{place}", "Jeddah, {place} = my {place}"), say,
			look("Riyadh", "Jeddah, {place} = my city", "elsewhere, not {place}"), say,
			look("c", "x = 1\n{list}\n{nothing}"), say,
			look("a", "{list}"), say,
		],
		onStart=[], onFinish=[],
	)  # fmt: skip
	# What a placeholder stands for is one value, or a whole list, and nothing in it is a placeholder.
	assert spoken == ["my Riyadh, SA = {date}", "elsewhere, not Riyadh, SA = {date}", "2", "{date}"]


def test_replace_using_an_incomplete_list(output):
	for entries in ("a = 1\n\nb", "a = 1\nx\nb"):  # also if another entry fits
		with pytest.raises(ValueError, match=r'^Line [23] of the list has no "="\.$'):
			output("transformText", "a", operation="replaceList", list=entries)
	for entries in ("", " \n"):
		with pytest.raises(ValueError, match='"List" is empty'):
			output("transformText", "a", operation="replaceList", list=entries)


def test_replace_using_a_list_in_the_editor_and_the_tree(engine):
	from keycubes import outline
	from keycubes.actions.registry import get
	from keycubes.model import Category, Store, Workflow

	transform = get("transformText")
	assert transform.form_state({"operation": "replaceList"}).disabled == {"find", "value"}
	assert transform.form_state({"operation": "upper"}).disabled == {"find", "value", "list", "otherwise"}
	look = action("transformText", text="{fileExtension}", operation="replaceList", list=_TYPES)
	look.outputName = "folder"
	store = Store(categories=[Category(name="C", workflows=[Workflow(name="W", actions=[look])])])
	assert outline.action_label(look, store) == (
		"Transform text: Replace using a list, pdf, docx = Documents…, input: {fileExtension}, stored as {folder}"
	)
	look.params["operation"] = "later"
	assert outline.action_label(look, store).startswith("Transform text: (unknown option: later)")
