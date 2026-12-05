# VVM-Translator

English · [简体中文](../README.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [Deutsch](README.de.md)

Translate the VisualVM interface with an LLM. The script extracts text from JARs and builds a language pack you can install and remove separately. The pack lives in your VisualVM user directory, so the original application JARs stay intact.

## Getting started

You need Python 3.10+, [uv](https://docs.astral.sh/uv/), and a clean copy of [VisualVM](https://visualvm.github.io/download.html). Use the extracted installation directory or `VisualVM.app` on macOS.

For first-time setup, copy [`.env.example`](../.env.example) to `.env` in the repository directory. Set `OPENAI_BASE_URL`, `OPENAI_API_KEY`, and `VVM_LLM_MODEL`. If your local endpoint allows unauthenticated requests, leave the key blank.

Replace `VISUALVM_PATH` with your installation path. This example extracts a Simplified Chinese catalog and translates 12 entries for review.

```sh
uv run python vvm_translate.py extract "VISUALVM_PATH" work/zh_CN.json --locale zh_CN
uv run python vvm_translate.py translate work/zh_CN.json --limit 12
```

Review the `translation` fields in `work/zh_CN.json` and edit them if needed. Finish translating, build the pack, then quit VisualVM before installing.

```sh
uv run python vvm_translate.py translate work/zh_CN.json
uv run python vvm_translate.py build work/zh_CN.json dist/visualvm-zh_CN.zip
uv run python vvm_translate.py install "VISUALVM_PATH" dist/visualvm-zh_CN.zip
```

Restart VisualVM. If it opens in another language, launch it with `--locale zh:CN`. If you launch with `--userdir` or `--cachedir`, pass the same options when installing or removing the pack so the script refreshes the right resource cache.

To remove the pack, quit VisualVM and run the following command.

```sh
uv run python vvm_translate.py uninstall "VISUALVM_PATH" --locale zh_CN
```

## Other languages

Replace `zh_CN` in the commands and filenames with your target locale. For example, use `ja` for Japanese and launch VisualVM with `--locale ja`.

Built-in glossaries cover [Simplified Chinese `zh_CN`](../prompts/visualvm-zh_CN.txt), [Traditional Chinese `zh_TW`](../prompts/visualvm-zh_TW.txt), [Japanese `ja`](../prompts/visualvm-ja.txt), and [German `de`](../prompts/visualvm-de.txt). The script chooses a glossary from the catalog locale and uses the [shared prompt](../prompts/visualvm-common.txt) for other languages.

## Options

- **Model settings.** The API URL can end in `/responses` or `/chat/completions`. [`.env.example`](../.env.example) lists concurrency, reasoning effort, and custom prompt options. Leave custom prompts blank to use the built-in glossary.
- **Resume and preview.** Run `translate` again to continue from the remaining entries. Use `build --allow-partial` to preview a pack with untranslated entries still shown in the source language.
- **Plugins and upgrades.** During extraction, `--plugins USERDIR` includes installed plugins. Use `--reuse OLD_CATALOG.json` to carry over translations for the same locale when the resource key and source text match.

Glossary additions and translation corrections are welcome.
