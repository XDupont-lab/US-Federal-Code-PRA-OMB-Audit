#!/usr/bin/env python3
"""
03_verify_outputs_manifest.py — Record SHA-256 checksums for all deterministic outputs in results/.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = REPO_ROOT / "results"
sys.path.insert(0, str(REPO_ROOT.parent / "US-Federal-Code-CrossRef-Audit" / "scripts"))
from audit_common import sha256_file  # noqa: E402


def main() -> int:
    files = []
    for p in sorted(RESULTS_DIR.iterdir()):
        if not p.is_file() or p.name == "OUTPUT_SHA256.json":
            continue
        files.append({
            "file": p.name,
            "bytes": p.stat().st_size,
            "sha256": sha256_file(p),
        })
    manifest = {"schema_version": 1, "release": "1.0.0", "files": files}
    out = RESULTS_DIR / "OUTPUT_SHA256.json"
    out.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {out.name}: {len(files)} files")
    for e in files:
        print(f"  {e['file']:44s} {e['bytes']:10d}  {e['sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
