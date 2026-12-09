"""Idempotent Demo Mode catalog and 35-day historical price trajectory seeder."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.domain.matching import ComparabilitySnapshot, ProductSpec, build_comparability_key, compute_comparable_delta
from backend.domain.statuses import PricingScope, RetrievalStatus, RunStatus, TaxBasis
from backend.models import (
    ExportJob,
    MonitoringRun,
    MonitoringSchedule,
    PriceAlert,
    PriceObservation,
    Product,
    RetrievalAttempt,
    Supplier,
)
from backend.services.monitor import MonitoringOrchestrator


async def ensure_demo_seed(
    session_factory: async_sessionmaker[AsyncSession],
    orchestrator: MonitoringOrchestrator | None = None,
    *,
    force_reset: bool = False,
) -> dict[str, int]:
    async with session_factory() as session:
        existing_count = await session.scalar(select(func.count(Supplier.id))) or 0
        if existing_count > 0 and not force_reset:
            prod_count = await session.scalar(select(func.count(Product.id))) or 0
            obs_count = await session.scalar(select(func.count(PriceObservation.id))) or 0
            return {"suppliers": int(existing_count), "products": int(prod_count), "observations": int(obs_count)}

        if force_reset:
            await session.execute(delete(PriceAlert))
            await session.execute(delete(RetrievalAttempt))
            await session.execute(delete(PriceObservation))
            await session.execute(delete(MonitoringRun))
            await session.execute(delete(MonitoringSchedule))
            await session.execute(delete(ExportJob))
            await session.execute(delete(Product))
            await session.execute(delete(Supplier))
            await session.commit()

        now = datetime.now(timezone.utc)

        sup_euro = Supplier(
            key="eurovalve_api",
            name="EuroValve Industrial API (DE)",
            provider_type="demo_b2b_api",
            base_url="https://api.eurovalve-demo.example/v2",
            access_classification="OFFICIAL_API",
            validation_state="VALIDATED",
            number_locale="de_DE",
            requests_per_minute=120,
            max_concurrency=4,
            is_demo=True,
            notes="Official B2B REST API with contract tiers and German decimal formatting.",
        )
        sup_nordic = Supplier(
            key="nordic_fasteners_feed",
            name="NordicFasteners EDI/CSV Feed (SE)",
            provider_type="demo_b2b_api",
            base_url="https://feeds.nordicfasteners-demo.example/pricat.csv",
            access_classification="AUTHORIZED_FEED",
            validation_state="VALIDATED",
            number_locale="de_DE",
            requests_per_minute=180,
            max_concurrency=4,
            is_demo=True,
            notes="Authorized daily CSV price list export covering DIN/ISO fasteners & lubricants.",
        )
        sup_apex = Supplier(
            key="apexmotion_portal",
            name="ApexMotion Trade Account API",
            provider_type="demo_expired_auth_portal",
            base_url="https://partner.apexmotion-demo.example/api",
            access_classification="OFFICIAL_API",
            validation_state="VALIDATED",
            auth_env_var="APEXMOTION_API_TOKEN",
            number_locale="en_US",
            requests_per_minute=30,
            max_concurrency=2,
            is_demo=True,
            notes="Demonstrates HTTP 401 expired token safe circuit-breaker stop while preserving historical prices.",
        )
        sup_portal = Supplier(
            key="client_target_portal",
            name="Client Target Portal (Pending Authorization)",
            provider_type="demo_unverified_client_portal",
            base_url="https://portal.client-supplier.example",
            access_classification="UNVERIFIED_PORTAL",
            validation_state="UNVALIDATED",
            number_locale="de_DE",
            requests_per_minute=15,
            max_concurrency=1,
            is_demo=True,
            notes="Unverified supplier web portal gated by anti-bot challenge; halted safely pending official API/feed.",
        )
        session.add_all([sup_euro, sup_nordic, sup_apex, sup_portal])
        await session.flush()

        catalog_defs = [
            # (supplier, sku, buyer_sku, gtin, name, category, pack_qty, uom, ref_qty, curr, scope, acct, variants, price_series)
            (
                sup_euro,
                "00048210",
                "BV-0048",
                "04006381333931",
                "DN25 Actuated Ball Valve 24V SS316",
                "Process Valves",
                Decimal("10"),
                "EA",
                Decimal("50"),
                "EUR",
                PricingScope.CONTRACT_FIXED,
                "CONTRACT-EU-01",
                {"material": "SS316", "voltage": "24V"},
                [Decimal("124.00"), Decimal("124.00"), Decimal("121.50"), Decimal("119.50"), Decimal("123.30")],
            ),
            (
                sup_euro,
                "00073105",
                "PR-0731",
                "04006381334013",
                "Proportional Pressure Regulator G1/2 0-10 bar",
                "Pneumatics",
                Decimal("1"),
                "EA",
                Decimal("10"),
                "EUR",
                PricingScope.CONTRACT_FIXED,
                "CONTRACT-EU-01",
                {"port": "G1/2", "range": "0-10bar"},
                [Decimal("289.00"), Decimal("289.00"), Decimal("294.50"), Decimal("294.50"), Decimal("284.00")],
            ),
            (
                sup_euro,
                "00019420",
                "FL-0194",
                "04006381334105",
                "Magnetic Inductive Flow Meter DN40 PN16",
                "Instrumentation",
                Decimal("1"),
                "EA",
                Decimal("5"),
                "EUR",
                PricingScope.PUBLIC_LIST,
                "PUBLIC",
                {"liner": "PTFE", "output": "4-20mA"},
                [Decimal("640.00"), Decimal("645.00"), Decimal("645.00"), Decimal("658.00"), Decimal("658.00")],
            ),
            (
                sup_euro,
                "00000001",
                "CAL-0001",
                "04006381000001",
                "PTFE Seal Ring Calibration Sample Pack (Free Trade Sample)",
                "Calibration Samples",
                Decimal("1"),
                "EA",
                Decimal("1"),
                "EUR",
                PricingScope.PUBLIC_LIST,
                "PUBLIC",
                {"kit": "sample"},
                [Decimal("0.00"), Decimal("0.00"), Decimal("0.00")],
            ),
            (
                sup_euro,
                "00099900",
                "MF-0999",
                "04006381999007",
                "Custom 12-Station Hydraulic Manifold Block (POA)",
                "Manifolds",
                Decimal("1"),
                "EA",
                Decimal("1"),
                "EUR",
                PricingScope.PUBLIC_LIST,
                "PUBLIC",
                {"stations": "12"},
                [],  # Always POA / missing price — never 0.00!
            ),
            (
                sup_euro,
                "00062040",
                "OR-0620",
                "04006381620406",
                "FKM Viton O-Ring 24x3mm (Box of 50)",
                "Seals & Gaskets",
                Decimal("50"),
                "EA",
                Decimal("50"),
                "EUR",
                PricingScope.PUBLIC_LIST,
                "PUBLIC",
                {"compound": "FKM-75"},
                [Decimal("92.00"), Decimal("92.00"), Decimal("94.00")],  # Next run catches Box of 40 shrinkflation!
            ),
            (
                sup_euro,
                "00051900",
                "SV-0519",
                "04006381519007",
                "3/2-Way Solenoid Pilot Valve 24V DC ATEX",
                "Process Valves",
                Decimal("1"),
                "EA",
                Decimal("20"),
                "EUR",
                PricingScope.PUBLIC_LIST,
                "PUBLIC",
                {"voltage": "24V", "zone": "ATEX-Ex"},
                [Decimal("78.50"), Decimal("78.50"), Decimal("79.90")],  # Next run catches 12V variant mismatch!
            ),
            (
                sup_nordic,
                "00412088",
                "FN-4120",
                "07312345412088",
                "ISO 4762 Socket Head Cap Screw M12x50 A4-80 (Box 100)",
                "Fasteners",
                Decimal("100"),
                "EA",
                Decimal("100"),
                "EUR",
                PricingScope.ACCOUNT_TIER,
                "TIER-NORDIC-A",
                {"grade": "A4-80", "thread": "M12x50"},
                [Decimal("68.40"), Decimal("69.10"), Decimal("71.20"), Decimal("71.20"), Decimal("73.50")],
            ),
            (
                sup_nordic,
                "00412095",
                "FN-4129",
                "07312345412095",
                "DIN 985 Nylon Insert Lock Nut M12 A4 (Box 200)",
                "Fasteners",
                Decimal("200"),
                "EA",
                Decimal("200"),
                "EUR",
                PricingScope.ACCOUNT_TIER,
                "TIER-NORDIC-A",
                {"grade": "A4", "thread": "M12"},
                [Decimal("44.00"), Decimal("44.00"), Decimal("42.80"), Decimal("42.80"), Decimal("41.25")],
            ),
            (
                sup_nordic,
                "00881010",
                "LB-8810",
                "07312345881010",
                "High-Temp Food-Grade PTFE Bearing Grease (1 KG Can)",
                "Lubricants",
                Decimal("1"),
                "KG",
                Decimal("12"),
                "EUR",
                PricingScope.PUBLIC_LIST,
                "PUBLIC",
                {"nsf": "H1"},
                [Decimal("51.00"), Decimal("51.00"), Decimal("52.40"), Decimal("54.10")],
            ),
            (
                sup_nordic,
                "00882055",
                "CL-8820",
                "07312345882055",
                "Heavy-Duty Pipe Clamp Twin Series Ø28mm PP (Pack 25)",
                "Mounting Hardware",
                Decimal("25"),
                "EA",
                Decimal("50"),
                "EUR",
                PricingScope.PUBLIC_LIST,
                "PUBLIC",
                {"diameter_mm": "28", "body": "PP"},
                [Decimal("37.50"), Decimal("37.50"), Decimal("36.90"), Decimal("36.90")],
            ),
            (
                sup_nordic,
                "00883400",
                "BR-8834",
                "07312345883403",
                "Sealed Deep-Groove Ball Bearing 6208-2RS C3",
                "Bearings",
                Decimal("10"),
                "EA",
                Decimal("50"),
                "EUR",
                PricingScope.ACCOUNT_TIER,
                "TIER-NORDIC-A",
                {"clearance": "C3", "seal": "2RS"},
                [Decimal("114.00"), Decimal("115.50"), Decimal("118.00"), Decimal("116.80")],
            ),
            (
                sup_apex,
                "00910450",
                "MT-9104",
                "00812345910459",
                "Brushless Servo Gearmotor 400W 48V IP65",
                "Motion Control",
                Decimal("1"),
                "EA",
                Decimal("4"),
                "USD",
                PricingScope.CONTRACT_FIXED,
                "APEX-US-14",
                {"power": "400W", "rating": "IP65"},
                [Decimal("415.00"), Decimal("415.00"), Decimal("422.00")],  # Stale >24h because 401 token expired!
            ),
            (
                sup_portal,
                "00550120",
                "CP-5501",
                "04099887550129",
                "Stainless Rotary Cam Coupling 2-Inch DN50",
                "Couplings",
                Decimal("1"),
                "EA",
                Decimal("10"),
                "EUR",
                PricingScope.PUBLIC_LIST,
                "PUBLIC",
                {"size": "DN50"},
                [],  # Unverified portal blocked by 403 anti-bot challenge
            ),
        ]

        created_products: list[Product] = []
        total_obs = 0

        for (
            sup,
            sku,
            buyer_sku,
            gtin,
            name,
            category,
            pack_qty,
            uom,
            ref_qty,
            curr,
            scope,
            acct,
            variants,
            series,
        ) in catalog_defs:
            v_json = json.dumps(variants, sort_keys=True)
            prod = Product(
                supplier_id=sup.id,
                supplier_sku=sku,
                buyer_sku=buyer_sku,
                gtin=gtin,
                name=name,
                category=category,
                variants_json=v_json,
                pack_quantity=pack_qty,
                base_uom=uom,
                reference_quantity=ref_qty,
                expected_currency=curr,
                expected_tax_basis=TaxBasis.EX_TAX.value,
                account_context=acct,
                pricing_scope=scope.value,
                freshness_sla_hours=24,
                alert_threshold_pct=Decimal("2.0"),
            )
            session.add(prod)
            await session.flush()

            spec = ProductSpec(
                supplier_sku=sku,
                expected_variants=variants,
                pack_quantity=pack_qty,
                base_uom=uom,
                reference_quantity=ref_qty,
                expected_currency=curr,
                expected_tax_basis=TaxBasis.EX_TAX,
                account_context=acct,
                pricing_scope=scope,
            )
            tier_min = ref_qty if ref_qty >= Decimal("50") else Decimal("1")
            comp_key = build_comparability_key(spec, tier_min)

            prev_price: Decimal | None = None
            last_obs: PriceObservation | None = None
            # For ApexMotion expired token product, anchor historical timestamps 52 hours ago so staleness is visible!
            time_offset_hours = 52 if sup.key == "apexmotion_portal" else 3

            for idx, raw_p in enumerate(series):
                days_back = (len(series) - 1 - idx) * 7
                obs_time = now - timedelta(days=days_back, hours=time_offset_hours)
                q_price = raw_p.quantize(Decimal("0.000001"))
                unit_p = (q_price / pack_qty).quantize(Decimal("0.000001"))

                d_abs: Decimal | None = None
                d_pct: Decimal | None = None
                if prev_price is not None:
                    d_abs, d_pct = compute_comparable_delta(
                        ComparabilitySnapshot(comp_key, prev_price, curr),
                        ComparabilitySnapshot(comp_key, q_price, curr),
                    )

                obs = PriceObservation(
                    product_id=prod.id,
                    supplier_sku=sku,
                    comparability_key=comp_key,
                    observed_price=q_price,
                    normalized_unit_price=unit_p,
                    currency=curr,
                    tax_basis=TaxBasis.EX_TAX.value,
                    pack_quantity=pack_qty,
                    base_uom=uom,
                    applied_tier_min_qty=tier_min,
                    moq=Decimal("1"),
                    in_stock=True,
                    delta_abs=d_abs,
                    delta_pct=d_pct,
                    raw_price_text=f"{raw_p} {curr}",
                    evidence_snippet=json.dumps({"sku": sku, "price": str(raw_p), "currency": curr}),
                    observed_at=obs_time,
                )
                session.add(obs)
                await session.flush()
                total_obs += 1
                last_obs = obs

                if prev_price is not None and d_abs is not None and d_pct is not None and abs(d_pct) >= Decimal("2.0"):
                    session.add(
                        PriceAlert(
                            product_id=prod.id,
                            observation_id=obs.id,
                            direction="INCREASE" if d_abs > Decimal("0") else "DECREASE",
                            previous_price=prev_price,
                            new_price=q_price,
                            currency=curr,
                            delta_abs=d_abs,
                            delta_pct=d_pct,
                            created_at=obs_time,
                        )
                    )
                prev_price = q_price

            if last_obs is not None:
                prod.last_verified_price = last_obs.observed_price
                prod.last_normalized_unit_price = last_obs.normalized_unit_price
                prod.last_comparability_key = comp_key
                prod.last_delta_abs = last_obs.delta_abs
                prod.last_delta_pct = last_obs.delta_pct
                if len(series) >= 2:
                    prod.previous_verified_price = series[-2].quantize(Decimal("0.000001"))
                prod.last_verified_at = last_obs.observed_at
                prod.last_attempt_at = last_obs.observed_at
                prod.last_attempt_status = RetrievalStatus.SUCCEEDED.value

            created_products.append(prod)

        # Add default recurring procurement schedule
        session.add(
            MonitoringSchedule(
                name="Daily European & Nordic Catalog Sync",
                interval_minutes=360,
                supplier_filter_id=None,
                is_enabled=True,
                last_run_at=now - timedelta(hours=2),
                next_run_at=now + timedelta(hours=4),
                last_run_status=RunStatus.COMPLETED_WITH_ISSUES.value,
            )
        )
        await session.commit()

    # Execute one initial monitoring run so RetrievalAttempts, circuit breakers, and realistic quarantine states populate!
    if orchestrator is not None:
        orchestrator.reset_circuit("apexmotion_portal")
        orchestrator.reset_circuit("client_target_portal")
        await orchestrator.execute_run(trigger_source="demo_seed")

    async with session_factory() as session:
        s_cnt = await session.scalar(select(func.count(Supplier.id))) or 0
        p_cnt = await session.scalar(select(func.count(Product.id))) or 0
        o_cnt = await session.scalar(select(func.count(PriceObservation.id))) or 0
        return {"suppliers": int(s_cnt), "products": int(p_cnt), "observations": int(o_cnt)}
