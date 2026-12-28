# Methodology

## 1. Candidate Selection & Cell-Aware Extraction (`01_audit_pra_omb.py`)

- Queries `intermediate/ecfr_index.sqlite` FTS5 (`OMB OR "control number" OR "control no"`) to select candidate active `<DIV8>` sections across all 49 active eCFR titles.
- Opens each affected `ECFR-title{N}.xml` file directly so `<TABLE>/<TR>/<TD>/<TH>` cells are parsed separately from prose:
  - **`display_table_row` (`table_cell`):** Matches `<TABLE>` elements whose `<TH>` header mentions `OMB`/`control no`/`control number` (or whose section heading names an OMB display table). Carries forward the previous non-empty left-hand CFR cell when a continuation row leaves column 0 blank (e.g., `7 CFR 271.8` `272.1(f)`), resets on single-cell banner rows, and stores the exact `table_cfr_ref`.
  - **`substantive_prose` (`prose`):** Scans text outside `<TABLE>` and skip tags (`AUTH`, `SOURCE`, `EDNOTE`, `EFFDNOT`, `CITA`, `NOTE`, `FTNT`, `HEAD`), requiring local OMB/PRA/control-number wording within `[-220, +60]` characters and excluding state-prefixed ZIP+4 codes, phone numbers, and unlabelled year ranges.
- Restricts `XXXX-XXXX` tokens to the `229` official 4-digit agency prefixes derived directly from the four OIRA XML reports.

## 2. OIRA Status Classification

Matches every extracted OMB control number against:
1. `CurrentInventoryReport.xml` (`ICRStatus == Active` master records, keeping latest `ExpirationDate`; empty-status Common Form adopter records only count if no `Active` master exists anywhere in the inventory).
2. `PaperworkPending.xml` (`1,158` pending ICRs).
3. `PRAExpirationReport.xml` (`30` ICRs expired `2026-11-30`).
4. `PaperworkReviewsConcluded.xml` (`326` recently concluded reviews).

## 3. History, Pending Join & Successor Matching (`02_parse_oira_history.py`)

- Parses the top row of all `54` cached `PRAOMBHistory` HTML pages and the official `Title:` and `Expiration Date` fields of all `54` cached `PRAViewICR` detail pages.
- Joins every OMB number against `PaperworkPending.xml` (`pending_flag`, `pending_icr_ref`, `pending_request_type`), splitting `expired_last_approved` into `expired_pending_renewal` vs. `expired_no_pending_renewal`.
- Automated successor matching against all `8,624` active ICRs in `CurrentInventoryReport.xml`:
  1. First checks for an explicit reference to another active `XXXX-XXXX` OMB number inside the `PRAViewICR` detail page (`explicit_icr_ref`).
  2. Otherwise computes stopword-filtered token Jaccard similarity (`>= 0.60`, `>= 2` shared substantive tokens, `renewal` excluded as generic boilerplate) within the same 4-digit agency prefix (`prefix_title_match`), or across all prefixes when `history_class == "transferred"` (`all_prefix_title_match`).
- Adds `prose_mentions`, `table_mentions`, and `primary_citation_role` so editorial display-table cleanup rows stay clearly separated from substantive prose reporting obligations.
