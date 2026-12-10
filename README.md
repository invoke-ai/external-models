# Invoke external models catalog

The provider and model definitions for [Invoke](https://github.com/invoke-ai/InvokeAI)'s external (API) image models.

Invoke ships a snapshot of these files. An admin can fetch newer ones from the Model Manager:

1. Open **API Keys**.
2. Under **External models catalog**, click **Check for updates**.
3. Click **Update all**, or **Update** on a single file.

Invoke reads `index.json` from this repository's `main` branch, then downloads the files it lists and checks each against its SHA-256. It installs them only after they validate.

## Layout

| Path | What it is |
| --- | --- |
| `providers/<provider-id>.json` | One file per provider: the provider and its models. |
| `index.json` | Generated list of the files with revision, schema version and SHA-256. Do not edit by hand. |
| `schemas/<invoke-version>.json` | JSON Schema of a provider file, as understood by that Invoke version. |
| `scripts/catalog.py` | Builds `index.json` and runs the checks CI runs. |

The file format is described in [Adding an external provider](https://invoke.ai/contributing/external-providers/). A file may point editors at its schema with `"$schema"`.

## Changing a file

1. Edit `providers/<provider-id>.json`.
2. Raise its `revision` by one. Invoke only replaces a file with a higher revision, so a change without a new revision never reaches anyone.
3. Run `python scripts/catalog.py build`. It rewrites `index.json`.
4. Run `python scripts/catalog.py check --base origin/main`. Requires `pip install jsonschema`.
5. Open a pull request.

Rules CI enforces:

- **File name and ID.** The file name equals `provider.id`. The provider ID never changes.
- **Revision.** Every changed file has a higher `revision` than on `main`.
- **Schemas.** Every file validates against every schema in `schemas/`. If a file needs something an older Invoke does not understand, set `provider.min_invoke_version` above that version. Older Invokes then skip the file instead of failing on it.
- **Format.** LF line endings. Files are at most 1 MiB. File names are not Windows device names (`con`, `nul`, `com1`, ...).
- **Versions.** `provider.min_invoke_version` looks like `7.1.0`.
- **Unique IDs.** No two provider IDs differ only in case or in `-` versus `_`; Invoke stores keys under that normalized form.
- **Index.** `index.json` matches the files.

A merged change reaches every Invoke install on its next catalog update. A provider file also decides where that provider's API key is sent, so every change needs a maintainer review.

## New Invoke versions

When an Invoke release changes the file format:

1. Export its schema into `schemas/<version>.json` with this command, run from the InvokeAI repository:

   ```
   python scripts/export_external_catalog_schema.py --output <path>/schemas/<version>.json
   ```

2. Before each Invoke release, run `scripts/sync_external_catalog.py` in the InvokeAI repository. It pulls the current files into the release.

## License

Apache License 2.0, see [LICENSE](LICENSE).
