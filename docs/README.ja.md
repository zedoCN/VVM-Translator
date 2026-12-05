# VVM-Translator

[English](README.en.md) · [简体中文](../README.md) · [繁體中文](README.zh-TW.md) · 日本語 · [Deutsch](README.de.md)

LLM を使って VisualVM の画面表示を翻訳するツールです。JAR からテキストを抽出し、個別にインストール・削除できる言語パックを作成します。言語パックは VisualVM のユーザーディレクトリに置かれるので、アプリ本体の JAR はそのまま使えます。

訳文を修正するには、[日本語の翻訳カタログ](../translations/2.2.2/ja)を編集してプルリクエストを送ってください。詳しくは[コントリビューションガイド](../CONTRIBUTING.md)を参照してください。

## プラグインマネージャーでインストールする

VisualVM の **Tools → Plugins → Downloaded** で言語管理プラグインの [`.nbm`](https://github.com/zedoCN/VVM-Translator/releases) を追加してインストールし、再起動します。**Tools → Language Settings** でローカルの `.vvm-lang` ファイルを読み込み、言語を選んで **Apply** を押し、通常どおり VisualVM を起動し直します。

オンラインダウンロードは初期設定で無効です。有効にすると、インデックスの URL と保存先を指定して更新を手動で確認できます。既定の保存先は VisualVM のユーザーディレクトリ内にある `vvm-translator/packs` です。

## スクリプトで翻訳する

Python 3.10 以上、[uv](https://docs.astral.sh/uv/)、および未変更の [VisualVM](https://visualvm.github.io/download.html) を用意します。展開したインストールディレクトリを指定できます。macOS では `VisualVM.app` も使えます。

初回は、リポジトリのディレクトリで [`.env.example`](../.env.example) を `.env` にコピーし、`OPENAI_BASE_URL`、`OPENAI_API_KEY`、`VVM_LLM_MODEL` を設定します。認証不要のローカルサービスを使う場合、API キーは空欄で構いません。

以下の `VISUALVM_PATH` を実際のインストール先に置き換えます。まず日本語用のカタログを抽出し、試しに12件を翻訳します。

```sh
uv run python vvm_translate.py extract "VISUALVM_PATH" work/ja --locale ja
uv run python vvm_translate.py translate work/ja --limit 12
```

`work/ja` の訳文を確認し、必要に応じて `translation` を編集します。残りの項目を翻訳してパックを作成したら、VisualVM を終了してからインストールします。

```sh
uv run python vvm_translate.py translate work/ja
uv run python vvm_translate.py build work/ja dist/visualvm-ja.vvm-lang
uv run python vvm_translate.py install "VISUALVM_PATH" dist/visualvm-ja.vvm-lang
```

VisualVM を再起動します。別の言語で表示される場合は、起動時に `--locale ja` を指定します。起動時に `--userdir` や `--cachedir` を指定する場合は、対応するリソースキャッシュを更新できるよう、言語パックのインストールと削除にも同じオプションを指定します。

言語パックを削除するには、VisualVM を終了してから次のコマンドを実行します。

```sh
uv run python vvm_translate.py uninstall "VISUALVM_PATH" --locale ja
```

## 他の言語に翻訳する

コマンドとファイル名の `ja` を翻訳先のロケールに置き換えます。たとえば台湾向けの繁体字中国語は `zh_TW` を指定し、VisualVM の起動時には `--locale zh:TW` を使います。

[簡体字中国語 `zh_CN`](../prompts/visualvm-zh_CN.txt)、[繁体字中国語 `zh_TW`](../prompts/visualvm-zh_TW.txt)、[日本語 `ja`](../prompts/visualvm-ja.txt)、[ドイツ語 `de`](../prompts/visualvm-de.txt) の用語集を同梱しています。カタログのロケールから用語集を自動で選び、他の言語には[共通プロンプト](../prompts/visualvm-common.txt)を使います。

## オプション

- **モデルの設定**。API URL の末尾に `/responses` または `/chat/completions` を指定できます。同時リクエスト数、推論レベル、カスタムプロンプトについては [`.env.example`](../.env.example) を参照してください。同梱の用語集を使う場合は、カスタムプロンプトを空欄にします。
- **再開とプレビュー**。`translate` をもう一度実行すると、未翻訳の項目から再開します。`build --allow-partial` で試用版を作ると、未翻訳の項目は原文で表示されます。
- **プラグインとアップグレード**。抽出時に `--plugins USERDIR` を指定すると、インストール済みのプラグインも対象になります。`--reuse PREVIOUS_CATALOG_DIR` を指定すると、ロケール、リソースキー、原文が一致する項目の訳文を引き継げます。
