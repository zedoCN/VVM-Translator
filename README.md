# VVM-Translator

提取 VisualVM 的界面文案，用可配置的 LLM 翻译，再生成可独立安装和卸载的 NetBeans 语言包。支持简中、繁中及其他 Java locale。应用本体和签名的 macOS `.app` 都可以保留原样，语言包安装在 VisualVM 的用户目录。

需要 Python 3.10+、[uv](https://docs.astral.sh/uv/) 和一份解压后的 [VisualVM](https://visualvm.github.io/download)。macOS 也可直接传入 `VisualVM.app`。

## 提取和翻译

把 `.env.example` 复制成仓库根目录下的 `.env`，按供应商填写配置。使用其他位置的配置时，在子命令前传 `--env-file 路径`。

| 变量 | 用途 |
| --- | --- |
| `OPENAI_BASE_URL` | OpenAI 兼容 API 的根地址或完整接口地址，例如 `https://api.deepseek.com` 或 `https://api.deepseek.com/responses`。 |
| `OPENAI_API_KEY` | API 密钥。本地无需鉴权的端点可以留空。 |
| `VVM_LLM_MODEL` | 供应商的模型名，可用 `translate --model` 覆盖。 |
| `VVM_API_PROTOCOL` | 可选。用 `chat_completions` 或 `responses` 显式选择协议，可用 `translate --api-protocol` 覆盖。 |
| `VVM_REASONING_EFFORT` | 可选。思考强度，可用 `translate --reasoning-effort` 覆盖。留空时使用供应商默认值。 |
| `VVM_CONCURRENCY` | 请求并发数，默认 `1`。可用 `translate --concurrency` 覆盖。 |
| `VVM_BATCH_CHAR_LIMIT` | 分批的字符阈值，默认 `12000`，可用 `translate --batch-char-limit` 覆盖。`0` 只按条目数分批。 |
| `VVM_TARGET_LOCALE` | 默认目标 locale，如 `zh_CN`、`zh_TW`、`ja` 或 `pt_BR`。提取时可用 `--locale` 覆盖。 |
| `VVM_TARGET_LANGUAGE` | 给模型看的语言名，例如 `繁體中文（台灣）`。也可以逐次传 `translate --language`。 |
| `VVM_SYSTEM_PROMPT` | 可选的系统提示词。 |
| `VVM_SYSTEM_PROMPT_FILE` | 可选的 UTF-8 系统提示词文件，路径相对于 `.env`。与上一项二选一。 |

环境变量优先于 `.env`。系统提示词也可用 `translate --system-prompt` 或 `--prompt-file` 覆盖，脚本会附加 JSON 输出格式与占位符约束。

简中可设 `VVM_SYSTEM_PROMPT_FILE=prompts/visualvm-zh_CN.txt`。这份词表覆盖性能分析、堆转储和线程状态。系统提示词放在每批请求的开头，固定内容有利于前缀缓存，是否命中以端点返回的用量为准。

发给模型的每批词条按模块和资源文件分组。每组只传一次模块名和资源路径，组内逐条保留词条 ID、键名、原文及已有的上下文字段。模型仍按词条 ID 返回译文。

两种协议都通过 OpenAI 官方 Python SDK 调用。优先使用 `--api-protocol`，其次是 `VVM_API_PROTOCOL`，再按 URL 的 `/chat/completions` 或 `/responses` 后缀选择。只填根地址时默认走 `/chat/completions`。例如配置 `OPENAI_BASE_URL=https://api.deepseek.com/responses` 和 `VVM_LLM_MODEL=deepseek-flash`，就可以直接走 Responses。显式切换时会保留根地址上的路径前缀，例如 `/v1`。 [DeepSeek Responses 文档](https://api-docs.deepseek.com/guides/responses_api/)

DeepSeek 的思考强度支持 `none`、`low`、`high`、`max`，其中 `none` 关闭思考。脚本在 Chat Completions 中发送 `reasoning_effort`，在 Responses 中发送 `reasoning.effort`。具体等级由所用模型支持。 [DeepSeek 思考模式](https://api-docs.deepseek.com/guides/thinking_mode/)

下面以简中为例。把命令里的 `VISUALVM_PATH` 替换成双引号包住的实际安装路径。

```sh
uv run python vvm_translate.py extract VISUALVM_PATH work/zh_CN.json --locale zh_CN
uv run python vvm_translate.py translate work/zh_CN.json --limit 12
uv run python vvm_translate.py translate work/zh_CN.json
uv run python vvm_translate.py build work/zh_CN.json dist/visualvm-zh_CN.zip
```

- 首次提取时，JSON 只包含原文。重复提取到同一个文件时会复用原文未变的已有译文。需要全量重译时可输出到新文件。
- 翻译后会逐批保存 JSON。按 Ctrl+C 后，脚本会停止派发新批次，等已发出的请求结束并保存成功回包。重跑会从待翻译条目继续。可以编辑 JSON 里的 `translation` 字段做人工校订，或清空该字段让脚本重翻。
- `--limit` 适合先看少量输出。模型响应格式或占位符校验失败时，本批不会写入，可用 `--batch-size` 缩小批次再试。
- 默认每批最多 24 条，`--timeout` 默认 120 秒。字符阈值按模块名、资源路径、键名和原文估算，单条内容超过阈值时会独占一批。输出 token 限制由 API 决定，脚本没有设置总 token 或费用上限。
- 例如 `translate work/zh_CN.json --concurrency 4 --batch-size 12` 最多同时发送 4 批，每批最多 12 条。某批失败后停止派发新批次，正在执行的批次仍会保存成功结果。重跑会继续处理待翻条目。
- 升级 VisualVM 时，用 `extract ... --reuse 旧目录.json` 新建目录。只有模块、资源文件、键和原文全部匹配的译文会沿用。要加上该用户目录里已安装的插件，可传 `--plugins 用户目录`。
- 默认要求所有条目已填写再打包。用 `build --allow-partial` 可以生成预览，未译条目由 VisualVM 使用原始文案。

## 安装和卸载

先退出 VisualVM。安装会读取 `visualvm.conf` 指定的默认用户目录，支持用 `--userdir` 覆盖。安装、启动和卸载应使用同一个目录。

```sh
uv run python vvm_translate.py install VISUALVM_PATH dist/visualvm-zh_CN.zip
uv run python vvm_translate.py uninstall VISUALVM_PATH --locale zh_CN
```

安装后重开 VisualVM。运行时语言随 Java locale。需要临时指定时可在 VisualVM 启动参数加 `--locale zh:CN`（语言和地区用冒号）。例如官方 ZIP 在 macOS 上的启动命令是 `./visualvm_222/bin/visualvm --locale zh:CN`，必要时再加 `--jdkhome JDK路径`。如果此前用旧版工具改写过官方 JAR，请从它的备份恢复，或用一份干净的官方安装包。

语言包按模块生成 `*_zh_CN.jar` 和 `*_visualvm_zh_CN.jar`，写入用户目录下对应的 `modules/locale`、`core/locale` 或 `lib/locale`。安装前会核对已翻译条目在当前 VisualVM 和插件中的原文。原文变化后用 `extract --reuse` 更新目录再打包。之前生成的语言包若缺少源文摘要，用原翻译目录重新 `build` 即可。

安装记录用于校验归属。已经存在的第三方文件或用户手动改过的 JAR 会保留，并报告冲突。进程在安装或卸载途中退出时，下次操作会先恢复上一次未完成的写入，再处理本次请求。 [NetBeans 本地化资源加载机制](https://bits.netbeans.org/28/javadoc/org-openide-modules/org/openide/modules/doc-files/i18n-branding.html#physloc)
