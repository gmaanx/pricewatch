"""Atomic UTF-8-BOM CSV and OpenPyXL XLSX export service with leading-zero & formula-injection protection."""

import csv
from datetime import datetime, timezone
from decimal import Decimal
import os
from pathlib import Path
import uuid

import openpyxl
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from backend.models import ExportJob, PriceObservation, Product, Supplier

FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")


def sanitize_spreadsheet_text(value: str | None) -> str:
    """Neutralizes spreadsheet formula injection on untrusted text strings."""
    if value is None:
        return ""
    s = str(value)
    if not s:
        return ""
    stripped = s.lstrip(" ")
    if s.startswith(FORMULA_TRIGGERS) or stripped.startswith(FORMULA_TRIGGERS):
        return f"'{s}"
    return s


def _iso_utc(dt: datetime | None) -> str:
    if dt is None:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fmt_dec(val: Decimal | None, scale: int = 6) -> str:
    if val is None:
        return ""
    q = Decimal(10) ** -scale
    return format(val.quantize(q), "f")


SNAPSHOT_COLUMNS = [
    ("supplier_sku", "text"),
    ("buyer_sku", "text"),
    ("gtin", "text"),
    ("product_name", "safe_text"),
    ("category", "safe_text"),
    ("supplier_name", "safe_text"),
    ("pack_quantity", "decimal"),
    ("base_uom", "safe_text"),
    ("reference_quantity", "decimal"),
    ("account_context", "text"),
    ("pricing_scope", "safe_text"),
    ("tax_basis", "safe_text"),
    ("currency", "safe_text"),
    ("last_verified_price", "decimal"),
    ("normalized_unit_price", "decimal"),
    ("previous_verified_price", "decimal"),
    ("delta_abs", "decimal"),
    ("delta_pct", "decimal_4"),
    ("last_verified_at_utc", "safe_text"),
    ("is_stale", "safe_text"),
    ("last_attempt_status", "safe_text"),
    ("last_attempt_at_utc", "safe_text"),
]

HISTORY_COLUMNS = [
    ("observation_id", "int"),
    ("observed_at_utc", "safe_text"),
    ("supplier_sku", "text"),
    ("buyer_sku", "text"),
    ("gtin", "text"),
    ("product_name", "safe_text"),
    ("supplier_name", "safe_text"),
    ("pack_quantity", "decimal"),
    ("base_uom", "safe_text"),
    ("applied_tier_min_qty", "decimal"),
    ("tax_basis", "safe_text"),
    ("currency", "safe_text"),
    ("observed_price", "decimal"),
    ("normalized_unit_price", "decimal"),
    ("delta_abs", "decimal"),
    ("delta_pct", "decimal_4"),
    ("raw_price_text", "safe_text"),
    ("evidence_snippet", "safe_text"),
]


class ExportService:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        export_dir: Path | str,
    ) -> None:
        self._session_factory = session_factory
        self._export_dir = Path(export_dir)
        self._export_dir.mkdir(parents=True, exist_ok=True)

    async def generate_export(
        self,
        *,
        dataset: str = "snapshot",
        file_format: str = "xlsx",
        include_archived: bool = False,
    ) -> ExportJob:
        ds = dataset.lower().strip()
        fmt = file_format.lower().strip()
        if ds not in ("snapshot", "history"):
            raise ValueError("dataset must be 'snapshot' or 'history'")
        if fmt not in ("xlsx", "csv"):
            raise ValueError("file_format must be 'xlsx' or 'csv'")

        now = datetime.now(timezone.utc)
        stamp = now.strftime("%Y%m%d_%H%M%SZ")
        file_name = f"pricewatch_{ds}_{stamp}_{uuid.uuid4().hex[:6]}.{fmt}"
        final_path = self._export_dir / file_name
        tmp_path = self._export_dir / f".{file_name}.tmp"

        columns, rows = await self._load_rows(ds, include_archived=include_archived, now_utc=now)

        if fmt == "csv":
            self._write_csv_atomic(tmp_path, final_path, columns, rows)
        else:
            sheet_title = "Price Snapshot" if ds == "snapshot" else "Observation History"
            self._write_xlsx_atomic(tmp_path, final_path, sheet_title, columns, rows)

        size_bytes = final_path.stat().st_size

        async with self._session_factory() as session:
            job = ExportJob(
                dataset=ds,
                file_format=fmt,
                file_name=file_name,
                file_path=str(final_path),
                row_count=len(rows),
                file_size_bytes=size_bytes,
                created_at=now,
            )
            session.add(job)
            await session.commit()
            await session.refresh(job)
            return job

    async def _load_rows(
        self,
        dataset: str,
        *,
        include_archived: bool,
        now_utc: datetime,
    ) -> tuple[list[tuple[str, str]], list[dict[str, object]]]:
        async with self._session_factory() as session:
            if dataset == "snapshot":
                stmt = select(Product).options(selectinload(Product.supplier)).order_by(Product.supplier_sku.asc())
                if not include_archived:
                    stmt = stmt.where(Product.is_archived.is_(False))
                products = list((await session.scalars(stmt)).all())
                rows: list[dict[str, object]] = []
                for p in products:
                    is_stale = (
                        True
                        if p.last_verified_at is None
                        else (now_utc - p.last_verified_at).total_seconds() > (p.freshness_sla_hours * 3600)
                    )
                    rows.append(
                        {
                            "supplier_sku": p.supplier_sku,
                            "buyer_sku": p.buyer_sku or "",
                            "gtin": p.gtin or "",
                            "product_name": p.name,
                            "category": p.category or "",
                            "supplier_name": p.supplier.name if p.supplier else "",
                            "pack_quantity": p.pack_quantity,
                            "base_uom": p.base_uom,
                            "reference_quantity": p.reference_quantity,
                            "account_context": p.account_context,
                            "pricing_scope": p.pricing_scope,
                            "tax_basis": p.expected_tax_basis,
                            "currency": p.expected_currency,
                            "last_verified_price": p.last_verified_price,
                            "normalized_unit_price": p.last_normalized_unit_price,
                            "previous_verified_price": p.previous_verified_price,
                            "delta_abs": p.last_delta_abs,
                            "delta_pct": p.last_delta_pct,
                            "last_verified_at_utc": _iso_utc(p.last_verified_at),
                            "is_stale": "TRUE" if is_stale else "FALSE",
                            "last_attempt_status": p.last_attempt_status or "NEVER_CHECKED",
                            "last_attempt_at_utc": _iso_utc(p.last_attempt_at),
                        }
                    )
                return SNAPSHOT_COLUMNS, rows

            stmt_obs = (
                select(
                    PriceObservation.id,
                    PriceObservation.observed_at,
                    PriceObservation.supplier_sku,
                    PriceObservation.pack_quantity,
                    PriceObservation.base_uom,
                    PriceObservation.applied_tier_min_qty,
                    PriceObservation.tax_basis,
                    PriceObservation.currency,
                    PriceObservation.observed_price,
                    PriceObservation.normalized_unit_price,
                    PriceObservation.delta_abs,
                    PriceObservation.delta_pct,
                    PriceObservation.raw_price_text,
                    PriceObservation.evidence_snippet,
                    Product.buyer_sku,
                    Product.gtin,
                    Product.name.label("product_name"),
                    Product.is_archived,
                    Supplier.name.label("supplier_name"),
                )
                .join(Product, PriceObservation.product_id == Product.id)
                .join(Supplier, Product.supplier_id == Supplier.id)
                .order_by(PriceObservation.observed_at.desc(), PriceObservation.id.desc())
            )
            if not include_archived:
                stmt_obs = stmt_obs.where(Product.is_archived.is_(False))
            obs_tuples = (await session.execute(stmt_obs)).all()
            hist_rows: list[dict[str, object]] = [
                {
                    "observation_id": r.id,
                    "observed_at_utc": _iso_utc(r.observed_at),
                    "supplier_sku": r.supplier_sku,
                    "buyer_sku": r.buyer_sku or "",
                    "gtin": r.gtin or "",
                    "product_name": r.product_name or "",
                    "supplier_name": r.supplier_name or "",
                    "pack_quantity": r.pack_quantity,
                    "base_uom": r.base_uom,
                    "applied_tier_min_qty": r.applied_tier_min_qty,
                    "tax_basis": r.tax_basis,
                    "currency": r.currency,
                    "observed_price": r.observed_price,
                    "normalized_unit_price": r.normalized_unit_price,
                    "delta_abs": r.delta_abs,
                    "delta_pct": r.delta_pct,
                    "raw_price_text": r.raw_price_text or "",
                    "evidence_snippet": r.evidence_snippet or "",
                }
                for r in obs_tuples
            ]
            return HISTORY_COLUMNS, hist_rows

    @staticmethod
    def _write_csv_atomic(
        tmp_path: Path,
        final_path: Path,
        columns: list[tuple[str, str]],
        rows: list[dict[str, object]],
    ) -> None:
        try:
            with tmp_path.open("w", encoding="utf-8-sig", newline="") as fh:
                writer = csv.writer(fh, quoting=csv.QUOTE_MINIMAL)
                writer.writerow([col_name for col_name, _ in columns])
                for row in rows:
                    out_row: list[str] = []
                    for col_name, col_kind in columns:
                        raw = row.get(col_name)
                        if col_kind == "decimal":
                            out_row.append(_fmt_dec(raw if isinstance(raw, Decimal) else None, scale=6))
                        elif col_kind == "decimal_4":
                            out_row.append(_fmt_dec(raw if isinstance(raw, Decimal) else None, scale=4))
                        elif col_kind == "int":
                            out_row.append("" if raw is None else str(raw))
                        else:
                            out_row.append(sanitize_spreadsheet_text(None if raw is None else str(raw)))
                    writer.writerow(out_row)
            os.replace(tmp_path, final_path)
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

    @staticmethod
    def _write_xlsx_atomic(
        tmp_path: Path,
        final_path: Path,
        sheet_title: str,
        columns: list[tuple[str, str]],
        rows: list[dict[str, object]],
    ) -> None:
        try:
            wb = openpyxl.Workbook(write_only=True)
            ws = wb.create_sheet(title=sheet_title)
            ws.freeze_panes = "A2"

            header_font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
            header_fill = PatternFill(fill_type="solid", start_color="1E293B", end_color="1E293B")
            body_font = Font(name="Arial", size=10, color="0F172A")
            mono_font = Font(name="Consolas", size=10, color="0F172A")
            header_align = Alignment(horizontal="left", vertical="center")
            right_align = Alignment(horizontal="right")

            col_widths: list[int] = [len(col_name) + 3 for col_name, _ in columns]
            for sample_row in rows[:200]:
                for idx_c, (col_name, col_kind) in enumerate(columns):
                    if col_kind in ("text", "safe_text"):
                        v = sample_row.get(col_name)
                        if v:
                            cap = 38 if col_kind == "text" else 44
                            col_widths[idx_c] = max(col_widths[idx_c], min(cap, len(str(v)) + 2))

            for col_idx, width in enumerate(col_widths, start=1):
                ws.column_dimensions[get_column_letter(col_idx)].width = max(12, width)

            header_cells: list[WriteOnlyCell] = []
            for col_name, _ in columns:
                hc = WriteOnlyCell(ws, value=col_name)
                hc.font = header_font
                hc.fill = header_fill
                hc.alignment = header_align
                header_cells.append(hc)
            ws.append(header_cells)

            style_rows = len(rows) <= 1200
            for row in rows:
                out_cells: list[WriteOnlyCell | None] = []
                for col_name, col_kind in columns:
                    raw = row.get(col_name)
                    if col_kind in ("text", "safe_text"):
                        text_val = sanitize_spreadsheet_text("" if raw is None else str(raw))
                        c = WriteOnlyCell(ws, value=text_val)
                        c.data_type = "s"
                        c.number_format = "@"
                        if style_rows:
                            c.font = mono_font if col_kind == "text" else body_font
                        out_cells.append(c)
                    elif col_kind in ("decimal", "decimal_4"):
                        if isinstance(raw, Decimal):
                            c = WriteOnlyCell(ws, value=raw)
                            c.number_format = "0.0000" if col_kind == "decimal_4" else "#,##0.0000"
                            if style_rows:
                                c.font = body_font
                                c.alignment = right_align
                            out_cells.append(c)
                        else:
                            out_cells.append(None)
                    elif col_kind == "int":
                        if isinstance(raw, int):
                            c = WriteOnlyCell(ws, value=int(raw))
                            c.number_format = "0"
                            out_cells.append(c)
                        else:
                            out_cells.append(None)
                ws.append(out_cells)

            # Add Export Notes & Compliance Legend sheet
            notes_ws = wb.create_sheet(title="Export Metadata")
            notes_ws.column_dimensions["A"].width = 32
            notes_ws.column_dimensions["B"].width = 96
            notes_rows = [
                ("Field", "Detail"),
                ("Application", "PriceWatch B2B Supplier Price Monitoring"),
                ("Sheet", sheet_title),
                ("Exported Rows", str(len(rows))),
                ("SKU / GTIN Cell Type", "Explicit Text (@) — preserves leading zeros such as 00048210"),
                ("Missing Price Representation", "Blank/Empty cell (never coerced to 0.00)"),
                ("Zero Price Representation", "Numeric 0.0000 only when verified free/sample offer exists"),
                ("Currency Handling", "Stored in explicit ISO-4217 currency column without symbol concatenation"),
                (
                    "CSV vs XLSX Leading-Zero Note",
                    "Opening CSV directly in Excel triggers automatic numeric type inference that strips leading zeros; "
                    "use this native .xlsx export or Excel Power Query Text Import for leading-zero SKUs.",
                ),
            ]
            bold_key_font = Font(name="Arial", size=10, bold=True)
            for r_i, (k, v) in enumerate(notes_rows, start=1):
                c1 = WriteOnlyCell(notes_ws, value=k)
                c2 = WriteOnlyCell(notes_ws, value=v)
                c1.font = header_font if r_i == 1 else bold_key_font
                c2.font = header_font if r_i == 1 else body_font
                if r_i == 1:
                    c1.fill = header_fill
                    c2.fill = header_fill
                notes_ws.append([c1, c2])

            wb.save(tmp_path)
            os.replace(tmp_path, final_path)
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
