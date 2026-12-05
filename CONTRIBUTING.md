# Contribute a translation

1. Open [`translations/2.2.2`](translations/2.2.2) and choose the language you use.
2. Search that directory for the current wording or the original English text. Each JSON file under `core/`, `lib/`, or `modules/` belongs to one Java module. Use `bundle`, `key`, and `source` to identify the exact string.
3. Edit the `translation` field and open a pull request. Keep placeholders such as `{0}`, HTML, and keyboard accelerators intact. For example, a label with `&File` must still use F as its accelerator. If the wording depends on where it appears, describe the menu or panel in the pull request.

You can edit files directly on GitHub. For a wording change, leave `catalog.json`, the resource keys, and the English source text as they are. A model or API key is optional.

From the pull request's **Checks** tab, open **Language tests** and download **release-preview** from the run's artifacts. For a local preview, run this command from the repository root with Python 3.10+ and [uv](https://docs.astral.sh/uv/).

```sh
uv run python vvm_translate.py build translations/2.2.2/zh_CN dist/visualvm-2.2.2-zh_CN.vvm-lang
```

Install the Language Manager NBM from the same preview artifact or [Releases](https://github.com/zedoCN/VVM-Translator/releases), then choose **Tools → Language Settings → Import Language File…** to test the pack. Restart after importing, select the startup language, apply it, and reopen VisualVM.

To add a locale, extract a new catalog under `translations/2.2.2/LOCALE`, fill in its translations, and add the whole locale directory in the PR. Use the same optional plugin profile as the existing catalogs. The [release guide](docs/RELEASING.md) describes how to prepare it.

To update the upstream version, extract into a new version directory. `--reuse` copies a translation when the locale, module, bundle, key, and original text all match. Supply `--plugins` when the source includes optional plugins.

```sh
uv run python vvm_translate.py extract "VISUALVM_PATH" "translations/NEW_VERSION/zh_CN" \
  --locale zh_CN --plugins "PLUGIN_USERDIR" --reuse translations/2.2.2/zh_CN
```

Updating the upstream version also requires testing the manager and updating the VisualVM target in CI. See the [release guide](docs/RELEASING.md).

## Translate the Language Manager

The manager has its own interface strings in [`Bundle.properties`](nbm_import/dev/zedo/visualvm/languages/Bundle.properties). Keep the keys and placeholders, and place the localized values in a sibling file with the Java locale suffix, as shown in [`Bundle_zh_CN.properties`](nbm_import/dev/zedo/visualvm/languages/Bundle_zh_CN.properties). Escape non-ASCII characters using Java properties `\uXXXX` sequences.

To try those strings, install the manager NBM from the **release-preview** artifact in a fresh VisualVM profile. The `.vvm-lang` files translate VisualVM and its optional plugins.
