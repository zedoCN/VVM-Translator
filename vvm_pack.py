"""Build and verify VisualVM language files."""

from collections import defaultdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import javaproperties

from vvm_llm import validate_translation
from vvm_resources import (
    NON_LOCALIZABLE_KEYS, SCHEMA, VERSION, atomic_write, logical_jar, normalize_locale, resource_path,
)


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
