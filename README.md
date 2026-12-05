# VVM-翻译助手

[English](docs/README.en.md) · 简体中文 · [繁體中文](docs/README.zh-TW.md) · [日本語](docs/README.ja.md) · [Deutsch](docs/README.de.md)

用 LLM 翻译 VisualVM 的界面。脚本从 JAR 提取文案，把译文打成可以单独安装和卸载的语言包。语言包放在 VisualVM 的用户目录，程序本体的 JAR 保持原样。

## 界面截图

![VisualVM 2.2.2 在 macOS 上的简体中文监控界面](docs/screenshots/visualvm-2.2.2-zh-cn-macos.png)

![VisualVM 2.2.2 在 macOS 上的简体中文线程界面](docs/screenshots/visualvm-2.2.2-zh-cn-threads.png)

## 用插件管理器安装

在 VisualVM 里打开「工具 → 插件 → 已下载」，添加语言管理插件 `.nbm`，安装并重启。这个流程只需要 VisualVM。

打开「工具 → 语言设置」，可以在「跟随系统」、英语和已安装语言之间选择，再点「保存并重启」。显式传入的 `--locale` 仍会优先于配置。

可以离线导入 `.vvm-lang` 或旧版 `.zip`，补充新语言或覆盖现有语言的部分词条。在线下载默认关闭。启用后可自定义索引地址和下载目录，再点「检查语言更新」。下载文件默认存放在 VisualVM 用户目录下的 `vvm-translator/packs`，选项由 VisualVM 的模块偏好设置保存。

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
uv run python vvm_translate.py build work/zh_CN.json dist/visualvm-zh_CN.vvm-lang
uv run python vvm_translate.py install "VISUALVM_PATH" dist/visualvm-zh_CN.vvm-lang
```

重启 VisualVM。如果界面仍显示其他语言，启动 VisualVM 时加 `--locale zh:CN`。如果启动时指定了 `--userdir` 或 `--cachedir`，安装和卸载时传入同样的参数，让脚本刷新对应的资源缓存。

要移除语言包，先退出 VisualVM，再执行下面的命令。

```sh
uv run python vvm_translate.py uninstall "VISUALVM_PATH" --locale zh_CN
```

## 打包为 NBM

维护者可以把一个或多个语言文件 打成同一个 NBM。输入的语言文件 各自对应一种语言，`--version` 用于区分同一个 NBM 的更新。

```sh
uv run python vvm_translate.py build-nbm "VISUALVM_PATH" dist/visualvm-languages.nbm dist/visualvm-zh_CN.vvm-lang --version 1.0
```

构建时加 `--language-manager` 可启用语言设置和导入功能，构建机需要安装 JDK。也可以省略语言文件，只构建管理插件。如果要支持可选插件的译文，用 `--plugins 用户目录` 将这些插件的原文加入校验索引。发布新版 NBM 时提高主版本号或次版本号，让插件管理器能识别新版。更新管理插件后，可以用下载目录里保留的语言文件重新导入额外语言。

社区可以用 `build-nbm --external` 将一种额外语言的文件 转成单独的 NBM，再用同一个插件管理器安装。给已有语言修订译文时，从修订后的词表重建该语言文件，再更新原有 NBM。同一种语言的资源文件应只由一个安装方式管理。已经通过 Python 脚本安装过该语言的用户，切换到 NBM 前先用脚本卸载。

### 在线语言索引

[`languages.json`](languages.json) 为每个 VisualVM 版本和语言列出一份当前译文。先将 `.vvm-lang` 上传到版本化的发布地址，再生成索引。命令会写入包的 SHA-256，可以重复传入 `--asset` 收录多个语言。

```sh
uv run python vvm_translate.py build-language-index languages.json \
  --asset dist/visualvm-de.vvm-lang 'https://example.org/releases/visualvm-de.vvm-lang' Deutsch 1.0
```

## 翻译成其他语言

把示例中的 `zh_CN` 和文件名一起换成目标语言代码，例如繁中用 `zh_TW`。启动 VisualVM 时，对应写成 `--locale zh:TW`。

内置术语表有 [简体中文 `zh_CN`](prompts/visualvm-zh_CN.txt)、[繁體中文 `zh_TW`](prompts/visualvm-zh_TW.txt)、[日本語 `ja`](prompts/visualvm-ja.txt) 和 [Deutsch `de`](prompts/visualvm-de.txt)。工具按词表里的语言代码自动选择，其他语言可以用[通用提示词](prompts/visualvm-common.txt)翻译。

## 按需调整

- **模型配置**。两种 API 路径都支持，`/responses` 和 `/chat/completions` 可按 URL 后缀自动选择。并发、临时错误重试、思考强度和自定义提示词见 [`.env.example`](.env.example)。要使用内置术语表，把自定义提示词配置留空。
- **续跑和预览**。重新运行 `translate` 会跳过已有译文。打包试译结果时加 `build --allow-partial`，未译文案继续显示原文。
- **插件和升级**。提取时用 `--plugins 用户目录` 加上已安装的插件，用 `--reuse 旧词表.json` 沿用同一语言、资源键和原文均匹配的译文。插件尚未安装时，语言包会先安装主程序和已有插件的译文。以后装好插件，重新安装同一个语言包即可补上译文。

欢迎补充术语表或纠正译文。
