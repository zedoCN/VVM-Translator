"""Build and maintain NetBeans locale variants in a VisualVM user directory."""

from base64 import b64decode, b64encode
from collections import defaultdict
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import javaproperties

from vvm_llm import validate_translation
from vvm_resources import (
    NON_LOCALIZABLE_KEYS, SCHEMA, VERSION, atomic_write, exclusive, logical_jar, normalize_locale, resource_path, save_json,
)

CACHED_RESOURCE_FILES = ("all-resources.dat", "all-files.dat", "all-modules.dat", "localeVariants")


def locale_jar(module, locale, branded):
    module = logical_jar(module)
    suffix = f"_visualvm_{locale}" if branded else f"_{locale}"
    return str(module.parent / "locale" / f"{module.stem}{suffix}.jar")


def write_member(archive, name, contents):
    archive.writestr(ZipInfo(name), contents, compress_type=ZIP_DEFLATED)


def require_language_file(path):
    if Path(path).suffix.lower() != ".vvm-lang":
        raise ValueError("Use a .vvm-lang language file.")


def build_pack(catalog, output, allow_partial):
    require_language_file(output)
    locale = catalog["locale"]
    plugins = set(catalog.get("plugin_modules", []))
    modules = defaultdict(dict)
    sources = defaultdict(dict)
    missing = 0
    for entry in catalog["entries"]:
        if entry["key"] in NON_LOCALIZABLE_KEYS:
            continue
        text = entry.get("translation")
        if not text:
            missing += 1
            continue
        try:
            validate_translation(entry["source"], text)
        except ValueError as exc:
            raise ValueError(f"{entry['module']}:{entry['bundle']}:{entry['key']}: {exc}") from None
        resource = PurePosixPath(entry["bundle"])
        jar_path = locale_jar(entry["module"], locale, resource.stem.endswith("_visualvm"))
        resource = str(resource.with_name(f"{resource.stem}_{locale}.properties"))
        modules[(entry["module"], jar_path)].setdefault(resource, {})[entry["key"]] = text
        sources[jar_path].setdefault(resource, {})[entry["key"]] = entry["source"]
    if missing and not allow_partial:
        raise ValueError(f"{missing} entries need translations. Use --allow-partial to build a preview.")
    if not modules:
        raise ValueError("No translations are available to package.")
    result = BytesIO()
    manifest = {"schema": SCHEMA, "locale": locale, "visualvm_version": catalog["visualvm_version"], "files": {}}
    with ZipFile(result, "w") as pack:
        for (module, name), bundles in sorted(modules.items()):
            jar_bytes = BytesIO()
            with ZipFile(jar_bytes, "w") as jar:
                for resource, values in sorted(bundles.items()):
                    write_member(jar, resource, javaproperties.dumps(values, timestamp=None, sort_keys=True))
            data = jar_bytes.getvalue()
            write_member(pack, name, data)
            manifest["files"][name] = {
                "module": module,
                "sha256": digest(data),
                "source_digests": {resource: source_digest(values) for resource, values in sources[name].items()},
            }
            if module in plugins:
                manifest["files"][name]["optional"] = True
        write_member(pack, "manifest.json", json.dumps(manifest, indent=2) + "\n")
    atomic_write(output, result.getvalue())
    return len(modules), missing


def digest(data):
    return sha256(data).hexdigest()


def source_digest(properties):
    return digest(javaproperties.dumps(properties, timestamp=None, sort_keys=True).encode("ascii"))


def is_digest(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def checked_manifest(manifest):
    if not isinstance(manifest, dict) or manifest.get("schema") != SCHEMA:
        raise ValueError("Unsupported language-pack manifest")
    locale, version, files = (manifest.get(key) for key in ("locale", "visualvm_version", "files"))
    if (not isinstance(locale, str) or normalize_locale(locale) != locale
            or not isinstance(version, str) or not VERSION.fullmatch(version)
            or not isinstance(files, dict) or not files):
        raise ValueError("Invalid language-pack manifest")
    for name, record in files.items():
        if not isinstance(record, dict) or not isinstance(record.get("module"), str):
            raise ValueError(f"Invalid language-pack file: {name}")
        module = record["module"]
        if name not in {locale_jar(module, locale, False), locale_jar(module, locale, True)}:
            raise ValueError(f"Unexpected language-pack path: {name}")
        if not is_digest(record.get("sha256")):
            raise ValueError(f"Invalid language-pack checksum: {name}")
        if "optional" in record and not isinstance(record["optional"], bool):
            raise ValueError(f"Invalid optional-module flag: {name}")
    return manifest


def read_pack(path):
    require_language_file(path)
    with ZipFile(path) as archive:
        manifest = checked_manifest(json.loads(archive.read("manifest.json")))
        files = manifest["files"]
        expected = set(files) | {"manifest.json"}
        if len(archive.namelist()) != len(expected) or set(archive.namelist()) != expected:
            raise ValueError("Unexpected or duplicate files in the language pack")
        payloads = {}
        for name, record in files.items():
            data = archive.read(name)
            if digest(data) != record["sha256"]:
                raise ValueError(f"Incorrect file checksum: {name}")
            # Locale JARs are data-only. Never install executable classes or JAR manifests.
            branded = name == locale_jar(record["module"], manifest["locale"], True)
            with ZipFile(BytesIO(data)) as jar:
                resources = jar.namelist()
                if not resources or len(set(resources)) != len(resources):
                    raise ValueError(f"Invalid resources inside locale JAR: {name}")
                for resource in resources:
                    original_bundle(resource, manifest["locale"], branded)
                source_digests = record.get("source_digests")
                if not isinstance(source_digests, dict) or set(source_digests) != set(resources) or not all(
                    is_digest(value) for value in source_digests.values()
                ):
                    raise ValueError(f"Missing or invalid source digests in {name}. Rebuild the pack from its catalog.")
            payloads[name] = data
    return manifest, payloads


def original_bundle(resource, locale, branded):
    path = PurePosixPath(resource)
    suffix = f"_{locale}.properties"
    if str(path) != resource or not path.name.endswith(suffix):
        raise ValueError(f"Invalid localized resource: {resource}")
    source = resource_path(str(path.with_name(path.name.removesuffix(suffix) + ".properties")))
    if source.stem.endswith("_visualvm") != branded:
        raise ValueError(f"Localized resource has the wrong branding: {resource}")
    return source


def check_pack_sources(vm, modules, manifest, payloads):
    locale = manifest["locale"]
    for name, record in manifest["files"].items():
        module = record["module"]
        archives = vm.module_archives(modules[module])
        branded = name == locale_jar(module, locale, True)
        with ExitStack() as stack, ZipFile(BytesIO(payloads[name])) as translated:
            source_archives = {}
            for resource, expected in record["source_digests"].items():
                origin = original_bundle(resource, locale, branded)
                source_file = archives.get(str(origin)) or archives.get(origin.name)
                if source_file is None:
                    raise ValueError(f"Source bundle archive is missing for {name}. Re-extract and rebuild the pack.")
                if source_file not in source_archives:
                    source_archives[source_file] = stack.enter_context(ZipFile(source_file))
                try:
                    current = javaproperties.loads(source_archives[source_file].read(str(origin)))
                    keys = javaproperties.loads(translated.read(resource))
                    values = {key: current[key] for key in keys}
                except KeyError:
                    raise ValueError(f"Source entries changed in {module}:{origin}. Re-extract and rebuild the pack.") from None
                if source_digest(values) != expected:
                    raise ValueError(f"Source entries changed in {module}:{origin}. Re-extract and rebuild the pack.")


def safe_userpath(root, name):
    path = root
    for part in PurePosixPath(name).parts:
        path /= part
        if path.is_symlink():
            raise ValueError(f"Refusing to write through a symbolic link: {path}")
    return path


def invalidate_resource_cache(cachedir):
    # These NetBeans indexes can retain old resource bytes or locale JAR paths after the pack changes.
    files = [safe_userpath(cachedir, name) for name in CACHED_RESOURCE_FILES]
    for file in files:
        file.unlink(missing_ok=True)


def record_install(root, pending, locale, changes):
    save_json(pending, {"locale": locale, "changes": {
        target.relative_to(root).as_posix(): {
            "before": b64encode(before).decode("ascii") if before is not None else None,
            "after": digest(after) if after is not None else None,
        } for target, (before, after) in changes.items()
    }})


def recovery_target(root, name, locale):
    if name != f".vvm-translator/{locale}.json":
        parts = PurePosixPath(name).parts
        if len(parts) != 3 or parts[1] != "locale" or str(PurePosixPath(name)) != name:
            raise ValueError(f"Invalid installation recovery path: {name}")
        suffix = f"_{locale}.jar"
        if not parts[2].endswith(suffix):
            raise ValueError(f"Invalid installation recovery JAR: {name}")
        logical_jar(f"{parts[0]}/{parts[2].removesuffix(suffix)}.jar")
    return safe_userpath(root, name)


def recover_install(root, pending, marker, cachedir):
    if not pending.exists():
        return
    journal = json.loads(pending.read_bytes())
    if (not isinstance(journal, dict) or not isinstance(journal.get("locale"), str)
            or not isinstance(journal.get("changes"), dict)):
        raise ValueError(f"Invalid installation recovery journal: {pending}")
    locale = normalize_locale(journal["locale"])
    restore = []
    for name, change in journal["changes"].items():
        target = recovery_target(root, name, locale)
        if not isinstance(change, dict) or set(change) != {"before", "after"}:
            raise ValueError(f"Invalid installation recovery record for {target}")
        before, after = change["before"], change["after"]
        if (before is not None and not isinstance(before, str)) or (after is not None and not is_digest(after)):
            raise ValueError(f"Invalid installation recovery record for {target}")
        original = b64decode(before, validate=True) if before is not None else None
        current = target.read_bytes() if target.exists() else None
        if current == original:
            continue
        if (digest(current) if current is not None else None) != after:
            raise ValueError(f"Cannot recover installation because this file was changed: {target}")
        restore.append((target, original))
    invalidate_resource_cache(cachedir)
    for target, original in restore:
        write_or_delete(target, original)
    marker.touch()
    pending.unlink()


def apply_pack(userdir, locale, replacement=None, data=None, *, cachedir=None):
    # The same state file tracks install, upgrade and uninstall ownership.
    root = Path(userdir).expanduser().resolve()
    if cachedir is None:
        cachedir = safe_userpath(root, "var/cache")
    state_dir = safe_userpath(root, ".vvm-translator")
    with exclusive(state_dir / "lock"):
        marker = safe_userpath(root, ".lastModified")
        if marker.exists() and not marker.is_file():
            raise ValueError(f"VisualVM cache marker is not a file: {marker}")
        pending = safe_userpath(root, ".vvm-translator/pending.json")
        recover_install(root, pending, marker, cachedir)
        state_file = safe_userpath(root, f".vvm-translator/{locale}.json")
        old_state = state_file.read_bytes() if state_file.exists() else None
        installed = checked_manifest(json.loads(old_state)) if old_state is not None else None
        if installed and installed["locale"] != locale:
            raise ValueError(f"Installed state belongs to a different language: {state_file}")
        if replacement is None and installed is None:
            return 0
        old_files = installed["files"] if installed else {}
        new_files = replacement["files"] if replacement else {}
        data = data or {}
        targets = {}
        for name in sorted(old_files.keys() | new_files.keys()):
            target = safe_userpath(root, name)
            current = target.read_bytes() if target.exists() else None
            if current is not None and (name not in old_files or digest(current) != old_files[name]["sha256"]):
                raise ValueError(f"Unowned or modified locale JAR, left in place: {target}")
            after = data.get(name)
            if after != current:
                targets[target] = (current, after)
        new_state = (json.dumps(replacement, indent=2) + "\n").encode("utf-8") if replacement else None
        if new_state != old_state:
            targets[state_file] = (old_state, new_state)
        invalidate_resource_cache(cachedir)
        if targets:
            record_install(root, pending, locale, targets)
            try:
                for target, (_, after) in targets.items():
                    write_or_delete(target, after)
                marker.touch()
            except (OSError, KeyboardInterrupt):
                recover_install(root, pending, marker, cachedir)
                raise
            pending.unlink()
    return len(new_files) if replacement else len(old_files)


def write_or_delete(path, contents):
    if contents is None:
        path.unlink(missing_ok=True)
    else:
        atomic_write(path, contents)
