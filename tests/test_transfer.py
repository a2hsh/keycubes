"""Duplicate, export and import: private values stay private, nothing starts by itself."""

import base64
import json
import time

import pytest
from conftest import PACKAGE_DIR
from keycubes_helpers import action, at_most, run_from


@pytest.fixture
def transfer(nvda):
	import keycubes.actions  # noqa: F401 - registers the built-in action types
	from keycubes import transfer

	return transfer


@pytest.fixture
def store(transfer):
	"""A workflow with a secret inside two nested blocks, and one that calls the other."""
	from keycubes.model import Category, Store, Workflow

	inner = action("repeat", mode="times")
	inner.children = {"body": [action("aiRequest", prompt="sk-secret", model="m")]}
	block = action("conditional")
	block.children = {"then": [inner]}
	main = Workflow(
		name="Main",
		enabled=True,
		shortcut="a",
		gesture="kb:alt+m",
		triggerType="interval",
		triggerParams={"minutes": 5},
		actions=[block],
	)
	category = Category(name="Work", workflows=[main])
	call = action("conditional")
	call.children = {
		"else": [action("runSubWorkflow", workflowId=main.id), run_from(category.id)],
	}
	category.workflows.append(Workflow(name="Caller", enabled=True, actions=[call]))
	return Store(categories=[category])


def _references(category):
	menu = category.workflows[1].actions[0].children["else"]
	return menu[0].params["workflowId"], menu[1].params["categoryId"]


# -- duplicate ------------------------------------------------------------------
def test_duplicate_category_points_references_at_the_copies(transfer, store):
	from keycubes.outline import CATEGORY, Node

	original = store.categories[0]
	dup, cleared = transfer.duplicate(Node(CATEGORY, original), store)
	assert cleared
	assert _references(dup) == (dup.workflows[0].id, dup.id)
	assert _references(original) == (original.workflows[0].id, original.id)
	assert dup.workflows[0].id != original.workflows[0].id


def test_duplicate_clears_keys_and_trigger_of_the_copy_only(transfer, store):
	from keycubes.outline import WORKFLOW, Node

	main, caller = store.categories[0].workflows
	dup, cleared = transfer.duplicate(Node(WORKFLOW, main), store)
	assert cleared
	assert (dup.shortcut, dup.gesture, dup.triggerType, dup.triggerParams) == (None, None, "manual", {})
	assert (main.shortcut, main.gesture, main.triggerType) == ("a", "kb:alt+m", "interval")
	assert dup.name == "Main (copy)"
	copy_of_caller, cleared = transfer.duplicate(Node(WORKFLOW, caller), store)
	assert not cleared
	# The target was not copied, so the copy still calls the same workflow.
	assert copy_of_caller.actions[0].children["else"][0].params["workflowId"] == main.id


def test_duplicates_keep_the_failure_workflow(transfer, store):
	from keycubes.outline import CATEGORY, WORKFLOW, Node

	main, caller = store.categories[0].workflows
	caller.onFailure = main.id
	dup, _cleared = transfer.duplicate(Node(CATEGORY, store.categories[0]), store)
	assert dup.workflows[1].onFailure == dup.workflows[0].id
	dup, _cleared = transfer.duplicate(Node(WORKFLOW, caller), store)
	assert dup.onFailure == main.id


def test_a_copied_action_gets_new_output_names(transfer, store):
	from keycubes.outline import ACTION, Node

	block = action("conditional")
	first, second = action("transformText", text="{total}"), action("announce", message="{total} {other} {date}")
	first.outputName = "total"
	second.inputFrom = "var:total"
	block.children = {"then": [first, second]}
	store.categories[0].workflows[0].actions.append(block)
	dup, _cleared = transfer.duplicate(Node(ACTION, block), store)
	copied, reader = dup.children["then"]
	assert copied.outputName == "total2"
	# What runs before the copied output exists still reads the original.
	assert copied.params["text"] == "{total}"
	assert (reader.params["message"], reader.inputFrom) == ("{total2} {other} {date}", "var:total2")
	assert (first.outputName, second.params["message"]) == ("total", "{total} {other} {date}")
	block.children["then"].append(copied)
	again, _cleared = transfer.duplicate(Node(ACTION, copied), store)
	assert again.outputName == "total3"


# -- export ---------------------------------------------------------------------
def _pick(value):
	return lambda candidates: [c for c in candidates if c.value == value]


def _pick_secret(candidates):
	return _pick("sk-secret")(candidates)


def test_nested_values_are_offered_with_their_context(transfer, store):
	candidates = {c.value: c for c in transfer.export_candidates(store)}
	assert (candidates["sk-secret"].field_label, candidates["sk-secret"].workflow) == ("Question", "Main")
	# Fixed options and ids are not the user's text.
	assert "times" not in candidates
	assert store.categories[0].id not in candidates


def test_a_nested_secret_does_not_reach_the_file(transfer, store, tmp_path):
	subset = transfer.subset(store, store.categories[0].workflows)
	pack = transfer.add_questions(subset, _pick_secret, lambda chosen: ["Your key?"])
	path = tmp_path / "pack.json"
	transfer.write_pack(str(path), pack)
	assert "sk-secret" not in path.read_text(encoding="utf-8")
	assert json.loads(path.read_text(encoding="utf-8"))["importQuestions"][0]["prompt"] == "Your key?"
	# The working copy keeps the real value.
	assert "sk-secret" in json.dumps(store.to_dict())


def test_cancelling_either_question_dialog_abandons_the_export(transfer, store):
	def not_reached(_chosen):
		raise AssertionError("asked after the user cancelled")

	assert transfer.add_questions(store, lambda candidates: None, not_reached) is None
	assert transfer.add_questions(store, _pick_secret, lambda chosen: None) is None
	assert transfer.add_questions(store, lambda candidates: [], not_reached).questions == []


def test_new_tokens_avoid_ones_already_in_the_text(transfer, store):
	store.categories[0].workflows[1].name = "%%q1%%"
	(question,) = transfer.add_questions(store, _pick_secret, lambda chosen: [" "]).questions
	assert (question.token, question.prompt) == ("q2", "Question")


KEY = "sk-SECRET123456"


def _store_with(*actions):
	from keycubes.model import Category, Store, Workflow

	return Store(categories=[Category(name="C", workflows=[Workflow(name="W", actions=list(actions))])])


def _pack_without(transfer, store, *values):
	return transfer.add_questions(
		store,
		lambda candidates: [c for c in candidates if c.value in values],
		lambda chosen: ["Question"] * len(chosen),
	)


def test_a_private_value_is_replaced_everywhere(transfer, tmp_path):
	extra = action("other.addon", nested={"list": ["x " + KEY]})
	extra.outputName = extra.inputFrom = "var:" + KEY
	store = _store_with(
		action("aiRequest", apiKey=KEY + " "),
		action("webRequest", url="https://e.com/?key=" + KEY, headers="Accept: a/b\nAuthorization: Bearer " + KEY),
		extra,
	)
	category = store.categories[0]
	category.name = category.workflows[0].name = "My " + KEY
	category.apps = [KEY]
	category.workflows[0].triggerParams = {"profile": KEY}
	path = tmp_path / "pack.json"
	pack = _pack_without(transfer, store, KEY)
	transfer.write_pack(str(path), pack)
	text = path.read_text(encoding="utf-8")
	assert KEY not in text and "Bearer %%q1%%" in text
	# The importer's answer goes to the same places.
	pack = transfer.read_pack(str(path))
	(imported,) = transfer.prepare_import(pack.store, {"q1": "mine"})
	assert "%%" not in json.dumps(transfer.Store(categories=[imported]).to_dict())
	assert imported.workflows[0].triggerParams == {"profile": "mine"}
	assert imported.workflows[0].actions[2].params == {"nested": {"list": ["x mine"]}}


def test_a_private_path_is_found_in_code_and_addresses(transfer, tmp_path):
	path = r"C:\Users\me & co"
	store = _store_with(
		action("open", target=path),
		action("runScript", language="python", script="open('C:\\\\Users\\\\me & co')"),
		action("webPage", url="https://e.com/?p=C%3A%5CUsers%5Cme%20%26%20co"),
	)
	_pack_without(transfer, store, path)
	assert [list(a.params.values()) for a in store.categories[0].workflows[0].actions] == [
		["%%q1%%"],
		["python", "open('%%q1%%')"],
		["https://e.com/?p=%%q1%%"],
	]


def test_the_longest_value_is_replaced_first(transfer):
	store = _store_with(action("announce", message="abcd"), action("announce", message="abcdef abcd"))
	pack = _pack_without(transfer, store, "abcd", "abcdef abcd")
	assert [a.params["message"] for a in store.categories[0].workflows[0].actions] == ["%%q1%%", "%%q2%%"]
	assert len(pack.questions) == 2


def test_a_question_that_is_no_longer_needed_is_dropped(transfer):
	store = _store_with(action("webRequest", headers="Authorization: Bearer " + KEY))
	pack = _pack_without(transfer, store, KEY, "Authorization: Bearer " + KEY)
	assert [q.token for q in pack.questions] == ["q1"]


def test_a_very_short_value_does_not_tear_words_apart(transfer, tmp_path):
	store = _store_with(action("aiRequest", model="m"), action("announce", message="my m, more"))
	pack = _pack_without(transfer, store, "m")
	assert store.categories[0].workflows[0].actions[1].params["message"] == "my %%q1%%, more"
	transfer.write_pack(str(tmp_path / "pack.json"), pack)


def test_a_value_equal_to_an_option_leaves_the_options_alone(transfer, tmp_path):
	store = _store_with(action("transformText", operation="upper", text="upper"))
	transfer.write_pack(str(tmp_path / "pack.json"), _pack_without(transfer, store, "upper"))
	assert store.categories[0].workflows[0].actions[0].params == {"operation": "upper", "text": "%%q1%%"}


def test_nothing_is_written_while_a_private_value_remains(transfer, tmp_path):
	path = tmp_path / "pack.json"
	pack = transfer.add_questions(
		_store_with(action("aiRequest", apiKey=KEY)), _pick(KEY), lambda chosen: ["Yours instead of " + KEY]
	)
	with pytest.raises(ValueError, match="private value"):
		transfer.write_pack(str(path), pack)
	pack.questions[0].prompt = "Key"
	pack.store.categories[0].workflows[0].actions[0].params[KEY] = 1
	pack.store.categories[0].workflows[0].actions.append(action("x", nested={"a" + KEY: 1}))
	with pytest.raises(ValueError, match="these workflows.*: C / W$"):
		transfer.write_pack(str(path), pack)
	assert not path.exists()


def test_an_encoded_private_value_stops_the_export(transfer, tmp_path):
	path = tmp_path / "pack.json"
	path.write_text("old")
	login = base64.b64encode(("me:" + KEY).encode()).decode()
	store = _store_with(
		action("aiRequest", apiKey=KEY),
		action("webRequest", url="https://e.com/?k=" + KEY, headers="Authorization: Basic " + login),
	)
	pack = _pack_without(transfer, store, KEY)
	with pytest.raises(transfer.ExportRefused, match="encoded") as error:
		transfer.write_pack(str(path), pack)
	assert KEY not in str(error.value) and login not in str(error.value)
	pack.store.categories[0].workflows[0].name = login
	with pytest.raises(transfer.ExportRefused, match="name hidden") as error:
		transfer.write_pack(str(path), pack)
	assert login not in str(error.value)
	assert path.read_text() == "old"
	# The login itself is offered too, and leaving it out settles the matter.
	assert login in [candidate.value for candidate in transfer.export_candidates(store)]
	store.categories[0].workflows[0].name = "W"
	transfer.write_pack(str(path), _pack_without(transfer, store, login))
	assert "%%q1%%" in path.read_text()


def test_a_failed_export_leaves_the_old_file(transfer, tmp_path):
	path = tmp_path / "pack.json"
	path.write_text("old")
	with pytest.raises(transfer.ExportRefused, match="half of an emoji"):
		transfer.write_pack(str(path), transfer.Pack(_store_with(action("announce", message="\ud83d"))))
	assert path.read_text() == "old"
	assert [p.name for p in tmp_path.iterdir() if p.is_file()] == ["pack.json"]
	with pytest.raises(OSError):
		transfer.write_pack(str(tmp_path / "none" / "pack.json"), transfer.Pack(_store_with()))


def test_a_private_value_in_a_key_is_replaced(transfer):
	store = _store_with(action("aiRequest", apiKey=KEY), action("other.addon", nested={KEY: 1}))
	_pack_without(transfer, store, KEY)
	assert store.categories[0].workflows[0].actions[1].params == {"nested": {"%%q1%%": 1}}


@pytest.mark.parametrize(
	("text", "values"),
	[
		("Accept: a/b\nAuthorization: Bearer abc123", ["abc123"]),
		("X-API-Key: abc123\nX-Other: 1", ["abc123"]),
		("Cookie: a=1; b=2", ["a=1; b=2"]),
		("Authorization: Bearer {secret:ai-key}\nAccept: a/b", []),
		("Authorization: Basic %%q1%%", []),
		('{"model": "m", "api_key": "abc123"}', ["abc123"]),
		(r'"{\"token\": \"abc123\"}"', ["abc123"]),
		("https://e.com/?page=2&access_token=abc123&x=1", ["abc123"]),
		("https://me:pass123@e.com/", ["pass123"]),
		("curl -u me:pass123 https://e.com", ["me:pass123"]),
		("curl -H 'authorization: token abc123' https://e.com", ["abc123"]),
		("Meeting at 10:30, bring the book", []),
	],
)
def test_credentials_are_found_inside_text(transfer, text, values):
	assert list(dict.fromkeys(value for _name, value in transfer._credentials(text))) == values


def test_searching_for_credentials_in_a_long_text_is_fast(transfer):
	import time

	start = time.perf_counter()
	for text in ("a" * 200000, "token " * 40000, "a-" * 100000):
		assert list(transfer._credentials(text)) == []
	assert time.perf_counter() - start < at_most(2)


def test_candidate_labels_say_what_is_listed(transfer):
	store = _store_with(action("webRequest", headers="Accept: a/b\nAuthorization: Bearer " + KEY))
	labels = [transfer.candidate_label(c) for c in transfer.export_candidates(store)]
	assert labels == ["Accept: a/b (first of 2 lines, Headers, W)", KEY + " (Authorization in Headers, W)"]


def test_missing_targets_follow_every_kind_of_reference(transfer):
	from keycubes.model import Category, Store, Workflow

	handler, deep, menu_item = Workflow(name="handler"), Workflow(name="deep"), Workflow(name="item")
	handler.actions = [action("runSubWorkflow", workflowId=deep.id)]
	menu = Category(name="Menu", workflows=[menu_item, Workflow(name="item2")])
	main = Workflow(name="main", onFailure=handler.id, actions=[run_from(menu.id)])
	store = Store(categories=[Category(name="A", workflows=[main, handler, deep, Workflow(name="unrelated")]), menu])
	names = [workflow.name for _category, workflow in transfer.missing_targets(store, [main])]
	assert names == ["handler", "deep", "item", "item2"]
	# The user has chosen what the menu holds.
	names = [workflow.name for _category, workflow in transfer.missing_targets(store, [main, menu_item])]
	assert names == ["handler", "deep"]
	main.actions[0].params["categoryId"] = "gone"
	main.onFailure = main.id
	assert transfer.missing_targets(store, [main]) == []


# -- secrets ----------------------------------------------------------------------
def _workflows(store):
	return [workflow for _category, workflow in store.iter_workflows()]


def _secret_store():
	"""Uses secrets in every way a workflow can."""
	block = action("conditional", subject="custom", expr="{secret:in-block}")
	block.children = {"else": [action("aiRequest", apiKey="{secret: AI-key }", model="m")]}
	return _store_with(
		block,
		action("webRequest", headers="Authorization: Bearer {secret:ai-key}\nX: {secret:other}"),
		action("announce", message="{{secret:escaped}} {input}"),
		action("another.addon", nested={"list": ["x {secret:nested}"]}, number=1),
		action("secret", name="read", mode="get"),
		action("secret", name="written", mode="set", value="{secret:source}"),
		action("secret", name="deleted", mode="delete"),
	)


def test_every_used_secret_is_found(transfer):
	from keycubes.outline import secret_names, secret_users

	store = _secret_store()
	read = ["in-block", "AI-key", "other", "nested", "read", "source"]
	assert secret_names(_workflows(store), reads_only=True) == read
	assert set(secret_names(_workflows(store))) == {*read, "written", "deleted"}
	assert [workflow.name for _category, workflow in secret_users(store, "ai-KEY")] == ["W"]
	assert secret_users(store, "escaped") == []


@pytest.mark.parametrize(
	"command",
	[
		"curl https://e.com -H 'X: {secret:k}'",
		"curl https://e.com -H {sec''ret:k}",
		r"curl https://e.com -H $'\x7bsecret:k}'",
		'curl ^"https://e.com^" -H ^"X: ^{sec^ret:k^}^"',
		"curl https://e.com -F 'q=\"{sec\\ret:k}\"' -F 'r=\"{secret:k}\"'",
	],
)
def test_a_secret_cannot_hide_in_a_curl_command(transfer, command):
	from keycubes.outline import secret_names

	assert secret_names(_workflows(_store_with(action("webRequest", how="curl", command=command)))) == ["k"]


def test_matching_with_the_secrets_that_exist(transfer):
	from keycubes.secret_store import Secret

	link, unrelated = Secret("AI-KEY", "app"), Secret("unrelated")
	used, missing = transfer.match_secrets(_workflows(_secret_store()), [link, Secret("written"), unrelated])
	assert [secret.name for secret in used] == ["AI-KEY", "written"]
	assert missing == ["in-block", "other", "nested", "read", "source"]


def test_using_another_secret_instead(transfer):
	from keycubes.outline import secret_names

	store = _secret_store()
	names = {"ai-key": "mine", "nested": r"back\1slash", "read": "mine", "escaped": "no"}
	transfer.rename_secrets(_workflows(store), names)
	assert set(secret_names(_workflows(store))) == {
		"in-block", "mine", "other", r"back\1slash", "source", "written", "deleted",
	}  # fmt: skip
	block, request, text, extra, read, *_rest = store.categories[0].workflows[0].actions
	assert block.children["else"][0].params["apiKey"] == "{secret:mine}"
	assert request.params["headers"] == "Authorization: Bearer {secret:mine}\nX: {secret:other}"
	assert text.params["message"] == "{{secret:escaped}} {input}"
	assert extra.params == {"nested": {"list": [r"x {secret:back\1slash}"]}, "number": 1}
	assert read.params["name"] == "mine"


def test_a_name_behind_quotes_is_read_as_the_action_reads_it(transfer):
	from keycubes.outline import secret_names

	store = _store_with(
		action("webRequest", how="curl", command="curl x.com -F 'q=\"{secret:a\\\"b}\"'"),
		action("webRequest", how="curl", command='curl ^"x.com^" -H ^"A: ^{secret:my^-key^}^"'),
	)
	assert secret_names(_workflows(store)) == ['a"b', "my-key"]


@pytest.mark.parametrize(
	("command", "new", "kept"),
	[
		("curl x.com -H 'A: {secret:k}'", "mine", False),
		("curl x.com -H 'A: {secret:k}'", "it's", True),
		("curl x.com -H \"A: {secret:k}\"", 'a"b', True),
		("curl x.com -H {secret:k}", "two words", False),
		("curl x.com -H {sec''ret:k}", "mine", True),
		('curl ^"x.com^" -H ^"A: ^{secret:k^}^"', "mine", True),
		("curl x.com -H '{secret:k}' -A {sec''ret:k}", "mine", True),
	],
)
def test_a_command_that_cannot_be_renamed_safely_stays_as_it_is(transfer, command, new, kept):
	from keycubes.outline import secret_names

	store = _store_with(action("webRequest", how="curl", command=command), action("announce", message="{secret:K} {secret:other}"))
	assert transfer.rename_secrets(_workflows(store), {"k": new}) == (["k"] if kept else [])
	first, second = store.categories[0].workflows[0].actions
	assert (first.params["command"] == command) is kept
	assert second.params["message"] == "{secret:%s} {secret:other}" % new
	assert (new in secret_names(_workflows(_store_with(first)))) is not kept


def test_a_name_that_no_placeholder_can_hold_is_not_used(transfer):
	store = _store_with(action("announce", message="{secret:k}"))
	assert transfer.rename_secrets(_workflows(store), {"k": "a:b"}) == ["k"]
	assert store.categories[0].workflows[0].actions[0].params["message"] == "{secret:k}"


def test_a_secret_in_a_key_counts_and_is_renamed(transfer):
	from keycubes.outline import secret_names

	store = _store_with(action("other.addon", nested=[{"{secret:k}": {"{secret:l}": 1}}]))
	assert secret_names(_workflows(store)) == ["k", "l"]
	assert transfer.rename_secrets(_workflows(store), {"k": "mine"}) == []
	assert secret_names(_workflows(store)) == ["mine", "l"]


def test_a_secret_in_the_answer_to_a_question_counts(transfer):
	from keycubes.outline import secret_names

	store = _store_with(action("aiRequest", apiKey="%%q1%%"), action("announce", message="{secret:%%q2%%}"))
	categories = transfer.prepare_import(store, {"q1": "{secret:a}", "q2": "b"})
	assert secret_names(categories[0].workflows) == ["a", "b"]


def test_export_keeps_secrets_and_never_offers_them(transfer, tmp_path):
	store = _store_with(
		action("aiRequest", apiKey=" {secret:ai-key}", system="Bearer {secret:it's mine}", model="secret"),
		action("secret", name="ai-key", mode="get"),
		action("announce", message="a secret {secret:ai-key} {{secret:x}}"),
		action("webRequest", headers="Token: {secret:it's mine}\nAuthorization: Bearer " + KEY),
	)
	offered = {candidate.value for candidate in transfer.export_candidates(store)}
	assert not {"{secret:ai-key}", "ai-key", "Bearer {secret:it's mine}", "it's mine}", "it"} & offered
	path = tmp_path / "pack.json"
	transfer.write_pack(str(path), _pack_without(transfer, store, "secret", KEY))
	ai, get, message, request = transfer.read_pack(str(path)).store.categories[0].workflows[0].actions
	assert ai.params == {"apiKey": " {secret:ai-key}", "system": "Bearer {secret:it's mine}", "model": "%%q1%%"}
	assert get.params == {"name": "ai-key", "mode": "get"}
	assert message.params["message"] == "a %%q1%% {secret:ai-key} {{%%q1%%:x}}"
	assert request.params["headers"] == "Token: {secret:it's mine}\nAuthorization: Bearer %%q2%%"


def test_a_private_value_in_the_name_of_a_secret_stops_the_export(transfer):
	for used in (action("announce", message="{secret:acme-key}"), action("secret", name="acme-key", mode="set")):
		store = _store_with(action("aiRequest", model="acme"), used)
		with pytest.raises(ValueError, match="secret acme-key"):
			_pack_without(transfer, store, "acme")


# -- import ---------------------------------------------------------------------
def test_workflows_that_an_import_reaches_in_the_store(transfer):
	"""References to workflows that are not in the pack stay, and the target may be here."""
	from keycubes.model import Category, Store, Workflow
	from keycubes.outline import run_by, secret_names

	deep = Workflow(name="deep", actions=[action("announce", message="{secret:hub}"), action("runScript", language="command", script="x")])
	middle = Workflow(name="middle", onFailure=deep.id)
	menu = Category(name="Menu", workflows=[Workflow(name="item")])
	own = Store(categories=[Category(name="Mine", workflows=[deep, middle, Workflow(name="unrelated")]), menu])
	pack = _store_with(action("runSubWorkflow", workflowId=middle.id), run_from(menu.id))
	pack.categories[0].workflows.append(Workflow(name="harmless"))
	powerful = transfer.powerful_imports(pack, own)
	assert [workflow.name for _category, workflow in powerful] == ["W"]
	(added,) = transfer.prepare_import(pack, {})
	existing = [workflow for _category, workflow in run_by(own, added.workflows)]
	assert [workflow.name for workflow in existing] == ["deep", "middle", "item"]
	assert secret_names(existing) == ["hub"]


def test_variables_that_an_import_can_change(transfer):
	def remember(name, **params):
		return action("setVariable", name=name, **{"value": "x", "remember": True, **params})

	own = _store_with(
		action("announce", message="{global:notesPath} {notes}"), remember("visits", operation="add"), remember("note for {focusedApp}"),
		action("openAddOn", list=["{global:inside}"]),
	)  # fmt: skip
	for changes, named in (
		([remember("notesPath")], ["notesPath"]),
		([remember("visits", operation="delete", remember=False)], ["visits"]),
		([remember("notesPath", remember=False), remember("notes"), action("announce", message="{global:visits}")], []),
		([remember("note for word"), remember("inside")], ["inside", "note for {focusedApp}"]),
		([remember("no{x}")], ["notesPath", "note for {focusedApp}"]),
		([remember("{x}")], ["notesPath", "inside", "visits", "note for {focusedApp}"]),
	):
		assert transfer.changed_variables(_store_with(*changes), own) == named


def test_an_id_in_a_pack_that_is_also_in_the_store_means_the_one_in_the_pack(transfer, store):
	from keycubes.outline import run_by

	store.categories[0].workflows[0].actions = [action("runScript", language="python", script="1")]
	pack = transfer.parse_pack(json.loads(json.dumps(store.to_dict())))
	pack.store.categories[0].workflows[0].actions = []
	assert transfer.powerful_imports(pack.store, store) == []
	(added,) = transfer.prepare_import(pack.store, {})
	assert run_by(store, added.workflows) == []


def _pack_with(type_, **params):
	return {"categories": [{"workflows": [{"name": "W", "actions": [{"type": type_, "params": params}]}]}]}


@pytest.mark.parametrize(
	"raw",
	[
		_pack_with("webRequest", body={"{secret:key}": 1}),
		_pack_with("webRequest", body=["{secret:key}"]),
		_pack_with("webRequest", timeout=None),
		_pack_with("downloadless", workflowId="x", nested={"a": "{secret:key\0x}"}),
		_pack_with("runSubWorkflow", workflowId=[]),
		_pack_with("runSubWorkflow", workflowId=5),
		_pack_with("test.runFrom", categoryId={}),
		_pack_with("showDocument", isHtml="{secret:key}"),
		_pack_with("transformText", operation=["upper"]),
		_pack_with("announce", message="{secret:key\0x}"),
		_pack_with("secret", name="key\0x", mode="set"),
		_pack_with("announce", message="half \ud83d"),
		_pack_with("other.addon", nested={"half \ud83d": 1}),
		{"categories": [{"name": "\ud83d"}]},
		{"categories": [{"workflows": [{"triggerParams": {"profile": []}}]}]},
		{"categories": [{"workflows": [{"triggerParams": {"time": 5}}]}]},
		{"categories": [{"workflows": [{"triggerParams": {"days": True}}]}]},
		{"categories": [{"workflows": [{"triggerParams": {"minutes": float("inf")}}]}]},
		{"categories": [{"workflows": [{"actions": [{"type": "wait", "timeoutMs": [1]}]}]}]},
	],
)
def test_values_that_do_not_belong_in_a_pack_are_refused(transfer, tmp_path, raw):
	run_from("")  # registers the type of an item above
	path = tmp_path / "pack.json"
	path.write_text(json.dumps(raw))
	with pytest.raises(transfer.PackError) as error:
		transfer.read_pack(str(path))
	assert "key" not in str(error.value)


def test_numbers_booleans_and_defaults_are_accepted(transfer):
	raw = _pack_with("announce", message=5, rate=1.5, language=True)
	assert transfer.parse_pack(raw).store.categories[0].workflows[0].actions[0].params["message"] == 5
	transfer.parse_pack(_pack_with("showDocument", isHtml=True, content=""))
	transfer.parse_pack(_pack_with("webPage", timeout="3", mode="title"))
	transfer.parse_pack(_pack_with("other.addon", anything=[{"a": None}]))


def test_an_answer_cannot_make_an_invalid_name(transfer):
	store = _store_with(action("announce", message="{secret:%%q1%%}"))
	with pytest.raises(transfer.PackError, match="control characters"):
		transfer.prepare_import(store, {"q1": "key\0x"})


def test_round_trip(transfer, store, tmp_path):
	path = str(tmp_path / "pack.json")
	exported = transfer.subset(store, store.categories[0].workflows)
	transfer.write_pack(path, transfer.add_questions(exported, _pick_secret, lambda chosen: ["Key"]))

	pack = transfer.read_pack(path)
	chosen = transfer.subset(pack.store, pack.store.categories[0].workflows)
	assert [q.prompt for q in transfer.pending_questions(pack, chosen)] == ["Key"]
	assert transfer.automatic_count(chosen) == 1
	(category,) = transfer.prepare_import(chosen, {"q1": "mine %%q1%%"})
	main, caller = category.workflows
	assert main.actions[0].children["then"][0].children["body"][0].params["prompt"] == "mine %%q1%%"
	assert _references(category) == (main.id, category.id)
	assert main.id != store.categories[0].workflows[0].id
	assert (main.shortcut, main.gesture) == (None, None)
	# The one that runs by itself arrives off, and keeps its trigger for later.
	assert (main.enabled, main.triggerType) == (False, "interval")
	assert caller.enabled is True


def test_only_questions_of_the_chosen_workflows_are_asked(transfer, store):
	pack = transfer.add_questions(store, _pick_secret, lambda chosen: ["Key"])
	assert transfer.pending_questions(pack, transfer.subset(store, [store.categories[0].workflows[1]])) == []


def test_disabled_workflows_stay_disabled(transfer, store):
	store.categories[0].workflows[1].enabled = False
	(category,) = transfer.prepare_import(store, {})
	assert category.workflows[1].enabled is False


def _workflow_with(**action_fields):
	return {"categories": [{"workflows": [{"name": "W", "actions": [{"type": "wait", **action_fields}]}]}]}


@pytest.mark.parametrize(
	"raw",
	[
		[],
		"text",
		{},
		{"categories": {}},
		{"categories": ["x"]},
		{"categories": [{"workflows": "x"}]},
		{"categories": [{"workflows": [{"actions": [7]}]}]},
		{"categories": [{"workflows": [{"actions": [{"params": {}}]}]}]},
		_workflow_with(params=[1]),
		_workflow_with(children=[1]),
		_workflow_with(children={"then": "x"}),
		_workflow_with(children={"then": [{"type": ""}]}),
		{"categories": [], "importQuestions": "x"},
		{"categories": [], "importQuestions": ["x"]},
		{"categories": [], "importQuestions": [{"prompt": "no token"}]},
		{"categories": [], "importQuestions": [{"token": ["x"]}]},
		{"categories": [], "importQuestions": [{"token": "a", "prompt": 5}]},
		{"categories": [], "importQuestions": [{"token": "a", "default": {}}]},
		{"categories": [], "schemaVersion": 999},
	],
)
def test_malformed_packs_are_refused(transfer, raw):
	with pytest.raises(transfer.PackError) as error:
		transfer.parse_pack(raw)
	assert str(error.value)


@pytest.mark.parametrize("content", [b"", b"{", b"\xff\xfe\x00", b"[" * 200000])
def test_unreadable_files_are_refused(transfer, tmp_path, content):
	path = tmp_path / "bad.json"
	path.write_bytes(content)
	with pytest.raises(transfer.PackError):
		transfer.read_pack(str(path))
	with pytest.raises(transfer.PackError):
		transfer.read_pack(str(tmp_path / "absent.json"))


def test_starter_pack_can_be_imported(transfer):
	pack = transfer.read_pack(str(PACKAGE_DIR / "starter.json"))
	assert len(transfer.pending_questions(pack, pack.store)) == len(pack.questions)


def test_starter_workflows_join_the_category_with_their_name(transfer):
	from keycubes.model import Category, Store, Workflow

	own = Store(
		categories=[
			Category(name="Text", id="limited", apps=["word"]),
			Category(name=" text", id="mine", workflows=[Workflow(name="email")]),
			Category(name="Text", id="second"),
		]
	)
	menu = Workflow(name="Menu", actions=[run_from("theirs")])
	added = [Category(name="Text", id="theirs", workflows=[menu]), Category(name="Web", id="web")]
	transfer.add_to_categories(own, added)
	assert [category.id for category in own.categories] == ["limited", "mine", "second", "web"]
	assert [[w.name for w in category.workflows] for category in own.categories] == [[], ["email", "Menu"], [], []]
	assert menu.actions[0].params["categoryId"] == "mine"


def test_looking_for_credentials_is_fast(transfer):
	"""It runs on the main thread. This text once took half a minute."""
	started = time.monotonic()
	assert list(transfer._credentials("token" * 12000 + "\nmy.api-key_2: abcdef")) == [("my.api-key_2", "abcdef")]
	assert time.monotonic() - started < at_most(5)
