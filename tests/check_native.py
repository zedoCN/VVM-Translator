"""Run the native language lifecycle against a supplied stock VisualVM installation."""

from argparse import ArgumentParser
import os
from pathlib import Path
from subprocess import run
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from vvm_nbm import build_nbm
from vvm_pack import build_pack
from vvm_resources import VisualVM, extract


def pack(vm, output, locale, plugins):
    catalog = extract(vm, locale, plugins)
    sources = {"&File": "ファイル(&F)" if locale == "ja" else "Datei(&F)", "Review {0}": "Prüfen {0}"}
    catalog["entries"] = [
        {**entry, "translation": sources[entry["source"]]}
        for entry in catalog["entries"]
        if entry["source"] in sources
    ]
    build_pack(catalog, output, allow_partial=False)


def write_plugin(path, source):
    with ZipFile(path, "w") as jar:
        jar.writestr("fixture/Bundle.properties", f"Label={source}\n")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("visualvm", type=Path)
    args = parser.parse_args()
    vm = VisualVM.from_path(args.visualvm)
    root = Path(__file__).resolve().parents[1]
    java_bin = Path(os.environ["JAVA_HOME"]) / "bin" if os.environ.get("JAVA_HOME") else Path()
    extensions = vm.clusters[0] / "modules/ext"
    with TemporaryDirectory(prefix="vvm-native-test-") as directory:
        work = Path(directory)
        profile = work / "profile"
        profile.mkdir()
        fake_platform = work / "platform"
        fake_platform.mkdir()
        fixture = work / "plugins"
        (fixture / "modules").mkdir(parents=True)
        optional = fixture / "modules/review-optional.jar"
        modified = work / "changed.jar"
        write_plugin(optional, "Review {0}")
        write_plugin(modified, "Review all values {0}")

        japanese, german = work / "ja.vvm-lang", work / "de.vvm-lang"
        pack(vm, japanese, "ja", None)
        pack(vm, german, "de", fixture)
        legacy, manager, upgrade = (work / f"{name}.nbm" for name in ("legacy", "manager", "upgrade"))
        build_nbm(vm, [japanese], legacy, "1.4")
        build_nbm(vm, [], manager, "1.5", zip_import=True)
        build_nbm(vm, [], upgrade, "1.6", zip_import=True)
        marker = work / "manager.jar"
        with ZipFile(upgrade) as archive:
            marker.write_bytes(archive.read("netbeans/modules/dev-zedo-visualvm-languages.jar"))
        classpath = os.pathsep.join(map(str, (marker, extensions / "updater.jar", next(extensions.glob("flatlaf-*.jar")), work)))
        run([str(java_bin / "javac"), "-cp", classpath, "-d", work, root / "tests/NativeLanguageLifecycle.java"], check=True)
        result = run([
            str(java_bin / "java"), "-Djava.awt.headless=true",
            f"-Dnetbeans.user={profile}", f"-Dnetbeans.home={fake_platform}", "-cp", classpath,
            "dev.zedo.visualvm.languages.NativeLanguageLifecycle", profile, *vm.clusters[:2],
            legacy, manager, upgrade, german, optional, modified,
            sys.executable, root / "vvm_translate.py", args.visualvm.resolve(),
        ], capture_output=True, text=True, errors="replace")
        if result.returncode:
            raise SystemExit(result.stdout + result.stderr)
        print(result.stdout.strip())


if __name__ == "__main__":
    main()
