# VVM-翻译助手

[English](docs/README.en.md) · 简体中文 · [繁體中文](docs/README.zh-TW.md) · [日本語](docs/README.ja.md) · [Deutsch](docs/README.de.md)

用 LLM 翻译 VisualVM 的界面。脚本从 JAR 提取文案，把译文打成可以单独安装和卸载的语言包。语言包放在 VisualVM 的用户目录，程序本体的 JAR 保持原样。

## 界面截图

![VisualVM 2.2.2 在 macOS 上的简体中文监控界面](docs/screenshots/visualvm-2.2.2-zh-cn-macos.png)

![VisualVM 2.2.2 在 macOS 上的简体中文线程界面](docs/screenshots/visualvm-2.2.2-zh-cn-threads.png)

## 用插件管理器安装

有 `.nbm` 成品时，在 VisualVM 里打开「工具 → 插件 → 已下载」，添加文件并安装，随后重启。译文跟随 VisualVM 的启动语言，例如简体中文用 `--locale zh:CN`。此方式只需要 VisualVM。

## 用脚本生成与安装

准备 Python 3.10+、[uv](https://docs.astral.sh/uv/) 和一份干净的 [VisualVM](https://visualvm.github.io/download.html)。可以用解压目录，macOS 也可以直接用 `VisualVM.app`。

首次使用时，在仓库目录把 [`.env.example`](.env.example) 复制为 `.env`，填写 `OPENAI_BASE_URL`、`OPENAI_API_KEY` 和 `VVM_LLM_MODEL`。本地服务无需鉴权时，密钥可以留空。

把下面的 `VISUALVM_PATH` 换成你的安装路径。先提取简中词表，再试译 12 条。

```sh
uv run python vvm_translate.py extract "VISUALVM_PATH" work/zh_CN.json --locale zh_CN
uv run python vvm_translate.py translate work/zh_CN.json --limit 12
```

在 `work/zh_CN.json` 里看看译文，也可以直接改 `translation`。确认后继续翻完，打包，再退出 VisualVM 并安装。

```sh
uv run python vvm_translate.py translate work/zh_CN.json
uv run python vvm_translate.py build work/zh_CN.json dist/visualvm-zh_CN.zip
uv run python vvm_translate.py install "VISUALVM_PATH" dist/visualvm-zh_CN.zip
```

重启 VisualVM。如果界面仍显示其他语言，启动 VisualVM 时加 `--locale zh:CN`。如果启动时指定了 `--userdir` 或 `--cachedir`，安装和卸载时传入同样的参数，让脚本刷新对应的资源缓存。

要移除语言包，先退出 VisualVM，再执行下面的命令。

```sh
uv run python vvm_translate.py uninstall "VISUALVM_PATH" --locale zh_CN
```

## 打包为 NBM

维护者可以把一个或多个语言 ZIP 打成同一个 NBM。输入的 ZIP 各自对应一种语言，`--version` 用于区分同一个 NBM 的更新。

```sh
uv run python vvm_translate.py build-nbm "VISUALVM_PATH" dist/visualvm-languages.nbm dist/visualvm-zh_CN.zip --version 1.0
```

社区可以用 `build-nbm --external` 将一种额外语言的 ZIP 转成单独的 NBM，再用同一个插件管理器安装。给已有语言修订译文时，从修订后的词表重建该语言 ZIP，再更新原有 NBM。同一种语言的资源文件应只由一个安装方式管理。已经通过 Python 脚本安装过该语言的用户，切换到 NBM 前先用脚本卸载。

## 翻译成其他语言

把示例中的 `zh_CN` 和文件名一起换成目标语言代码，例如繁中用 `zh_TW`。启动 VisualVM 时，对应写成 `--locale zh:TW`。

内置术语表有 [简体中文 `zh_CN`](prompts/visualvm-zh_CN.txt)、[繁體中文 `zh_TW`](prompts/visualvm-zh_TW.txt)、[日本語 `ja`](prompts/visualvm-ja.txt) 和 [Deutsch `de`](prompts/visualvm-de.txt)。工具按词表里的语言代码自动选择，其他语言可以用[通用提示词](prompts/visualvm-common.txt)翻译。

## 按需调整

- **模型配置**。两种 API 路径都支持，`/responses` 和 `/chat/completions` 可按 URL 后缀自动选择。并发、临时错误重试、思考强度和自定义提示词见 [`.env.example`](.env.example)。要使用内置术语表，把自定义提示词配置留空。
- **续跑和预览**。重新运行 `translate` 会跳过已有译文。打包试译结果时加 `build --allow-partial`，未译文案继续显示原文。
- **插件和升级**。提取时用 `--plugins 用户目录` 加上已安装的插件，用 `--reuse 旧词表.json` 沿用同一语言、资源键和原文均匹配的译文。插件尚未安装时，语言包会先安装主程序和已有插件的译文。以后装好插件，重新安装同一个语言包即可补上译文。

欢迎补充术语表或纠正译文。
