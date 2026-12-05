# VVM 翻譯助手

[English](README.en.md) · [简体中文](../README.md) · 繁體中文 · [日本語](README.ja.md) · [Deutsch](README.de.md)

用 LLM 翻譯 VisualVM 的介面。指令碼從 JAR 擷取文字，再把譯文打包成可以單獨安裝和解除安裝的語言套件。語言套件存放在 VisualVM 使用者目錄，原有的程式 JAR 保持原樣。

修正譯文時，可以直接編輯[繁體中文詞表](../translations/2.2.2/zh_TW)並提交 PR。操作詳見[貢獻指南](../CONTRIBUTING.md)。

## 使用外掛管理員安裝

在 VisualVM 的 **Tools → Plugins → Downloaded** 加入語言管理外掛 [`.nbm`](https://github.com/zedoCN/VVM-Translator/releases)，安裝後重新啟動。到 **Tools → Language Settings** 匯入本機 `.vvm-lang`，選擇語言，按 **Apply** 後照平常的方式重新開啟 VisualVM。

預設關閉線上下載。啟用後可自訂語言索引網址與下載位置，並手動檢查更新。預設下載位置為 VisualVM 使用者目錄下的 `vvm-translator/packs`。

## 用指令碼翻譯與安裝

準備 Python 3.10+、[uv](https://docs.astral.sh/uv/) 和一份乾淨的 [VisualVM](https://visualvm.github.io/download.html)。可以使用解壓縮後的目錄，macOS 也可以直接選用 `VisualVM.app`。

第一次使用時，在專案目錄將 [`.env.example`](../.env.example) 複製為 `.env`，填入 `OPENAI_BASE_URL`、`OPENAI_API_KEY` 和 `VVM_LLM_MODEL`。如果本機端點不需要驗證，金鑰可以留空。

將下列命令中的 `VISUALVM_PATH` 換成安裝路徑。先擷取正體中文詞表，再試譯 12 筆。

```sh
uv run python vvm_translate.py extract "VISUALVM_PATH" work/zh_TW --locale zh_TW
uv run python vvm_translate.py translate work/zh_TW --limit 12
```

檢查 `work/zh_TW` 裡的譯文，有需要可以直接編輯 `translation` 欄位。確認後繼續翻譯並打包，再關閉 VisualVM 並安裝。

```sh
uv run python vvm_translate.py translate work/zh_TW
uv run python vvm_translate.py build work/zh_TW dist/visualvm-zh_TW.vvm-lang
uv run python vvm_translate.py install "VISUALVM_PATH" dist/visualvm-zh_TW.vvm-lang
```

重新啟動 VisualVM。如果介面仍顯示其他語言，啟動時加上 `--locale zh:TW`。若啟動時指定了 `--userdir` 或 `--cachedir`，安裝和解除安裝時請帶入相同的參數，讓指令碼更新對應的資源快取。

如要移除語言套件，請先關閉 VisualVM，再執行以下命令。

```sh
uv run python vvm_translate.py uninstall "VISUALVM_PATH" --locale zh_TW
```

## 翻譯成其他語言

將指令和檔名中的 `zh_TW` 換成目標語言代碼。例如日語用 `ja`，啟動 VisualVM 時加上 `--locale ja`。

內建術語表涵蓋[簡體中文 `zh_CN`](../prompts/visualvm-zh_CN.txt)、[正體中文 `zh_TW`](../prompts/visualvm-zh_TW.txt)、[日語 `ja`](../prompts/visualvm-ja.txt)和[德語 `de`](../prompts/visualvm-de.txt)。工具會根據詞表的語言代碼選擇術語表，其他語言可使用[通用提示詞](../prompts/visualvm-common.txt)。

## 選用設定

- **模型設定**。API 網址可使用 `/responses` 或 `/chat/completions` 結尾。[`.env.example`](../.env.example) 列有並行數、推理強度和自訂提示詞設定。要使用內建術語表，請讓自訂提示詞設定留空。
- **繼續翻譯及預覽**。再次執行 `translate` 即可繼續處理未譯項目。用 `build --allow-partial` 打包試譯結果時，未譯文字依然顯示原文。
- **外掛及升級**。擷取時加上 `--plugins USERDIR` 可納入已安裝的外掛。用 `--reuse PREVIOUS_CATALOG_DIR` 沿用語言、資源索引鍵和原文都相同的譯文。
