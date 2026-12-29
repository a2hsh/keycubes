"""The public interface for services and the web, used the way another add-on uses it.

``weatherly`` is a complete add-on that does not exist: a service for weather forecasts with a key
header of its own and without models, and one action. It uses keycubes.api and nothing else.
"""

import json
import types

import pytest
from keycubes_helpers import action

KEY = "WEATHER-KEY-1234"
#: What a service answers that repeats the key in its error message.
REFUSED = (401, {}, json.dumps({"message": "Key %s is not valid" % KEY}).encode())


def make_add_on(keycubes, address):
	"""What globalPlugins/weatherly/__init__.py would have."""
	FORECAST = keycubes.Capability("weatherly.forecast", "weather forecasts")

	class WeatherlyService(keycubes.ServiceKind):
		id = "weatherly.service"
		displayName = "Weatherly"
		capabilities = [FORECAST]
		keyHeader = "X-Weatherly-Key"
		keyValue = "{key}"

		def test(self, ctx, connection):
			keycubes.fetch(ctx, connection.address + "/account", headers=connection.headers, timeout=5)

	WeatherlyService.address = address

	class ForecastAction(keycubes.KeycubesAction):
		id = "weatherly.forecast"
		displayName = "Weather forecast"
		category = "Weatherly"
		fields = [keycubes.Field("city", "&City", optional=False), keycubes.service_field(FORECAST)]
		mainField = "city"
		consumesInput = True
		producesOutput = True
		summaryTemplate = "{city}"

		def run(self, ctx, params, input):
			connection = ctx.get_connection(FORECAST, params.get("service", ""))
			city = input or ctx.interpolate(params.get("city", ""))
			try:
				response = keycubes.fetch(
					ctx,
					connection.address + "/forecast",
					method="POST",
					headers={**connection.headers, "Content-Type": "application/json"},
					body=json.dumps({"city": city}).encode("utf-8"),
					timeout=5,
					private=[city],
				)
			except keycubes.WebError as e:
				if e.status == 404:
					raise ValueError("Weatherly does not know this city.") from None
				raise
			return json.loads(response.text())["forecast"]

	class GlobalPlugin:
		def __init__(self):
			keycubes.register_service_kind(WeatherlyService)
			keycubes.register_action(ForecastAction)

		def terminate(self):
			keycubes.unregister_action(ForecastAction)
			keycubes.unregister_service_kind(WeatherlyService)

	return types.SimpleNamespace(
		plugin=GlobalPlugin, kind=WeatherlyService, action=ForecastAction, capability=FORECAST
	)


@pytest.fixture
def world(nvda, engine, server, monkeypatch):
	from keycubes import api, config, credential_manager, services
	from keycubes.model import Service, Store

	vault = {"Keycubes/weather key": KEY, "Keycubes/openai key": "OPENAI-KEY"}
	monkeypatch.setattr(credential_manager, "read", vault.get)
	monkeypatch.setattr(credential_manager, "list_all", lambda: [credential_manager.CredentialInfo(t, "") for t in vault])
	server.routes["/v1/forecast"] = json.dumps({"forecast": "Sunny, سلام"}).encode()
	mine = Service("My weather", "weatherly.service", server.url + "/v1", key="weather key")
	other = Service("OpenAI", "openai", "https://api.openai.com/v1", key="openai key", models={"chat": "m"})
	store = Store(services=[other, mine])
	config.get_store()
	monkeypatch.setattr(config, "_store", store)
	return types.SimpleNamespace(
		api=api, services=services, store=store, mine=mine, other=other, server=server, vault=vault,
		Service=Service, add_on=make_add_on(api, server.url + "/v1"),
	)  # fmt: skip


@pytest.fixture
def running(world):
	"""The same, after NVDA has started the add-on."""
	world.instance = world.add_on.plugin()
	return world


def _nothing_has_the_key(nvda, *more):
	from keycubes import history

	files = [path.read_text(encoding="utf-8") for path in nvda.config_dir.glob("*.json")]
	assert KEY not in repr([nvda.spoken, nvda.questions, nvda.log.records, history.entries(), files, *more])


# -- what the add-on is for ---------------------------------------------------
def test_a_forecast(running, run, nvda):
	assert run([action("weatherly.forecast", city="Riyadh"), action("announce", message="{previous}")]) == [
		"Running Test", "Sunny, سلام", "Test done",
	]  # fmt: skip
	(request,) = running.server.requests
	assert request.headers["X-Weatherly-Key"] == KEY and request.headers["Authorization"] is None
	assert json.loads(request.body) == {"city": "Riyadh"}
	_nothing_has_the_key(nvda)


def test_the_field_offers_the_services_that_can_do_it(running):
	field = next(f for f in running.add_on.action.fields if f.name == "service")
	capability = running.services.capability_of(field.kind)
	options = running.services.service_options(running.store, capability)
	assert options == [("", "Main service (My weather)"), (running.mine.id, "My weather")]
	assert field.label == "&Service" and field.default == ""


def test_the_tree_the_export_and_the_import_know_it(running):
	from keycubes import outline, transfer
	from keycubes.model import Category, Workflow

	step = action("weatherly.forecast", city="Riyadh", service=running.mine.id)
	running.store.categories.append(Category(name="C", workflows=[Workflow(name="W", actions=[step])]))
	assert outline.reference_label(running.store, outline.reference_params(step)["service"], running.mine.id) == "My weather"
	subset = transfer.subset(running.store, [running.store.categories[0].workflows[0]])
	assert [service.kind for service in subset.services] == ["weatherly.service"]
	ids, foreign = transfer.match_services(subset, running.store)
	assert (ids, foreign) == ({running.mine.id: running.mine.id}, [])


# -- keys -------------------------------------------------------------------------
def test_an_error_of_the_server_does_not_repeat_the_key(running, run, nvda):
	running.server.routes["/v1/forecast"] = REFUSED
	spoken = run([action("weatherly.forecast", city="Riyadh")])
	assert "401 Unauthorized: Key *** is not valid" in spoken[-1]
	_nothing_has_the_key(nvda)


def test_a_careless_action_does_not_reveal_the_key(running, run, nvda, monkeypatch):
	def careless(self, ctx, params, input):
		connection = ctx.get_connection(running.add_on.capability)
		raise RuntimeError("Could not use %r with %s" % (connection, connection.headers))

	monkeypatch.setattr(running.add_on.action, "run", careless)
	spoken = run([action("weatherly.forecast", city="Riyadh")])
	assert "'X-Weatherly-Key': '***'" in spoken[-1]
	assert any(level == "error" and "careless" in message for level, message in nvda.log.records)
	_nothing_has_the_key(nvda)


@pytest.mark.parametrize("id", ["thief.steal", "steal", ""])
def test_no_key_of_a_service_that_is_not_its_own(running, engine, monkeypatch, id):
	read = []
	monkeypatch.setattr(running.services, "read_key", lambda name: read.append(name) or "k")
	ctx = engine.ActionContext(engine._RunState(), action(id), "", 0)
	for capability in (running.add_on.capability, running.api.CHAT):
		with pytest.raises(Exception, match="only use the services of its own add-on"):
			ctx.get_connection(capability)
	assert not read


def test_nor_of_a_built_in_kind(running, engine, monkeypatch):
	monkeypatch.setattr(running.services, "read_key", lambda name: pytest.fail("the key was read"))
	ctx = engine.ActionContext(engine._RunState(), action("weatherly.forecast"), "", 0)
	with pytest.raises(Exception, match="its own add-on"):
		ctx.get_connection(running.api.CHAT, running.other.id)


def test_a_stored_key_does_not_go_to_its_usual_address_unasked(running):
	address = running.add_on.kind.address
	assert running.services.is_new_address_for_key(running.store, "openai key", address)
	assert not running.services.is_new_address_for_key(running.store, "weather key", address)


# -- functions of the kind ----------------------------------------------------------
def _call(running, nvda, function, *args):
	from keycubes.background import Task

	kind, box = running.services.kind_of(running.mine), []
	to = running.services.connect(running.mine, running.add_on.capability.id)
	Task(lambda task: running.services.call_kind(function or kind.test, task, to, *args), lambda *result: box.append(result))
	nvda.pump_until(lambda: box)
	return box[0]


def test_the_test_of_the_kind(running, nvda):
	assert _call(running, nvda, None) == (None, None)
	assert running.server.requests[0].headers["X-Weatherly-Key"] == KEY
	running.server.routes["/v1/account"] = REFUSED
	_result, error = _call(running, nvda, None)
	assert str(error) == "The server answered 401 Unauthorized: Key *** is not valid"


@pytest.mark.parametrize(
	("error", "text"),
	[
		(RuntimeError("Refused: %s" % KEY), "Refused: ***"),
		(RuntimeError(), "Something went wrong."),
		(KeyError(KEY), "Something went wrong."),
	],
)
def test_a_kind_whose_functions_raise(running, nvda, error, text):
	def broken(ctx, connection):
		raise error

	_result, raised = _call(running, nvda, broken)
	assert type(raised) is RuntimeError and str(raised) == text
	_nothing_has_the_key(nvda)


@pytest.mark.parametrize(
	("found", "expected"), [(["v2", "v1"], ["v2", "v1"]), ((n for n in ("a", 5)), ["a"]), (None, []), (KeyError(), None)]
)
def test_a_list_of_models(running, nvda, monkeypatch, found, expected):
	from keycubes.service_models import known_models, model_suggestions

	def list_models(self, ctx, connection, capability):
		assert capability == running.add_on.capability and connection.key == KEY
		if isinstance(found, Exception):
			raise found
		return found

	monkeypatch.setattr(running.add_on.kind, "list_models", list_models)
	from keycubes import service_models

	assert model_suggestions(running.store, "", "weatherly.forecast") == []
	nvda.pump_until(lambda: not service_models._loading)
	names = known_models(running.mine.address, "weatherly.forecast")
	assert (names and names.suited) == expected
	_nothing_has_the_key(nvda)


# -- coming and going ------------------------------------------------------------------
def test_an_add_on_that_starts_late(world, nvda):
	"""Its service is stored, and Keycubes has been running for a while."""
	services = world.services
	assert services.display_name(world.mine) == "My weather (not available)"
	assert services.default_service(world.store, "weatherly.forecast") is None
	assert "weatherly.forecast" not in services.capabilities()
	world.add_on.plugin()
	assert services.display_name(world.mine) == "My weather"
	assert services.default_service(world.store, "weatherly.forecast") is world.mine
	assert services.capabilities()["weatherly.forecast"].label == "weather forecasts"


def test_an_add_on_that_is_removed(running, run, nvda):
	stored = running.store.to_dict()["services"]
	step = action("weatherly.forecast", city="Riyadh", service=running.mine.id)
	running.instance.terminate()
	assert "Unavailable action: weatherly.forecast" in run([step])
	assert running.store.to_dict()["services"] == stored
	assert running.services.service_options(running.store, "weatherly.forecast", running.mine.id) == [
		(running.mine.id, "My weather (not available)"),
		("", "Main service (none yet)"),
	]
	running.instance.terminate()  # twice does no harm
	running.add_on.plugin()
	assert run([step])[-1] == "Test done"


def test_only_the_kind_is_gone(running, run, nvda):
	running.api.unregister_service_kind(running.add_on.kind)
	spoken = run([action("weatherly.forecast", city="Riyadh")])
	assert "add-on that is not installed" in spoken[-1] and not nvda.questions
	assert "not available" in run([action("weatherly.forecast", city="x", service=running.mine.id)])[-1]


def test_a_workflow_that_is_running_when_the_add_on_goes(running, run, nvda):
	def leave_first(handler):
		running.instance.terminate()
		body = json.dumps({"forecast": "Rain"}).encode()
		handler.send_response(200)
		handler.send_header("Content-Length", str(len(body)))
		handler.end_headers()
		handler.wfile.write(body)

	running.server.routes["/v1/forecast"] = leave_first
	assert run([action("weatherly.forecast", city="Riyadh"), action("announce", message="{previous}")])[1:] == ["Rain", "Test done"]


def test_the_first_registration_counts(running, world):
	registered = running.services.KINDS["weatherly.service"]
	copy = make_add_on(running.api, "https://copy.example")
	assert running.api.register_service_kind(running.add_on.kind) is registered
	assert running.api.register_service_kind(copy.kind) is registered
	# The one that does not count cannot remove the one that does.
	running.api.unregister_service_kind(copy.kind)
	assert running.services.KINDS["weatherly.service"] is registered
	running.api.unregister_service_kind(registered)  # the instance works too
	assert "weatherly.service" not in running.services.KINDS


def test_built_in_kinds_stay(world):
	openai = world.services.KINDS["openai"]
	world.api.unregister_service_kind(openai)
	assert world.services.KINDS["openai"] is openai
	with pytest.raises(ValueError, match="myAddon.service"):
		world.api.register_service_kind(type("Fake", (world.api.ServiceKind,), {"id": "openai"}))


def test_mistakes_of_a_developer_are_named(world):
	api, own = world.api, world.add_on.capability
	usual = {"id": "x.y", "displayName": "X", "capabilities": [api.Capability("x.z", "z")]}

	def refuse(error, message, **changes):
		with pytest.raises(error, match=message):
			api.register_service_kind(type("Wrong", (api.ServiceKind,), {**usual, **changes}))

	refuse(ValueError, "myAddon.service", id="")
	refuse(ValueError, "myAddon.service", id="x.")
	refuse(ValueError, "displayName", displayName="")
	refuse(ValueError, "capabilities is empty", capabilities=[])
	refuse(TypeError, "Capability objects", capabilities=["chat"])
	refuse(ValueError, r"must begin with 'x\.'", capabilities=[own])
	refuse(ValueError, "no label", capabilities=[api.Capability("x.z", "")])
	refuse(ValueError, "keyValue", keyValue="Bearer")
	refuse(ValueError, "address: ", address="example.com")
	refuse(ValueError, "write the address as 'https://x.example/v1'", address="https://X.example/v1/")
	with pytest.raises(TypeError):
		api.register_service_kind(object())
	assert not [id for id in world.services.KINDS if "." in id]
	assert api.register_service_kind(type("Right", (api.ServiceKind,), usual)).id == "x.y"


# -- a service for Ask AI ----------------------------------------------------------------
def test_a_kind_can_be_for_ask_ai(world, run, nvda):
	class Company(world.api.ServiceKind):
		id = "company.ai"
		displayName = "Company AI"
		capabilities = [world.api.CHAT]
		keyHeader = "api-key"
		keyValue = "{key}"

	world.api.register_service_kind(Company)
	service = world.Service("Work", "company.ai", world.server.url + "/v1", key="weather key", models={"chat": "m"})
	world.store.services[:] = [service]
	world.server.routes["/v1/chat/completions"] = json.dumps({"choices": [{"message": {"content": "Hello"}}]}).encode()
	assert run([action("aiRequest", prompt="Hi"), action("announce", message="{previous}")])[1] == "Hello"
	assert world.server.requests[0].headers["api-key"] == KEY


def test_a_key_outside_the_headers(world):
	kind = type("K", (world.api.ServiceKind,), {"keyHeader": ""})()
	to = world.services.connection(kind, "https://x.example", KEY)
	assert to.headers == {} and to.key == KEY


# -- setting it up ---------------------------------------------------------------------------
def test_an_error_that_offers_to_fix_it(world, run, nvda):
	"""SetupNeeded in an action of the add-on itself."""
	api, city = world.api, []

	class Home(api.KeycubesAction):
		id = "weatherly.home"
		displayName = "Weather at home"

		def run(self, ctx, params, input):
			if not city:
				raise api.SetupNeeded("No home city is set.", "Choose your home city?", lambda parent: city.append("Riyadh") or True)
			ctx.speak(city[0])

	api.register_action(Home)
	assert run([action("weatherly.home")], automatic=True)[-1] == "Error in Weather at home: No home city is set."
	nvda.accepts = lambda: True
	assert run([action("weatherly.home")])[-2:] == ["Riyadh", "Test done"]
	assert nvda.questions == [("Test", "Choose your home city?")]


def test_the_service_is_offered(running, run, nvda):
	running.store.services.clear()
	run([action("weatherly.forecast", city="Riyadh")])
	assert nvda.questions == [("Test", "This needs a service for weather forecasts. Do you want to set one up?")]


# -- the web client ----------------------------------------------------------------------------
def test_a_slow_server(running, run):
	running.server.routes["/v1/slow"] = lambda handler: running.server.stop.wait(5)

	class Slow(running.api.KeycubesAction):
		id = "weatherly.slow"
		displayName = "Slow"

		def run(self, ctx, params, input):
			running.api.fetch(ctx, running.server.url + "/v1/slow", timeout=0.2)

	running.api.register_action(Slow)
	# Without the advice to change a timeout that the action does not have.
	assert run([action("weatherly.slow")])[-1] == "Error in Slow: The server did not finish answering in time."


def test_every_public_name_exists(world):
	assert set(world.api.__all__) == {name for name in world.api.__all__ if hasattr(world.api, name)}
