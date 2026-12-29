import json

import addonHandler
from globalPlugins.keycubes import api as keycubes

try:
	addonHandler.initTranslation()
except addonHandler.AddonError:
	pass  # The code runs from NVDA's scratchpad, where add-ons have no translations.

# Translators: what a service is used for, as in "This needs a service for weather forecasts".
FORECAST = keycubes.Capability("weatherly.forecast", _("weather forecasts"))


class WeatherlyService(keycubes.ServiceKind):
	id = "weatherly.service"
	# Translators: a kind of service in Keycubes.
	displayName = _("Weatherly")
	capabilities = [FORECAST]
	address = "https://api.weatherly.example/v1"
	keyHeader = "X-Weatherly-Key"
	keyValue = "{key}"

	def test(self, ctx, connection):
		keycubes.fetch(ctx, connection.address + "/account", headers=connection.headers)


class GetForecast(keycubes.KeycubesAction):
	id = "weatherly.getForecast"
	# Translators: the name of an action in Keycubes.
	displayName = _("Weather forecast")
	category = "Weatherly"
	fields = [
		# Translators: the field for the name of a city.
		keycubes.Field("city", _("&City"), optional=False),
		keycubes.service_field(FORECAST),
	]
	producesOutput = True
	summaryTemplate = "{city}"

	def run(self, ctx, params, input):
		connection = ctx.get_connection(FORECAST, params["service"])
		city = ctx.interpolate(params["city"])
		response = keycubes.fetch(
			ctx,
			connection.address + "/forecast",
			method="POST",
			headers={**connection.headers, "Content-Type": "application/json"},
			body=json.dumps({"city": city}).encode("utf-8"),
			private=[city],
		)
		try:
			return json.loads(response.text())["forecast"]
		except (ValueError, KeyError, TypeError):
			# Translators: the error if the weather service sends something unexpected.
			raise RuntimeError(_("The answer of the service could not be read.")) from None


def register():
	keycubes.register_service_kind(WeatherlyService)
	keycubes.register_action(GetForecast)


def unregister():
	keycubes.unregister_action(GetForecast)
	keycubes.unregister_service_kind(WeatherlyService)
