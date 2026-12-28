# Reproducibility Guide

Pure Python 3.12 standard library only (zero third-party runtime packages). Reuses `scripts/audit_common.py` and `intermediate/ecfr_index.sqlite` from sibling repo `US-Federal-Code-CrossRef-Audit` `v1.0.0`, and raw eCFR XML from `US-Federal-Code-CFR-Authority-Audit` `v1.0.0`.

## 1. Determinism

- Verified byte-identical across `PYTHONHASHSEED=111` and `PYTHONHASHSEED=999` (`results/OUTPUT_SHA256.json`).
- Approximate runtime on 7800X3D: `~7.5 s` for `01_audit_pra_omb.py`, `<1 s` for `02_parse_oira_history.py`.

## 2. Verified Inputs & Manifests (`data/`)

- `data/MANIFEST_SHA256.json`: `50` upstream eCFR/USC files (`932,851,553` bytes)
- `data/OIRA_MANIFEST_SHA256.json`: `4` official RegInfo PRA XML reports (`108,549,614` bytes total: `CurrentInventoryReport.xml`, `PRAExpirationReport.xml`, `PaperworkPending.xml`, `PaperworkReviewsConcluded.xml`)
- `data/OIRA_HISTORY_MANIFEST_SHA256.json`: `54` cached `PRAOMBHistory` HTML snapshots (`reginfo.gov/public/do/PRAOMBHistory`)
- `data/OIRA_ICR_MANIFEST_SHA256.json`: `54` cached `PRAViewICR` detail HTML snapshots (`reginfo.gov/public/do/PRAViewICR`)
- `ecfr_index.sqlite`: `939,061,248` bytes, SHA-256 `f192583aa47780952c141c0cfd16ac4059df52524288592306ef775bc039dc6d`

## 3. Execution Order

```bash
python scripts/00_verify_inputs.py
python scripts/01_audit_pra_omb.py
python scripts/02_parse_oira_history.py
python scripts/03_verify_outputs_manifest.py
```

## 4. Expected Outputs (`results/`)

1. `b5_omb_active_expired.csv` (`0` rows, header only)
2. `b5_omb_concluded_nonapproved.csv` (`1` row)
3. `b5_omb_empty_status_only.csv` (`0` rows, header only)
4. `b5_omb_in_expiration_report.csv` (`14` rows across `5` unique OMB numbers)
5. `b5_omb_not_in_current_inventory.csv` (`3,042` rows across `1,174` unique OMB numbers: `2,121` `display_table_row`, `921` `substantive_prose`)
6. `b5_summary.json`
7. `b5_verified_oira_history.csv` (`54` rows with pending flag, citation-role counts, historical ICR title, expiration date, and automated successor candidate fields)
8. `OUTPUT_SHA256.json` (exact byte sizes and SHA-256 digests of items 1–7)
