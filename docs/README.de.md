# VVM-Translator

[English](README.en.md) · [简体中文](../README.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · Deutsch

Übersetze die Oberfläche von VisualVM mit einem LLM. Das Skript liest Texte aus den JAR-Dateien und erstellt ein Sprachpaket, das du separat installieren und wieder entfernen kannst. Das Paket liegt im VisualVM-Benutzerverzeichnis. Die JAR-Dateien der Anwendung bleiben unverändert.

Bearbeite für Korrekturen den [deutschen Übersetzungskatalog](../translations/2.2.2/de) und öffne einen Pull Request. Einzelheiten findest du im [Leitfaden für Beiträge](../CONTRIBUTING.md).

## Sprachen installieren und wechseln

1. Lade die Sprachverwaltung als `.nbm` für **VisualVM 2.2.2** von [Releases](https://github.com/zedoCN/VVM-Translator/releases) herunter. Füge sie unter **Tools → Plugins → Downloaded** hinzu, installiere sie und starte VisualVM neu.
2. Wähle unter **Tools → Language Settings** den Punkt **Import Language File…** und öffne eine lokale `.vvm-lang`-Datei. Für einen Download aktiviere die Online-Downloads, wähle **Check for language updates** und klicke nach der Sprachwahl auf **Download and Install**.
3. Öffne nach dem Neustart erneut die Spracheinstellungen, wähle die Startsprache und übernimm sie. Öffne VisualVM anschließend wie gewohnt. Du kannst die Systemsprache, Englisch oder eine installierte Sprache wählen. Ein beim Start ausdrücklich gesetztes `--locale` hat Vorrang.

Vor der Veröffentlichung kannst du das Artefakt `release-preview` aus **Language tests** unter [Actions](https://github.com/zedoCN/VVM-Translator/actions) ausprobieren.

Online-Downloads sind standardmäßig deaktiviert. Die Index-URL und der Speicherort sind einstellbar. Der Standardordner ist `vvm-translator/packs` im VisualVM-Benutzerverzeichnis. Ein Teilpaket überschreibt die darin enthaltenen Einträge. Installierte Sprachen lassen sich unter **Tools → Plugins → Installed** einzeln entfernen.

Die Pakete enthalten Übersetzungen für VisualVM und optionale Plugins. Wenn du später ein Plugin installierst, importiere dieselbe Datei erneut. Dabei wird der Ausgangstext geprüft und die Übersetzung installiert. Fest im Programm hinterlegte Texte und Beschreibungen aus dem Plugin-Center stammen weiterhin von den ursprünglichen Anbietern.

## Ein Sprachpaket mit dem Skript erstellen

Du brauchst Python 3.10 oder neuer, [uv](https://docs.astral.sh/uv/) und eine unveränderte Kopie von [VisualVM](https://visualvm.github.io/download.html). Gib das entpackte Installationsverzeichnis an. Unter macOS kannst du auch `VisualVM.app` verwenden.

Kopiere beim ersten Einsatz im Projektverzeichnis [`.env.example`](../.env.example) nach `.env` und setze `OPENAI_BASE_URL`, `OPENAI_API_KEY` und `VVM_LLM_MODEL`. Wenn dein lokaler Endpunkt keine Authentifizierung verlangt, kann der API-Schlüssel leer bleiben.

Ersetze `VISUALVM_PATH` durch deinen Installationspfad. Das Beispiel erstellt einen deutschen Katalog und übersetzt zunächst 12 Einträge zur Kontrolle.

```sh
uv run python vvm_translate.py extract "VISUALVM_PATH" work/de --locale de
uv run python vvm_translate.py translate work/de --limit 12
```

Prüfe die Übersetzungen in `work/de` und passe die `translation`-Felder bei Bedarf an. Übersetze danach die restlichen Einträge und erstelle das Sprachpaket.

```sh
uv run python vvm_translate.py translate work/de
uv run python vvm_translate.py build work/de dist/visualvm-de.vvm-lang
```

Importiere die erzeugte Datei unter **Tools → Language Settings → Import Language File…**. Mit `--allow-partial` kannst du einen teilweise übersetzten Katalog ausprobieren.

## In andere Sprachen übersetzen

Ersetze `de` in den Befehlen und Dateinamen durch das gewünschte Sprachkürzel. Verwende zum Beispiel `ja` für Japanisch und starte VisualVM mit `--locale ja`.

Glossare sind für [vereinfachtes Chinesisch `zh_CN`](../prompts/visualvm-zh_CN.txt), [traditionelles Chinesisch `zh_TW`](../prompts/visualvm-zh_TW.txt), [Japanisch `ja`](../prompts/visualvm-ja.txt) und [Deutsch `de`](../prompts/visualvm-de.txt) enthalten. Das Skript wählt das Glossar anhand des Sprachkürzels im Katalog. Für andere Sprachen verwendet es den [gemeinsamen Prompt](../prompts/visualvm-common.txt).

## Optionen

- **Modelleinstellungen.** Die API-URL kann auf `/responses` oder `/chat/completions` enden. [`.env.example`](../.env.example) beschreibt parallele Anfragen, die Reasoning-Stufe und eigene Prompts. Lass die Einstellungen für eigene Prompts leer, um das mitgelieferte Glossar zu verwenden.
- **Fortsetzen und Vorschau.** Starte `translate` erneut, um die noch offenen Einträge zu übersetzen. `build --allow-partial` erstellt ein Vorschaupaket, in dem unübersetzte Einträge im Original angezeigt werden.
- **Plugins und Upgrades.** `--plugins USERDIR` bezieht bei der Extraktion installierte Plugins ein. Mit `--reuse PREVIOUS_CATALOG_DIR` übernimmst du Übersetzungen, wenn Sprache, Ressourcenschlüssel und Ausgangstext übereinstimmen.

Die Anleitung zum Erstellen und Veröffentlichen steht im [Release-Leitfaden](RELEASING.md). Siehe auch die [MIT-Lizenz](../LICENSE) und die [Quellen und Hinweise](../THIRD_PARTY_NOTICES.md).
