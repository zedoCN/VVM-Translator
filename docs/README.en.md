# VVM-Translator

English · [简体中文](../README.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [Deutsch](README.de.md)

Translate the VisualVM interface with an LLM. The script extracts text from JARs and builds a language pack you can install and remove separately. The pack lives in your VisualVM user directory, so the original application JARs stay intact.

Edit a language in the [translation catalogs](../translations/2.2.2) and open a pull request. See the [contribution guide](../CONTRIBUTING.md) to find a string or build a preview.

## Install and switch languages

1. Download the Language Manager `.nbm` for **VisualVM 2.2.2** from [Releases](https://github.com/zedoCN/VVM-Translator/releases). Add it under **Tools → Plugins → Downloaded**, install it, and restart.
2. Open **Tools → Language Settings** and select **Import Language File…** to use a local `.vvm-lang` file. To download a pack, enable online downloads, select **Check for language updates**, choose a language, and select **Download and Install**.
3. Restart VisualVM, return to the language settings, and apply the startup language. Reopen VisualVM using your usual launcher. You can use the system default, English, or an installed language. An explicit `--locale` launch argument takes precedence.

Before a release is available, try the `release-preview` artifact from **Language tests** in [Actions](https://github.com/zedoCN/VVM-Translator/actions).

Online downloads are off by default. You can set the index URL and download directory. The default directory is `vvm-translator/packs` under the VisualVM user directory. A partial pack overrides the entries it contains. Remove any installed language separately under **Tools → Plugins → Installed**.

Packs include resources for VisualVM and optional plugins. After installing an optional plugin, reimport the same file to validate the source and install its translations. Text hardcoded in the program and catalog descriptions served by the plugin center come from upstream.

## Generate a language pack

You need Python 3.10+, [uv](https://docs.astral.sh/uv/), and a clean copy of [VisualVM](https://visualvm.github.io/download.html). Use the extracted installation directory or `VisualVM.app` on macOS.

For first-time setup, copy [`.env.example`](../.env.example) to `.env` in the repository directory. Set `OPENAI_BASE_URL`, `OPENAI_API_KEY`, and `VVM_LLM_MODEL`. If your local endpoint allows unauthenticated requests, leave the key blank.

Replace `VISUALVM_PATH` with your installation path. This example extracts a Simplified Chinese catalog and translates 12 entries for review.

```sh
uv run python vvm_translate.py extract "VISUALVM_PATH" work/zh_CN --locale zh_CN
uv run python vvm_translate.py translate work/zh_CN --limit 12
```

Review the `translation` fields in `work/zh_CN` and edit them if needed. Finish translating and build the pack.

```sh
uv run python vvm_translate.py translate work/zh_CN
uv run python vvm_translate.py build work/zh_CN dist/visualvm-zh_CN.vvm-lang
```

Import the generated file through **Tools → Language Settings → Import Language File…**. To try a partially translated catalog, build with `--allow-partial`.

## Other languages

Replace `zh_CN` in the commands and filenames with your target locale. For example, use `ja` for Japanese and launch VisualVM with `--locale ja`.

Built-in glossaries cover [Simplified Chinese `zh_CN`](../prompts/visualvm-zh_CN.txt), [Traditional Chinese `zh_TW`](../prompts/visualvm-zh_TW.txt), [Japanese `ja`](../prompts/visualvm-ja.txt), and [German `de`](../prompts/visualvm-de.txt). The script chooses a glossary from the catalog locale and uses the [shared prompt](../prompts/visualvm-common.txt) for other languages.

## Options

- **Model settings.** The API URL can end in `/responses` or `/chat/completions`. [`.env.example`](../.env.example) lists concurrency, reasoning effort, and custom prompt options. Leave custom prompts blank to use the built-in glossary.
- **Resume and preview.** Run `translate` again to continue from the remaining entries. Use `build --allow-partial` to preview a pack with untranslated entries still shown in the source language.
- **Plugins and upgrades.** During extraction, `--plugins USERDIR` includes installed plugins. Use `--reuse PREVIOUS_CATALOG_DIR` to carry over translations for the same locale when the resource key and source text match.

See the [release guide](RELEASING.md) to build and publish the manager, language packs, and online index.

See the [MIT license](../LICENSE) and [upstream sources and notices](../THIRD_PARTY_NOTICES.md).
