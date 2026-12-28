# US-Federal-Code-PRA-OMB-Audit

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25703374.svg)](https://doi.org/10.5281/zenodo.25703374)

> Deterministic, `PYTHONHASHSEED`-invariant Paperwork Reduction Act (`44 U.S.C. § 3512`) audit matching OMB control numbers cited across all 49 active eCFR titles (`227,294` sections, current through `2026-12-22`) against four official OIRA/RegInfo bulk PRA XML reports (`RUNDATE 27 DEC 2026`).

*Release status:* `v1.0.0` published on GitHub and archived on Zenodo ([`10.5281/zenodo.25703374`](https://doi.org/10.5281/zenodo.25703374); concept DOI `10.5281/zenodo.25703373`). Reuses `scripts/audit_common.py` and `intermediate/ecfr_index.sqlite` from `US-Federal-Code-CrossRef-Audit` `v1.0.0` (`10.5281/zenodo.25702980`) and the SHA-256-verified raw eCFR XML snapshots from `US-Federal-Code-CFR-Authority-Audit` `v1.0.0` (`10.5281/zenodo.25701965`).

## Key Improvements in `v1.0.0`

1. **Cell-aware XML table parsing:** Parses `<TABLE>/<TR>/<TD>/<TH>` directly from eCFR XML for all `85` OMB display table sections (eliminating concatenated-cell drops in `26 CFR 602.101`, `40 CFR 9.1`, `7 CFR 271.8`, and `7 CFR 246.28` and carrying forward blank left-hand CFR cells). Total parsed mentions rose from `4,777` to `10,030` (`7,030` `table_cell` + `3,000` `prose`).
2. **Explicit `citation_role` column:** Separates `display_table_row` (editorial display-table cleanup) from `substantive_prose` (potential `44 U.S.C. § 3512` public-protection display issues) in every output CSV and records `prose_mentions`, `table_mentions`, and `primary_citation_role` in `results/b5_verified_oira_history.csv`.
3. **`PaperworkPending.xml` join:** Splits `expired_last_approved` into `expired_pending_renewal` vs. `expired_no_pending_renewal` (`0` of the `12` top expired numbers had a pending renewal; `3206-0005` SF-86 cleanly classified as `reinstatement_pending`).
4. **Automated successor-candidate mapping:** Extracts historical ICR titles and `Expiration Date` from `54` cached official `PRAViewICR` pages and matches against all `8,624` active ICRs in `CurrentInventoryReport.xml` (explicit ICR cross-reference or Jaccard `>= 0.60` within the same 4-digit agency prefix; cross-prefix for `transferred`).

## Verified Findings (`v1.0.0`)

- **Population (`2,767` active eCFR sections, `85` OMB display tables):** `10,030` explicit OMB control-number mentions matched against `8,624` unique active OMB numbers (`229` official agency prefixes) in `CurrentInventoryReport.xml`:
  - `6,934` `active_unexpired` (`1,769` unique OMBs)
  - `3,042` `not_in_current_inventory` (`1,174` unique OMBs): **`2,121` `display_table_row` + `921` `substantive_prose`**
  - `39` `pending_only_not_active` (`15` unique)
  - `14` `in_expiration_report_only` (`5` unique, all expired `2026-11-30`)
  - `1` `recently_concluded_nonapproved` (`17 CFR 200.800`, `Form S-11`, `3235-0067`, `Comment filed on proposed rule`)
- **Central OMB display tables (row-level, unglued):**
  - `26 CFR 602.101` (IRS): `1,286` `not_in_current_inventory` vs. `1,054` `active_unexpired`
  - `40 CFR 9.1` (EPA): `384` `not_in_current_inventory` vs. `1,233` `active_unexpired`
  - `7 CFR 271.8` (SNAP): `61` `not_in_current_inventory` vs. `33` `active_unexpired`
  - `7 CFR 246.28` (WIC): `5` `not_in_current_inventory` vs. `11` `active_unexpired`
- **Top CFR titles by `not_in_current_inventory`:** Title 26 (`1,293`), Title 40 (`431`), Title 7 (`220`), Title 9 (`125`), Title 34 (`116`), Title 24 (`83`), Title 38 (`75`), Title 29 (`74`), Title 48 (`60`), Title 14 (`57`).
- **Live OIRA verification of `54` top/expiration OMB numbers (`results/b5_verified_oira_history.csv`):**
  - `32` `discontinued` (e.g., `2040-0027` 33x discontinued `06/05/2006`; `1545-0099` 31x discontinued `07/31/2014`; `1545-0152` 31x discontinued `10/04/2017`; `1545-0139` 28x discontinued `04/04/2006`; `1545-0052` 25x discontinued `09/30/2019`; `2040-0180` 19x discontinued `03/31/2009`)
  - `12` `expired_no_pending_renewal` (`0` pending in `PaperworkPending.xml`; e.g., `2040-0033` 42x last approved `10/08/1993`, exp. `10/31/1996`)
  - `4` `in_expiration_report_2026_11_30` (`0551-0007`, `1625-0041`, `1625-0066`, `2106-0005`)
  - `2` `emergency_or_comment_only` (`1845-0019` 19x, `2127-0019` 7x)
  - `2` `transferred` (`0915-0047` 15x -> active `0906-0088` [`1.000` exact title match]; `0960-0385` 8x)
  - `1` `reinstatement_pending` (`3206-0005` SF-86, `pending_flag=1`)
  - `1` `returned_to_agency` (`2040-0170` 22x, `03/31/2009`)
  - **Automated successor status:** `8` `candidate_found` (all high-precision `explicit_icr_ref` or `>= 0.667` Jaccard), `41` `no_successor_found`, `5` `not_applicable`.
  - **Role split:** `26` `display_table_only`, `17` `substantive_prose_only`, `6` `both_prose_and_table`, `5` `expiration_report_only`.

## Quick Start

```bash
python scripts/00_verify_inputs.py
python scripts/01_audit_pra_omb.py
python scripts/02_parse_oira_history.py
python scripts/03_verify_outputs_manifest.py
```

## Licensing

- **Scripts (`scripts/`):** MIT License.
- **Documentation & outputs (`README.md`, `REPRODUCIBILITY.md`, `methods/`, `docs/`, `results/`):** CC BY 4.0.
- **Upstream eCFR & OIRA/RegInfo data:** U.S. Government public domain (`17 U.S.C. 105`), not redistributed in this archive.
