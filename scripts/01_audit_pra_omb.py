#!/usr/bin/env python3
"""
01_audit_pra_omb.py — Batch 5: Paperwork Reduction Act (44 U.S.C. § 3512) OMB Control Number Audit.

Hardened cell-aware version:
- Uses intermediate/ecfr_index.sqlite FTS5 to select candidate DIV8 sections mentioning OMB / control numbers.
- Parses those candidate DIV8 elements DIRECTLY from the verified eCFR XML files so <TABLE>/<TR>/<TD>/<TH>
  cells are separated cleanly (eliminating concatenated-cell drops in 26 CFR 602.101 [IRS], 40 CFR 9.1 [EPA],
  7 CFR 271.8, 7 CFR 246.28, and all other OMB display tables) and carrying forward blank left-hand CFR cells.
- Separates 'table_cell' (with exact table_cfr_ref) from 'prose' references.
- Cross-checks every OMB control number against all four official OIRA/RegInfo PRA XML reports
  (CurrentInventoryReport.xml, PRAExpirationReport.xml, PaperworkPending.xml, PaperworkReviewsConcluded.xml).
- Reuses scripts/audit_common.py. Deterministic across PYTHONHASHSEED (no timing in JSON, explicit sort keys).
"""
from __future__ import annotations

import argparse
import csv
import gc
import json
import re
import sqlite3
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CROSSREF = REPO_ROOT.parent / "US-Federal-Code-CrossRef-Audit"
DEFAULT_AUTH = REPO_ROOT.parent / "US-Federal-Code-CFR-Authority-Audit"
sys.path.insert(0, str(DEFAULT_CROSSREF / "scripts"))

from audit_common import ECFR_SKIP_TAGS, norm_text, resolve_ecfr_db, sorted_counter_items  # noqa: E402

ECFR_SNAPSHOT_DATE = "2026-12-22"

OMB_CUE_RE = re.compile(
    r"\b(?:OMB|Office\s+of\s+Management\s+and\s+Budget|Paperwork\s+Reduction\s+Act|control\s+(?:number|no\.?)|44\s+U\.?S\.?C\.?\s*(?:§+\s*)?35\d\d)\b",
    re.I,
)
TABLE_OMB_HEAD_RE = re.compile(r"\b(?:OMB|control\s+no|control\s+number)\b", re.I)
ZIP_PREFIX_RE = re.compile(
    r"\b(?:DC|MD|VA|NY|CA|TX|IL|PA|OH|GA|FL|NC|MI|NJ|MA|WA|AZ|TN|IN|MO|CO|WI|MN|AL|LA|KY|OR|OK|CT|UT|IA|NV|AR|MS|KS|NM|NE|ID|WV|HI|NH|ME|RI|MT|DE|SD|ND|AK|VT|WY|PR|GU|VI)\s+$"
)
PHONE_PREFIX_RE = re.compile(r"(?:\(\d{3}\)|\d{3}-)\s*$")
OMB_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9-])(\d{4})-(\d{4})(?![A-Za-z0-9-])")
OMB_TABLE_SEC_HEAD_RE = re.compile(r"\b(?:OMB|control\s+number|information\s+collection|display.*control|paperwork)\b", re.I)


def load_reginfo_xml(oira_dir: Path):
    active_by_omb: dict[str, dict] = {}
    empty_status_by_omb: dict[str, dict] = {}
    valid_prefixes: set[str] = set()

    with (oira_dir / "pra_inventory.xml").open("rb") as fh:
        for _ev, el in ET.iterparse(fh, events=("end",)):
            if el.tag != "InformationCollectionRequest":
                continue
            omb = (el.findtext("OMBControlNumber") or "").strip()
            if OMB_TOKEN_RE.fullmatch(omb):
                valid_prefixes.add(omb[:4])
            st = (el.findtext("ICRStatus") or "").strip()
            ed = (el.findtext("Expiration/ExpirationDate") or "").strip()[:10]
            title = re.sub(r"\s+", " ", (el.findtext("Title") or "").strip())
            icr_ref = (el.findtext("ICRReferenceNumber") or "").strip()
            icr_type = (el.findtext("ICRTypeCode") or "").strip()
            rec = {"omb": omb, "status": st, "exp_date": ed, "title": title[:120], "icr_ref": icr_ref, "icr_type": icr_type}
            if st == "Active":
                prev = active_by_omb.get(omb)
                if prev is None or ed > prev["exp_date"]:
                    active_by_omb[omb] = rec
            else:
                prev = empty_status_by_omb.get(omb)
                if prev is None or ed > prev["exp_date"]:
                    empty_status_by_omb[omb] = rec
            el.clear()

    expiration_by_omb: dict[str, dict] = {}
    with (oira_dir / "pra_expiration.xml").open("rb") as fh:
        for _ev, el in ET.iterparse(fh, events=("end",)):
            if el.tag != "InformationCollectionRequest":
                continue
            omb = (el.findtext("OMBControlNumber") or "").strip()
            ed = (el.findtext("Expiration/ExpirationDate") or "").strip()[:10]
            title = re.sub(r"\s+", " ", (el.findtext("Title") or "").strip())
            if OMB_TOKEN_RE.fullmatch(omb):
                valid_prefixes.add(omb[:4])
                expiration_by_omb[omb] = {"omb": omb, "exp_date": ed, "title": title[:120]}
            el.clear()

    pending_ombs: set[str] = set()
    with (oira_dir / "pra_pending.xml").open("rb") as fh:
        for _ev, el in ET.iterparse(fh, events=("end",)):
            if el.tag != "InformationCollectionRequest":
                continue
            omb = (el.findtext("OMBControlNumber") or "").strip()
            if OMB_TOKEN_RE.fullmatch(omb):
                valid_prefixes.add(omb[:4])
                pending_ombs.add(omb)
            el.clear()

    concluded_by_omb: dict[str, dict] = {}
    with (oira_dir / "pra_concluded.xml").open("rb") as fh:
        for _ev, el in ET.iterparse(fh, events=("end",)):
            if el.tag != "InformationCollectionRequest":
                continue
            omb = (el.findtext("OMBControlNumber") or "").strip()
            act = (el.findtext("OIRAConclusion/ICRConclusionActionCode") or "").strip()
            ed = (el.findtext("Expiration/ExpirationDate") or "").strip()[:10]
            cdate = (el.findtext("OIRAConclusion/ConcludedDate/Date") or "").strip()
            if OMB_TOKEN_RE.fullmatch(omb):
                valid_prefixes.add(omb[:4])
                concluded_by_omb[omb] = {"omb": omb, "action": act, "exp_date": ed, "concluded_date": cdate}
            el.clear()

    empty_only_by_omb = {k: v for k, v in empty_status_by_omb.items() if k not in active_by_omb}
    return active_by_omb, empty_only_by_omb, expiration_by_omb, pending_ombs, concluded_by_omb, valid_prefixes


def collect_prose_chunks(el: ET.Element, out: list[str]) -> None:
    """Collect text outside TABLE and ECFR_SKIP_TAGS."""
    for ch in el:
        if ch.tag in ECFR_SKIP_TAGS or ch.tag == "TABLE":
            continue
        if ch.tag == "DIV":
            collect_prose_chunks(ch, out)
            continue
        # Flatten node while skipping any nested TABLE
        parts: list[str] = []

        def walk(n: ET.Element):
            if n.tag == "TABLE" or n.tag in ECFR_SKIP_TAGS:
                if n.tail:
                    parts.append(n.tail)
                return
            if n.text:
                parts.append(n.text)
            for sub in n:
                walk(sub)
            if n.tail:
                parts.append(n.tail)

        walk(ch)
        txt = norm_text("".join(parts))
        if txt:
            out.append(txt)


def extract_table_omb_entries(d8: ET.Element, sec_is_omb_table: bool, valid_prefixes: set[str]):
    """Yield (table_cfr_ref, omb_control_no, row_context) from OMB-labeled <TABLE> elements."""
    out = []
    for tbl in d8.iter("TABLE"):
        th_texts = [norm_text("".join(th.itertext())) for th in tbl.iter("TH")]
        th_joined = " | ".join(t for t in th_texts if t)
        if not (TABLE_OMB_HEAD_RE.search(th_joined) or sec_is_omb_table):
            continue
        # Identify which column holds OMB numbers from header cells when possible
        omb_col_idxs = {i for i, t in enumerate(th_texts) if TABLE_OMB_HEAD_RE.search(t)}
        prev_cfr = ""
        for tr in tbl.iter("TR"):
            cells = [norm_text("".join(td.itertext())) for td in tr.findall("TD")]
            if not cells:
                continue
            # Subheading banner row (e.g., colspan="2" 'Public Information')
            if len(cells) == 1 and not OMB_TOKEN_RE.search(cells[0]):
                prev_cfr = ""
                continue
            cfr_cell = cells[0].strip() if cells else ""
            if cfr_cell:
                prev_cfr = cfr_cell
            else:
                cfr_cell = prev_cfr
            # Scan OMB column(s), or all non-first cells if header didn't isolate OMB column
            target_idxs = sorted(i for i in omb_col_idxs if i < len(cells)) if omb_col_idxs else list(range(len(cells)))
            # In case a row has colspan / fewer cells than header index, fall back to scanning all cells
            if not target_idxs:
                target_idxs = list(range(len(cells)))
            row_seen = set()
            row_ctx = " | ".join(c for c in cells if c)
            for ci in target_idxs:
                cell_txt = cells[ci]
                for m in OMB_TOKEN_RE.finditer(cell_txt):
                    pref, suf = m.group(1), m.group(2)
                    if pref not in valid_prefixes:
                        continue
                    omb = f"{pref}-{suf}"
                    if (ci, omb) in row_seen:
                        continue
                    row_seen.add((ci, omb))
                    # Avoid echoing the OMB itself as cfr_cell when single-column rows appear
                    label = "" if cfr_cell == cell_txt else cfr_cell
                    out.append((label[:80], omb, row_ctx[:220]))
    return out


def classify_omb(omb, active_by_omb, empty_only_by_omb, expiration_by_omb, pending_ombs, concluded_by_omb):
    if omb in active_by_omb:
        rec = active_by_omb[omb]
        ed = rec["exp_date"]
        if ed and ed < ECFR_SNAPSHOT_DATE:
            cat = "active_expired_pending_renewal" if omb in pending_ombs else "active_expired_no_pending"
            return cat, ed, rec["title"], ""
        if omb in expiration_by_omb:
            return "active_in_expiration_report", ed, rec["title"], expiration_by_omb[omb]["exp_date"]
        return "active_unexpired", ed, rec["title"], ""
    if omb in expiration_by_omb:
        return "in_expiration_report_only", "", expiration_by_omb[omb]["title"], expiration_by_omb[omb]["exp_date"]
    if omb in empty_only_by_omb:
        rec = empty_only_by_omb[omb]
        return "non_active_common_form_or_empty", rec["exp_date"], rec["title"], rec["icr_type"]
    if omb in pending_ombs:
        return "pending_only_not_active", "", "", ""
    if omb in concluded_by_omb:
        c = concluded_by_omb[omb]
        if "Approved" in c["action"]:
            return "recently_approved_not_yet_in_inventory", c["exp_date"], "", c["action"]
        return "recently_concluded_nonapproved", c["concluded_date"], "", c["action"]
    return "not_in_current_inventory", "", "", ""


def write_csv(path: Path, headers: list[str], rows: list[list]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(headers)
        w.writerows(rows)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", default=None)
    ap.add_argument("--oira-dir", default=None)
    ap.add_argument("--ecfr-db", default=None)
    ap.add_argument("--out-dir", default=None)
    args = ap.parse_args()

    t0 = time.time()
    raw_base = Path(args.data_root) if args.data_root else DEFAULT_AUTH
    ecfr_dir = raw_base / "data" / "raw" / "ecfr_xml"
    oira_dir = Path(args.oira_dir) if args.oira_dir else (REPO_ROOT / "data" / "oira_raw")
    ecfr_db = resolve_ecfr_db(args.ecfr_db, DEFAULT_CROSSREF)
    out_dir = Path(args.out_dir) if args.out_dir else (REPO_ROOT / "results")
    out_dir.mkdir(parents=True, exist_ok=True)

    active_by_omb, empty_only_by_omb, expiration_by_omb, pending_ombs, concluded_by_omb, valid_prefixes = load_reginfo_xml(oira_dir)

    # Use ecfr_index.sqlite FTS5 to pinpoint candidate (title, xml_n) sections in milliseconds
    con = sqlite3.connect(ecfr_db)
    cand_rows = con.execute(
        """
        SELECT s.title, s.part_num, s.xml_n
        FROM sections_fts f
        JOIN sections s ON s.rowid = f.rowid
        WHERE s.is_reserved = 0
          AND (sections_fts MATCH 'OMB OR "control number" OR "control no"')
        ORDER BY s.title, s.ord
        """
    ).fetchall()
    con.close()

    cand_by_title: dict[int, dict[str, str]] = defaultdict(dict)
    for tnum, pnum, xml_n in cand_rows:
        cand_by_title[tnum][xml_n] = pnum

    cat_counts = Counter()
    source_kind_counts = Counter()
    unique_by_cat: dict[str, set[str]] = defaultdict(set)
    not_found_rows = []
    not_found_by_omb = Counter()
    not_found_by_title = Counter()
    not_found_by_kind = Counter()
    expired_active_rows = []
    empty_only_rows = []
    exp_report_rows = []
    concluded_nonapproved_rows = []
    table_sec_count = 0
    total_mentions = 0
    secs_with_omb = set()
    table_stats = Counter()  # (title, xml_n, cat)

    for tnum in sorted(cand_by_title.keys()):
        targets = cand_by_title[tnum]
        xf = ecfr_dir / f"ECFR-title{tnum}.xml"
        root = ET.parse(xf).getroot()
        for d8 in root.iter("DIV8"):
            xml_n = norm_text(d8.attrib.get("N", "")).lstrip("§ ")
            if xml_n not in targets:
                continue
            sh_el = d8.find("HEAD")
            hd = norm_text("".join(sh_el.itertext())) if sh_el is not None else ""
            if re.search(r"\[?\breserved\b\]?", hd, re.I):
                continue
            pnum = targets[xml_n]
            sec_is_omb_table = bool(OMB_TABLE_SEC_HEAD_RE.search(hd))

            # 1. Cell-aware table extraction
            tbl_entries = extract_table_omb_entries(d8, sec_is_omb_table, valid_prefixes)
            if tbl_entries:
                table_sec_count += 1
            for table_cfr_ref, omb, row_ctx in tbl_entries:
                secs_with_omb.add((tnum, xml_n))
                total_mentions += 1
                source_kind_counts["table_cell"] += 1
                cat, d_str, oira_title, extra = classify_omb(
                    omb, active_by_omb, empty_only_by_omb, expiration_by_omb, pending_ombs, concluded_by_omb
                )
                cat_counts[cat] += 1
                unique_by_cat[cat].add(omb)
                if (tnum, xml_n) in ((26, "602.101"), (40, "9.1"), (7, "271.8"), (7, "246.28")):
                    table_stats[(tnum, xml_n, cat)] += 1
                if cat == "not_in_current_inventory":
                    not_found_by_omb[omb] += 1
                    not_found_by_title[tnum] += 1
                    not_found_by_kind["table_cell"] += 1
                    not_found_rows.append([tnum, pnum, xml_n, "display_table_row", "table_cell", table_cfr_ref, omb, omb[:4], hd[:80], row_ctx])
                elif cat in ("active_expired_pending_renewal", "active_expired_no_pending"):
                    expired_active_rows.append([tnum, pnum, xml_n, "display_table_row", "table_cell", table_cfr_ref, omb, cat, d_str, oira_title, row_ctx])
                elif cat in ("active_in_expiration_report", "in_expiration_report_only"):
                    exp_report_rows.append([tnum, pnum, xml_n, "display_table_row", "table_cell", table_cfr_ref, omb, d_str, extra, oira_title, row_ctx])
                elif cat == "non_active_common_form_or_empty":
                    empty_only_rows.append([tnum, pnum, xml_n, "display_table_row", "table_cell", table_cfr_ref, omb, d_str, extra, oira_title, row_ctx])
                elif cat == "recently_concluded_nonapproved":
                    concluded_nonapproved_rows.append([tnum, pnum, xml_n, "display_table_row", "table_cell", table_cfr_ref, omb, extra, d_str, row_ctx])

            # 2. Prose extraction (outside TABLE and skip tags)
            pchunks: list[str] = []
            collect_prose_chunks(d8, pchunks)
            body = " ".join(pchunks)
            if not body:
                continue
            for m in OMB_TOKEN_RE.finditer(body):
                pref, suf = m.group(1), m.group(2)
                if pref not in valid_prefixes:
                    continue
                pre_win = body[max(0, m.start() - 20):m.start()]
                if ZIP_PREFIX_RE.search(pre_win) or PHONE_PREFIX_RE.search(pre_win):
                    continue
                if not sec_is_omb_table and not OMB_CUE_RE.search(body[max(0, m.start() - 220):min(len(body), m.end() + 60)]):
                    continue
                if (pref.startswith("19") or pref.startswith("20")) and (suf.startswith("19") or suf.startswith("20")):
                    if not re.search(r"\b(?:OMB|control\s+(?:number|no\.?))\b", body[max(0, m.start() - 90):m.start()], re.I):
                        continue
                omb = f"{pref}-{suf}"
                ctx = body[max(0, m.start() - 100):min(len(body), m.end() + 100)]
                secs_with_omb.add((tnum, xml_n))
                total_mentions += 1
                source_kind_counts["prose"] += 1
                cat, d_str, oira_title, extra = classify_omb(
                    omb, active_by_omb, empty_only_by_omb, expiration_by_omb, pending_ombs, concluded_by_omb
                )
                cat_counts[cat] += 1
                unique_by_cat[cat].add(omb)
                if cat == "not_in_current_inventory":
                    not_found_by_omb[omb] += 1
                    not_found_by_title[tnum] += 1
                    not_found_by_kind["prose"] += 1
                    not_found_rows.append([tnum, pnum, xml_n, "substantive_prose", "prose", "", omb, pref, hd[:80], ctx[:220]])
                elif cat in ("active_expired_pending_renewal", "active_expired_no_pending"):
                    expired_active_rows.append([tnum, pnum, xml_n, "substantive_prose", "prose", "", omb, cat, d_str, oira_title, ctx[:220]])
                elif cat in ("active_in_expiration_report", "in_expiration_report_only"):
                    exp_report_rows.append([tnum, pnum, xml_n, "substantive_prose", "prose", "", omb, d_str, extra, oira_title, ctx[:220]])
                elif cat == "non_active_common_form_or_empty":
                    empty_only_rows.append([tnum, pnum, xml_n, "substantive_prose", "prose", "", omb, d_str, extra, oira_title, ctx[:220]])
                elif cat == "recently_concluded_nonapproved":
                    concluded_nonapproved_rows.append([tnum, pnum, xml_n, "substantive_prose", "prose", "", omb, extra, d_str, ctx[:220]])
        root.clear()
        del root
        gc.collect()

    not_found_rows.sort()
    expired_active_rows.sort()
    empty_only_rows.sort()
    exp_report_rows.sort()
    concluded_nonapproved_rows.sort()

    write_csv(
        out_dir / "b5_omb_not_in_current_inventory.csv",
        ["cfr_title", "part_num", "cfr_sec", "citation_role", "source_kind", "table_cfr_ref", "omb_control_no", "agency_prefix", "heading", "context"],
        not_found_rows,
    )
    write_csv(
        out_dir / "b5_omb_active_expired.csv",
        ["cfr_title", "part_num", "cfr_sec", "citation_role", "source_kind", "table_cfr_ref", "omb_control_no", "category", "exp_date", "oira_title", "context"],
        expired_active_rows,
    )
    write_csv(
        out_dir / "b5_omb_in_expiration_report.csv",
        ["cfr_title", "part_num", "cfr_sec", "citation_role", "source_kind", "table_cfr_ref", "omb_control_no", "inv_exp_date", "report_exp_date", "oira_title", "context"],
        exp_report_rows,
    )
    write_csv(
        out_dir / "b5_omb_empty_status_only.csv",
        ["cfr_title", "part_num", "cfr_sec", "citation_role", "source_kind", "table_cfr_ref", "omb_control_no", "exp_date", "icr_type", "oira_title", "context"],
        empty_only_rows,
    )
    write_csv(
        out_dir / "b5_omb_concluded_nonapproved.csv",
        ["cfr_title", "part_num", "cfr_sec", "citation_role", "source_kind", "table_cfr_ref", "omb_control_no", "action", "concluded_date", "context"],
        concluded_nonapproved_rows,
    )

    key_tables = {}
    for (t, s, c), v in sorted(table_stats.items()):
        key_tables.setdefault(f"{t} CFR {s}", {})[c] = v

    summary = {
        "ecfr_snapshot_date": ECFR_SNAPSHOT_DATE,
        "reginfo_inventory_active_unique": len(active_by_omb),
        "reginfo_inventory_empty_status_only_unique": len(empty_only_by_omb),
        "reginfo_expiration_report_unique": len(expiration_by_omb),
        "reginfo_pending_unique": len(pending_ombs),
        "reginfo_concluded_unique": len(concluded_by_omb),
        "reginfo_valid_agency_prefixes": len(valid_prefixes),
        "ecfr_sections_with_omb_mentions": len(secs_with_omb),
        "ecfr_omb_table_sections_parsed": table_sec_count,
        "total_omb_mentions": total_mentions,
        "mention_counts_by_source_kind": sorted_counter_items(source_kind_counts),
        "mention_counts_by_status": sorted_counter_items(cat_counts),
        "unique_omb_counts_by_status": [[k, len(v)] for k, v in sorted(unique_by_cat.items(), key=lambda kv: (-len(kv[1]), kv[0]))],
        "not_in_inventory_by_source_kind": sorted_counter_items(not_found_by_kind),
        "not_in_inventory_by_citation_role": [
            ["display_table_row", not_found_by_kind["table_cell"]],
            ["substantive_prose", not_found_by_kind["prose"]],
        ],
        "key_tables_breakdown": key_tables,
        "top_not_in_inventory_ombs": sorted_counter_items(not_found_by_omb)[:30],
        "top_not_in_inventory_cfr_titles": sorted_counter_items(not_found_by_title)[:15],
    }
    (out_dir / "b5_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"BATCH 5 DONE in {time.time() - t0:.2f}s | secs={len(secs_with_omb):,} | table_secs={table_sec_count} | mentions={total_mentions:,}", file=sys.stderr)
    print("  BY SOURCE KIND:", sorted_counter_items(source_kind_counts))
    print("  STATUS:", sorted_counter_items(cat_counts))
    print("  UNIQUE OMBs:", summary["unique_omb_counts_by_status"])
    print("  NOT_IN_INV BY KIND:", sorted_counter_items(not_found_by_kind))
    print("  KEY TABLES:", key_tables)
    print("  TOP 15 MISSING OMBs:", summary["top_not_in_inventory_ombs"][:15])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
