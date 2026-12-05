"""Package VisualVM language ZIPs for the NetBeans Plugin Manager."""

from io import BytesIO
import json
import os
from pathlib import Path
import re
from shutil import which
from subprocess import CalledProcessError, run
from tempfile import TemporaryDirectory
from xml.etree.ElementTree import Element, SubElement, tostring
from zipfile import ZipFile

import javaproperties

from vvm_pack import check_pack_sources, read_pack, write_member
from vvm_resources import VERSION, atomic_write, extract

MODULE_ID = "dev.zedo.visualvm.languages"
CORE_JAR = "modules/org-graalvm-visualvm-core.jar"
IMPORT_PACKAGE = "dev/zedo/visualvm/languages/"
IMPORT_SOURCE = Path(__file__).resolve().parent / "nbm_import"
INFO_DTD = ('<!DOCTYPE module PUBLIC "-//NetBeans//DTD Autoupdate Module Info 2.5//EN" '
            '"http://www.netbeans.org/dtds/autoupdate-info-2_5.dtd">')
CONFIG_DTD = ('<!DOCTYPE module PUBLIC "-//NetBeans//DTD Module Status 1.0//EN" '
              '"http://www.netbeans.org/dtds/module-status-1_0.dtd">')


def core_dependency(vm):
    with ZipFile(vm.modules()[CORE_JAR]) as jar:
        manifest = jar.read("META-INF/MANIFEST.MF").decode("utf-8").replace("\r\n", "\n").replace("\n ", "")
    attributes = dict(line.split(": ", 1) for line in manifest.split("\n\n", 1)[0].splitlines() if ": " in line)
    name = attributes.get("OpenIDE-Module", "")
    implementation = attributes.get("OpenIDE-Module-Implementation-Version", "")
    if (not re.fullmatch(r"org\.graalvm\.visualvm\.core(?:/\d+)?", name)
            or not re.fullmatch(r"[A-Za-z0-9_.-]+", implementation)):
        raise ValueError("Cannot determine the exact VisualVM core module dependency.")
    return f"{name} = {implementation}"


def xml_document(element, doctype):
    return f'<?xml version="1.0" encoding="UTF-8"?>\n{doctype}\n'.encode() + tostring(element, encoding="utf-8")


def module_jar(attributes, assets):
    lines = ["Manifest-Version: 1.0"]
    for key, value in attributes.items():
        line = f"{key}: {value}"
        lines.append(line[:70])
        lines.extend(" " + line[index:index + 69] for index in range(70, len(line), 69))
    result = BytesIO()
    with ZipFile(result, "w") as jar:
        write_member(jar, "META-INF/MANIFEST.MF", "\r\n".join([*lines, "", ""]).encode("ascii"))
        for path, contents in sorted(assets.items()):
            write_member(jar, path, contents)
    return result.getvalue()


def import_plugin(vm):
    platform = vm.root / "platform"
    flatlaf = next((platform / "modules/ext").glob("flatlaf-*.jar"), None)
    if flatlaf is None or not re.fullmatch(r"flatlaf-[0-9.]+\.jar", flatlaf.name):
        raise ValueError("ZIP import requires VisualVM's bundled FlatLaf library.")
    compiler = (Path(os.environ["JAVA_HOME"]) / "bin/javac") if os.environ.get("JAVA_HOME") else which("javac")
    if compiler is None:
        raise ValueError("Install a JDK to build the ZIP import plugin.")
    classpath = os.pathsep.join(str(path) for path in (platform / "lib/*", platform / "modules/*", flatlaf))
    with TemporaryDirectory(prefix="vvm-java-") as directory:
        classes = Path(directory)
        try:
            run([compiler, "--release", "8", "-encoding", "UTF-8", "-classpath", classpath,
                 "-d", classes, *sorted(IMPORT_SOURCE.rglob("*.java"))], check=True)
        except CalledProcessError as error:
            raise ValueError("Could not compile the ZIP import plugin.") from error
        assets = {p.relative_to(classes).as_posix(): p.read_bytes() for p in classes.rglob("*.class")}
    assets.update({p.relative_to(IMPORT_SOURCE).as_posix(): p.read_bytes()
                   for p in IMPORT_SOURCE.rglob("*") if p.is_file() and p.suffix in {".png", ".properties", ".xml"}})
    dependencies = (
        f"org.netbeans.libs.flatlaf/1 = {flatlaf.stem.removeprefix('flatlaf-')}, "
        "org.netbeans.modules.autoupdate.services, org.netbeans.modules.autoupdate.ui, "
        "org.netbeans.modules.options.api/1, org.openide.modules, org.openide.util, "
        "org.openide.util.lookup, org.openide.util.ui, org.openide.windows"
    )
    return assets, dependencies


def build_nbm(vm, packs, output, version, plugins=None, external=False, zip_import=False):
    if output.suffix.lower() != ".nbm" or any(pack.resolve() == output.resolve() for pack in packs):
        raise ValueError("Use a separate .nbm output file.")
    if not VERSION.fullmatch(version):
        raise ValueError("The NBM version must contain dot-separated numbers, such as 1.0.")
    if external and len(packs) != 1:
        raise ValueError("An external NBM adds one language. Supply exactly one language ZIP.")
    if external and zip_import:
        raise ValueError("ZIP import belongs in the main language NBM.")

    modules = vm.modules(plugins)
    locales = set()
    resources = {}
    for pack in packs:
        manifest, payloads = read_pack(pack)
        locale = manifest["locale"]
        if manifest["visualvm_version"] != vm.version:
            raise ValueError(f"{pack} targets VisualVM {manifest['visualvm_version']}, expected {vm.version}.")
        if locale in locales:
            raise ValueError(f"More than one ZIP for {locale}. Build one catalog for this language first.")
        locales.add(locale)
        files = manifest["files"]
        missing = {entry["module"] for entry in files.values() if not entry.get("optional") and entry["module"] not in modules}
        if missing:
            raise ValueError(f"Required modules are missing: {', '.join(sorted(missing))}")
        available = {name: entry for name, entry in files.items() if entry["module"] in modules}
        check_pack_sources(vm, modules, {**manifest, "files": available}, payloads)
        if resources.keys() & payloads.keys():
            raise ValueError("The language ZIPs contain overlapping locale JAR paths.")
        resources.update(payloads)
    if not resources and not zip_import:
        raise ValueError("Supply at least one language pack.")

    languages = ", ".join(sorted(locales))
    module = f"{MODULE_ID}.{languages.lower()}" if external else MODULE_ID
    name = module.replace(".", "-")
    module_path = f"modules/{name}.jar"
    attributes = {
        "OpenIDE-Module": module,
        "OpenIDE-Module-Name": f"VisualVM Language Pack ({languages})" if languages else "VisualVM Languages",
        "OpenIDE-Module-Display-Category": "Localization",
        "OpenIDE-Module-Specification-Version": version,
        "OpenIDE-Module-Module-Dependencies": core_dependency(vm),
        "OpenIDE-Module-Short-Description": f"VisualVM {vm.version} translations",
        "AutoUpdate-Show-In-Client": "true",
    }
    assets = {}
    if zip_import:
        assets, dependencies = import_plugin(vm)
        attributes["OpenIDE-Module-Layer"] = f"{IMPORT_PACKAGE}layer.xml"
        attributes["OpenIDE-Module-Module-Dependencies"] += f", {dependencies}"
        attributes["OpenIDE-Module-Public-Packages"] = "-"
    info = Element("module", codenamebase=module, distribution="", downloadsize="0", needsrestart="true", **{"global": "false"})
    SubElement(info, "manifest", attributes)
    config = Element("module", name=module)
    for key, value in {"autoload": "false", "eager": "false", "enabled": "true", "jar": module_path,
                       "reloadable": "false"}.items():
        SubElement(config, "param", name=key).text = value
    info_xml = xml_document(info, INFO_DTD)
    config_xml = xml_document(config, CONFIG_DTD)
    if zip_import:
        sources = {}
        for row in extract(vm, "en", plugins)["entries"]:
            entries = sources.setdefault(row["module"], {}).setdefault(row["bundle"], {})
            entries[row["key"]] = javaproperties.dumps({row["key"]: row["source"]}, timestamp=None, sort_keys=True)
        index = {"visualvm": vm.version, "version": version, "sources": sources}
        assets[f"{IMPORT_PACKAGE}index.json"] = json.dumps(index).encode("ascii")
        installed = {"locales": ",".join(sorted(locales)), "files": ",".join(sorted(resources))}
        assets[f"{IMPORT_PACKAGE}installed.properties"] = javaproperties.dumps(installed, timestamp=None).encode("ascii")
        assets[f"{IMPORT_PACKAGE}info.xml"] = info_xml
        assets[f"{IMPORT_PACKAGE}config.xml"] = config_xml

    result = BytesIO()
    with ZipFile(result, "w") as nbm:
        write_member(nbm, "Info/info.xml", info_xml)
        write_member(nbm, f"netbeans/config/Modules/{name}.xml", config_xml)
        write_member(nbm, f"netbeans/{module_path}", module_jar(attributes, assets))
        for path, payload in sorted(resources.items()):
            write_member(nbm, f"netbeans/{path}", payload)
    atomic_write(output, result.getvalue())
    return languages, len(resources)
