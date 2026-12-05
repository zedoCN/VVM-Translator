"""Validate translation coverage and stage release artifacts from a single source tree."""

from pathlib import Path
from tempfile import TemporaryDirectory

from vvm_nbm import build_nbm
from vvm_pack import build_pack, digest
from vvm_resources import exclusive, extract, identity, read_catalog


def source_entries(catalog):
    return {identity(entry): entry["source"] for entry in catalog["entries"]}


def check_coverage(directory, entries, expected):
    missing = expected.keys() - entries.keys()
    extra = entries.keys() - expected.keys()
    changed = {key for key in expected.keys() & entries.keys() if expected[key] != entries[key]}
    for mismatches, reason in ((missing, "Missing source"), (extra, "Unexpected source"), (changed, "Changed source")):
        if mismatches:
            example = ":".join(min(mismatches))
            raise ValueError(f"{directory}: {reason} in {example} ({len(mismatches)} entries).")


def build_release(vm, catalogs, output, version, plugins, preview):
    if plugins is not None and not plugins.is_dir():
        raise ValueError(f"Plugin profile does not exist: {plugins}")
    directories = sorted(path for path in catalogs.iterdir() if path.is_dir())
    if not directories:
        raise ValueError(f"No translation catalogs under {catalogs}.")

    source = extract(vm, "en", plugins)
    expected = source_entries(source)
    expected_plugins = set(source.get("plugin_modules", ()))
    available = vm.modules(plugins)
    preview_entries = None
    builds = []
    for directory in directories:
        catalog = read_catalog(directory)
        locale = catalog["locale"]
        if catalog["visualvm_version"] != vm.version or locale != directory.name:
            raise ValueError(f"Incorrect VisualVM version or locale in {directory}.")
        optional = set(catalog["plugin_modules"])
        entries = source_entries(catalog)
        if preview:
            if optional & available.keys():
                raise ValueError(f"{directory}: Bundled modules are marked optional.")
            check_coverage(directory, {key: value for key, value in entries.items() if key[0] not in optional}, expected)
            if preview_entries is None:
                preview_entries = entries
            check_coverage(directory, entries, preview_entries)
        else:
            if optional != expected_plugins:
                difference = ", ".join(sorted(optional ^ expected_plugins))
                raise ValueError(f"{directory}: Optional source modules do not match the plugin profile: {difference}.")
            check_coverage(directory, entries, expected)
        builds.append(catalog)

    output.parent.mkdir(parents=True, exist_ok=True)
    with exclusive(output.with_name(output.name + ".lock")):
        if output.exists() or output.is_symlink():
            raise ValueError(f"Choose a new release output directory: {output}.")
        with TemporaryDirectory(prefix=".vvm-release-", dir=output.parent) as temporary:
            staged = Path(temporary) / "release"
            staged.mkdir()
            assets = []
            for catalog in builds:
                pack = staged / f"visualvm-{vm.version}-{catalog['locale']}.vvm-lang"
                count, _ = build_pack(catalog, pack, allow_partial=False)
                assets.append(pack)
                print(f"Built {pack.name}: {count} locale JARs.")
            manager = staged / f"visualvm-{vm.version}-language-manager-{version}.nbm"
            build_nbm(vm, manager, version)
            assets.append(manager)
            checksums = "".join(f"{digest(asset.read_bytes())}  {asset.name}\n" for asset in sorted(assets))
            (staged / "SHA256SUMS").write_bytes(checksums.encode("ascii"))
            staged.rename(output)
    scope = "Preview artifacts (bundled sources verified)" if preview else "Release artifacts (all sources verified)"
    print(f"{scope}: {output}")
