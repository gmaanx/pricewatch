# Agent Skills Usage & Supply-Chain Audit (`PriceWatch`)

This document records every workspace Agent Skill installed under `.agents/skills/`, its verified upstream source repository and immutable commit SHA (locked in [skills-lock.json](file:///d:/Upwork/PriceWatch/skills-lock.json)), license posture, security review findings, implementation phases where it was actively applied, and concrete verification evidence.

---

## 1. External Skills Inventory & Pinned Revisions

Installed via pinned Vercel Skills CLI **`skills@1.10.1`** (`https://github.com/vercel-labs/skills` @ `b8bd9835b665fc434c9ed54247a5f320a4208707`, MIT License).

| Skill Directory | Source Repository | Pinned Commit SHA | License | Status & Substitutions | Phases Applied | Concrete Improvements Produced |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `frontend-design` | `anthropics/skills` | `c82f95bc9d46711013adb11f692bcd915f559ce0` | Apache-2.0 | Installed & Applied | Phase 3, Sec 8 | Established the *Precision Procurement Ledger* token system (`tokens.css`), pairing `IBM Plex Sans` with `IBM Plex Mono` (`tabular-nums`), calm machined-slate surfaces, and high-signal status pills without generic AI dashboard gradients or cards. |
| `webapp-testing` | `anthropics/skills` | `c82f95bc9d46711013adb11f692bcd915f559ce0` | Apache-2.0 | Installed & Applied *(helper `with_server.py` audited; native `subprocess` fixture used instead of `shell=True`)* | Phase 5, Phase 7, Sec 8 | Built [test_playwright_workflow.py](file:///d:/Upwork/PriceWatch/tests/e2e/test_playwright_workflow.py) verifying all 12 procurement steps + responsive `960×768` check, zero console/5xx errors, and [capture_screenshots.py](file:///d:/Upwork/PriceWatch/scripts/capture_screenshots.py) generating 9 real `1440×900` screenshots. |
| `xlsx` | `anthropics/skills` | `c82f95bc9d46711013adb11f692bcd915f559ce0` | Apache-2.0 | Installed & Applied | Phase 4, Sec 7 | Shaped [exporter.py](file:///d:/Upwork/PriceWatch/backend/services/exporter.py): explicit `@` text cell types (`data_type = "s"`) preserving leading-zero SKUs/GTINs, exact `Decimal` cells, `Export Metadata` legend sheet, and streaming `write_only=True` cutting 11k-row memory by 77%. |
| `react-best-practices` | `vercel-labs/agent-skills` | `5a37a6329fbad3666c3207392a6a7c0110e92efb` | MIT | Installed & Applied *(renamed from upstream `vercel-react-best-practices`; Next.js/RSC rules excluded for Vite SPA)* | Phase 3, Sec 7 | Applied `Promise.all` parallel API hydration in [App.tsx](file:///d:/Upwork/PriceWatch/frontend/src/App.tsx) (`async-parallel`), `useDeferredValue` on SKU table search (`rerender-use-deferred-value`), and ternary conditional rendering (`rendering-conditional-render`), yielding a `92.4 kB` gzipped SPA bundle. |
| `web-design-guidelines` | `vercel-labs/agent-skills` | `5a37a6329fbad3666c3207392a6a7c0110e92efb` | MIT | Installed & Applied *(offline pinned `references/command.md`)* | Phase 3, Phase 5 | Enforced semantic `<button>` vs `<a>`, skip-to-workspace link, `:focus-visible` outlines, explicit CSS transitions (no `transition: all`), `prefers-reduced-motion`, `Intl.DateTimeFormat`, `translate="no"` on SKUs, and `aria-live="polite"` progress banners. |
| `test-driven-development` | `obra/superpowers` | `22f0b463e7a5e579904dd6211a520321035526f7` | MIT | Installed & Applied | Phase 1, Phase 2, Phase 4 | Authored failing RED test suites ([test_domain_pricing.py](file:///d:/Upwork/PriceWatch/tests/test_domain_pricing.py), [test_resilience_security.py](file:///d:/Upwork/PriceWatch/tests/test_resilience_security.py), [test_monitoring_engine.py](file:///d:/Upwork/PriceWatch/tests/test_monitoring_engine.py), [test_exports_csv_xlsx.py](file:///d:/Upwork/PriceWatch/tests/test_exports_csv_xlsx.py), [test_api_integration.py](file:///d:/Upwork/PriceWatch/tests/test_api_integration.py)) and observed each fail before implementing production modules. |
| `systematic-debugging` | `obra/superpowers` | `22f0b463e7a5e579904dd6211a520321035526f7` | MIT | Installed & Applied | Phase 2, Phase 5, Sec 7 | Traced API supplier DTO key mismatch (`id` vs `supplier_id`), history export `Supplier` import gap (adding a regression test), and benchmarked real ORM/DOM bottlenecks before optimizing. |
| `verification-before-completion` | `obra/superpowers` | `22f0b463e7a5e579904dd6211a520321035526f7` | MIT | Installed & Applied | Phase 0, Phase 7 | Executed fresh CLI verification for `pytest`, `vitest`, `tsc --noEmit`, `vite build`, Playwright E2E, screenshot generation, and `docker compose config`, reporting the offline Docker daemon pipe transparently instead of claiming container startup passed. |
| `fastapi-pro` | `sickn33/agentic-awesome-skills` | `5ae700262fb751d7861fd292bc115d1bad66e477` | MIT | Installed & Applied *(retained pragmatic SQLite WAL instead of microservices/Redis)* | Phase 1, Sec 7 | Structured [main.py](file:///d:/Upwork/PriceWatch/backend/main.py) lifespan resource management, strict Pydantic V2 `extra="forbid"` schemas, SQLAlchemy 2.x async sessions, and SQL `COUNT`/`LIMIT`/`OFFSET` pagination (`3.77×` faster `/api/products`). |
| `async-python-patterns` | `sickn33/agentic-awesome-skills` | `5ae700262fb751d7861fd292bc115d1bad66e477` | MIT | Installed & Applied | Phase 1, Phase 2, Sec 7 | Implemented producer-consumer `asyncio.Queue` batch persistence, per-supplier `asyncio.Semaphore` concurrency caps, pooled `httpx.AsyncClient`, and cooperative `asyncio.Event` run cancellation. |
| `python-testing-patterns` | `sickn33/agentic-awesome-skills` | `5ae700262fb751d7861fd292bc115d1bad66e477` | MIT | Installed & Applied | Phase 2, Phase 4, Phase 7 | Designed isolated `tmp_path` SQLite WAL async fixtures, deterministic `StubProvider` doubles, `httpx.ASGITransport` lifespan integration fixtures, and OpenPyXL read-back assertions. |
| `api-security-best-practices` | `sickn33/agentic-awesome-skills` | `5ae700262fb751d7861fd292bc115d1bad66e477` | MIT | Installed & Applied | Phase 1, Phase 6 | Implemented strict Pydantic V2 input bounds, `validate_outbound_url` private-IP/metadata SSRF blocking, `redact_secrets` log/evidence sanitization, formula-injection neutralization, and `127.0.0.1` localhost default binding. |
| `api-rate-limit-handler` | `sickn33/agentic-awesome-skills` | `5ae700262fb751d7861fd292bc115d1bad66e477` | MIT | Installed & Applied | Phase 2 | Implemented `AsyncTokenBucketLimiter`, numeric & HTTP-date `Retry-After` parsing (`parse_retry_after_seconds`), terminal `401/403/404` non-retry classification, and `ProviderCircuitBreaker`. |
| `docker-expert` | `sickn33/agentic-awesome-skills` | `5ae700262fb751d7861fd292bc115d1bad66e477` | MIT | Installed & Applied *(syntax validated; live daemon startup not executed due to host daemon offline)* | Phase 6 | Authored multi-stage [Dockerfile](file:///d:/Upwork/PriceWatch/Dockerfile) (`node:22-alpine` build -> `python:3.13-slim` non-root UID `1001`, `HEALTHCHECK`), [.dockerignore](file:///d:/Upwork/PriceWatch/.dockerignore), and [docker-compose.yml](file:///d:/Upwork/PriceWatch/docker-compose.yml) with `127.0.0.1:8000:8000` exposure and `no-new-privileges:true`. |

---

## 2. Project-Specific Workspace Skills Created & Applied

| Custom Skill | Location | Phases Applied | Domain Invariants & Engineering Rules Enforced |
| :--- | :--- | :--- | :--- |
| `b2b-price-monitoring` | [.agents/skills/b2b-price-monitoring/SKILL.md](file:///d:/Upwork/PriceWatch/.agents/skills/b2b-price-monitoring/SKILL.md) + 5 `references/*.md` | All Phases (0–7) | Master B2B pricing reference: 13 non-negotiable business invariants, `ComparabilityKey`, localized number parsing, retrieval status taxonomy, authorized access tiers, and TDD acceptance checklist. |
| `pricewatch-b2b-price-integrity` | [.agents/skills/pricewatch-b2b-price-integrity/SKILL.md](file:///d:/Upwork/PriceWatch/.agents/skills/pricewatch-b2b-price-integrity/SKILL.md) | Phases 1, 2, 4 | Enforced accuracy over speed: exact leading-zero string SKUs, variant/pack validation, `ExactDecimal` SQLite storage, volume-tier resolution at `reference_quantity`, and `POA != 0.00`. |
| `pricewatch-authorized-access` | [.agents/skills/pricewatch-authorized-access/SKILL.md](file:///d:/Upwork/PriceWatch/.agents/skills/pricewatch-authorized-access/SKILL.md) | Phases 1, 2, 3, 5 | Enforced zero-bypass compliance, immediate circuit-breaker trip on `401` / `403` Cloudflare challenge, honest `UNVERIFIED` client portal status, and Feasibility Report generation. |
| `pricewatch-operational-reliability` | [.agents/skills/pricewatch-operational-reliability/SKILL.md](file:///d:/Upwork/PriceWatch/.agents/skills/pricewatch-operational-reliability/SKILL.md) | Phases 1, 2, 4, 6 | Enforced SQLite `WAL` + `foreign_keys=ON`, overlap prevention (`DuplicateRunError`), cooperative run cancellation, orphan `RUNNING -> INTERRUPTED` startup recovery, and atomic `*.tmp -> os.replace` exports. |
| `pricewatch-portfolio-delivery` | [.agents/skills/pricewatch-portfolio-delivery/SKILL.md](file:///d:/Upwork/PriceWatch/.agents/skills/pricewatch-portfolio-delivery/SKILL.md) | Phases 5, 7, Sec 8 | Governed Demo Mode UI/README disclosure, real `1440×900` Playwright screenshots, sample CSV & generated `.xlsx`/`.csv` artifacts, and truthful Upwork handover documentation. |

---

## 3. Supply-Chain Security & License Summary

- **Licenses**: All 14 external skills are published under permissive open-source licenses (**Apache License 2.0** for `anthropics/skills`; **MIT License** for `vercel-labs/agent-skills`, `obra/superpowers`, `sickn33/agentic-awesome-skills`, and `vercel-labs/skills` CLI). Original `LICENSE.txt` files shipped by upstream skills are preserved intact. Zero proprietary third-party skill content is redistributed.
- **Static Script Inspection**: Every bundled script (`.py`, `.sh`, `.ts`) across `.agents/skills/` was audited prior to development. Zero scripts perform unexpected outbound network calls, credential reads, or browser cookie access.
- **Runtime Separation**: Skills under `.agents/skills/` are strictly development-time engineering resources; the PriceWatch runtime (`Dockerfile`, `requirements.txt`, `frontend/dist`) has zero runtime dependency on the Skills CLI or `.agents/`.

---

## 4. Verification Commands Executed

```bash
# 1. Skill inventory verification
npx -y skills@1.10.1 list

# 2. Backend unit, domain, export & FastAPI integration suite
uv run pytest --ignore=tests/e2e -v

# 3. Frontend TypeScript strict check, Vitest unit tests, and production bundle
cd frontend && npm run typecheck && npm test && npm run build

# 4. 100-product & 1,000-product / 10,000-observation performance benchmark
uv run python scripts/benchmark_pricewatch.py

# 5. Full 12-step Playwright browser E2E workflow & responsive viewport test
uv run pytest tests/e2e/test_playwright_workflow.py -v

# 6. Automated 1440x900 portfolio screenshot & sample export generation
uv run python scripts/capture_screenshots.py

# 7. Docker Compose specification validation
docker compose config --quiet
```
