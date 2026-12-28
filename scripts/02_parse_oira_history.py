#!/usr/bin/env python3
"""
02_parse_oira_history.py — Parse cached RegInfo PRAOMBHistory + PRAViewICR HTML snapshots
with PaperworkPending.xml join, automated successor-candidate matching, and explicit
substantive_prose vs display_table_row mention counts.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from html import unescape
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "cfr", "collection", "collections",
    "currently", "data", "department", "extension", "federal", "for", "form", "forms",
    "from", "general", "icr", "in", "information", "into", "is", "no", "notice", "of",
    "omb", "on", "or", "part", "parts", "previously", "program", "programs", "recordkeeping",
    "regulation", "regulations", "regulatory", "reporting", "request", "requirement",
    "requirements", "revision", "rule", "rules", "sec", "section", "sections", "standard",
    "state", "states", "system", "the", "this", "title", "to", "under", "us", "with", "without",
    "approved", "change", "changes", "administrative", "policy", "related", "annual", "renewal",
}
TOKEN_RE = re.compile(r"[a-z0-9]+")
OMB_RE = re.compile(r"\b(\d{4}-\d{4})\b")


def norm_tokens(title: str) -> set[str]:
    return {tok for tok in TOKEN_RE.findall(title.lower()) if len(tok) > 1 and tok not in STOPWORDS}


def load_active_and_pending(oira_dir: Path):
    active_by_omb: dict[str, str] = {}
    active_by_prefix: dict[str, list[tuple[str, str, set[str]]]] = defaultdict(list)
    active_all: list[tuple[str, str, set[str]]] = []

    with (oira_dir / "pra_inventory.xml").open("rb") as fh:
        for _ev, el in ET.iterparse(fh, events=("end",)):
            if el.tag != "InformationCollectionRequest":
                continue
            st = (el.findtext("ICRStatus") or "").strip()
            omb = (el.findtext("OMBControlNumber") or "").strip()
            if st == "Active" and OMB_RE.fullmatch(omb):
                title = re.sub(r"\s+", " ", (el.findtext("Title") or "").strip())
                if omb not in active_by_omb:
                    active_by_omb[omb] = title
                    toks = norm_tokens(title)
                    item = (omb, title, toks)
                    active_by_prefix[omb[:4]].append(item)
                    active_all.append(item)
            el.clear()

    pending_by_omb: dict[str, dict] = {}
    with (oira_dir / "pra_pending.xml").open("rb") as fh:
        for _ev, el in ET.iterparse(fh, events=("end",)):
            if el.tag != "InformationCollectionRequest":
                continue
            omb = (el.findtext("OMBControlNumber") or "").strip()
            if OMB_RE.fullmatch(omb):
                pending_by_omb[omb] = {
                    "icr_ref": (el.findtext("ICRReferenceNumber") or "").strip(),
                    "icr_type": (el.findtext("ICRTypeCode") or "").strip(),
                }
            el.clear()

    return active_by_omb, active_by_prefix, active_all, pending_by_omb


def parse_icr_detail(icr_dir: Path, omb: str, ref: str) -> tuple[str, str, list[str]]:
    fp = icr_dir / f"{omb}__{ref}.html"
    if not fp.exists():
        return "", "", []
    html = fp.read_text(encoding="utf-8", errors="ignore")
    txt = unescape(re.sub(r"<[^>]+>", " | ", re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S | re.I)))
    txt = re.sub(r"\s+", " ", txt).replace("\xa0", " ")

    title = ""
    i_t = txt.find("Title:")
    if i_t >= 0:
        seg = txt[i_t + len("Title:"):i_t + len("Title:") + 260]
        parts = [p.strip() for p in seg.split("|") if p.strip()]
        if parts:
            title = parts[0]

    exp_date = ""
    i_e = txt.find("Expiration Date")
    if i_e >= 0:
        m_d = re.search(r"\b(\d{2}/\d{2}/\d{4})\b", txt[i_e:i_e + 120])
        if m_d:
            exp_date = m_d.group(1)

    other_ombs = sorted({o for o in OMB_RE.findall(txt) if o != omb})
    return title[:140], exp_date, other_ombs


def find_successor_candidate(
    omb: str,
    cls: str,
    hist_title: str,
    other_ombs: list[str],
    active_by_omb: dict[str, str],
    active_by_prefix: dict[str, list[tuple[str, str, set[str]]]],
    active_all: list[tuple[str, str, set[str]]],
) -> tuple[str, str, str, str, str]:
    if cls in ("in_expiration_report_2026_11_30", "reinstatement_pending", "expired_pending_renewal"):
        return "not_applicable", "", "", "", ""

    # 1. Explicit cross-reference to another Active OMB number inside PRAViewICR detail page
    for o in other_ombs:
        if o in active_by_omb:
            return "candidate_found", "explicit_icr_ref", o, "1.000", active_by_omb[o][:110]

    # 2. Lexical token Jaccard + overlap check (same agency prefix; all prefixes for 'transferred')
    qtoks = norm_tokens(hist_title)
    if len(qtoks) < 2:
        return "no_successor_found", "title_too_short", "", "", ""

    pool = active_all if cls == "transferred" else active_by_prefix.get(omb[:4], [])
    best: tuple[float, int, str, str] | None = None
    for cand_omb, cand_title, ctoks in pool:
        if cand_omb == omb or not ctoks:
            continue
        inter = len(qtoks & ctoks)
        if inter < 2:
            continue
        union = len(qtoks | ctoks)
        jaccard = inter / union
        # Prefer high Jaccard; require >= 0.60 to exclude sibling programs sharing generic words
        if jaccard < 0.60:
            continue
        key = (round(jaccard, 6), inter, cand_omb, cand_title)
        if best is None or (-key[0], -key[1], key[2]) < (-best[0], -best[1], best[2]):
            best = key

    if best is None:
        return "no_successor_found", "prefix_title_match" if cls != "transferred" else "all_prefix_title_match", "", "", ""
    method = "all_prefix_title_match" if cls == "transferred" else "prefix_title_match"
    return "candidate_found", method, best[2], f"{best[0]:.3f}", best[3][:110]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hist-dir", default=None)
    ap.add_argument("--icr-dir", default=None)
    ap.add_argument("--oira-dir", default=None)
    ap.add_argument("--results-dir", default=None)
    args = ap.parse_args()

    hist_dir = Path(args.hist_dir) if args.hist_dir else (REPO_ROOT / "data" / "oira_hist_cache")
    icr_dir = Path(args.icr_dir) if args.icr_dir else (REPO_ROOT / "data" / "oira_icr_cache")
    oira_dir = Path(args.oira_dir) if args.oira_dir else (REPO_ROOT / "data" / "oira_raw")
    res_dir = Path(args.results_dir) if args.results_dir else (REPO_ROOT / "results")
    if not hist_dir.exists():
        print(f"MISSING {hist_dir}", file=sys.stderr)
        return 1

    active_by_omb, active_by_prefix, active_all, pending_by_omb = load_active_and_pending(oira_dir)

    prose_cnt = Counter()
    table_cnt = Counter()
    with (res_dir / "b5_omb_not_in_current_inventory.csv").open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r["citation_role"] == "substantive_prose":
                prose_cnt[r["omb_control_no"]] += 1
            else:
                table_cnt[r["omb_control_no"]] += 1

    exp_dates = {}
    with (res_dir / "b5_omb_in_expiration_report.csv").open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            exp_dates[r["omb_control_no"]] = r["report_exp_date"]

    out_rows = []
    for fp in sorted(hist_dir.glob("*.html")):
        omb = fp.stem
        html = fp.read_text(encoding="utf-8", errors="ignore")
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html, flags=re.S | re.I)
        top_cells = []
        for r in rows:
            tds = re.findall(r"<td[^>]*>(.*?)</td>", r, flags=re.S | re.I)
            cleaned = [re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", td))).replace("\xa0", " ").strip(" '\"<>") for td in tds]
            cleaned = [c for c in cleaned if c]
            if cleaned and re.search(r"\b(?:20\d{2}|19\d{2})\d{2}-\d{4}-\d{3}", cleaned[0]):
                top_cells = cleaned
                break

        icr_ref = top_cells[0] if len(top_cells) > 0 else ""
        req_type = top_cells[1] if len(top_cells) > 1 else ""
        dates = [c for c in top_cells if re.fullmatch(r"\d{2}/\d{2}/\d{4}", c)]
        sub_date = dates[0] if len(dates) > 0 else ""
        conc_date = dates[1] if len(dates) > 1 else ""
        non_dates = [c for c in top_cells[2:] if not re.fullmatch(r"\d{2}/\d{2}/\d{4}", c) and c != "View ICR"]
        action = non_dates[0] if non_dates else ""

        pend = pending_by_omb.get(omb)
        pend_flag = 1 if pend else 0
        pend_ref = pend["icr_ref"] if pend else ""
        pend_type = pend["icr_type"][:45] if pend else ""

        low_rt, low_ac = req_type.lower(), action.lower()
        if "discontinue" in low_rt:
            cls = "discontinued"
        elif "transfer" in low_rt:
            cls = "transferred"
        elif "returned" in low_ac:
            cls = "returned_to_agency"
        elif "withdrawn" in low_ac:
            cls = "withdrawn"
        elif ("reinstatement" in low_rt and not conc_date) or (pend_flag and omb in exp_dates):
            cls = "reinstatement_pending"
        elif "comment filed" in low_ac or "emergency" in low_rt:
            cls = "expired_pending_renewal" if pend_flag else "emergency_or_comment_only"
        elif omb in exp_dates:
            cls = "in_expiration_report_2026_11_30"
        elif not icr_ref:
            cls = "no_history_found"
        else:
            cls = "expired_pending_renewal" if pend_flag else "expired_no_pending_renewal"

        hist_title, icr_exp_date, other_ombs = parse_icr_detail(icr_dir, omb, icr_ref)
        succ_status, succ_method, succ_omb, succ_score, succ_title = find_successor_candidate(
            omb, cls, hist_title, other_ombs, active_by_omb, active_by_prefix, active_all
        )

        pm = prose_cnt.get(omb, 0)
        tm = table_cnt.get(omb, 0)
        if pm > 0 and tm > 0:
            role = "both_prose_and_table"
        elif pm > 0:
            role = "substantive_prose_only"
        elif tm > 0:
            role = "display_table_only"
        else:
            role = "expiration_report_only"

        out_rows.append([
            omb, pm + tm, pm, tm, role, cls,
            pend_flag, pend_ref, pend_type,
            icr_ref, req_type[:55], sub_date, conc_date, icr_exp_date, action[:45],
            hist_title, succ_status, succ_method, succ_omb, succ_score, succ_title,
        ])

    out_rows.sort(key=lambda x: (x[5], -x[1], x[0]))
    out_csv = res_dir / "b5_verified_oira_history.csv"
    with out_csv.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow([
            "omb_control_no", "ecfr_not_in_inv_total", "prose_mentions", "table_mentions", "primary_citation_role",
            "history_class", "pending_flag", "pending_icr_ref", "pending_request_type",
            "latest_icr_ref", "latest_request_type", "submitted_date", "concluded_date", "icr_exp_date", "oira_action",
            "oira_hist_title", "successor_status", "successor_method", "successor_omb", "successor_score", "successor_title",
        ])
        w.writerows(out_rows)

    print(f"Wrote {out_csv.name}: {len(out_rows)} rows")
    print("  CLASSES:", Counter(r[5] for r in out_rows).most_common())
    print("  PENDING:", Counter(r[6] for r in out_rows).most_common())
    print("  ROLES:", Counter(r[4] for r in out_rows).most_common())
    print("  SUCCESSOR:", Counter(r[16] for r in out_rows).most_common())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
