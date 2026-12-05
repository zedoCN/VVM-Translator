# VVM 翻譯助手

[English](README.en.md) · [简体中文](../README.md) · 繁體中文 · [日本語](README.ja.md) · [Deutsch](README.de.md)

用 LLM 翻譯 VisualVM 的介面。指令碼從 JAR 擷取文字，再把譯文打包成可以單獨安裝和解除安裝的語言套件。語言套件存放在 VisualVM 使用者目錄，原有的程式 JAR 保持原樣。

修正譯文時，可以直接編輯[繁體中文詞表](../translations/2.2.2/zh_TW)並提交 PR。操作詳見[貢獻指南](../CONTRIBUTING.md)。

## 安裝與切換語言

1. 從 [Releases](https://github.com/zedoCN/VVM-Translator/releases) 下載適用於 **VisualVM 2.2.2** 的語言管理外掛 `.nbm`。在 **Tools → Plugins → Downloaded** 加入檔案、安裝並重新啟動。
2. 在 **Tools → Language Settings** 選擇 **Import Language File…**，匯入本機 `.vvm-lang`。也可以啟用線上下載，按 **Check for language updates**，選擇語言後按 **Download and Install**。
3. 重新啟動後回到語言設定，選擇啟動語言並套用，再照平常的方式開啟 VisualVM。可選用系統預設值、英文或已安裝的語言。啟動時明確指定的 `--locale` 優先。

正式版發布前，可從 [Actions](https://github.com/zedoCN/VVM-Translator/actions) 的 **Language tests** 下載 `release-preview` 試用。

預設關閉線上下載。你可以自訂索引網址與下載位置，預設位置為 VisualVM 使用者目錄下的 `vvm-translator/packs`。匯入部分譯文時，會覆蓋檔案中包含的詞條。可在 **Tools → Plugins → Installed** 個別解除安裝語言。

語言套件包含 VisualVM 與選用外掛的資源譯文。安裝選用外掛後，重新匯入同一個檔案即可驗證原文並安裝譯文。程式內寫死的文字與外掛中心提供的說明仍由上游提供。

## 用指令碼產生語言套件

準備 Python 3.10+、[uv](https://docs.astral.sh/uv/) 和一份乾淨的 [VisualVM](https://visualvm.github.io/download.html)。可以使用解壓縮後的目錄，macOS 也可以直接選用 `VisualVM.app`。

第一次使用時，在專案目錄將 [`.env.example`](../.env.example) 複製為 `.env`，填入 `OPENAI_BASE_URL`、`OPENAI_API_KEY` 和 `VVM_LLM_MODEL`。如果本機端點不需要驗證，金鑰可以留空。

將下列命令中的 `VISUALVM_PATH` 換成安裝路徑。先擷取正體中文詞表，再試譯 12 筆。

```sh
uv run python vvm_translate.py extract "VISUALVM_PATH" work/zh_TW --locale zh_TW
uv run python vvm_translate.py translate work/zh_TW --limit 12
```

檢查 `work/zh_TW` 裡的譯文，有需要可以直接編輯 `translation` 欄位。確認後繼續翻譯並打包。

```sh
uv run python vvm_translate.py translate work/zh_TW
uv run python vvm_translate.py build work/zh_TW dist/visualvm-zh_TW.vvm-lang
```

透過 **Tools → Language Settings → Import Language File…** 匯入產生的檔案。只想試用部分譯文時，可以在打包命令加上 `--allow-partial`。

## 翻譯成其他語言

將指令和檔名中的 `zh_TW` 換成目標語言代碼。例如日語用 `ja`，啟動 VisualVM 時加上 `--locale ja`。

內建術語表涵蓋[簡體中文 `zh_CN`](../prompts/visualvm-zh_CN.txt)、[正體中文 `zh_TW`](../prompts/visualvm-zh_TW.txt)、[日語 `ja`](../prompts/visualvm-ja.txt)和[德語 `de`](../prompts/visualvm-de.txt)。工具會根據詞表的語言代碼選擇術語表，其他語言可使用[通用提示詞](../prompts/visualvm-common.txt)。

## 選用設定

- **模型設定**。API 網址可使用 `/responses` 或 `/chat/completions` 結尾。[`.env.example`](../.env.example) 列有並行數、推理強度和自訂提示詞設定。要使用內建術語表，請讓自訂提示詞設定留空。
- **繼續翻譯及預覽**。再次執行 `translate` 即可繼續處理未譯項目。用 `build --allow-partial` 打包試譯結果時，未譯文字依然顯示原文。
- **外掛及升級**。擷取時加上 `--plugins USERDIR` 可納入已安裝的外掛。用 `--reuse PREVIOUS_CATALOG_DIR` 沿用語言、資源索引鍵和原文都相同的譯文。

管理者可參考[發布指南](RELEASING.md)建置與發布。另見 [MIT 授權](../LICENSE)與[上游來源及聲明](../THIRD_PARTY_NOTICES.md)。
