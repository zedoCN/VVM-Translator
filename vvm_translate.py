#!/usr/bin/env python3
"""Command-line workflow for VisualVM language packs."""

import argparse
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import signal
from urllib.parse import urlsplit
from zipfile import BadZipFile

from dotenv import dotenv_values
from openai import DEFAULT_MAX_RETRIES

from vvm_llm import (
    DEFAULT_BATCH_CHAR_LIMIT,
    PROTOCOL_PATHS,
    REASONING_EFFORTS,
    LLMTranslator,
    batches,
    translate_batches,
)
from vvm_nbm import backup_legacy_languages, build_nbm
from vvm_pack import apply_pack, build_pack, check_pack_sources, digest, read_pack
from vvm_resources import NON_LOCALIZABLE_KEYS, VisualVM, exclusive, extract, normalize_locale, read_catalog, reuse, save_json

PROMPTS = Path(__file__).resolve().parent / "prompts"


def settings(args):
    env_path = (args.env_file or Path.cwd() / ".env").expanduser().resolve()
    if args.env_file and not env_path.is_file():
        raise ValueError(f"Configuration file does not exist: {env_path}")
    values = dotenv_values(env_path) if env_path.is_file() else {}
    return {**values, **os.environ}, env_path.parent


def target_locale(args, env):
    return normalize_locale(args.locale or env.get("VVM_TARGET_LOCALE") or "zh_CN")


def extract_command(args):
    env, _ = settings(args)
    vm = VisualVM.from_path(args.visualvm)
    with exclusive(args.output.with_name(args.output.name + ".lock")):
        catalog = extract(vm, target_locale(args, env), args.plugins)
        prior = args.reuse or (args.output if args.output.is_file() else None)
        reused = reuse(catalog, read_catalog(prior)) if prior else 0
        save_json(args.output, catalog)
    print(f"VisualVM {vm.version}: {len(catalog['entries'])} entries for {catalog['locale']}, "
          f"{reused} reused. Saved to {args.output}.")


def system_prompt(args, env, config_dir, locale):
    if args.prompt_file:
        return args.prompt_file.expanduser().read_text(encoding="utf-8")
    if args.system_prompt is not None:
        return args.system_prompt
    inline = env.get("VVM_SYSTEM_PROMPT")
    file = env.get("VVM_SYSTEM_PROMPT_FILE")
    if inline and file:
        raise ValueError("Set either VVM_SYSTEM_PROMPT or VVM_SYSTEM_PROMPT_FILE.")
    if file:
        return (config_dir / Path(file).expanduser()).read_text(encoding="utf-8")
    if inline:
        return inline
    common = (PROMPTS / "visualvm-common.txt").read_text(encoding="utf-8").strip()
    language = locale.partition("_")[0]
    for name in dict.fromkeys((locale, language)):
        glossary = PROMPTS / f"visualvm-{name}.txt"
        if glossary.is_file():
            return f"{common}\n\n{glossary.read_text(encoding='utf-8').strip()}"
    return common


@contextmanager
def stop_dispatch_on_interrupt():
    stop = False

    def request_stop(_signal, _frame):
        nonlocal stop
        stop = True

    previous = signal.signal(signal.SIGINT, request_stop)
    try:
        yield lambda: stop
    finally:
        signal.signal(signal.SIGINT, previous)


def translate_command(args):
    env, config_dir = settings(args)
    with exclusive(args.catalog.with_name(args.catalog.name + ".lock")):
        catalog = read_catalog(args.catalog)
        pending = [entry for entry in catalog["entries"]
                   if entry["key"] not in NON_LOCALIZABLE_KEYS and not entry.get("translation")]
        entries = pending[:args.limit]
        if not entries:
            print("All translatable catalog entries already have translations.")
            return
        model = args.model or env.get("VVM_LLM_MODEL")
        if not model:
            raise ValueError("Set VVM_LLM_MODEL in .env or pass --model.")
        locale = catalog["locale"]
        configured_locale = env.get("VVM_TARGET_LOCALE")
        language = args.language
        if not language and (not configured_locale or normalize_locale(configured_locale) == locale):
            language = env.get("VVM_TARGET_LANGUAGE")
        concurrency = numeric_setting(args.concurrency, env, "VVM_CONCURRENCY", 1, positive)
        char_limit = numeric_setting(
            args.batch_char_limit, env, "VVM_BATCH_CHAR_LIMIT", DEFAULT_BATCH_CHAR_LIMIT, nonnegative,
        )
        max_retries = numeric_setting(args.max_retries, env, "VVM_API_MAX_RETRIES", DEFAULT_MAX_RETRIES, nonnegative)
        client = LLMTranslator(
            env.get("OPENAI_BASE_URL") or "https://api.openai.com/v1", env.get("OPENAI_API_KEY"),
            model, language or locale, locale, system_prompt(args, env, config_dir, locale), args.timeout,
            args.api_protocol or env.get("VVM_API_PROTOCOL"), args.reasoning_effort or env.get("VVM_REASONING_EFFORT"),
            max_retries=max_retries,
        )
        done = 0
        work = batches(entries, args.batch_size, char_limit)
        print(f"Translating via {PROTOCOL_PATHS[client.protocol]}, up to {concurrency} concurrent batches.", flush=True)
        with closing(client), stop_dispatch_on_interrupt() as stopping:
            for batch, values in translate_batches(client, work, min(concurrency, len(entries)), stopping):
                for entry, value in zip(batch, values, strict=True):
                    entry["translation"] = value
                save_json(args.catalog, catalog)
                done += len(batch)
                print(f"Saved {done}/{len(entries)} selected translations.", flush=True)
        print(f"{len(pending) - done} entries still need translation.")


def build_command(args):
    if args.catalog.resolve() == args.output.resolve():
        raise ValueError("Use a separate path for the built pack.")
    catalog = read_catalog(args.catalog)
    jars, missing = build_pack(catalog, args.output, args.allow_partial)
    print(f"Built {args.output}: {jars} locale JARs for {catalog['locale']}, {missing} untranslated entries.")


def build_nbm_command(args):
    vm = VisualVM.from_path(args.visualvm)
    languages, jars = build_nbm(vm, args.packs, args.output, args.version, args.plugins, args.external, args.language_manager)
    summary = f"{jars} locale JARs for {languages}" if languages else "language manager without bundled translations"
    print(f"Built {args.output}: {summary}.")


def backup_legacy_command(args):
    vm = VisualVM.from_path(args.visualvm)
    userdir = profile_directory(vm, args.userdir)
    files = backup_legacy_languages(vm, userdir, args.output)
    for path in files:
        print(f"Backed up {path}")
    if not files:
        print("No installed language files from the legacy manager were found.")


def build_language_index_command(args):
    updates = {}
    for filename, url, name, version in args.asset:
        pack = Path(filename)
        if pack.resolve() == args.output.resolve():
            raise ValueError("Use a separate path for the repository index.")
        address = urlsplit(url)
        if address.scheme != "https" or not address.hostname or address.username is not None or address.fragment:
            raise ValueError(f"Expected an HTTPS release asset URL for {pack}.")
        manifest, _ = read_pack(pack)
        visualvm, locale = manifest["visualvm_version"], manifest["locale"]
        if (visualvm, locale) in updates:
            raise ValueError(f"More than one release for VisualVM {visualvm}, locale {locale}.")
        if not name.strip() or not version.strip():
            raise ValueError("Language display name and release version must not be empty.")
        updates[visualvm, locale] = {
            "visualvm": visualvm, "locale": locale, "name": name, "version": version,
            "url": url, "sha256": digest(pack.read_bytes()),
        }
    releases = {}
    with exclusive(args.output.with_name(args.output.name + ".lock")):
        if args.output.exists():
            stored = json.loads(args.output.read_bytes())
            if not isinstance(stored, dict) or stored.get("schema") != 1 or not isinstance(stored.get("releases"), list):
                raise ValueError(f"Invalid language index: {args.output}")
            for entry in stored["releases"]:
                if not isinstance(entry, dict) or not all(isinstance(entry.get(k), str) for k in (
                    "visualvm", "locale", "name", "version", "url", "sha256",
                )):
                    raise ValueError(f"Invalid language index entry: {args.output}")
                key = entry["visualvm"], entry["locale"]
                if key in releases:
                    raise ValueError(f"Duplicate entry in language index: {key}")
                releases[key] = entry
        releases.update(updates)
        save_json(args.output, {"schema": 1, "releases": [releases[key] for key in sorted(releases)]})
    print(f"Built {args.output}: {len(releases)} compatible language releases.")


def install_command(args):
    vm = VisualVM.from_path(args.visualvm)
    userdir = profile_directory(vm, args.userdir)
    cachedir = cache_directory(vm, userdir, args)
    manifest, payloads = read_pack(args.pack)
    if manifest["visualvm_version"] != vm.version:
        raise ValueError(f"The pack targets VisualVM {manifest['visualvm_version']}; this install is {vm.version}.")
    modules = vm.modules(userdir)
    missing = {entry["module"] for entry in manifest["files"].values()
               if not entry.get("optional") and entry["module"] not in modules}
    if missing:
        raise ValueError(f"Required modules are missing: {', '.join(sorted(missing))}")
    available = {name: entry for name, entry in manifest["files"].items() if entry["module"] in modules}
    deferred = {entry["module"] for name, entry in manifest["files"].items() if name not in available}
    if deferred:
        print(f"Deferred translations for {len(deferred)} optional modules. Reinstall this pack after adding them.")
    if not available:
        return
    manifest["files"] = available
    payloads = {name: payloads[name] for name in available}
    check_pack_sources(vm, modules, manifest, payloads)
    locale = manifest["locale"]
    count = apply_pack(userdir, locale, manifest, payloads, cachedir=cachedir)
    print(f"Installed {count} locale JARs for {locale} in {userdir}. Restart VisualVM.")


def uninstall_command(args):
    env, _ = settings(args)
    locale = target_locale(args, env)
    vm = VisualVM.from_path(args.visualvm)
    userdir = profile_directory(vm, args.userdir)
    cachedir = cache_directory(vm, userdir, args)
    count = apply_pack(userdir, locale, cachedir=cachedir)
    print(f"Removed {count} managed locale JARs for {locale} from {userdir}.")


def profile_directory(vm, option):
    path = (option or vm.default_userdir()).expanduser().resolve()
    if path.is_relative_to(vm.root) or any(parent.suffix == ".app" for parent in (path, *path.parents)):
        raise ValueError("Specify a user directory outside the VisualVM installation and app bundle.")
    return path


def cache_directory(vm, userdir, args):
    default = userdir / "var/cache" if args.userdir else None
    path = (args.cachedir or default or vm.default_cachedir()).expanduser().resolve()
    if path == userdir or path.is_relative_to(vm.root) or any(parent.suffix == ".app" for parent in (path, *path.parents)):
        raise ValueError("Specify a cache directory separate from the user directory and installation.")
    return path


def positive(value):
    count = int(value)
    if count < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return count


def nonnegative(value):
    count = int(value)
    if count < 0:
        raise argparse.ArgumentTypeError("expected a nonnegative integer")
    return count


def numeric_setting(cli_value, env, name, default, parse):
    if cli_value is not None:
        return cli_value
    value = env.get(name)
    if not value:
        return default
    try:
        return parse(value)
    except (ValueError, argparse.ArgumentTypeError):
        raise ValueError(f"Invalid integer setting: {name}.") from None


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, help="Configuration file (default: .env in the current directory)")
    commands = parser.add_subparsers(dest="command", required=True)
    extract_parser = commands.add_parser("extract", help="Read a VisualVM installation into an editable catalog")
    extract_parser.add_argument("visualvm", type=Path)
    extract_parser.add_argument("output", type=Path)
    extract_parser.add_argument("--locale", help="Java language/region such as zh_CN or pt_BR")
    extract_parser.add_argument("--plugins", type=Path, metavar="USERDIR", help="Also read modules from this profile")
    extract_parser.add_argument("--reuse", type=Path, help="Keep translations of unchanged entries from a catalog")
    extract_parser.set_defaults(run=extract_command)

    translate_parser = commands.add_parser("translate", help="Translate pending catalog entries through an LLM")
    translate_parser.add_argument("catalog", type=Path)
    translate_parser.add_argument("--model")
    translate_parser.add_argument("--api-protocol", choices=PROTOCOL_PATHS,
                                  help="Override the protocol inferred from the API URL")
    translate_parser.add_argument("--reasoning-effort", choices=REASONING_EFFORTS,
                                  help="Model reasoning effort (default: VVM_REASONING_EFFORT or the server default)")
    translate_parser.add_argument("--language", help="Target language name for the model")
    prompt = translate_parser.add_mutually_exclusive_group()
    prompt.add_argument("--system-prompt", help="Override the default translation system prompt")
    prompt.add_argument("--prompt-file", type=Path, help="Read the system prompt from a UTF-8 file")
    translate_parser.add_argument("--batch-size", default=24, type=positive)
    translate_parser.add_argument("--batch-char-limit", type=nonnegative,
                                  help="Split batches around this many record characters; 0 disables this rule")
    translate_parser.add_argument("--concurrency", type=positive, help="Total parallel API requests (default: VVM_CONCURRENCY or 1)")
    translate_parser.add_argument("--timeout", default=120, type=positive, help="Request timeout in seconds")
    translate_parser.add_argument("--max-retries", type=nonnegative,
                                  help="Retries for transient API failures (default: VVM_API_MAX_RETRIES or the SDK default)")
    translate_parser.add_argument("--limit", type=positive, help="Translate at most this many pending entries")
    translate_parser.set_defaults(run=translate_command)

    builder = commands.add_parser("build", help="Generate a ZIP containing locale JARs")
    builder.add_argument("catalog", type=Path)
    builder.add_argument("output", type=Path)
    builder.add_argument("--allow-partial", action="store_true", help="Let untranslated entries fall back to VisualVM's defaults")
    builder.set_defaults(run=build_command)

    nbm = commands.add_parser("build-nbm", help="Package language ZIPs for VisualVM's Plugin Manager")
    nbm.add_argument("visualvm", type=Path)
    nbm.add_argument("output", type=Path)
    nbm.add_argument("packs", type=Path, nargs="*", help="Optional bundled language ZIPs for a language manager")
    nbm.add_argument("--version", default="1.0", help="NetBeans module version for updates")
    nbm.add_argument("--plugins", type=Path, metavar="USERDIR", help="Verify sources of installed optional plugins")
    nbm.add_argument("--external", action="store_true", help="Build a separately installable additional language")
    nbm.add_argument("--language-manager", "--import-zip", action="store_true",
                     help="Include VisualVM's language manager (requires a JDK to build)")
    nbm.set_defaults(run=build_nbm_command)

    backup = commands.add_parser("backup-legacy", help="Save a legacy manager's installed languages before an upgrade")
    backup.add_argument("visualvm", type=Path)
    backup.add_argument("output", type=Path, help="Directory for the exported language files")
    backup.add_argument("--userdir", type=Path, help="VisualVM profile directory")
    backup.set_defaults(run=backup_legacy_command)

    index = commands.add_parser("build-language-index", help="Index published language assets by VisualVM version and locale")
    index.add_argument("output", type=Path)
    index.add_argument("--asset", action="append", nargs=4, required=True, metavar=("PACK", "URL", "NAME", "VERSION"))
    index.set_defaults(run=build_language_index_command)

    installer = commands.add_parser("install", help="Add a pack to a VisualVM user directory")
    installer.add_argument("visualvm", type=Path)
    installer.add_argument("pack", type=Path)
    installer.add_argument("--userdir", type=Path, help="VisualVM profile (default: its standard versioned profile)")
    installer.add_argument("--cachedir", type=Path, help="Same cache directory used to launch VisualVM")
    installer.set_defaults(run=install_command)

    uninstaller = commands.add_parser("uninstall", help="Remove this tool's locale JARs from a VisualVM profile")
    uninstaller.add_argument("visualvm", type=Path)
    uninstaller.add_argument("--locale")
    uninstaller.add_argument("--userdir", type=Path, help="Same profile used for install")
    uninstaller.add_argument("--cachedir", type=Path, help="Same cache directory used to launch VisualVM")
    uninstaller.set_defaults(run=uninstall_command)
    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    try:
        args.run(args)
    except (ValueError, OSError, KeyError, BadZipFile) as exc:
        # Chat API errors are sanitized before reaching here.
        parser.exit(1, f"Error: {exc}\n")
    except KeyboardInterrupt:
        parser.exit(130, "Interrupted. Saved translation batches are retained.\n")


if __name__ == "__main__":
    main()
