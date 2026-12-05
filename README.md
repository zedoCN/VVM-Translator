# VVM-翻译助手

[English](docs/README.en.md) · 简体中文 · [繁體中文](docs/README.zh-TW.md) · [日本語](docs/README.ja.md) · [Deutsch](docs/README.de.md)

为 VisualVM 安装和切换界面语言，也可以从 JAR 提取文案，用 LLM 生成自己的译文。语言管理器把导入的译文安装到 VisualVM 用户目录，程序本体的 JAR 保持原样。

修正译文可以直接编辑[简体中文词表](translations/2.2.2/zh_CN)并提 PR。其他语言和本地预览的方法见[贡献指南](CONTRIBUTING.md)。

## 界面截图

![VisualVM 2.2.2 在 macOS 上的简体中文监控界面](docs/screenshots/visualvm-2.2.2-zh-cn-macos.png)

![VisualVM 2.2.2 在 macOS 上的简体中文线程界面](docs/screenshots/visualvm-2.2.2-zh-cn-threads.png)

## 安装与切换语言

1. 从 [Releases](https://github.com/zedoCN/VVM-Translator/releases) 下载与 **VisualVM 2.2.2** 匹配的语言管理器 `.nbm`。在「工具 → 插件 → 已下载」中添加它，安装并重启。
2. 在「工具 → 语言设置」点「导入语言文件…」，选择本地 `.vvm-lang`。也可以启用在线下载，点「检查语言更新」，选择语言后点「下载并安装」。
3. 重启 VisualVM，再打开语言设置，选择启动语言并应用，然后照平常的方式重新打开 VisualVM。可选「跟随系统」、英语或已安装语言。启动时显式传入的 `--locale` 优先。

正式版发布前可在 [Actions](https://github.com/zedoCN/VVM-Translator/actions) 的 **Language tests** 中下载 `release-preview` 试用。

在线下载默认关闭。启用后可自定义索引地址和下载目录，默认目录为 VisualVM 用户目录下的 `vvm-translator/packs`。导入部分译文时，只覆盖语言文件里包含的词条。每种语言可以在「工具 → 插件 → 已安装」中单独卸载。

语言包包含主程序和可选插件的资源译文。以后安装可选插件时，重新导入同一个语言文件即可安装经过原文校验的译文。插件中心远程提供的名称和简介，以及程序中写死的文本，仍由上游提供。

## 用脚本生成语言包

准备 Python 3.10+、[uv](https://docs.astral.sh/uv/) 和一份干净的 [VisualVM](https://visualvm.github.io/download.html)。可以用解压目录，macOS 也可以直接用 `VisualVM.app`。

首次使用时，在仓库目录把 [`.env.example`](.env.example) 复制为 `.env`，填写 `OPENAI_BASE_URL`、`OPENAI_API_KEY` 和 `VVM_LLM_MODEL`。本地服务无需鉴权时，密钥可以留空。

把下面的 `VISUALVM_PATH` 换成你的安装路径。先提取简中词表，再试译 12 条。

```sh
uv run python vvm_translate.py extract "VISUALVM_PATH" work/zh_CN --locale zh_CN
uv run python vvm_translate.py translate work/zh_CN --limit 12
```

在 `work/zh_CN` 里看看译文，也可以直接改 `translation`。确认后继续翻译并打包。

```sh
uv run python vvm_translate.py translate work/zh_CN
uv run python vvm_translate.py build work/zh_CN dist/visualvm-zh_CN.vvm-lang
```

从「工具 → 语言设置 → 导入语言文件…」导入生成的文件。只想试用一部分译文时，打包命令可加 `--allow-partial`，未译文案继续显示原文。

## 翻译成其他语言

把示例中的 `zh_CN` 和文件名一起换成目标语言代码，例如繁中用 `zh_TW`。启动 VisualVM 时，对应写成 `--locale zh:TW`。

内置术语表有 [简体中文 `zh_CN`](prompts/visualvm-zh_CN.txt)、[繁體中文 `zh_TW`](prompts/visualvm-zh_TW.txt)、[日本語 `ja`](prompts/visualvm-ja.txt) 和 [Deutsch `de`](prompts/visualvm-de.txt)。工具按词表里的语言代码自动选择，其他语言可以用[通用提示词](prompts/visualvm-common.txt)翻译。

## 按需调整

- **模型配置**。两种 API 路径都支持，`/responses` 和 `/chat/completions` 可按 URL 后缀自动选择。并发、临时错误重试、思考强度和自定义提示词见 [`.env.example`](.env.example)。要使用内置术语表，把自定义提示词配置留空。
- **续跑**。重新运行 `translate` 会跳过已有译文。
- **插件和升级**。提取时用 `--plugins 用户目录` 加上已安装的插件，用 `--reuse 旧词表目录` 沿用同一语言、资源键和原文均匹配的译文。插件尚未安装时，语言包会先安装主程序和已有插件的译文。以后装好插件，重新导入同一个语言文件即可校验并安装对应译文。

维护者构建和发布语言管理器、语言包或在线索引时，见[发布指南](docs/RELEASING.md)。

见 [MIT 许可](LICENSE)和[上游来源与声明](THIRD_PARTY_NOTICES.md)。
