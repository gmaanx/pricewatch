"""RED-first TDD suite for CSV (UTF-8 BOM) and OpenPyXL (.xlsx) export integrity & formula injection defense."""

import csv
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import openpyxl
import pytest

from backend.database import create_db_engine, create_session_factory, init_db
from backend.domain.statuses import PricingScope, RetrievalStatus, TaxBasis
from backend.models import PriceObservation, Product, Supplier
from backend.services.exporter import ExportService


@pytest.fixture
async def seeded_export_env(tmp_path: Path):
    db_file = tmp_path / "export_test.db"
    export_dir = tmp_path / "exports"
    engine = create_db_engine(db_file)
    await init_db(engine)
    session_factory = create_session_factory(engine)

    async with session_factory() as session:
        sup = Supplier(
            key="demo_api",
            name="=CMD|' /C calc'!A0 Malicious GmbH",  # tests formula injection neutralization!
            provider_type="demo_api",
            access_classification="OFFICIAL_API",
            validation_state="VALIDATED",
        )
        session.add(sup)
        await session.flush()

        p_priced = Product(
            supplier_id=sup.id,
            supplier_sku="00048210",
            buyer_sku="00912",
            gtin="04006381333931",
            name="M12×1,5 Edelstahl — Prüfgerät",
            category="@InjectedCategory",
            pack_quantity=Decimal("50"),
            base_uom="EA",
            reference_quantity=Decimal("100"),
            expected_currency="EUR",
            expected_tax_basis=TaxBasis.EX_TAX.value,
            account_context="001992",
            pricing_scope=PricingScope.CONTRACT_FIXED.value,
            last_verified_price=Decimal("119.500000"),
            last_normalized_unit_price=Decimal("2.390000"),
            previous_verified_price=Decimal("123.750000"),
            last_delta_abs=Decimal("-4.250000"),
            last_delta_pct=Decimal("-3.4343"),
            last_verified_at=datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc),
            last_attempt_at=datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc),
            last_attempt_status=RetrievalStatus.SUCCEEDED.value,
        )
        p_missing = Product(
            supplier_id=sup.id,
            supplier_sku="00099900",
            buyer_sku="00999",
            gtin="00012345678905",
            name="Unpriced Custom Manifold (POA)",
            category="Manifolds",
            pack_quantity=Decimal("1"),
            base_uom="EA",
            reference_quantity=Decimal("1"),
            expected_currency="EUR",
            expected_tax_basis=TaxBasis.EX_TAX.value,
            last_verified_price=None,
            last_attempt_at=datetime(2026, 12, 9, 12, 5, tzinfo=timezone.utc),
            last_attempt_status=RetrievalStatus.PRICE_UNAVAILABLE.value,
        )
        p_zero = Product(
            supplier_id=sup.id,
            supplier_sku="00000001",
            buyer_sku="00001",
            name="Calibration Sample Kit (Free Promotional SKU)",
            category="Samples",
            pack_quantity=Decimal("1"),
            base_uom="EA",
            reference_quantity=Decimal("1"),
            expected_currency="EUR",
            expected_tax_basis=TaxBasis.EX_TAX.value,
            last_verified_price=Decimal("0.000000"),
            last_normalized_unit_price=Decimal("0.000000"),
            last_verified_at=datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc),
            last_attempt_at=datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc),
            last_attempt_status=RetrievalStatus.SUCCEEDED.value,
        )
        session.add_all([p_priced, p_missing, p_zero])
        await session.flush()

        session.add(
            PriceObservation(
                product_id=p_priced.id,
                supplier_sku="00048210",
                comparability_key="00048210|{}|COUNT:50|tier:100|EX_TAX|EUR|CONTRACT_FIXED:001992",
                observed_price=Decimal("119.500000"),
                normalized_unit_price=Decimal("2.390000"),
                currency="EUR",
                tax_basis=TaxBasis.EX_TAX.value,
                pack_quantity=Decimal("50"),
                base_uom="EA",
                applied_tier_min_qty=Decimal("100"),
                raw_price_text="119,50 €",
                evidence_snippet="+InjectedEvidenceText",
                observed_at=datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc),
            )
        )
        await session.commit()

    yield session_factory, export_dir
    await engine.dispose()


class TestCsvAndXlsxExports:
    async def test_xlsx_preserves_leading_zeros_decimal_precision_null_vs_zero_and_formula_safety(
        self, seeded_export_env
    ) -> None:
        session_factory, export_dir = seeded_export_env
        svc = ExportService(session_factory, export_dir)

        rec = await svc.generate_export(dataset="snapshot", file_format="xlsx", include_archived=True)
        xlsx_path = Path(rec.file_path)
        assert xlsx_path.exists()
        assert not any(export_dir.glob("*.tmp"))

        wb = openpyxl.load_workbook(xlsx_path, data_only=False)
        ws = wb["Price Snapshot"]
        headers = [ws.cell(1, col).value for col in range(1, ws.max_column + 1)]
        idx = {h: i + 1 for i, h in enumerate(headers)}

        # Map rows by supplier_sku
        rows_by_sku = {}
        for r in range(2, ws.max_row + 1):
            sku_cell = ws.cell(r, idx["supplier_sku"])
            rows_by_sku[sku_cell.value] = r

        # 1. Leading-zero identifiers preserved as explicit text ('s' / '@')
        r1 = rows_by_sku["00048210"]
        assert ws.cell(r1, idx["supplier_sku"]).data_type == "s"
        assert ws.cell(r1, idx["supplier_sku"]).number_format == "@"
        assert ws.cell(r1, idx["gtin"]).value == "04006381333931"
        assert ws.cell(r1, idx["gtin"]).data_type == "s"
        assert ws.cell(r1, idx["buyer_sku"]).value == "00912"

        # 2. Formula injection neutralized on text cells without corrupting signed numeric delta
        supplier_val = str(ws.cell(r1, idx["supplier_name"]).value)
        category_val = str(ws.cell(r1, idx["category"]).value)
        assert not supplier_val.startswith("=")
        assert supplier_val.startswith("'")
        assert not category_val.startswith("@")

        # Signed negative numeric delta stays numeric (-4.25)
        delta_cell = ws.cell(r1, idx["delta_abs"])
        assert delta_cell.data_type == "n"
        assert Decimal(str(delta_cell.value)) == Decimal("-4.25")

        # 3. Null missing price vs genuine 0.00 price
        r_missing = rows_by_sku["00099900"]
        assert ws.cell(r_missing, idx["last_verified_price"]).value is None

        r_zero = rows_by_sku["00000001"]
        assert ws.cell(r_zero, idx["last_verified_price"]).data_type == "n"
        assert Decimal(str(ws.cell(r_zero, idx["last_verified_price"]).value)) == Decimal("0")

    async def test_csv_uses_utf8_bom_rfc4180_quoting_and_formula_neutralization(self, seeded_export_env) -> None:
        session_factory, export_dir = seeded_export_env
        svc = ExportService(session_factory, export_dir)

        rec = await svc.generate_export(dataset="snapshot", file_format="csv", include_archived=True)
        csv_path = Path(rec.file_path)
        raw_bytes = csv_path.read_bytes()
        # Verify UTF-8 BOM for Excel UTF-8 auto-detection
        assert raw_bytes.startswith(b"\xef\xbb\xbf")

        decoded = raw_bytes.decode("utf-8-sig")
        reader = list(csv.DictReader(decoded.splitlines()))
        by_sku = {row["supplier_sku"]: row for row in reader}

        assert "00048210" in by_sku
        assert by_sku["00048210"]["product_name"] == "M12×1,5 Edelstahl — Prüfgerät"
        assert by_sku["00048210"]["currency"] == "EUR"
        assert by_sku["00048210"]["last_verified_price"] == "119.500000"
        assert by_sku["00048210"]["delta_abs"] == "-4.250000"
        assert not by_sku["00048210"]["supplier_name"].startswith("=")
        # Missing price exports as empty string, never "0" or "0.00"
        assert by_sku["00099900"]["last_verified_price"] == ""
        # Genuine zero exports as "0.000000"
        assert by_sku["00000001"]["last_verified_price"] == "0.000000"

    async def test_history_xlsx_and_csv_exports_preserve_leading_zeros_and_sanitize_evidence(
        self, seeded_export_env
    ) -> None:
        session_factory, export_dir = seeded_export_env
        svc = ExportService(session_factory, export_dir)

        rec_xlsx = await svc.generate_export(dataset="history", file_format="xlsx", include_archived=True)
        assert rec_xlsx.row_count == 1
        wb = openpyxl.load_workbook(rec_xlsx.file_path, data_only=False)
        ws = wb["Observation History"]
        headers = [ws.cell(1, col).value for col in range(1, ws.max_column + 1)]
        idx = {h: i + 1 for i, h in enumerate(headers)}
        assert ws.cell(2, idx["supplier_sku"]).value == "00048210"
        assert ws.cell(2, idx["supplier_sku"]).data_type == "s"
        assert str(ws.cell(2, idx["evidence_snippet"]).value).startswith("'+")

        rec_csv = await svc.generate_export(dataset="history", file_format="csv", include_archived=True)
        assert rec_csv.row_count == 1
