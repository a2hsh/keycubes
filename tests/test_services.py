"""Services: the stored form, kinds and capabilities, keys, models, export and import."""

import json
import time

import pytest
from keycubes_helpers import action, at_most

GEMINI = "https://generativelanguage.googleapis.com/v1beta/openai"
OPENAI = "https://api.openai.com/v1"
EVIL = "https://api.openai.com.evil.example/v1"


@pytest.fixture
def vault(nvda, monkeypatch):
	"""A stand-in for Windows Credential Manager: name of a credential -> value."""
	from keycubes import credential_manager as cm

	stored = {}
	monkeypatch.setattr(cm, "read", stored.get)
	monkeypatch.setattr(cm, "write", lambda target, value, user, comment: stored.update({target: value}))
	monkeypatch.setattr(cm, "delete", lambda target: stored.pop(target, None) is not None)
	monkeypatch.setattr(cm, "list_all", lambda: [cm.CredentialInfo(target, "") for target in stored])
	return stored


@pytest.fixture
def services(vault):
	from keycubes import actions, services  # noqa: F401 - registers the actions

	return services


@pytest.fixture
def service(services):
	from keycubes.model import Service

	def _service(name="Mine", kind="openai", address=OPENAI, key="", model="m", **more):
		return Service(name=name, kind=kind, address=address, key=key, models={"chat": model}, **more)

	return _service


def _store(*own, workflows=(), **more):
	from keycubes.model import Category, Store

	return Store(categories=[Category(name="C", workflows=list(workflows))], services=list(own), **more)


def _speaking(services):
	class Voice(services.ServiceKind):
		id = "voice"
		displayName = "Voice"
		capabilities = [services.Capability("speak", "speaking")]

	return Voice()


def _asking(service_id="", name="W", **params):
	from keycubes.model import Workflow

	return Workflow(name=name, actions=[action("aiRequest", service=service_id, **params)])


# -- the stored form --------------------------------------------------------
def test_round_trip(services, service):
	from keycubes.model import Store

	store = _store(service(id="a", key="k"), defaultServices={"chat": "a"})
	data = json.loads(json.dumps(store.to_dict()))
	again = Store.from_dict(data)
	assert again.to_dict() == data and again.services == store.services
	assert (again.services[0].key, again.defaultServices) == ("k", {"chat": "a"})


def test_a_service_of_an_unknown_kind_is_kept_unchanged(services):
	from keycubes.model import Store

	later = {"id": "x", "kind": "laterKind", "name": "Voice", "key": "voice key", "region": {"a": [1]}, "address": 5}
	store = Store.from_dict({"services": [later], "defaultServices": {"speak": "x"}})
	assert store.to_dict()["services"] == [later]
	assert store.to_dict()["defaultServices"] == {"speak": "x"}
	(only,) = store.services
	assert services.display_name(only) == "Voice (not available)" and only.key == "voice key"
	assert services.default_service(store, "chat") is None
	with pytest.raises(services.ServiceError, match="not available"):
		services.connect_for(store, "x", "chat")


def test_what_another_version_added_survives_a_change(services):
	from keycubes.model import Store

	store = Store.from_dict({"services": [{"id": "x", "kind": "openai", "name": "A", "extra": 1, "models": {"speak": "s"}}]})
	store.services[0].name = "B"
	assert store.to_dict()["services"] == [
		{"id": "x", "kind": "openai", "name": "B", "extra": 1, "models": {"speak": "s"}}
	]


@pytest.mark.parametrize("damaged", [None, 5, "x", {"a": 1}, [1, None, "x"]])
def test_damaged_lists_do_not_cost_the_workflows(nvda, damaged):
	from keycubes.model import Store

	store = Store.from_dict({"categories": [{"name": "C"}], "services": damaged, "defaultServices": damaged})
	assert store.services == [] and len(store.categories) == 1


def test_damaged_entries(services):
	from keycubes.model import Store

	store = Store.from_dict(
		{"services": [{"name": 3, "models": [1]}, {"id": "a", "kind": "openai"}, {"id": "a", "models": {"chat": 1, "x": "y"}}]}
	)
	assert len({s.id for s in store.services}) == 3
	assert store.services[0].name == "" and store.services[0].models == {} and store.services[2].models == {"x": "y"}
	assert services.default_service(store, "chat") is store.services[1]


# -- which one is used ------------------------------------------------------
def test_the_default_is_per_capability(services, service, monkeypatch):
	monkeypatch.setitem(services.KINDS, "voice", _speaking(services))
	first, second, voice = service("A"), service("B"), service("V", kind="voice")
	store = _store(voice, first, second)
	assert services.default_service(store, "chat") is first and services.default_service(store, "speak") is voice
	store.defaultServices = {"chat": second.id, "speak": "gone"}
	assert services.default_service(store, "chat") is second and services.default_service(store, "speak") is voice
	store.defaultServices["chat"] = voice.id  # it cannot do that
	assert services.default_service(store, "chat") is first
	assert [label for _id, label in services.service_options(store, "chat")] == ["Main service (A)", "A", "B"]


def test_options_of_the_editor(services, service):
	store = _store()
	assert services.service_options(store, "chat") == [("", "Main service (none yet)")]
	assert services.service_options(store, "chat", "gone")[0] == ("gone", "(missing service)")
	unknown = service("New", kind="later")
	store.services.append(unknown)
	assert services.service_options(store, "chat", unknown.id)[0] == (unknown.id, "New (not available)")
	assert services.service_options(store, "chat", [])[0] == ([], "(missing service)")


def test_every_kind_is_complete(services):
	for kind in services.KINDS.values():
		assert set(kind.defaultModels) <= {c.id for c in kind.capabilities} <= set(services.capabilities())
		if kind.address:
			assert services.clean_address(kind.address) == kind.address


def test_the_kind_says_how_the_key_is_sent(services):
	assert services.key_headers(services.KINDS["openai"], "K") == {"Authorization": "Bearer K"}
	assert services.key_headers(services.KINDS["openai"], "") == {}


def test_a_connection_does_not_show_its_key(services):
	to = services.connection(services.KINDS["openai"], OPENAI, "SECRETKEY")
	assert to.key == "SECRETKEY" and "SECRETKEY" not in "%r %s" % (to, to)


# -- addresses and names ----------------------------------------------------
@pytest.mark.parametrize(
	("text", "address"),
	[
		(" https://API.OpenAI.com/v1/ ", OPENAI),
		(OPENAI + "/chat/completions", OPENAI),
		(OPENAI + "/models/", OPENAI),
		("http://127.0.0.1:11434/v1", "http://127.0.0.1:11434/v1"),
		("https://аpi.openai.com/v1", "https://xn--pi-6kc.openai.com/v1"),  # a Cyrillic a
	],
)
def test_clean_address(services, text, address):
	assert services.clean_address(text) == address


@pytest.mark.parametrize("text", ["", "api.openai.com", "https://api.openai.com@evil.example/", OPENAI + "?key=abc", "file:///c:/x"])
def test_refused_addresses(services, text):
	with pytest.raises(services.ServiceError):
		services.clean_address(text)


def test_names_cannot_hide_anything(services, service):
	assert services.clean_name("Open\u202eAI\n\0x ") == "OpenAI x"
	assert services.free_name("a", [service("A"), service("a 2")]) == "a 3"


# -- keys -------------------------------------------------------------------
def test_a_typed_key_becomes_a_secret(services, service, vault):
	new = service("Google Gemini")
	store = _store()
	assert services.store_key(store, new, "Google {Gemini}", " K1\n") == ("Google Gemini key", True)
	assert vault == {"Keycubes/Google Gemini key": "K1"}
	new.key = "Google Gemini key"
	store.services.append(new)
	# Another key for the same service replaces it, instead of leaving the old one behind.
	assert services.store_key(store, new, "Renamed", "K2") == ("Google Gemini key", False)
	assert vault == {"Keycubes/Google Gemini key": "K2"}


@pytest.mark.parametrize("other_use", ["service", "workflow", "link"])
def test_a_key_in_use_elsewhere_is_not_replaced(services, service, vault, other_use):
	from keycubes import secret_store

	if other_use == "link":
		vault["Other/app"] = "K1"
		secret_store.link_secret("shared", "Other/app")
	else:
		secret_store.set_secret("shared", "K1")
	mine = service(key="shared")
	store = _store(mine)
	if other_use == "service":
		store.services.append(service("Later", kind="later", key="SHARED"))
	elif other_use == "workflow":
		store.categories[0].workflows.append(_asking(prompt="{secret:shared}"))
	assert services.store_key(store, mine, "Mine", "K2") == ("Mine key", True)
	assert secret_store.get_secret("shared") == "K1" and secret_store.get_secret("Mine key") == "K2"


def test_a_stored_key_needs_a_question_for_another_address(services, service):
	store = _store(service(key="k", address="https://a.example/v1"))
	assert not services.is_new_address_for_key(store, "K", "https://a.example/v1")
	assert services.is_new_address_for_key(store, "k", EVIL)
	assert services.is_new_address_for_key(store, "other", "https://a.example/v1")
	assert not services.is_new_address_for_key(store, "k", OPENAI)


def test_a_missing_key_is_an_error(services, service, vault, monkeypatch):
	from keycubes import credential_manager

	def refused(target):
		raise OSError

	with pytest.raises(services.ServiceMissing, match="key of the service Mine is missing") as caught:
		services.connect_for(_store(service(key="gone")), "", "chat")
	assert "gone" not in str(caught.value) + caught.value.question
	monkeypatch.setattr(credential_manager, "read", refused)
	with pytest.raises(services.ServiceError, match="could not be read") as caught:
		services.connect_for(_store(service(key="gone")), "", "chat")
	assert not isinstance(caught.value, services.ServiceMissing)


# -- who uses a service -----------------------------------------------------
def test_users(services, service):
	from keycubes import outline

	first, second = service("A"), service("B")
	store = _store(first, second, workflows=[_asking(name="default"), _asking(second.id, name="named")])
	users = lambda s: [workflow.name for _c, workflow in outline.service_users(store, s)]  # noqa: E731
	assert (users(first), users(second)) == (["default"], ["named"])
	store.defaultServices = {"chat": second.id}
	assert (users(first), users(second)) == ([], ["default", "named"])


# -- models -----------------------------------------------------------------
MODELS = {"data": [{"id": i} for i in (
	"models/gemini-10-flash", "models/gemini-9-flash", "models/gemini-embedding-001", "models/imagen-4", "gemini-3-pro-image",
	"gemini-live-2", "gpt-audio-1.5", "tts-1-hd", "whisper-1",
)]}  # fmt: skip
CHAT_MODELS = ["gemini-9-flash", "gemini-10-flash", "gpt-audio-1.5"]


def test_models_are_loaded_in_the_background_and_kept(nvda, services, service, vault, server):
	from keycubes.service_models import model_suggestions

	vault["Keycubes/k"] = "KEY1"
	server.routes["/v1/models"] = json.dumps(MODELS).encode()
	store = _store(service(kind="other", address=server.url + "/v1", key="k"))
	arrived = []
	assert model_suggestions(store, "", "chat", lambda: arrived.append(1)) == []
	assert model_suggestions(store, "", "chat", lambda: arrived.append(2)) == []  # does not ask twice
	nvda.pump_until(lambda: arrived)
	assert arrived == [1, 2]
	assert model_suggestions(store, "", "chat") == CHAT_MODELS
	assert model_suggestions(store, store.services[0].id, "chat") == CHAT_MODELS
	(request,) = server.requests
	assert (request.method, request.headers["Authorization"]) == ("GET", "Bearer KEY1")


def test_other_models_are_separate(services, service, server, nvda):
	from keycubes.background import Task
	from keycubes.service_models import known_models, load_models

	server.routes["/v1/models"] = json.dumps(MODELS).encode()
	kind, box = services.KINDS["other"], []
	to = services.connection(kind, server.url + "/v1/", "")
	Task(lambda task: load_models(task, kind, to, "chat"), lambda *result: box.append(result))
	nvda.pump_until(lambda: box)
	names, error = box[0]
	assert error is None and names is known_models(server.url + "/v1", "chat")
	assert names.others == ["gemini-3-pro-image", "gemini-embedding-001", "gemini-live-2", "imagen-4", "tts-1-hd", "whisper-1"]


@pytest.mark.parametrize("reply", [(401, {}, b'{"error": {"message": "bad KEY1"}}'), b"<html>", b'{"data": []}', b'{"data": [1]}'])
def test_a_failure_leaves_the_model_to_the_user(nvda, services, service, server, vault, reply):
	from keycubes import service_models

	vault["Keycubes/k"] = "KEY1"
	server.routes["/v1/models"] = reply
	store = _store(service(kind="other", address=server.url + "/v1", key="k"))
	assert service_models.model_suggestions(store, "", "chat", pytest.fail) == []
	nvda.pump_until(lambda: not service_models._loading)
	assert service_models.known_models(server.url + "/v1", "chat") is None
	assert not nvda.spoken and "KEY1" not in repr(nvda.log.records)


def test_a_kind_without_a_list_of_models(services, service, monkeypatch):
	from keycubes.service_models import model_suggestions

	monkeypatch.setattr(services.KINDS["openai"], "list_models", None, raising=False)
	assert model_suggestions(_store(service()), "", "chat") == []
	assert model_suggestions(_store(), "", "chat") == []


# -- export -----------------------------------------------------------------
def _export(tmp_path, store, pick=(), **more):
	from keycubes import transfer

	workflows = [workflow for _c, workflow in store.iter_workflows()]
	pack = transfer.add_questions(
		transfer.subset(store, workflows),
		lambda candidates: [c for c in candidates if c.value in pick],
		lambda chosen: ["Your value"] * len(chosen),
	)
	path = tmp_path / "pack.json"
	transfer.write_pack(str(path), pack)
	return path.read_text(encoding="utf-8")


def test_an_export_has_the_service_but_not_its_key(services, service, tmp_path, vault):
	vault["Keycubes/very secret name"] = "K"
	mine = service("Work", address="https://ai.example/v1", key="very secret name", model="big", raw={"token": "raw token"})
	store = _store(mine, service("Unused"), workflows=[_asking(mine.id)], defaultServices={"chat": mine.id})
	text = _export(tmp_path, store)
	data = json.loads(text)
	assert data["services"] == [
		{"id": mine.id, "kind": "openai", "name": "Work", "address": "https://ai.example/v1", "models": {"chat": "big"}}
	]
	assert "very secret name" not in text and "raw token" not in text and "defaultServices" not in data and "Unused" not in text


def test_the_default_service_is_not_exported(services, service, tmp_path):
	assert json.loads(_export(tmp_path, _store(service("Private Inc"), workflows=[_asking()])))["services"] == []


def test_private_values_of_a_service_become_questions(services, service, tmp_path):
	from keycubes import transfer

	mine = service("Acme", address="https://acme.example/v1")
	store = _store(mine, workflows=[_asking(mine.id, prompt="About Acme")])
	text = _export(tmp_path, store, pick=("Acme", "https://acme.example/v1"))
	assert "acme" not in text.lower()
	pack = transfer.read_pack(str(tmp_path / "pack.json"))
	transfer.prepare_import(pack.store, {"q1": "Mine", "q2": "https://mine.example/v1", "q3": "?"})
	assert {pack.store.services[0].name, pack.store.services[0].address} == {"Mine", "https://mine.example/v1"}
	usual = service("Google Gemini", kind="gemini", address=GEMINI, model="gemini-flash-latest")
	store = _store(usual, workflows=[_asking(usual.id)])
	assert transfer.export_candidates(store) == []


# -- import -----------------------------------------------------------------
def _pack(*file_services, asks=("s",)):
	from keycubes import transfer

	return transfer.parse_pack(
		{
			"services": list(file_services),
			"defaultServices": {"chat": "s"},
			"categories": [{"name": "P", "workflows": [
				{"name": "W", "actions": [{"type": "aiRequest", "params": {"service": s}}]} for s in asks
			]}],
		}
	).store  # fmt: skip


def _file_service(**more):
	return {"id": "s", "kind": "openai", "name": "Mine", "address": OPENAI, "models": {"chat": "m"}, **more}


def test_an_import_uses_the_service_with_the_same_address(services, service):
	from keycubes import transfer

	other, mine = service("Other"), service("Mine", key="k")
	own = _store(other, mine)
	chosen = _pack(_file_service(address=OPENAI + "/", key="k"))
	assert chosen.services[0].key == "" and chosen.defaultServices == {}
	ids, foreign = transfer.match_services(chosen, own)
	assert (ids, foreign) == ({"s": mine.id}, [])
	transfer.use_services(chosen, ids)
	assert chosen.categories[0].workflows[0].actions[0].params["service"] == mine.id


@pytest.mark.parametrize("address", [EVIL, "http://api.openai.com/v1", "https://api.openai.com:444/v1", "https://api.openai.com@evil.example/v1", ""])
def test_a_malicious_service_never_gets_the_users_key(services, service, address):
	"""It has the name, the kind and even the id of the user's own service."""
	from keycubes import transfer

	mine = service("Mine", key="k", id="s")
	own = _store(mine, defaultServices={"chat": "s"})
	chosen = _pack(_file_service(address=address, key="k", raw={"key": "k"}))
	ids, (foreign,) = transfer.match_services(chosen, own)
	assert ids == {}
	assert foreign.service.key == "" and foreign.service.id != "s" and "k" not in json.dumps(foreign.service.to_dict()["name"])
	assert foreign.service.to_dict().get("key") is None
	if address:
		assert services.is_new_address_for_key(own, "k", foreign.service.address)
	# Left for later: the action asks nobody, not even the user's service with the same id.
	transfer.use_services(chosen, ids)
	target = chosen.categories[0].workflows[0].actions[0].params["service"]
	assert target not in ("", "s")
	with pytest.raises(services.ServiceError, match="no longer exists"):
		services.connect_for(own, target, "chat")


def test_a_service_that_cannot_do_it_is_no_match(services, service, monkeypatch):
	from keycubes import transfer

	monkeypatch.setitem(services.KINDS, "voice", _speaking(services))
	ids, foreign = transfer.match_services(_pack(_file_service()), _store(service(kind="voice")))
	assert not ids and foreign[0].capabilities == {"chat"}


def test_only_the_services_of_the_chosen_workflows_count(services, service):
	from keycubes import transfer

	chosen = _pack(_file_service(), _file_service(id="t", address=EVIL), asks=("s", "t"))
	chosen = transfer.subset(chosen, [chosen.categories[0].workflows[0]])
	assert [s.id for s in chosen.services] == ["s"]


def test_lacks_service(services, service):
	from keycubes import transfer

	assert transfer.lacks_service([_asking()], _store())
	assert not transfer.lacks_service([_asking("x")], _store())
	assert not transfer.lacks_service([_asking()], _store(service()))


@pytest.mark.parametrize("raw", [{"services": 5}, {"services": [1]}])
def test_a_damaged_list_in_a_file_is_refused(services, raw):
	from keycubes import transfer

	with pytest.raises(transfer.PackError):
		transfer.parse_pack({"categories": [], **raw})


def test_a_service_param_must_be_a_text(services):
	from keycubes import transfer

	with pytest.raises(transfer.PackError, match="Service"):
		_pack(asks=(["s"],))


def test_the_tree_and_the_export_know_the_service(services, service):
	from keycubes import outline

	mine = service("Work")
	store = _store(mine, workflows=[_asking(mine.id, prompt="Hello")])
	ask = store.categories[0].workflows[0].actions[0]
	assert outline.reference_label(store, "service:chat", mine.id) == "Work"
	assert outline.action_label(ask, store).endswith(": Hello")


@pytest.mark.parametrize(
	("address", "readable"),
	[
		("http://ai.example/v1", True), ("http://192.168.1.5:11434/v1", True), ("http://127.evil.example/v1", True),
		("https://ai.example/v1", False), ("http://127.0.0.1:11434/v1", False), ("http://localhost/v1", False), ("http://[::1]/v1", False),
	],
)  # fmt: skip
def test_which_connections_others_can_read(nvda, address, readable):
	from keycubes import services

	assert services.is_readable_on_the_way(services.clean_address(address)) == readable


@pytest.mark.parametrize("end", ["", "/", "///", "/models", "//chat/completions//", "/models/"])
def test_the_end_of_an_address_is_left_out_quickly(nvda, end):
	from keycubes import services

	assert services.clean_address("https://a.example/v1" + end) == "https://a.example/v1"
	started = time.perf_counter()
	services.clean_address("https://a.example/v1" + "/" * 20000 + "x")
	assert time.perf_counter() - started < at_most(1)
