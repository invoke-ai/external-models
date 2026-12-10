"""Build and check the catalog: `index.json`, schemas, file names and revisions.

usage:
  python scripts/catalog.py build              write index.json from providers/
  python scripts/catalog.py check [--base REF] validate everything; with --base, also require a higher revision for
                                               every provider file that differs from REF (e.g. origin/main)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROVIDERS = ROOT / "providers"
SCHEMAS = ROOT / "schemas"
INDEX = ROOT / "index.json"
NAME = re.compile(r"^[a-z0-9][a-z0-9_-]*\.json$")
# Windows refuses these as file names whatever the extension, so Invoke would fail to install them.
RESERVED_STEMS = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(0, 10)), *(f"lpt{i}" for i in range(0, 10))}
VERSION = re.compile(r"^\d+\.\d+\.\d+$")
MAX_FILE_BYTES = 1024 * 1024
MAX_FILES = 256


def _release(version: str) -> tuple[int, ...]:
    """major.minor.patch of a version string; anything after the patch number is ignored."""
    return tuple(int(part) for part in re.findall(r"\d+", version)[:3])


def _provider_files() -> list[Path]:
    return sorted(PROVIDERS.glob("*.json"))


def build_index() -> dict:
    files = []
    for path in _provider_files():
        raw = path.read_bytes()
        data = json.loads(raw)
        entry = {
            "name": path.name,
            "revision": data["revision"],
            "schema_version": data["schema_version"],
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
        required = (data.get("provider") or {}).get("min_invoke_version")
        if required:
            entry["min_invoke_version"] = required
        files.append(entry)
    return {"index_version": 1, "files": files}


def _render(index: dict) -> bytes:
    return (json.dumps(index, indent=2) + "\n").encode()


def _git_show(ref: str, path: str) -> bytes | None:
    result = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=ROOT, capture_output=True)
    return result.stdout if result.returncode == 0 else None


def _normalized(provider_id: str) -> str:
    """Invoke stores keys under this form, so two IDs that agree here would share one key."""
    return provider_id.casefold().replace("-", "_")


def check(base: str | None) -> list[str]:
    import jsonschema

    errors: list[str] = []
    seen_ids: dict[str, str] = {}
    files = _provider_files()
    if len(files) > MAX_FILES:
        errors.append(f"providers/: {len(files)} files, at most {MAX_FILES}")

    schemas = {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in sorted(SCHEMAS.glob("*.json"))}
    if not schemas:
        errors.append("schemas/: no schema")

    for path in files:
        where = f"providers/{path.name}"
        raw = path.read_bytes()
        if not NAME.fullmatch(path.name):
            errors.append(f"{where}: the file name must match {NAME.pattern}")
        if path.stem.casefold() in RESERVED_STEMS:
            errors.append(f"{where}: {path.stem!r} is a reserved device name on Windows")
        if len(raw) > MAX_FILE_BYTES:
            errors.append(f"{where}: larger than {MAX_FILE_BYTES} bytes")
        if b"\r" in raw:
            errors.append(f"{where}: CRLF line endings; the index hashes the raw bytes, use LF")
        try:
            data = json.loads(raw)
        except ValueError as exc:
            errors.append(f"{where}: invalid JSON: {exc}")
            continue

        provider = data.get("provider")
        if not isinstance(provider, dict):
            errors.append(f"{where}: an official file needs a provider block")
            continue
        if provider.get("id") != path.stem:
            errors.append(f"{where}: provider.id must equal the file name ({path.stem!r})")
        revision = data.get("revision")
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
            errors.append(f"{where}: revision must be an integer >= 1")
        provider_id = provider.get("id")
        if isinstance(provider_id, str):
            other = seen_ids.setdefault(_normalized(provider_id), path.name)
            if other != path.name:
                errors.append(f"{where}: provider.id {provider_id!r} clashes with {other} (case, '-' and '_' count as equal)")
        required = provider.get("min_invoke_version")
        if required is not None and not (isinstance(required, str) and VERSION.fullmatch(required)):
            errors.append(f"{where}: provider.min_invoke_version must look like 7.1.0; Invoke refuses the file otherwise")

        # A file must load in every Invoke it claims to support: a schema it fails needs a higher min_invoke_version.
        for version, schema in schemas.items():
            failures = sorted(jsonschema.Draft202012Validator(schema).iter_errors(data), key=lambda e: e.json_path)
            if not failures:
                continue
            if isinstance(required, str) and VERSION.fullmatch(required) and _release(required) > _release(version):
                continue
            for failure in failures[:5]:
                errors.append(
                    f"{where}: fails the schema of Invoke {version} at {failure.json_path}: {failure.message}; "
                    f"fix it or set provider.min_invoke_version above {version}"
                )

        if base is not None:
            old_raw = _git_show(base, f"providers/{path.name}")
            if old_raw is not None and old_raw != raw:
                old_revision = json.loads(old_raw).get("revision", 0)
                if not isinstance(data.get("revision"), int) or data["revision"] <= old_revision:
                    errors.append(f"{where}: changed since {base}, so revision must be above {old_revision}")
            old_id = (json.loads(old_raw).get("provider") or {}).get("id") if old_raw else None
            if old_id is not None and old_id != provider.get("id"):
                errors.append(f"{where}: the provider ID must never change (was {old_id!r})")

    expected = _render(build_index())
    if not INDEX.exists() or INDEX.read_bytes() != expected:
        errors.append("index.json: out of date; run `python scripts/catalog.py build` and commit the result")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("build")
    check_parser = sub.add_parser("check")
    check_parser.add_argument("--base", help="git ref to compare revisions with, e.g. origin/main")
    args = parser.parse_args()

    if args.command == "build":
        INDEX.write_bytes(_render(build_index()))
        print(f"wrote {INDEX.relative_to(ROOT)}")
        return 0

    errors = check(args.base)
    for error in errors:
        print(f"error: {error}")
    print("ok" if not errors else f"{len(errors)} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
