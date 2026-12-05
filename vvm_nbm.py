"""Package VisualVM language ZIPs for the NetBeans Plugin Manager."""

from io import BytesIO
import re
from xml.etree.ElementTree import Element, SubElement, tostring
from zipfile import ZipFile

from vvm_pack import check_pack_sources, read_pack, write_member
from vvm_resources import VERSION, atomic_write

MODULE_ID = "dev.zedo.visualvm.languages"
CORE_JAR = "modules/org-graalvm-visualvm-core.jar"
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


def module_jar(attributes):
    lines = ["Manifest-Version: 1.0"]
    for key, value in attributes.items():
        line = f"{key}: {value}"
        lines.append(line[:70])
        lines.extend(" " + line[index:index + 69] for index in range(70, len(line), 69))
    result = BytesIO()
    with ZipFile(result, "w") as jar:
        write_member(jar, "META-INF/MANIFEST.MF", "\r\n".join([*lines, "", ""]).encode("ascii"))
    return result.getvalue()


def build_nbm(vm, packs, output, version, plugins=None, external=False):
    if output.suffix.lower() != ".nbm" or any(pack.resolve() == output.resolve() for pack in packs):
        raise ValueError("Use a separate .nbm output file.")
    if not VERSION.fullmatch(version):
        raise ValueError("The NBM version must contain dot-separated numbers, such as 1.0.")
    if external and len(packs) != 1:
        raise ValueError("An external NBM adds one language. Supply exactly one language ZIP.")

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
    if not resources:
        raise ValueError("Supply at least one language pack.")

    languages = ", ".join(sorted(locales))
    module = f"{MODULE_ID}.{languages.lower()}" if external else MODULE_ID
    name = module.replace(".", "-")
    module_path = f"modules/{name}.jar"
    attributes = {
        "OpenIDE-Module": module,
        "OpenIDE-Module-Name": f"VisualVM Language Pack ({languages})",
        "OpenIDE-Module-Display-Category": "Localization",
        "OpenIDE-Module-Specification-Version": version,
        "OpenIDE-Module-Module-Dependencies": core_dependency(vm),
        "OpenIDE-Module-Short-Description": f"VisualVM {vm.version} translations",
        "AutoUpdate-Show-In-Client": "true",
    }
    info = Element("module", codenamebase=module, distribution="", downloadsize="0", needsrestart="true", **{"global": "false"})
    SubElement(info, "manifest", attributes)
    config = Element("module", name=module)
    for key, value in {"autoload": "false", "eager": "false", "enabled": "true", "jar": module_path,
                       "reloadable": "false"}.items():
        SubElement(config, "param", name=key).text = value

    result = BytesIO()
    with ZipFile(result, "w") as nbm:
        write_member(nbm, "Info/info.xml", xml_document(info, INFO_DTD))
        write_member(nbm, f"netbeans/config/Modules/{name}.xml", xml_document(config, CONFIG_DTD))
        write_member(nbm, f"netbeans/{module_path}", module_jar(attributes))
        for path, payload in sorted(resources.items()):
            write_member(nbm, f"netbeans/{path}", payload)
    atomic_write(output, result.getvalue())
    return languages, len(resources)
