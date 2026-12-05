# Contribute a translation

1. Open the [translation catalogs](translations/2.2.2) and choose a language.
2. Search that directory for the current wording or the original English text. The file path identifies the Java module. Use `bundle`, `key`, and `source` to find the exact string.
3. Edit `translation` and open a pull request. Keep placeholders such as `{0}`, HTML, and keyboard accelerators intact. If the wording depends on where it appears, describe the menu or panel in the pull request.

You can edit a catalog on GitHub. From the pull request's **Checks** tab, open the **Language tests** run and download **translation-packs** from its artifacts. For a local preview, build the language you changed and import the resulting file from **Tools → Language Settings**.

```sh
uv run python vvm_translate.py build translations/2.2.2/zh_CN dist/visualvm-zh_CN.vvm-lang
```

To sync a new VisualVM version, extract its resources into a new directory. Use the previous language directory with `--reuse` to preserve translations whose resource identity and original text match. Supply `--plugins USERDIR` when the source profile includes optional VisualVM plugins.

```sh
uv run python vvm_translate.py extract "VISUALVM_PATH" "translations/VERSION/zh_CN" \
  --locale zh_CN --reuse translations/2.2.2/zh_CN
```
