import globalPluginHandler

try:
	from globalPlugins.keycubes.api import API_VERSION
except ImportError:
	API_VERSION = 0  # Keycubes is not installed.

# The actions are written for version 1 of the interface. With any other, the add-on does without them.
if API_VERSION == 1:
	from . import actions
else:
	actions = None


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	def __init__(self):
		super().__init__()
		if actions is not None:
			actions.register()

	def terminate(self):
		if actions is not None:
			actions.unregister()
		super().terminate()
