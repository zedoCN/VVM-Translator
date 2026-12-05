"""Build preview packs and verify their sources against a VisualVM installation."""

from argparse import ArgumentParser
from pathlib import Path

from vvm_pack import build_pack, check_pack_sources, read_pack
from vvm_resources import VisualVM, read_catalog


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("visualvm", type=Path)
    parser.add_argument("catalogs", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    vm = VisualVM.from_path(args.visualvm)
    modules = vm.modules()
    catalogs = sorted(path for path in args.catalogs.iterdir() if path.is_dir())
    if not catalogs:
        raise ValueError(f"No translation catalogs under {args.catalogs}")
    for directory in catalogs:
        catalog = read_catalog(directory)
        locale = catalog["locale"]
        if catalog["visualvm_version"] != vm.version or locale != directory.name:
            raise ValueError(f"Incorrect VisualVM version or locale in {directory}")
        output = args.output / f"visualvm-{vm.version}-{locale}.vvm-lang"
        count, _ = build_pack(catalog, output, allow_partial=False)
        manifest, payloads = read_pack(output)
        available = {}
        for name, record in manifest["files"].items():
            if record["module"] in modules:
                available[name] = record
            elif not record.get("optional"):
                raise ValueError(f"Required source module is missing: {record['module']}")
        check_pack_sources(vm, modules, {**manifest, "files": available}, payloads)
        print(f"Built {output.name}: {count} locale JARs, verified {len(available)} against VisualVM.")


if __name__ == "__main__":
    main()
