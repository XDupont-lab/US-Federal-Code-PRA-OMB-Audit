# Source Data Provenance & Integrity

Raw external files (`data/raw/*`, `data/oira_raw/*`, `data/oira_hist_cache/*`, `data/oira_icr_cache/*`) are excluded from this archive and tracked by SHA-256 manifests:

1. **eCFR Bulk XML (`data/MANIFEST_SHA256.json`):** Reused from `US-Federal-Code-CFR-Authority-Audit` `v1.0.0` (`10.5281/zenodo.25701965`; 49 active titles current through `2026-12-22`).
2. **OIRA/RegInfo PRA XML Reports (`data/OIRA_MANIFEST_SHA256.json`):**
   - `pra_inventory.xml` (`CurrentInventoryReport.xml`, `RUNDATE 27 DEC 2026`, `105,332,795` bytes)
   - `pra_expiration.xml` (`PRAExpirationReport.xml`, `RUNDATE 02 DEC 2026`, `42,241` bytes)
   - `pra_pending.xml` (`PaperworkPending.xml`, `RUNDATE 27 DEC 2026`, `2,128,031` bytes)
   - `pra_concluded.xml` (`PaperworkReviewsConcluded.xml`, `RUNDATE 27 DEC 2026`, `1,046,547` bytes)
   - Combined: `108,549,614` bytes.
3. **OIRA History & ICR Detail Snapshots:** `data/OIRA_HISTORY_MANIFEST_SHA256.json` (`54` `PRAOMBHistory` HTML pages) and `data/OIRA_ICR_MANIFEST_SHA256.json` (`54` `PRAViewICR` detail HTML pages), fetched from `reginfo.gov/public/do/`.

Note: `00_verify_inputs.py` verifies `MANIFEST_SHA256.json`, `OIRA_MANIFEST_SHA256.json`, `OIRA_HISTORY_MANIFEST_SHA256.json` (when present), and `ecfr_index.sqlite`. All upstream U.S. government works are public domain under `17 U.S.C. 105`.
