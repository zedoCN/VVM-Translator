# Build and publish a release

Run these commands from the repository root with Python 3.10+, [uv](https://docs.astral.sh/uv/), and a JDK. CI uses JDK 21. A release needs the [VisualVM 2.2.2 installation](https://github.com/oracle/visualvm/releases/tag/2.2.2) and a VisualVM user directory containing the optional plugins from its [plugin center](https://visualvm.github.io/pluginscenters.html). Use **Tools → Plugins → Available Plugins** to install them and restart to finish the installation.

## Prepare and verify the artifacts

1. Use the commit you plan to tag. Review the catalogs under [`translations/2.2.2`](../translations/2.2.2) and the project's [upstream notices](../THIRD_PARTY_NOTICES.md). The Python project version in `pyproject.toml` and the Git tag identify the project release. The value passed to `--version` is the NetBeans manager module version. Increase that version when shipping a manager update so VisualVM can install it over the earlier one.
2. Replace `VISUALVM_PATH`, `PLUGIN_USERDIR`, and the example manager version with the release values. Choose a new output directory.

   ```sh
   uv sync --locked
   uv run --locked python vvm_translate.py build-release "VISUALVM_PATH" translations/2.2.2 dist/candidate \
     --plugins "PLUGIN_USERDIR" --version 1.0
   (cd dist/candidate && shasum -a 256 -c SHA256SUMS)
   ```

   This checks that each catalog contains all the bundled and optional source entries with unchanged source text and valid translations. It stages one manager `.nbm`, a `.vvm-lang` per locale, and `SHA256SUMS`. Translation source lives in the release's tagged Git tree. The **Language tests** workflow uses the same build command with `--preview`, which checks bundled sources and consistency across languages, then uploads the manager, test packs, and checksums together as the **release-preview** CI artifact.

3. Run the Python and native tests. After CI passes, install the candidate NBM in a clean VisualVM profile and try an offline import, a language change across a restart, and a translation in an optional plugin. For an updated manager, also test upgrading over the previously released NBM.

   ```sh
   uv run --locked python -m unittest -q test_vvm
   uv run --locked python -m tests.check_native "VISUALVM_PATH"
   ```

## Publish and update the index

1. Once the release is approved, tag the tested commit. Upload the tested artifacts and their checksums to GitHub Releases in this repository. Include the supported VisualVM version and the installation steps in the release notes. Use the tagged Git source for contributors.
2. Publish the release and verify the public downloads against `SHA256SUMS`. Then generate changes to [`languages.json`](../languages.json) from the packs you uploaded. Repeat `--asset PACK URL NAME VERSION` for each language to update. Use the versioned HTTPS asset URL and the project release version, as in this example for German.

   ```sh
   uv run --locked python vvm_translate.py build-language-index languages.json \
     --asset dist/candidate/visualvm-2.2.2-de.vvm-lang \
       "https://github.com/zedoCN/VVM-Translator/releases/download/v1.0.0/visualvm-2.2.2-de.vvm-lang" \
       "Deutsch" 1.0.0
   ```

   One current entry is served per VisualVM version and locale. The command calculates SHA-256 from each local pack, updates matching entries, and keeps other entries.
3. Review and push the index update to the default branch, then check the online list and install one of the new packs from **Tools → Language Settings**.

The build and index commands work locally. GitHub tags, releases, and uploads are managed by the maintainer.
