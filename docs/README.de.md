# VVM-Translator

[English](README.en.md) · [简体中文](../README.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · Deutsch

Übersetze die Oberfläche von VisualVM mit einem LLM. Das Skript liest Texte aus den JAR-Dateien und erstellt ein Sprachpaket, das du separat installieren und wieder entfernen kannst. Das Paket liegt im VisualVM-Benutzerverzeichnis. Die JAR-Dateien der Anwendung bleiben unverändert.

Bearbeite für Korrekturen den [deutschen Übersetzungskatalog](../translations/2.2.2/de) und öffne einen Pull Request. Einzelheiten findest du im [Leitfaden für Beiträge](../CONTRIBUTING.md).

## Über die Plugin-Verwaltung installieren

Öffne in VisualVM **Tools → Plugins → Downloaded**, füge die [`.nbm`](https://github.com/zedoCN/VVM-Translator/releases)-Datei der Sprachverwaltung hinzu, installiere sie und starte VisualVM neu. Importiere unter **Tools → Language Settings** eine lokale `.vvm-lang`-Datei, wähle die Sprache und bestätige mit **Apply**. Starte VisualVM anschließend wie gewohnt neu.

Online-Downloads sind standardmäßig deaktiviert. Wenn du sie aktivierst, kannst du die Index-URL und den Speicherort wählen und manuell nach Updates suchen. Der Standardordner ist `vvm-translator/packs` im VisualVM-Benutzerverzeichnis.

## Mit dem Skript übersetzen

Du brauchst Python 3.10 oder neuer, [uv](https://docs.astral.sh/uv/) und eine unveränderte Kopie von [VisualVM](https://visualvm.github.io/download.html). Gib das entpackte Installationsverzeichnis an. Unter macOS kannst du auch `VisualVM.app` verwenden.

Kopiere beim ersten Einsatz im Projektverzeichnis [`.env.example`](../.env.example) nach `.env` und setze `OPENAI_BASE_URL`, `OPENAI_API_KEY` und `VVM_LLM_MODEL`. Wenn dein lokaler Endpunkt keine Authentifizierung verlangt, kann der API-Schlüssel leer bleiben.

Ersetze `VISUALVM_PATH` durch deinen Installationspfad. Das Beispiel erstellt einen deutschen Katalog und übersetzt zunächst 12 Einträge zur Kontrolle.

```sh
uv run python vvm_translate.py extract "VISUALVM_PATH" work/de --locale de
uv run python vvm_translate.py translate work/de --limit 12
```

Prüfe die Übersetzungen in `work/de` und passe die `translation`-Felder bei Bedarf an. Übersetze danach die restlichen Einträge, erstelle das Paket und beende VisualVM vor der Installation.

```sh
uv run python vvm_translate.py translate work/de
uv run python vvm_translate.py build work/de dist/visualvm-de.vvm-lang
uv run python vvm_translate.py install "VISUALVM_PATH" dist/visualvm-de.vvm-lang
```

Starte VisualVM neu. Falls die Oberfläche in einer anderen Sprache erscheint, starte es mit `--locale de`. Wenn du beim Start `--userdir` oder `--cachedir` angibst, verwende bei der Installation und beim Entfernen dieselben Optionen. So aktualisiert das Skript den richtigen Ressourcen-Cache.

Um das Sprachpaket zu entfernen, beende VisualVM und führe diesen Befehl aus.

```sh
uv run python vvm_translate.py uninstall "VISUALVM_PATH" --locale de
```

## In andere Sprachen übersetzen

Ersetze `de` in den Befehlen und Dateinamen durch das gewünschte Sprachkürzel. Verwende zum Beispiel `ja` für Japanisch und starte VisualVM mit `--locale ja`.

Glossare sind für [vereinfachtes Chinesisch `zh_CN`](../prompts/visualvm-zh_CN.txt), [traditionelles Chinesisch `zh_TW`](../prompts/visualvm-zh_TW.txt), [Japanisch `ja`](../prompts/visualvm-ja.txt) und [Deutsch `de`](../prompts/visualvm-de.txt) enthalten. Das Skript wählt das Glossar anhand des Sprachkürzels im Katalog. Für andere Sprachen verwendet es den [gemeinsamen Prompt](../prompts/visualvm-common.txt).

## Optionen

- **Modelleinstellungen.** Die API-URL kann auf `/responses` oder `/chat/completions` enden. [`.env.example`](../.env.example) beschreibt parallele Anfragen, die Reasoning-Stufe und eigene Prompts. Lass die Einstellungen für eigene Prompts leer, um das mitgelieferte Glossar zu verwenden.
- **Fortsetzen und Vorschau.** Starte `translate` erneut, um die noch offenen Einträge zu übersetzen. `build --allow-partial` erstellt ein Vorschaupaket, in dem unübersetzte Einträge im Original angezeigt werden.
- **Plugins und Upgrades.** `--plugins USERDIR` bezieht bei der Extraktion installierte Plugins ein. Mit `--reuse PREVIOUS_CATALOG_DIR` übernimmst du Übersetzungen, wenn Sprache, Ressourcenschlüssel und Ausgangstext übereinstimmen.
