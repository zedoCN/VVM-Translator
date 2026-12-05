# VVM-Translator

[English](README.en.md) · [简体中文](../README.md) · [繁體中文](README.zh-TW.md) · 日本語 · [Deutsch](README.de.md)

LLM を使って VisualVM の画面表示を翻訳するツールです。JAR からテキストを抽出し、個別にインストール・削除できる言語パックを作成します。言語パックは VisualVM のユーザーディレクトリに置かれるので、アプリ本体の JAR はそのまま使えます。

訳文を修正するには、[日本語の翻訳カタログ](../translations/2.2.2/ja)を編集してプルリクエストを送ってください。詳しくは[コントリビューションガイド](../CONTRIBUTING.md)を参照してください。

## 言語のインストールと切り替え

1. [Releases](https://github.com/zedoCN/VVM-Translator/releases) から **VisualVM 2.2.2** 用の言語管理プラグイン `.nbm` をダウンロードします。**Tools → Plugins → Downloaded** で追加してインストールし、再起動します。
2. **Tools → Language Settings** の **Import Language File…** からローカルの `.vvm-lang` を読み込みます。オンラインで取得するには、ダウンロードを有効にして **Check for language updates** を押し、言語を選んで **Download and Install** を押します。
3. 再起動後に言語設定を開き直し、起動時の言語を選んで適用します。その後は通常どおり VisualVM を起動し直します。システムの既定言語、英語、インストール済みの言語から選べます。起動時に明示した `--locale` が優先されます。

正式版の公開前は、[Actions](https://github.com/zedoCN/VVM-Translator/actions) の **Language tests** で `release-preview` をダウンロードして試せます。

オンラインダウンロードは初期設定で無効です。インデックスの URL と保存先を変更できます。既定の保存先は VisualVM のユーザーディレクトリ内の `vvm-translator/packs` です。一部の訳文だけを読み込むと、ファイルに含まれる項目が上書きされます。追加した言語は **Tools → Plugins → Installed** から個別に削除できます。

言語パックには VisualVM 本体とオプションのプラグインの訳文が含まれます。プラグインを追加した後は、同じファイルを読み込み直すと原文が検証され、対応する訳文がインストールされます。コードに直接書かれたテキストや、プラグインセンターが配信する説明は上流のままです。

## スクリプトで言語パックを作成する

Python 3.10 以上、[uv](https://docs.astral.sh/uv/)、および未変更の [VisualVM](https://visualvm.github.io/download.html) を用意します。展開したインストールディレクトリを指定できます。macOS では `VisualVM.app` も使えます。

初回は、リポジトリのディレクトリで [`.env.example`](../.env.example) を `.env` にコピーし、`OPENAI_BASE_URL`、`OPENAI_API_KEY`、`VVM_LLM_MODEL` を設定します。認証不要のローカルサービスを使う場合、API キーは空欄で構いません。

以下の `VISUALVM_PATH` を実際のインストール先に置き換えます。まず日本語用のカタログを抽出し、試しに12件を翻訳します。

```sh
uv run python vvm_translate.py extract "VISUALVM_PATH" work/ja --locale ja
uv run python vvm_translate.py translate work/ja --limit 12
```

`work/ja` の訳文を確認し、必要に応じて `translation` を編集します。残りの項目を翻訳し、言語パックを作成します。

```sh
uv run python vvm_translate.py translate work/ja
uv run python vvm_translate.py build work/ja dist/visualvm-ja.vvm-lang
```

作成したファイルを **Tools → Language Settings → Import Language File…** で読み込みます。翻訳途中のカタログを試すには、ビルド時に `--allow-partial` を指定します。

## 他の言語に翻訳する

コマンドとファイル名の `ja` を翻訳先のロケールに置き換えます。たとえば台湾向けの繁体字中国語は `zh_TW` を指定し、VisualVM の起動時には `--locale zh:TW` を使います。

[簡体字中国語 `zh_CN`](../prompts/visualvm-zh_CN.txt)、[繁体字中国語 `zh_TW`](../prompts/visualvm-zh_TW.txt)、[日本語 `ja`](../prompts/visualvm-ja.txt)、[ドイツ語 `de`](../prompts/visualvm-de.txt) の用語集を同梱しています。カタログのロケールから用語集を自動で選び、他の言語には[共通プロンプト](../prompts/visualvm-common.txt)を使います。

## オプション

- **モデルの設定**。API URL の末尾に `/responses` または `/chat/completions` を指定できます。同時リクエスト数、推論レベル、カスタムプロンプトについては [`.env.example`](../.env.example) を参照してください。同梱の用語集を使う場合は、カスタムプロンプトを空欄にします。
- **再開とプレビュー**。`translate` をもう一度実行すると、未翻訳の項目から再開します。`build --allow-partial` で試用版を作ると、未翻訳の項目は原文で表示されます。
- **プラグインとアップグレード**。抽出時に `--plugins USERDIR` を指定すると、インストール済みのプラグインも対象になります。`--reuse PREVIOUS_CATALOG_DIR` を指定すると、ロケール、リソースキー、原文が一致する項目の訳文を引き継げます。

メンテナー向けの手順は[リリースガイド](RELEASING.md)を参照してください。[MIT ライセンス](../LICENSE)と[上流のソースおよび告知](../THIRD_PARTY_NOTICES.md)も確認できます。
