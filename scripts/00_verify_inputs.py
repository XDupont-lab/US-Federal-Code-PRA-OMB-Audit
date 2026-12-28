#!/usr/bin/env python3
"""
00_verify_inputs.py — Verify upstream eCFR/USC manifest, OIRA PRA XML manifest, and SQLite index.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CROSSREF = REPO_ROOT.parent / "US-Federal-Code-CrossRef-Audit"
DEFAULT_AUTH = REPO_ROOT.parent / "US-Federal-Code-CFR-Authority-Audit"
sys.path.insert(0, str(DEFAULT_CROSSREF / "scripts"))
from audit_common import resolve_ecfr_db, sha256_file  # noqa: E402


def verify_manifest(manifest_path: Path, base_dirs: list[Path], label: str) -> tuple[int, int]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = manifest["files"]
    ok = 0
    bad = 0
    for m in entries:
        rel = m.get("local_name") or m["file"]
        fp = None
        for b in base_dirs:
            cand = b / rel
            if cand.exists():
                fp = cand
                break
            cand2 = b / "data" / "raw" / rel
            if cand2.exists():
                fp = cand2
                break
        if fp is None:
            print(f"MISSING [{label}]: {rel}")
            bad += 1
            continue
        actual = sha256_file(fp)
        if actual != m["sha256"]:
            print(f"MISMATCH [{label}]: {rel} actual={actual} expected={m['sha256']}")
            bad += 1
        else:
            ok += 1
    print(f"{label}: ok={ok} bad={bad} total={len(entries)}")
    return ok, bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", default=None)
    ap.add_argument("--ecfr-db", default=None)
    ap.add_argument("--oira-dir", default=None)
    args = ap.parse_args()

    raw_base = Path(args.data_root) if args.data_root else DEFAULT_AUTH
    oira_dir = Path(args.oira_dir) if args.oira_dir else (REPO_ROOT / "data" / "oira_raw")
    hist_dir = REPO_ROOT / "data" / "oira_hist_cache"

    _, b1 = verify_manifest(REPO_ROOT / "data" / "MANIFEST_SHA256.json", [raw_base], "UPSTREAM_50")
    _, b2 = verify_manifest(REPO_ROOT / "data" / "OIRA_MANIFEST_SHA256.json", [oira_dir], "OIRA_XML_4")
    b3 = 0
    hist_manifest = REPO_ROOT / "data" / "OIRA_HISTORY_MANIFEST_SHA256.json"
    if hist_manifest.exists() and hist_dir.exists():
        _, b3 = verify_manifest(hist_manifest, [hist_dir], "OIRA_HIST_HTML")

    ecfr_db = resolve_ecfr_db(args.ecfr_db, DEFAULT_CROSSREF)
    if not ecfr_db.exists():
        print(f"MISSING ECFR_SQLITE: {ecfr_db}")
        return 1
    con = sqlite3.connect(ecfr_db)
    meta = dict(con.execute("SELECT key, value FROM meta").fetchall())
    con.close()
    print(
        f"ECFR_SQLITE: {ecfr_db.name} bytes={ecfr_db.stat().st_size} sha256={sha256_file(ecfr_db)} "
        f"div5={meta.get('total_div5_parts')} div8={meta.get('total_div8_sections')}"
    )
    return 0 if (b1 + b2 + b3) == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
