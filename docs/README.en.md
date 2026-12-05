# VVM-Translator

English · [简体中文](../README.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [Deutsch](README.de.md)

Translate the VisualVM interface with an LLM. The script extracts text from JARs and builds a language pack you can install and remove separately. The pack lives in your VisualVM user directory, so the original application JARs stay intact.

## Install with the Plugin Manager

In VisualVM, open **Tools → Plugins → Downloaded**, add the [language manager `.nbm`](https://github.com/zedoCN/VVM-Translator/releases), install it, and restart.

Open **Tools → Language Settings** to choose the system language, English, or an installed language, then select **Apply** and reopen VisualVM using your usual launcher. An explicit `--locale` launch argument takes precedence.

Import a `.vvm-lang` file or an existing ZIP offline to install another locale or override selected entries. To use a repository, enable online downloads, choose an index URL and download directory, and select **Check for language updates**. Online checks are off by default. The default download directory is `vvm-translator/packs` under the VisualVM user directory.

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
uv run python vvm_translate.py build work/zh_CN.json dist/visualvm-zh_CN.vvm-lang
uv run python vvm_translate.py install "VISUALVM_PATH" dist/visualvm-zh_CN.vvm-lang
```

Restart VisualVM. If it opens in another language, launch it with `--locale zh:CN`. If you launch with `--userdir` or `--cachedir`, pass the same options when installing or removing the pack so the script refreshes the right resource cache.

To remove the pack, quit VisualVM and run the following command.

```sh
uv run python vvm_translate.py uninstall "VISUALVM_PATH" --locale zh_CN
```

## Build an NBM

Each imported language has its own NetBeans module and can be removed from **Tools → Plugins → Installed**. If you're upgrading a manager from version 1.4 or earlier, quit VisualVM and export the installed translations before upgrading. The Windows updater may remove the old manager's language JARs. Import the exported `.vvm-lang` files after upgrading to move them into independent modules.

```sh
uv run python vvm_translate.py backup-legacy "VISUALVM_PATH" work/legacy-backup
```

A JDK is required to build the manager.

```sh
uv run python vvm_translate.py build-nbm "VISUALVM_PATH" dist/visualvm-language-manager.nbm --version 1.5 --language-manager
```

Use `build-nbm --external` to build a standalone NBM for one language. When you want to include optional plugin translations in that NBM, pass `--plugins USERDIR` from a profile that contains those plugins.

### Repository index

[`languages.json`](../languages.json) lists current releases. Each entry in `releases` gives `visualvm` (the exact application version), `locale` (the Java locale code), `name` (the language's display name), `version` (the translation release), `url` (the language file), and `sha256` (its SHA-256 checksum). Host language files as versioned release assets and keep one current entry per VisualVM version and locale. Repeat `--asset` to add multiple packs. The command updates matching entries and preserves the other releases.

```sh
uv run python vvm_translate.py build-language-index languages.json \
  --asset dist/visualvm-de.vvm-lang 'https://example.org/releases/visualvm-de.vvm-lang' Deutsch 1.0
```

## Other languages

Replace `zh_CN` in the commands and filenames with your target locale. For example, use `ja` for Japanese and launch VisualVM with `--locale ja`.

Built-in glossaries cover [Simplified Chinese `zh_CN`](../prompts/visualvm-zh_CN.txt), [Traditional Chinese `zh_TW`](../prompts/visualvm-zh_TW.txt), [Japanese `ja`](../prompts/visualvm-ja.txt), and [German `de`](../prompts/visualvm-de.txt). The script chooses a glossary from the catalog locale and uses the [shared prompt](../prompts/visualvm-common.txt) for other languages.

## Options

- **Model settings.** The API URL can end in `/responses` or `/chat/completions`. [`.env.example`](../.env.example) lists concurrency, reasoning effort, and custom prompt options. Leave custom prompts blank to use the built-in glossary.
- **Resume and preview.** Run `translate` again to continue from the remaining entries. Use `build --allow-partial` to preview a pack with untranslated entries still shown in the source language.
- **Plugins and upgrades.** During extraction, `--plugins USERDIR` includes installed plugins. Use `--reuse OLD_CATALOG.json` to carry over translations for the same locale when the resource key and source text match.

Glossary additions and translation corrections are welcome.

Release assets include editable catalogs and upstream notices. See the [MIT license](../LICENSE) and [upstream sources and notices](../THIRD_PARTY_NOTICES.md).
