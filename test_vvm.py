import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Event, Thread
import time
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import javaproperties

from vvm_llm import (
    BatchFormatError, LLMTranslator, grouped_batch_input, repair_mnemonic, resolve_api_route, translate_batches,
    validate_translation,
)
from vvm_nbm import MODULE_ID, build_nbm
from vvm_pack import apply_pack, build_pack, read_pack
from vvm_resources import VisualVM, extract, read_catalog, reuse
from vvm_translate import build_parser, system_prompt

SCRIPT = Path(__file__).with_name("vvm_translate.py")


def request_rows(text):
    return {
        entry_id: {"module": group["module"], "bundle": group["bundle"], "key": key, "source": source}
        for group in json.loads(text)["groups"]
        for entry_id, key, source, *_ in group["items"]
    }


class TranslationTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.app = self.root / "visualvm"
        (self.app / "etc").mkdir(parents=True)
        (self.app / "etc/visualvm.conf").write_text(
            'visualvm_default_userdir="${DEFAULT_USERDIR_ROOT}/2.2.2"\n', encoding="ascii",
        )
        (self.app / "etc/visualvm.clusters").write_text("visualvm\n", encoding="ascii")
        self.first = self.add_jar("platform/modules/platform-ui.jar", "ui/Bundle.properties", {
            "same": "&File", "format": "Loaded {0} files in %s", "image": "org/example/ui/icon.png",
        })
        self.second = self.add_jar("visualvm/modules/profiler-ui.jar", "profiler/Bundle.properties", {
            "same": "&Application", "previous": "Overview",
        })
        self.add_jar("visualvm/modules/locale/platform-ui_visualvm.jar", "ui/Bundle_visualvm.properties", {
            "name": "VisualVM Profiler",
        })

    def add_jar(self, path, resource, values):
        jar_path = self.app / path
        jar_path.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(jar_path, "w") as jar:
            jar.writestr(resource, javaproperties.dumps(values, timestamp=None))
        return jar_path

    def run_cli(self, *args, expected=0):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), *map(str, args)], cwd=self.root, env=self.cli_environment(),
            text=True, capture_output=True, check=False,
        )
        self.assertEqual(result.returncode, expected, result.stderr)
        return result

    @staticmethod
    def cli_environment():
        return {name: value for name, value in os.environ.items() if not name.startswith(("VVM_", "OPENAI_"))}

    def test_reuse_requires_identity_and_source(self):
        vm = VisualVM.from_path(self.app)
        before = extract(vm, "zh_CN")
        for entry in before["entries"]:
            entry["translation"] = "previous translation"
        self.add_jar("visualvm/modules/profiler-ui.jar", "profiler/Bundle.properties", {"same": "&New application"})
        after = extract(vm, "zh_CN")
        self.assertEqual(reuse(after, before), 3)
        changed = next(entry for entry in after["entries"] if entry["source"] == "&New application")
        self.assertNotIn("translation", changed)
        self.assertNotIn("image", [entry["key"] for entry in after["entries"]])

    def test_catalog_requires_each_listed_module(self):
        catalog = self.root / "catalog"
        self.run_cli("extract", self.app, catalog)
        self.assertEqual({entry["module"] for entry in read_catalog(catalog)["entries"]},
                         {"modules/platform-ui.jar", "modules/profiler-ui.jar"})
        (catalog / "modules" / "platform-ui.json").unlink()
        result = self.run_cli("build", catalog, self.root / "broken.vvm-lang", "--allow-partial", expected=1)
        self.assertIn("platform-ui.json", result.stderr)

    def test_placeholders_html_choices_and_mnemonics(self):
        validate_translation("Open {0,choice,0#documents|1#one} <b>%s</b> &File",
                             "打开 {0,choice,0#文档|1#一项} <b>%s</b> 文件(&F)")
        for target in ["载入 <b>%s</b>", "载入 {0} <i>%s</i>", "载入 {0} <b>%d</b>"]:
            with self.subTest(target=target), self.assertRaises(ValueError):
                validate_translation("Load {0} <b>%s</b>", target)
        with self.assertRaises(ValueError):
            validate_translation("Open {0,choice,0#documents|1#one}", "打开 {0,choice,0#文档|2#一项}")
        with self.assertRaises(ValueError):
            validate_translation("Available at {0}", "Disponible à l'adresse {0}")
        validate_translation("Available at {0}", "Disponible à l''adresse {0}")
        validate_translation("Can't copy {0}", "无法复制 {0}")
        validate_translation("Date {0,date,yyyy-MM-dd'T'HH:mm}", "日期 {0,date,yyyy-MM-dd'T'HH:mm}")
        with self.assertRaises(ValueError):
            validate_translation("{0} and {1}", "{0} et '{1}'")

    def test_named_placeholders_are_kept_verbatim(self):
        source = "Hint: {URL} = URL of the page to be loaded by the web browser"
        validate_translation(source, "提示：{URL} = 浏览器要打开的地址")
        for target in ("提示：{网址} = 浏览器要打开的地址", "提示：${URL}", "提示：{url}", "提示：地址"):
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, "Named placeholders changed"):
                validate_translation(source, target)
        validate_translation("Save ${project.root} or {file-name}", "保存 {file-name} 或 ${project.root}")

    def test_percent_signs_before_prose_are_not_printf_placeholders(self):
        validate_translation("Total Thread Util % for {0}", "{0} 的总线程利用率（%）")
        validate_translation("Total Thread Util % for {0}", "Gesamte Thread-Auslastung in % für {0}")
        validate_translation("Generated thread dump {0} of {1} ({2}% complete)", "已生成线程转储 {0}/{1}（{2}%）")
        validate_translation("Less than 15% free memory", "可用内存不足 15%")
        validate_translation("Amount: % f", "金额：% f")
        with self.assertRaisesRegex(ValueError, "printf placeholders changed"):
            validate_translation("Amount: % f", "金额：%d")

    def test_angle_labels_are_translatable_but_markup_and_cli_arguments_are_preserved(self):
        for source, target in [
            ("<no references>", "<无引用>"),
            ("<another {0} values left>", "<还有 {0} 个值>"),
            ("<no instances>", "<无实例>"),
            ("<select a predefined command>", "<选择预定义命令>"),
            ("<HTML results not collected>", "<尚未收集 HTML 结果>"),
            ('<HTML><a href="path?a=>&amp;b=2">Open</a><br/></HTML>',
             '<HTML><a href="path?a=>&amp;b=2">打开</a><br/></HTML>'),
            ("Open the file at <arg1>", "打开 <arg1> 指定的文件"),
        ]:
            with self.subTest(source=source):
                validate_translation(source, target)
        for source, target in [
            ("<no references>", "无引用"),
            ("<another {0} values left>", "<还有几个值>"),
            ('<a href="path">Open</a>', '<a href="other">打开</a>'),
            ("<select disabled></select>", "<select></select>"),
            ("Open the file at <arg1>", "打开 <参数1> 指定的文件"),
        ]:
            with self.subTest(source=source), self.assertRaises(ValueError):
                validate_translation(source, target)

    def test_mnemonic_keys_keep_the_original_letter_or_digit(self):
        for source, target in [
            ("Select Docume&nt in", "現在のドキュメントを選択(&N)"),
            ("Select Docume&nt in", "Aktuelles Dokume&nt auswählen"),
            ("Snapshot &1:", "快照(&1)："),
            ("<html>Drag &amp; &Drop</html>", "<html>拖放(&D) &amp;</html>"),
            ("Download & Install", "下载并安装"),
        ]:
            with self.subTest(target=target):
                validate_translation(source, target)
        for source, target in [
            ("Select Docume&nt in", "ドキュメントを&選択"),
            ("Select Docume&nt in", "Dokument &in"),
            ("Select Docume&nt in", "Aktuelles Dokument auswählen"),
            ("Snapshot &1:", "快照(&2)："),
            ("<html>Drag &amp; &Drop</html>", "<html>拖放(&N) &amp;</html>"),
            ("Download & Install", "下载并安装(&I)"),
        ]:
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, "Swing mnemonic keys changed"):
                validate_translation(source, target)

    def test_corrects_single_mnemonics_in_plain_labels(self):
        for source, target, expected in (
            ("&Browse...", "Durch&suchen...", "Durchsuchen(&B)..."),
            ("&Replace:", "E&rsetzen:", "E&rsetzen:"),
            ("&Apply", "&Anwenden", "&Anwenden"),
            ("&File", "Datei", "Datei(&F)"),
            ("Snapshot &1:", "快照(&2)：", "快照(&1)："),
            ("&Name", "Na&&N", "&Na&&N"),
        ):
            with self.subTest(source=source, target=target):
                actual = repair_mnemonic(source, target)
                self.assertEqual(actual, expected)
                validate_translation(source, actual)
        for source, target in (
            ("<b>&Copy</b>", "<b>&Kopieren</b>"),
            ("&Copy {0}", "&Kopieren {0}"),
            ("&Cut and &Paste", "Ausschneiden und &Einfügen"),
        ):
            with self.subTest(source=source, target=target):
                self.assertEqual(repair_mnemonic(source, target), target)

    def test_prompt_selection_uses_catalog_locale_and_preserves_overrides(self):
        parser = build_parser()
        args = parser.parse_args(["translate", "sample.json"])
        locales = {
            "zh_CN": "等待监视器锁",
            "zh_TW": "堆積傾印",
            "ja_JP": "モニターロック待ち",
            "de_DE": "Wartet auf Monitor-Sperre",
        }
        common = system_prompt(args, {}, self.root, "fr_FR")
        self.assertIn("Use concise, idiomatic desktop UI language", common)
        for locale, term in locales.items():
            with self.subTest(locale=locale):
                prompt = system_prompt(args, {"VVM_TARGET_LOCALE": "zh_CN"}, self.root, locale)
                self.assertTrue(prompt.startswith(common + "\n\n"))
                self.assertIn(term, prompt)
                for other_term in set(locales.values()) - {term}:
                    self.assertNotIn(other_term, prompt)

        prompt_file = self.root / "custom.txt"
        prompt_file.write_text("Custom file prompt", encoding="utf-8")
        env = {"VVM_SYSTEM_PROMPT_FILE": prompt_file.name}
        self.assertEqual(system_prompt(args, env, self.root, "ja_JP"), "Custom file prompt")
        inline = {"VVM_SYSTEM_PROMPT": "Custom inline prompt"}
        self.assertEqual(system_prompt(args, inline, self.root, "ja_JP"), "Custom inline prompt")
        override = parser.parse_args(["translate", "sample.json", "--system-prompt", "CLI prompt"])
        self.assertEqual(system_prompt(override, env, self.root, "ja_JP"), "CLI prompt")

    def test_extract_ignores_boolean_and_hex_values_without_removing_ui_text(self):
        self.add_jar("visualvm/modules/settings.jar", "settings/Bundle.properties", {
            "Feature.Enabled": "false",
            "Feature.Default": "TRUE",
            "ContentBackgroundColor": "0xeff7fb",
            "Address": "Address 0x1F",
            "TrueFalse": "True or false",
            "Empty": "<no references>",
        })
        catalog = extract(VisualVM.from_path(self.app), "zh_CN")
        self.assertEqual(
            {entry["key"] for entry in catalog["entries"] if entry["module"] == "modules/settings.jar"},
            {"Address", "TrueFalse", "Empty"},
        )

    def test_runtime_settings_are_excluded_from_extraction_and_existing_catalogs(self):
        bundle = "org/netbeans/swing/plaf/Bundle.properties"
        module = "modules/org-netbeans-swing-plaf.jar"
        protected = {"LookAndFeelClassName": "default", "LookAndFeelCustomsClassName": "default"}
        self.add_jar(f"platform/{module}", bundle, {**protected, "Label": "Appearance"})
        awt_bundle = "org/openide/awt/Bundle.properties"
        awt_module = "modules/org-openide-awt.jar"
        self.add_jar(f"platform/{awt_module}", awt_bundle, {"USE_MNEMONICS": "default"})
        catalog = extract(VisualVM.from_path(self.app), "zh_CN")
        self.assertFalse(any(entry["module"] == awt_module for entry in catalog["entries"]))
        labels = [entry for entry in catalog["entries"] if entry["module"] == module]
        self.assertEqual([entry["key"] for entry in labels], ["Label"])
        labels[0]["translation"] = "外观"
        catalog["entries"].extend(
            {"module": module, "bundle": bundle, "key": key, "source": value, "translation": "默认"}
            for key, value in protected.items()
        )
        catalog["entries"].append({
            "module": awt_module, "bundle": awt_bundle, "key": "USE_MNEMONICS",
            "source": "default", "translation": "默认",
        })

        pack = self.root / "appearance.vvm-lang"
        build_pack(catalog, pack, allow_partial=True)
        _, payloads = read_pack(pack)
        self.assertNotIn("modules/locale/org-openide-awt_zh_CN.jar", payloads)
        with ZipFile(BytesIO(payloads["modules/locale/org-netbeans-swing-plaf_zh_CN.jar"])) as jar:
            resource = "org/netbeans/swing/plaf/Bundle_zh_CN.properties"
            self.assertEqual(javaproperties.loads(jar.read(resource)), {"Label": "外观"})

    def test_batch_recovery_resubmits_only_missing_or_invalid_entries(self):
        entries = extract(VisualVM.from_path(self.app), "zh_CN")["entries"][:4]
        replies = {
            "Loaded {0} files in %s": "已加载 {0} 个文件，用时 %s",
            "&File": "文件(&F)",
            "VisualVM Profiler": "VisualVM 性能分析器",
            "Overview": "概览",
        }
        requests = []

        class Translator(LLMTranslator):
            def __init__(self):
                pass

            def completion_text(self, user_text):
                rows = request_rows(user_text)
                sources = [row["source"] for row in rows.values()]
                requests.append(sources)
                formatted = {key: replies[row["source"]] for key, row in rows.items()}
                if len(sources) == 4:
                    del formatted["3"]
                    formatted["0"] = "已加载文件，用时 %s"
                    formatted["1"] = "文件(&X)"
                    formatted["99"] = "模型多返回的条目"
                return json.dumps(formatted)

        results = {
            entry["source"]: value
            for batch, values in translate_batches(Translator(), [entries], 1, lambda: False)
            for entry, value in zip(batch, values, strict=True)
        }
        self.assertEqual(results, replies)
        self.assertEqual(requests, [
            [entry["source"] for entry in entries],
            ["Loaded {0} files in %s"],
            ["Overview"],
        ])

    def test_batch_shares_paths_and_retains_original_ids_and_context(self):
        bundle = "pkg/Bundle.properties"
        a = {"module": "modules/a.jar", "bundle": bundle}
        b = {"module": "modules/b.jar", "bundle": bundle}
        rows = [
            {**a, "key": "same", "source": "First", "translation": "已翻译"},
            {**b, "key": "same", "source": "Second"},
            {**a, "key": "count", "source": "{0} of {1}", "context": "Object count"},
        ]

        encoded = grouped_batch_input(rows)

        self.assertEqual(json.loads(encoded), {"groups": [
            {**a, "items": [["0", "same", "First"], ["2", "count", "{0} of {1}", {"context": "Object count"}]]},
            {**b, "items": [["1", "same", "Second"]]},
        ]})
        self.assertEqual(encoded.count('"modules/a.jar"'), 1)
        self.assertNotIn('", "', encoded)

    def test_an_invalid_singleton_does_not_stop_later_translation_batches(self):
        class Translator:
            def translate(self, entries):
                if entries == ["broken"]:
                    raise BatchFormatError("placeholders changed")
                return ["translated"]

        updates = translate_batches(Translator(), [["broken"], ["other"]], 1, lambda: False)
        self.assertEqual(next(updates), (["other"], ["translated"]))
        with self.assertRaisesRegex(ValueError, r"1 entries remain.*placeholders changed"):
            next(updates)

    def build_file_menu_pack(self):
        catalog = extract(VisualVM.from_path(self.app), "zh_CN")
        entry = next(entry for entry in catalog["entries"] if entry["source"] == "&File")
        entry["translation"] = "文件(&F)"
        pack = self.root / "pack.vvm-lang"
        build_pack(catalog, pack, allow_partial=True)
        return pack

    def test_build_nbm_separates_manager_and_language_modules(self):
        with ZipFile(self.app / "visualvm/modules/org-graalvm-visualvm-core.jar", "w") as jar:
            jar.writestr("META-INF/MANIFEST.MF", "OpenIDE-Module: org.graalvm.visualvm.core/2\n"
                         "OpenIDE-Module-Implementation-Version: 260831\n")
        vm = VisualVM.from_path(self.app)
        pack = self.build_file_menu_pack()
        external = self.root / "external.nbm"
        self.assertEqual(build_nbm(vm, external, "1.0", pack=pack), ("zh_CN", 1))
        with ZipFile(external) as nbm:
            self.assertIn(b'codenamebase="dev.zedo.visualvm.languages.zh_cn"', nbm.read("Info/info.xml"))
            self.assertIn(b'needsrestart="true" global="false"', nbm.read("Info/info.xml"))
            _, data = read_pack(pack)
            for name, payload in data.items():
                self.assertEqual(nbm.read(f"netbeans/{name}"), payload)

        output = self.root / "manager.nbm"
        assets = {"dev/zedo/visualvm/languages/layer.xml": b"<filesystem/>"}
        with patch("vvm_nbm.import_plugin", return_value=(assets, "org.openide.modules")):
            self.assertEqual(build_nbm(vm, output, "1.0"), (None, 0))
        marker = f"netbeans/modules/{MODULE_ID.replace('.', '-')}.jar"
        with ZipFile(output) as nbm, ZipFile(BytesIO(nbm.read(marker))) as jar:
            info = javaproperties.loads(jar.read("dev/zedo/visualvm/languages/manager.properties"))
            self.assertEqual(info, {"visualvm": "2.2.2", "core": "org.graalvm.visualvm.core/2 = 260831"})
            self.assertIn(b"OpenIDE-Module-Specification-Version: 1.0", jar.read("META-INF/MANIFEST.MF"))
            self.assertFalse(any("/locale/" in name for name in nbm.namelist()))

    def test_legacy_nbm_and_import_entry_points_are_rejected(self):
        pack = self.build_file_menu_pack()
        output = self.root / "manager.nbm"
        zip_path = pack.with_suffix(".zip")
        zip_path.write_bytes(pack.read_bytes())
        with self.assertRaisesRegex(ValueError, r"\.vvm-lang"):
            read_pack(zip_path)
        for args in (
            ("build-nbm", self.app, output, "--import-zip"),
            ("build-nbm", self.app, output, pack),
            ("build-nbm", self.app, output, pack, pack, "--external"),
            ("backup-legacy", self.app, self.root),
        ):
            with self.subTest(args=args):
                self.run_cli(*args, expected=2)
        self.run_cli("build-nbm", self.app, output, pack, "--language-manager", expected=1)

    def test_build_language_index_identifies_published_assets_and_checksums(self):
        pack = self.build_file_menu_pack()
        index = self.root / "languages.json"
        url = "https://example.com/releases/zh_CN.vvm-lang"
        self.run_cli("build-language-index", index, "--asset", pack, url, "简体中文", "1.0")
        releases = json.loads(index.read_text())["releases"]
        self.assertEqual(len(releases), 1)
        self.assertEqual(releases[0]["locale"], "zh_CN")
        self.assertEqual(releases[0]["visualvm"], "2.2.2")
        self.assertEqual(releases[0]["url"], url)
        self.assertEqual(len(releases[0]["sha256"]), 64)
        german = self.root / "de.vvm-lang"
        catalog = extract(VisualVM.from_path(self.app), "de")
        catalog["entries"] = [row for row in catalog["entries"] if row["source"] == "&File"]
        catalog["entries"][0]["translation"] = "Datei(&F)"
        build_pack(catalog, german, allow_partial=False)
        self.run_cli("build-language-index", index, "--asset", german, url, "Deutsch", "1.0")
        self.run_cli("build-language-index", index, "--asset", pack, url, "简体中文", "1.1")
        releases = json.loads(index.read_text())["releases"]
        self.assertEqual([(row["locale"], row["version"]) for row in releases], [("de", "1.0"), ("zh_CN", "1.1")])
        self.run_cli("build-language-index", index, "--asset", pack, url, "简体中文", "1.0",
                     "--asset", pack, url, "简体中文", "1.1", expected=1)

    def test_install_refuses_unowned_or_edited_files(self):
        manifest, data = read_pack(self.build_file_menu_pack())
        profile = self.root / "profile"
        jar = profile / "modules/locale/platform-ui_zh_CN.jar"
        jar.parent.mkdir(parents=True)
        jar.write_bytes(b"unrelated")
        with self.assertRaisesRegex(ValueError, "Unowned or modified"):
            apply_pack(profile, "zh_CN", manifest, data)
        self.assertEqual(jar.read_bytes(), b"unrelated")
        jar.unlink()
        self.assertEqual(apply_pack(profile, "zh_CN", manifest, data), 1)
        jar.write_bytes(b"edited")
        with self.assertRaisesRegex(ValueError, "Unowned or modified"):
            apply_pack(profile, "zh_CN")
        self.assertEqual(jar.read_bytes(), b"edited")
        jar.write_bytes(data["modules/locale/platform-ui_zh_CN.jar"])
        self.assertEqual(apply_pack(profile, "zh_CN"), 1)
        self.assertFalse(jar.exists())

    def test_install_recovers_after_an_abrupt_exit(self):
        profile = self.root / "profile"
        pack = self.build_file_menu_pack()
        child = """
import os
import sys
import vvm_pack as pack

write = pack.write_or_delete
def interrupted_write(path, contents):
    write(path, contents)
    if path.suffix == '.jar':
        os._exit(89)

pack.write_or_delete = interrupted_write
if sys.argv[3] == 'install':
    manifest, data = pack.read_pack(sys.argv[1])
    pack.apply_pack(sys.argv[2], 'zh_CN', manifest, data)
else:
    pack.apply_pack(sys.argv[2], 'zh_CN')
"""
        interrupted = subprocess.run(
            [sys.executable, "-c", child, str(pack), str(profile), "install"], cwd=SCRIPT.parent, check=False,
        )
        self.assertEqual(interrupted.returncode, 89)
        jar = profile / "modules/locale/platform-ui_zh_CN.jar"
        state = profile / ".vvm-translator/zh_CN.json"
        pending = state.with_name("pending.json")
        self.assertTrue(jar.is_file() and pending.is_file())
        self.assertFalse(state.exists())
        self.run_cli("install", self.app, pack, "--userdir", profile)
        self.assertTrue(jar.is_file() and state.is_file())
        self.assertFalse(pending.exists())
        interrupted = subprocess.run(
            [sys.executable, "-c", child, str(pack), str(profile), "uninstall"], cwd=SCRIPT.parent, check=False,
        )
        self.assertEqual(interrupted.returncode, 89)
        self.assertTrue(state.is_file() and pending.is_file())
        self.assertFalse(jar.exists())
        self.run_cli("uninstall", self.app, "--userdir", profile)
        self.assertFalse(jar.exists() or state.exists() or pending.exists())

    def test_custom_profile_is_used_and_version_comes_from_branding(self):
        profile = self.root / "custom profile"
        (self.app / "etc/visualvm.conf").write_text(f'visualvm_default_userdir="{profile.as_posix()}"\n', encoding="utf-8")
        self.add_jar("visualvm/core/locale/core_visualvm.jar", "org/netbeans/core/startup/Bundle_visualvm.properties", {
            "currentVersion": "VisualVM 2.2.2",
        })
        vm = VisualVM.from_path(self.app)
        self.assertEqual(vm.version, "2.2.2")
        self.assertEqual(vm.default_userdir().resolve(), profile.resolve())
        self.run_cli("install", self.app, self.build_file_menu_pack())
        jar = profile / "modules/locale/platform-ui_zh_CN.jar"
        self.assertTrue(jar.exists())
        self.run_cli("uninstall", self.app)
        self.assertFalse(jar.exists())

    def test_install_and_uninstall_invalidate_only_the_selected_resource_cache(self):
        default_profile = self.root / "default-profile"
        other_profile = self.root / "other-profile"
        default_cache = self.root / "default-cache"
        other_cache = other_profile / "var/cache"
        explicit_cache = self.root / "explicit-cache"
        (self.app / "etc/visualvm.conf").write_text(
            f'visualvm_default_userdir="{default_profile.as_posix()}"\n'
            f'visualvm_default_cachedir="{default_cache.as_posix()}"\n', encoding="ascii",
        )
        self.add_jar("visualvm/core/locale/core_visualvm.jar", "org/netbeans/core/startup/Bundle_visualvm.properties", {
            "currentVersion": "VisualVM 2.2.2",
        })
        pack = self.build_file_menu_pack()
        generated = ("all-resources.dat", "all-files.dat", "all-modules.dat", "localeVariants")
        for directory in (default_cache, other_cache, explicit_cache):
            directory.mkdir(parents=True)
            (directory / "catalog-cache").write_bytes(b"keep")

        def seed(directory):
            for name in generated:
                (directory / name).write_bytes(b"stale")

        for selected, options in (
            (default_cache, ()),
            (other_cache, ("--userdir", other_profile)),
            (explicit_cache, ("--userdir", other_profile, "--cachedir", explicit_cache)),
        ):
            with self.subTest(selected=selected):
                for directory in (default_cache, other_cache, explicit_cache):
                    seed(directory)
                self.run_cli("install", self.app, pack, *options)
                self.assertFalse(any((selected / name).exists() for name in generated))
                for command in (("install", self.app, pack), ("uninstall", self.app)):
                    seed(selected)
                    self.run_cli(*command, *options)
                    self.assertFalse(any((selected / name).exists() for name in generated))
                for directory in (default_cache, other_cache, explicit_cache):
                    self.assertEqual((directory / "catalog-cache").read_bytes(), b"keep")
                    if directory != selected:
                        self.assertTrue(all((directory / name).exists() for name in generated))

    def test_pack_rejects_a_changed_plugin_source(self):
        profile = self.root / "profile"
        plugin = profile / "modules/plugin.jar"
        plugin.parent.mkdir(parents=True)

        def write_plugin(values):
            with ZipFile(plugin, "w") as jar:
                jar.writestr("pkg/Bundle.properties", javaproperties.dumps(values, timestamp=None))

        write_plugin({"export": "Export {0}", "other": "Original side label"})
        catalog = extract(VisualVM.from_path(self.app), "zh_CN", profile)
        entry = next(entry for entry in catalog["entries"] if entry["key"] == "export")
        entry["translation"] = "导出 {0}"
        pack = self.root / "plugin.vvm-lang"
        build_pack(catalog, pack, allow_partial=True)
        jar = profile / "modules/locale/plugin_zh_CN.jar"

        write_plugin({"export": "Export {0} to {1}", "other": "New side label"})
        result = self.run_cli("install", self.app, pack, "--userdir", profile, expected=1)
        self.assertIn("Source entries changed in modules/plugin.jar:pkg/Bundle.properties", result.stderr)
        self.assertFalse(jar.exists())

        write_plugin({"export": "Export {0}", "other": "New side label"})
        self.run_cli("install", self.app, pack, "--userdir", profile)
        self.assertTrue(jar.is_file())

    def test_one_pack_defers_absent_plugins_and_can_install_them_later(self):
        profile = self.root / "profile"
        plugin = profile / "modules/plugin.jar"
        plugin.parent.mkdir(parents=True)
        with ZipFile(plugin, "w") as jar:
            jar.writestr("plugin/Bundle.properties", "Export=Export\n")
        catalog = extract(VisualVM.from_path(self.app), "zh_CN", profile)
        self.assertEqual(catalog["plugin_modules"], ["modules/plugin.jar"])
        for entry in catalog["entries"]:
            if entry["source"] in ("&File", "Export"):
                entry["translation"] = {"&File": "文件(&F)", "Export": "导出"}[entry["source"]]
        pack = self.root / "combined.vvm-lang"
        build_pack(catalog, pack, allow_partial=True)
        plugin_mount = profile / "modules/locale/plugin_zh_CN.jar"
        core_mount = profile / "modules/locale/platform-ui_zh_CN.jar"
        original = plugin.read_bytes()
        plugin.unlink()
        result = self.run_cli("install", self.app, pack, "--userdir", profile)
        self.assertIn("Deferred translations for 1 optional modules", result.stdout)
        self.assertTrue(core_mount.is_file())
        self.assertFalse(plugin_mount.exists())
        plugin.write_bytes(original)
        self.run_cli("install", self.app, pack, "--userdir", profile)
        self.assertTrue(plugin_mount.is_file())
        self.run_cli("uninstall", self.app, "--userdir", profile)
        self.assertFalse(core_mount.exists() or plugin_mount.exists())
        self.assertEqual(plugin.read_bytes(), original)

    def test_tda_locale_bundle_is_packaged_for_its_owning_module(self):
        profile = self.root / "profile"
        modules = profile / "modules"
        (modules / "ext").mkdir(parents=True)
        with ZipFile(modules / "net-java-dev-tda.jar", "w") as jar:
            jar.writestr("net/java/dev/tda/Bundle.properties", "Label=Thread Dump Analyzer\n")
        with ZipFile(modules / "ext/tda.jar", "w") as jar:
            jar.writestr("de/grimmfrost/tda/locale.properties", "file.open=Open\nfile.open.mnem=O\nfile.open.accel=alt O\n")
        catalog = extract(VisualVM.from_path(self.app), "zh_CN", profile)
        tda = [entry for entry in catalog["entries"] if entry["module"] == "modules/net-java-dev-tda.jar"]
        self.assertEqual({entry["key"] for entry in tda}, {"Label", "file.open"})
        for entry in tda:
            entry["translation"] = {"Label": "线程转储分析器", "file.open": "打开"}[entry["key"]]
        pack = self.root / "tda.vvm-lang"
        build_pack(catalog, pack, allow_partial=True)
        self.run_cli("install", self.app, pack, "--userdir", profile)
        with ZipFile(modules / "locale/net-java-dev-tda_zh_CN.jar") as jar:
            resource = javaproperties.loads(jar.read("de/grimmfrost/tda/locale_zh_CN.properties"))
            self.assertEqual(resource, {"file.open": "打开"})

    def test_cli_dotenv_batches_resume_and_roundtrip(self):
        replies = {
            "Loaded {0} files in %s": "已加载 {0} 个文件，用时 %s",
            "&File": "文件(&F)", "&Application": "应用(&A)",
            "VisualVM Profiler": "VisualVM 性能分析器", "Overview": "概览",
        }
        requests = []
        broken = True

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                inputs = request_rows(payload["messages"][1]["content"])
                requests.append((self.path, self.headers.get("Authorization"), payload, inputs))
                values = {key: replies[entry["source"]] for key, entry in inputs.items()}
                if broken:
                    for key, entry in inputs.items():
                        if entry["source"] in {"VisualVM Profiler", "Overview"}:
                            values[key] = ""
                data = json.dumps({"choices": [{"message": {"content": json.dumps(values)}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        (self.root / "prompt.txt").write_text("Use the team terminology.", encoding="utf-8")
        (self.root / ".env").write_text(
            f"OPENAI_BASE_URL=http://127.0.0.1:{server.server_port}/v1\n"
            "OPENAI_API_KEY=local-test\nVVM_LLM_MODEL=fake-model\n"
            "VVM_TARGET_LOCALE=zh-CN\nVVM_TARGET_LANGUAGE=Simplified Chinese\n"
            "VVM_SYSTEM_PROMPT_FILE=prompt.txt\nVVM_REASONING_EFFORT=low\nVVM_BATCH_CHAR_LIMIT=1\n",
            encoding="utf-8",
        )
        catalog = self.root / "catalog"
        pack = self.root / "pack.vvm-lang"
        profile = self.root / "profile"
        official = self.first.read_bytes(), self.second.read_bytes()
        self.run_cli("extract", self.app, catalog)
        self.run_cli("translate", catalog, "--batch-size", 2, "--batch-char-limit", 0, expected=1)
        self.assertEqual(sum("translation" in entry for entry in read_catalog(catalog)["entries"]), 3)
        broken = False
        self.run_cli("translate", catalog, "--batch-size", 2, "--batch-char-limit", 0)
        path, auth, payload, inputs = requests[0]
        self.assertEqual((path, auth, payload["model"]), ("/v1/chat/completions", "Bearer local-test", "fake-model"))
        self.assertEqual(payload["reasoning_effort"], "low")
        self.assertIn("Use the team terminology.", payload["messages"][0]["content"])
        self.assertIn("Simplified Chinese (zh_CN)", payload["messages"][0]["content"])
        self.assertTrue(all(entry["module"].endswith(".jar") for entry in inputs.values()))
        refreshed = self.root / "refreshed-catalog"
        self.run_cli("extract", self.app, refreshed, "--reuse", catalog)
        self.run_cli("build", refreshed, pack)
        self.run_cli("install", self.app, pack, "--userdir", profile)
        self.run_cli("install", self.app, pack, "--userdir", profile)
        first = profile / "modules/locale/platform-ui_zh_CN.jar"
        second = profile / "modules/locale/profiler-ui_zh_CN.jar"
        branded = profile / "modules/locale/platform-ui_visualvm_zh_CN.jar"
        with ZipFile(first) as jar:
            self.assertEqual(javaproperties.loads(jar.read("ui/Bundle_zh_CN.properties"))["same"], "文件(&F)")
        with ZipFile(second) as jar:
            self.assertEqual(javaproperties.loads(jar.read("profiler/Bundle_zh_CN.properties"))["same"], "应用(&A)")
        with ZipFile(BytesIO(branded.read_bytes())) as jar:
            self.assertIn("ui/Bundle_visualvm_zh_CN.properties", jar.namelist())
        self.run_cli("uninstall", self.app, "--userdir", profile)
        self.assertFalse(first.exists() or second.exists() or branded.exists())
        self.assertEqual((self.first.read_bytes(), self.second.read_bytes()), official)

    def test_concurrent_batches_save_successes_after_a_failure(self):
        requests = []
        concurrent_requests = Barrier(2, timeout=3)
        replies = {"Loaded {0} files in %s": "已加载 {0} 个文件，用时 %s", "&File": "文件(&F)"}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                inputs = request_rows(payload["messages"][1]["content"])
                requests.append((self.path, self.headers.get("Authorization"), payload["model"], "reasoning_effort" in payload))
                concurrent_requests.wait()
                failed = inputs["0"]["source"] == "Loaded {0} files in %s"
                self.send_response(401 if failed else 200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                if not failed:
                    values = {key: replies[entry["source"]] for key, entry in inputs.items()}
                    self.wfile.write(json.dumps({"choices": [{"message": {"content": json.dumps(values)}}]}).encode())

            def log_message(self, *_args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        (self.root / ".env").write_text(
            f"OPENAI_BASE_URL=http://127.0.0.1:{server.server_port}/v1\n"
            "OPENAI_API_KEY=test-key\nVVM_LLM_MODEL=test-model\nVVM_CONCURRENCY=2\n",
            encoding="utf-8",
        )
        catalog = self.root / "catalog"
        self.run_cli("extract", self.app, catalog)
        result = self.run_cli("translate", catalog, "--batch-size", 1, "--limit", 2, expected=1)
        self.assertIn("Batch 1: Translation API returned HTTP 401", result.stderr)
        self.assertEqual(requests, [("/v1/chat/completions", "Bearer test-key", "test-model", False)] * 2)
        translated = [entry for entry in read_catalog(catalog)["entries"] if "translation" in entry]
        self.assertEqual([entry["translation"] for entry in translated], ["文件(&F)"])

    def test_transient_api_errors_retry_before_dispatching_the_next_batch(self):
        attempts = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                source = request_rows(payload["messages"][1]["content"])["0"]["source"]
                attempts.append(source)
                status = {1: 429, 2: 503}.get(len(attempts), 200)
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Retry-After", "0.001")
                self.end_headers()
                if status == 200:
                    text = json.dumps({"0": source})
                    self.wfile.write(json.dumps({"choices": [{"message": {"content": text}}]}).encode())

            def log_message(self, *_args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        (self.root / ".env").write_text(
            f"OPENAI_BASE_URL=http://127.0.0.1:{server.server_port}/v1\n"
            "VVM_LLM_MODEL=test-model\nVVM_API_MAX_RETRIES=2\n", encoding="utf-8",
        )
        catalog = self.root / "catalog"
        self.run_cli("extract", self.app, catalog)
        failed = self.run_cli("translate", catalog, "--batch-size", 1, "--limit", 2, "--max-retries", 0, expected=1)
        self.assertIn("HTTP 429", failed.stderr)
        self.assertEqual(attempts, ["Loaded {0} files in %s"])
        attempts.clear()
        self.run_cli("translate", catalog, "--batch-size", 1, "--limit", 2)
        self.assertEqual(attempts, ["Loaded {0} files in %s"] * 3 + ["&File"])
        self.assertEqual(len([e for e in read_catalog(catalog)["entries"] if e.get("translation")]), 2)

    @unittest.skipUnless(os.name == "posix", "Requires delivery of SIGINT to a child process")
    def test_ctrl_c_saves_in_flight_batches_and_stops_dispatch(self):
        started = Event()
        release = Event()
        requests = []
        replies = {"Loaded {0} files in %s": "已加载 {0} 个文件，用时 %s", "&File": "文件(&F)"}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                source = request_rows(payload["messages"][1]["content"])["0"]["source"]
                requests.append(source)
                if len(requests) == 2:
                    started.set()
                if not release.wait(5):
                    return
                content = json.dumps({"0": replies.get(source, "意外请求")})
                data = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        (self.root / ".env").write_text(
            f"OPENAI_BASE_URL=http://127.0.0.1:{server.server_port}/v1\nVVM_LLM_MODEL=test-model\n", encoding="utf-8",
        )
        catalog = self.root / "catalog"
        self.run_cli("extract", self.app, catalog)
        with subprocess.Popen(
            [sys.executable, str(SCRIPT), "translate", str(catalog), "--batch-size", "1", "--concurrency", "2"],
            cwd=self.root, env=self.cli_environment(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        ) as process:
            try:
                self.assertTrue(started.wait(5), "did not receive the first two requests")
                process.send_signal(signal.SIGINT)
                time.sleep(0.1)
                release.set()
                _, errors = process.communicate(timeout=5)
                self.assertEqual(process.returncode, 130, errors)
            finally:
                release.set()
                if process.poll() is None:
                    process.kill()
        self.assertCountEqual(requests, list(replies))
        translations = [entry["translation"] for entry in read_catalog(catalog)["entries"] if "translation" in entry]
        self.assertCountEqual(translations, list(replies.values()))

    def test_route_keeps_the_api_prefix_and_accepts_an_override(self):
        root = "https://example.com/compat/v1"
        for path, override, expected in (
            ("", None, "chat_completions"),
            ("/chat/completions/", None, "chat_completions"),
            ("/responses", None, "responses"),
            ("/responses", "chat_completions", "chat_completions"),
            ("/chat/completions", "responses", "responses"),
            ("/", "responses", "responses"),
        ):
            with self.subTest(path=path, override=override):
                self.assertEqual(resolve_api_route(root + path, override), (root, expected))

    def test_sdk_selects_one_protocol_per_run(self):
        requests = []
        incomplete = False
        replies = {"Loaded {0} files in %s": "已加载 {0} 个文件，用时 %s", "&File": "文件(&F)"}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append((self.path, self.headers.get("Authorization"), payload))
                if self.path == "/v1/responses":
                    inputs = request_rows(payload["input"])
                    values = {key: replies[entry["source"]] for key, entry in inputs.items()}
                    response = {
                        "status": "incomplete" if incomplete else "completed",
                        "output": [
                            {"type": "reasoning", "id": "thought", "summary": []},
                            {"type": "message", "role": "assistant", "content": [
                                {"type": "output_text", "text": json.dumps(values)},
                            ]},
                        ],
                    }
                else:
                    inputs = request_rows(payload["messages"][1]["content"])
                    values = {key: replies[entry["source"]] for key, entry in inputs.items()}
                    response = {"choices": [{"message": {"content": json.dumps(values)}}]}
                data = json.dumps(response).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        api_root = f"http://127.0.0.1:{server.server_port}/v1"
        config = "VVM_LLM_MODEL=test-model\nVVM_REASONING_EFFORT=high\nVVM_BATCH_CHAR_LIMIT=1\n"
        env_file = self.root / ".env"
        env_file.write_text(f"OPENAI_BASE_URL={api_root}/responses\nOPENAI_API_KEY=test-key\n" + config, encoding="utf-8")
        catalog = self.root / "catalog"
        self.run_cli("extract", self.app, catalog)
        self.run_cli("translate", catalog, "--limit", 2, "--concurrency", 2)
        self.assertEqual([(path, key) for path, key, _ in requests], [("/v1/responses", "Bearer test-key")] * 2)
        payload = next(item for _, _, item in requests if request_rows(item["input"])["0"]["source"] == "&File")
        self.assertNotIn("messages", payload)
        self.assertEqual(payload["reasoning"], {"effort": "high"})
        self.assertIn("Target language:", payload["instructions"])
        self.assertEqual(request_rows(payload["input"])["0"]["source"], "&File")
        translations = [entry["translation"] for entry in read_catalog(catalog)["entries"] if "translation" in entry]
        self.assertEqual(translations, list(replies.values()))

        retry_catalog = self.root / "retry-catalog"
        self.run_cli("extract", self.app, retry_catalog)
        before = {p: p.read_bytes() for p in retry_catalog.rglob("*.json")}
        env_file.write_text(f"OPENAI_BASE_URL={api_root}/chat/completions\nVVM_API_PROTOCOL=chat_completions\n" + config,
                            encoding="utf-8")
        incomplete = True
        result = self.run_cli("translate", retry_catalog, "--limit", 1, "--api-protocol", "responses",
                              "--reasoning-effort", "none", expected=1)
        self.assertIn("Responses API returned an incomplete batch", result.stderr)
        self.assertEqual(requests[-1][:2], ("/v1/responses", None))
        self.assertEqual(requests[-1][2]["reasoning"], {"effort": "none"})
        self.assertEqual({p: p.read_bytes() for p in retry_catalog.rglob("*.json")}, before)


if __name__ == "__main__":
    unittest.main()
