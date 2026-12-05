"""VisualVM layout and translation-catalog handling."""

from contextlib import contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path, PurePosixPath
import re
from tempfile import NamedTemporaryFile, TemporaryDirectory
from zipfile import ZipFile

import javaproperties
from filelock import FileLock, Timeout

SCHEMA = 1
LOCALE = re.compile(r"[a-z]{2,3}(?:_(?:[A-Z]{2}|[0-9]{3}))?")
JAR_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*[.]jar")
BUNDLE_NAME = re.compile(r"Bundle(?:_visualvm)?[.]properties")
TDA_BUNDLE = "de/grimmfrost/tda/locale.properties"
VERSION = re.compile(r"\d+(?:[.]\d+)+")
MODULE_FOLDERS = ("modules", "lib", "core")
PRODUCT_BUNDLE = "org/netbeans/core/startup/Bundle_visualvm.properties"
NON_TEXT_KEY = re.compile(
    r"(?:[._-](?:icon(?:[._-]?base)?|image|mnemonic|mnem|accel|blacklist|whitelist|mime(?:type)?))$", re.I,
)
NON_LOCALIZABLE_KEYS = frozenset({
    "ALLOWED_PAC_ENGINES",
    "DefaulNoProxyHosts",
    "LookAndFeelClassName",
    "LookAndFeelCustomsClassName",
    "OpenIDE-Module-Install",
    "OpenIDE-Module-Layer",
    "OpenIDE-Module-Localizing-Bundle",
    "USE_MNEMONICS",
    "URL_Prefix_Hash_Code",
    "UpdateAllResources",
})
INTERNAL_VALUE = re.compile(r"(?:[A-Za-z_$][\w$]*[.]){2,}[A-Za-z_$][\w$]*|(?:[\w$.-]+/){2,}[\w$.-]+")
HEX_LITERAL = re.compile(r"0x[0-9a-f]+", re.IGNORECASE)


def normalize_locale(value):
    parts = value.replace("-", "_").split("_")
    locale = "_".join([parts[0].lower(), *(part.upper() for part in parts[1:])])
    if not LOCALE.fullmatch(locale):
        raise ValueError(f"Invalid Java locale: {value!r}. Use a locale such as zh_CN, ja, or pt_BR.")
    return locale


def logical_jar(value):
    path = PurePosixPath(value)
    if str(path) != value or len(path.parts) != 2 or path.parts[0] not in MODULE_FOLDERS:
        raise ValueError(f"Invalid module path: {value!r}")
    if not JAR_NAME.fullmatch(path.name):
        raise ValueError(f"Invalid module name: {value!r}")
    return path


def resource_path(value):
    path = PurePosixPath(value)
    if (path.is_absolute() or ".." in path.parts or "\\" in value or str(path) != value
            or (not BUNDLE_NAME.fullmatch(path.name) and value != TDA_BUNDLE)):
        raise ValueError(f"Invalid bundle path: {value!r}")
    return path


def launcher_settings(config):
    settings = {}
    for line in config.read_text(encoding="utf-8-sig").splitlines():
        key, _, value = line.partition("=")
        if key.strip() in {"visualvm_default_userdir", "visualvm_default_cachedir"}:
            value = value.strip()
            if len(value) >= 2 and value[0] in "\"'" and value[0] == value[-1]:
                value = value[1:-1]
            settings[key.strip()] = value
    return settings


def product_version(clusters, settings):
    for cluster in clusters:
        branding = cluster / "core/locale/core_visualvm.jar"
        if branding.is_file():
            with ZipFile(branding) as archive:
                if PRODUCT_BUNDLE in archive.namelist():
                    properties = javaproperties.loads(archive.read(PRODUCT_BUNDLE))
                    match = re.fullmatch(rf"VisualVM\s+({VERSION.pattern})", properties.get("currentVersion", ""))
                    if match:
                        return match[1]
    for member, token in (("userdir", "DEFAULT_USERDIR_ROOT"), ("cachedir", "DEFAULT_CACHEDIR_ROOT")):
        value = settings.get(f"visualvm_default_{member}", "").replace("\\", "/").rstrip("/")
        prefix = f"${{{token}}}/"
        if value.startswith(prefix) and VERSION.fullmatch(value.removeprefix(prefix)):
            return value.removeprefix(prefix)
    raise ValueError("Cannot read the VisualVM product version from its branding or standard launcher paths.")


@dataclass(frozen=True)
class VisualVM:
    root: Path
    version: str
    clusters: tuple[Path, ...]
    userdir_template: str
    cachedir_template: str

    @classmethod
    def from_path(cls, path):
        path = Path(path).expanduser().resolve()
        if path.suffix == ".app":
            path = path / "Contents/Resources/visualvm"
        config = path / "etc/visualvm.conf"
        if not config.is_file():
            raise ValueError(f"Select an unpacked VisualVM directory or VisualVM.app: {path}")
        settings = launcher_settings(config)
        cluster_list = (path / "etc/visualvm.clusters").read_text(encoding="utf-8").splitlines()
        clusters = ("platform", *(line.strip() for line in cluster_list
                                   if line.strip() and not line.lstrip().startswith("#")))
        for cluster in clusters:
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", cluster) or not (path / cluster).is_dir():
                raise ValueError(f"Invalid or missing VisualVM cluster: {cluster!r}")
        roots = tuple(path / cluster for cluster in dict.fromkeys(clusters))
        version = product_version(roots, settings)
        userdir = settings.get("visualvm_default_userdir") or f"${{DEFAULT_USERDIR_ROOT}}/{version}"
        cachedir = settings.get("visualvm_default_cachedir") or f"${{DEFAULT_CACHEDIR_ROOT}}/{version}"
        return cls(path, version, roots, userdir, cachedir)

    def default_userdir(self):
        import sys

        if sys.platform == "darwin":
            root = Path.home() / "Library/Application Support/VisualVM"
        elif sys.platform == "win32":
            root = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming")) / "VisualVM"
        else:
            root = Path.home() / ".visualvm"
        return self.launcher_directory(self.userdir_template, "userdir", root)

    def default_cachedir(self):
        import sys

        if sys.platform == "darwin":
            root = Path.home() / "Library/Caches/VisualVM"
        elif sys.platform == "win32":
            root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "VisualVM/Cache"
        else:
            root = Path.home() / ".cache/visualvm"
        return self.launcher_directory(self.cachedir_template, "cachedir", root)

    @staticmethod
    def launcher_directory(template, name, root):
        value = template.replace(f"${{DEFAULT_{name.upper()}_ROOT}}", str(root)).replace("${HOME}", str(Path.home()))
        path = Path(value).expanduser()
        if not path.is_absolute():
            raise ValueError(f"VisualVM's {name} is not absolute. Specify it using --{name}.")
        return path

    def modules(self, userdir=None):
        clusters = (Path(userdir).expanduser(), *self.clusters) if userdir is not None else self.clusters
        modules = {}
        for cluster in clusters:
            for folder in MODULE_FOLDERS:
                for jar in sorted((cluster / folder).glob("*.jar")):
                    if JAR_NAME.fullmatch(jar.name):
                        modules.setdefault(f"{folder}/{jar.name}", jar)
        return modules

    def module_archives(self, jar):
        name = f"{jar.stem}_visualvm.jar"
        candidates = (jar.parent / "locale" / name,
                      *(cluster / jar.parent.name / "locale" / name for cluster in self.clusters))
        archives = {"Bundle.properties": jar}
        branding = next((path for path in candidates if path.is_file()), None)
        if branding is not None:
            archives["Bundle_visualvm.properties"] = branding
        if jar.name == "net-java-dev-tda.jar" and (library := jar.parent / "ext/tda.jar").is_file():
            # The module's Class-Path shares this nested library's ResourceBundle with its locale JAR.
            archives[TDA_BUNDLE] = library
        return archives


def atomic_write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as temporary:
        staging = Path(temporary.name)
        try:
            temporary.write(data)
            temporary.close()
            os.replace(staging, path)
        finally:
            staging.unlink(missing_ok=True)


def save_json(path, value):
    atomic_write(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


@contextmanager
def exclusive(path):
    lock_path = Path(path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    if lock_path.is_dir() or lock_path.is_symlink():
        raise ValueError(f"Invalid lock path: {lock_path}. Remove an old lock directory only when no operation is running.")
    lock = FileLock(lock_path, timeout=0)
    try:
        lock.acquire()
    except Timeout:
        raise ValueError(f"Another operation owns {lock_path}.") from None
    try:
        yield
    finally:
        lock.release()


def identity(entry):
    return tuple(entry[name] for name in ("module", "bundle", "key"))


def read_catalog(directory):
    directory = Path(directory)
    if not directory.is_dir():
        raise ValueError(f"Expected a catalog directory: {directory}")
    header = json.loads((directory / "catalog.json").read_text(encoding="utf-8"))
    if not isinstance(header, dict) or header.get("schema") != SCHEMA:
        raise ValueError(f"Unsupported catalog format: {directory}")
    version, locale, modules = (header.get(key) for key in ("visualvm_version", "locale", "modules"))
    if (not isinstance(version, str) or not VERSION.fullmatch(version)
            or not isinstance(locale, str) or normalize_locale(locale) != locale
            or not isinstance(modules, list) or not modules or not all(isinstance(module, str) for module in modules)):
        raise ValueError(f"Invalid catalog header: {directory}")
    plugins = header.get("plugin_modules", [])
    if (not isinstance(plugins, list) or not all(isinstance(module, str) for module in plugins)
            or set(plugins) - set(modules)):
        raise ValueError(f"Invalid plugin module list: {directory}")
    if len(set(modules)) != len(modules):
        raise ValueError(f"Duplicate modules in catalog: {directory}")

    entries = []
    paths = {directory / logical_jar(module).with_suffix(".json"): module for module in modules}
    actual = {path for folder in MODULE_FOLDERS for path in (directory / folder).glob("*.json")}
    if actual - paths.keys():
        extra = min(actual - paths.keys())
        raise ValueError(f"Module file is absent from the catalog manifest: {extra}")
    for path, module in paths.items():
        rows = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(rows, list) or not rows:
            raise ValueError(f"Expected a nonempty list of translations in {path}")
        seen = set()
        for row in rows:
            if not isinstance(row, dict) or "module" in row or not all(
                isinstance(row.get(field), str) for field in ("bundle", "key", "source")
            ):
                raise ValueError(f"Invalid catalog entry in {path}: {row!r}")
            resource_path(row["bundle"])
            key = row["bundle"], row["key"]
            if key in seen:
                raise ValueError(f"Duplicate string in {path}: {key}")
            seen.add(key)
            translation = row.get("translation")
            if translation is not None and not isinstance(translation, str):
                raise ValueError(f"Invalid translation in {path}: {key}")
            entries.append({"module": module, **row})
    return {"schema": SCHEMA, "visualvm_version": version, "locale": locale, "plugin_modules": plugins, "entries": entries}


def group_catalog_entries(entries):
    modules = {}
    for entry in entries:
        modules.setdefault(entry["module"], []).append(entry)
    return modules


def save_catalog_module(directory, module, entries):
    path = directory / logical_jar(module).with_suffix(".json")
    save_json(path, [{field: value for field, value in entry.items() if field != "module"} for entry in entries])


def write_catalog(directory, catalog):
    directory = Path(directory)
    modules = group_catalog_entries(catalog["entries"])
    if not modules:
        raise ValueError("The catalog has no entries.")
    if directory.exists() or directory.is_symlink():
        raise ValueError(f"Choose a new catalog directory: {directory}")
    directory.parent.mkdir(parents=True, exist_ok=True)
    header = {key: catalog[key] for key in ("schema", "visualvm_version", "locale")}
    header["modules"] = sorted(modules)
    header["plugin_modules"] = sorted(set(catalog.get("plugin_modules", [])) & modules.keys())
    with TemporaryDirectory(prefix=".vvm-catalog-", dir=directory.parent) as temporary:
        staged = Path(temporary) / "catalog"
        save_json(staged / "catalog.json", header)
        for name, entries in sorted(modules.items()):
            save_catalog_module(staged, name, entries)
        staged.rename(directory)


def is_text(key, value):
    value = value.strip()
    return (
        any(char.isalpha() for char in value)
        and value.casefold() not in {"n/a", "null", "true", "false", "text/html", "text/plain"}
        and not HEX_LITERAL.fullmatch(value)
        and not value.startswith(("http://", "https://", "nbres:", "nbresloc:", "#"))
        and not INTERNAL_VALUE.fullmatch(value)
        and not NON_TEXT_KEY.search(key)
        and not key.endswith("/javax.swing.JSeparator")
        and key not in NON_LOCALIZABLE_KEYS
    )


def extract(vm, locale, userdir=None):
    entries = []
    for module, jar in vm.modules(userdir).items():
        for bundle_name, archive_path in vm.module_archives(jar).items():
            with ZipFile(archive_path) as archive:
                for bundle in sorted(archive.namelist()):
                    selector = bundle if "/" in bundle_name else PurePosixPath(bundle).name
                    if selector != bundle_name:
                        continue
                    for key, source in sorted(javaproperties.loads(archive.read(bundle)).items()):
                        if is_text(key, source):
                            entries.append({"module": module, "bundle": bundle, "key": key, "source": source})
    if not entries:
        raise ValueError(f"No VisualVM resource bundles found under {vm.root}")
    catalog = {"schema": SCHEMA, "visualvm_version": vm.version, "locale": locale, "entries": entries}
    if userdir is not None:
        core_modules = vm.modules()
        catalog["plugin_modules"] = sorted({entry["module"] for entry in entries} - core_modules.keys())
    return catalog


def reuse(catalog, previous):
    if previous["locale"] != catalog["locale"]:
        raise ValueError("The previous catalog uses a different locale.")
    saved = {identity(entry): entry for entry in previous["entries"] if entry.get("translation")}
    reused = 0
    for entry in catalog["entries"]:
        old = saved.get(identity(entry))
        if old and old["source"] == entry["source"]:
            entry["translation"] = old["translation"]
            reused += 1
    return reused
