# Weatherly

The complete example from the section about services of the [API reference](../../API.md#a-complete-add-on): a kind of service with a key, and an action that uses it. The service does not exist, so the add-on shows how things are done, but gives no forecast.

- `actions.py` has the capability, the kind of service and the action.
- `__init__.py` is the same as in the example [readingTime](../readingTime/README.md).

## Building it

Run these two commands in this folder:

```bat
tar -a -c -f weatherly-1.0.0.zip -C addon manifest.ini globalPlugins
ren weatherly-1.0.0.zip weatherly-1.0.0.nvda-addon
```

After the installation, choose **More...**, **Services...** and **Add...** in the Keycubes manager. **Weatherly** is among the kinds of services.
