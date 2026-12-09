---
name: pricewatch-portfolio-delivery
description: >-
  Governs truthful, client-ready Upwork portfolio packaging for PriceWatch: accurate
  README documentation, explicit Demo Mode disclosure, real browser screenshots,
  reproducible local and Docker setup, sample import CSVs, real generated CSV/XLSX
  exports, and client portal handover documentation.
---

# PriceWatch — Portfolio & Handover Delivery

## Truthfulness & Packaging Rules

1. **Strict Honesty**:
   - Never invent prior clients, production deployments, fabricated benchmark numbers, or claims of validated access to an unverified client portal.
   - Clearly label **Demo Mode** data in both the UI and documentation, explaining how simulated B2B supplier responses demonstrate real domain safeguards while awaiting authorized client credentials/APIs.
2. **Authentic Visual & Data Artifacts**:
   - Capture every screenshot in `docs/screenshots/` directly from the running PriceWatch application at `~1440x900` using Playwright against real demo database state (zero mockups or generated illustrations).
   - Select the 3 highest-impact screenshots for the Upwork proposal and embed representative views in `README.md`.
   - Ship tested sample input (`samples/sample_procurement_import.csv`) and real application-generated CSV/XLSX export examples.
3. **Reproducible Handover**:
   - Document exact one-command / step-by-step local startup, Docker Compose startup (`127.0.0.1` default binding), SQLite & export backup/restore procedures, CSV vs XLSX leading-zero behavior in Excel, and the client onboarding checklist for connecting an authorized supplier API or feed.
