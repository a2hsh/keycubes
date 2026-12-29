# Reading time

The add-on from the first chapter of the [developer guide](../../docs/developer-guide.md#a-first-action-in-ten-minutes): one action for Keycubes that says how many minutes it takes to read a text.

- `addon` has what NVDA installs. The guide explains every file.
- `tests` has tests that run without NVDA. In this folder, run `py -3.13 -m unittest discover tests`.

## Building it

Run these two commands in this folder:

```bat
tar -a -c -f readingTime-1.0.0.zip -C addon manifest.ini globalPlugins
ren readingTime-1.0.0.zip readingTime-1.0.0.nvda-addon
```

You can also copy the folder `addon/globalPlugins` to the [template for NVDA add-ons](https://github.com/nvaccess/AddonTemplate) and put the values from `manifest.ini` in its file `buildVars.py`. The template then makes the manifest itself.

## Using it for your own add-on

1. Replace `readingTime` with the name of your add-on, in the names of the folder and the package, in `manifest.ini` and in the `id` of the action.
2. Put your own name in `manifest.ini`.
3. Replace the class in `actions.py`.
