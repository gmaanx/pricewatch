"""CSV product import previewer and batch importer for procurement teams."""

import csv
from decimal import Decimal, InvalidOperation
import io
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.domain.statuses import PricingScope, TaxBasis
from backend.models import Product, Supplier

HEADER_ALIASES: dict[str, str] = {
    "sku": "supplier_sku",
    "supplier_sku": "supplier_sku",
    "item_code": "supplier_sku",
    "buyer_sku": "buyer_sku",
    "internal_sku": "buyer_sku",
    "gtin": "gtin",
    "ean": "gtin",
    "mpn": "mpn",
    "name": "name",
    "product_name": "name",
    "description": "name",
    "supplier_key": "supplier_key",
    "supplier": "supplier_key",
    "category": "category",
    "pack_quantity": "pack_quantity",
    "pack_qty": "pack_quantity",
    "base_uom": "base_uom",
    "uom": "base_uom",
    "unit": "base_uom",
    "reference_quantity": "reference_quantity",
    "ref_qty": "reference_quantity",
    "order_qty": "reference_quantity",
    "currency": "expected_currency",
    "expected_currency": "expected_currency",
    "tax_basis": "expected_tax_basis",
    "expected_tax_basis": "expected_tax_basis",
    "account_context": "account_context",
    "pricing_scope": "pricing_scope",
    "variants": "variants",
    "target_url": "target_url",
}


class CsvProductImporter:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def preview_csv(self, csv_text: str) -> dict[str, Any]:
        cleaned_text = csv_text.lstrip("\ufeff").strip()
        if not cleaned_text:
            return {"rows": [], "valid_count": 0, "error_count": 0, "columns_detected": []}

        reader = csv.DictReader(io.StringIO(cleaned_text))
        raw_headers = reader.fieldnames or []
        col_map = {h: HEADER_ALIASES.get(h.strip().lower(), h.strip().lower()) for h in raw_headers if h}

        async with self._session_factory() as session:
            suppliers = list((await session.scalars(select(Supplier))).all())
            sup_by_key = {s.key.lower(): s for s in suppliers}
            sup_by_name = {s.name.lower(): s for s in suppliers}
            default_sup = suppliers[0] if suppliers else None

            existing_products = list((await session.scalars(select(Product))).all())
            existing_map = {
                (p.supplier_id, p.supplier_sku, p.account_context): p.id for p in existing_products
            }

        preview_rows: list[dict[str, Any]] = []
        valid_count = 0
        error_count = 0

        for line_idx, raw_row in enumerate(reader, start=2):
            norm: dict[str, str] = {}
            for orig_k, val in raw_row.items():
                if orig_k is None:
                    continue
                canonical_k = col_map.get(orig_k, orig_k)
                norm[canonical_k] = (val or "").strip()

            errors: list[str] = []
            sku = norm.get("supplier_sku", "")
            name = norm.get("name", "")
            if not sku:
                errors.append("Missing supplier_sku.")
            if not name:
                errors.append("Missing product name.")

            sup_token = norm.get("supplier_key", "").lower()
            matched_sup = (
                sup_by_key.get(sup_token)
                or sup_by_name.get(sup_token)
                or (default_sup if not sup_token else None)
            )
            if matched_sup is None:
                errors.append(f"Unknown supplier '{norm.get('supplier_key', '')}'.")

            pack_qty = self._parse_positive_decimal(norm.get("pack_quantity") or "1", "pack_quantity", errors)
            ref_qty = self._parse_positive_decimal(norm.get("reference_quantity") or "1", "reference_quantity", errors)
            uom = (norm.get("base_uom") or "EA").upper()
            currency = (norm.get("expected_currency") or "EUR").upper()
            if len(currency) != 3 or not currency.isalpha():
                errors.append(f"Invalid ISO-4217 currency '{currency}'.")

            tax_str = (norm.get("expected_tax_basis") or "EX_TAX").upper()
            if tax_str not in {t.value for t in TaxBasis}:
                errors.append(f"Invalid tax_basis '{tax_str}' (use EX_TAX or INC_TAX).")

            scope_str = (norm.get("pricing_scope") or "PUBLIC_LIST").upper()
            if scope_str not in {s.value for s in PricingScope}:
                errors.append(f"Invalid pricing_scope '{scope_str}'.")

            acct = norm.get("account_context") or "PUBLIC"
            variants_dict = self._parse_variants(norm.get("variants") or "", errors)

            action = "INVALID"
            if not errors and matched_sup is not None:
                key_tuple = (matched_sup.id, sku, acct)
                action = "UPDATE" if key_tuple in existing_map else "CREATE"
                valid_count += 1
            else:
                error_count += 1

            preview_rows.append(
                {
                    "row_number": line_idx,
                    "action": action,
                    "is_valid": len(errors) == 0,
                    "errors": errors,
                    "supplier_id": matched_sup.id if matched_sup else None,
                    "supplier_key": matched_sup.key if matched_sup else norm.get("supplier_key", ""),
                    "supplier_name": matched_sup.name if matched_sup else norm.get("supplier_key", ""),
                    "supplier_sku": sku,
                    "buyer_sku": norm.get("buyer_sku") or None,
                    "gtin": norm.get("gtin") or None,
                    "mpn": norm.get("mpn") or None,
                    "name": name,
                    "category": norm.get("category") or None,
                    "pack_quantity": str(pack_qty) if pack_qty is not None else "1",
                    "base_uom": uom,
                    "reference_quantity": str(ref_qty) if ref_qty is not None else "1",
                    "expected_currency": currency,
                    "expected_tax_basis": tax_str,
                    "account_context": acct,
                    "pricing_scope": scope_str,
                    "variants": variants_dict,
                    "target_url": norm.get("target_url") or None,
                }
            )

        return {
            "columns_detected": sorted(set(col_map.values())),
            "total_rows": len(preview_rows),
            "valid_count": valid_count,
            "error_count": error_count,
            "rows": preview_rows,
        }

    async def commit_csv(self, csv_text: str) -> dict[str, Any]:
        preview = await self.preview_csv(csv_text)
        created = 0
        updated = 0

        async with self._session_factory() as session:
            for row in preview["rows"]:
                if not row["is_valid"] or row["supplier_id"] is None:
                    continue

                existing = await session.scalar(
                    select(Product).where(
                        Product.supplier_id == row["supplier_id"],
                        Product.supplier_sku == row["supplier_sku"],
                        Product.account_context == row["account_context"],
                    )
                )
                v_json = json.dumps(row["variants"], sort_keys=True)
                if existing is not None:
                    existing.name = row["name"]
                    existing.buyer_sku = row["buyer_sku"]
                    existing.gtin = row["gtin"]
                    existing.mpn = row["mpn"]
                    existing.category = row["category"]
                    existing.pack_quantity = Decimal(row["pack_quantity"])
                    existing.base_uom = row["base_uom"]
                    existing.reference_quantity = Decimal(row["reference_quantity"])
                    existing.expected_currency = row["expected_currency"]
                    existing.expected_tax_basis = row["expected_tax_basis"]
                    existing.pricing_scope = row["pricing_scope"]
                    existing.variants_json = v_json
                    existing.target_url = row["target_url"]
                    existing.is_archived = False
                    updated += 1
                else:
                    session.add(
                        Product(
                            supplier_id=row["supplier_id"],
                            supplier_sku=row["supplier_sku"],
                            buyer_sku=row["buyer_sku"],
                            gtin=row["gtin"],
                            mpn=row["mpn"],
                            name=row["name"],
                            category=row["category"],
                            pack_quantity=Decimal(row["pack_quantity"]),
                            base_uom=row["base_uom"],
                            reference_quantity=Decimal(row["reference_quantity"]),
                            expected_currency=row["expected_currency"],
                            expected_tax_basis=row["expected_tax_basis"],
                            account_context=row["account_context"],
                            pricing_scope=row["pricing_scope"],
                            variants_json=v_json,
                            target_url=row["target_url"],
                        )
                    )
                    created += 1
            await session.commit()

        return {
            "imported_count": created + updated,
            "created_count": created,
            "updated_count": updated,
            "skipped_error_count": preview["error_count"],
        }

    @staticmethod
    def _parse_positive_decimal(raw: str, field_name: str, errors: list[str]) -> Decimal | None:
        try:
            d = Decimal(raw.strip())
            if d <= Decimal("0"):
                errors.append(f"{field_name} must be > 0.")
                return None
            return d
        except (InvalidOperation, ValueError):
            errors.append(f"Invalid numeric {field_name} '{raw}'.")
            return None

    @staticmethod
    def _parse_variants(raw: str, errors: list[str]) -> dict[str, str]:
        if not raw:
            return {}
        if raw.startswith("{"):
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    return {str(k): str(v) for k, v in parsed.items()}
            except json.JSONDecodeError:
                errors.append("Malformed JSON in variants column.")
                return {}
        # Also support simple key=value;key2=value2 shorthand for non-technical buyers!
        out: dict[str, str] = {}
        for pair in raw.split(";"):
            if not pair.strip():
                continue
            if "=" not in pair:
                errors.append(f"Variant token '{pair}' must use key=value format.")
                continue
            k, v = pair.split("=", 1)
            out[k.strip()] = v.strip()
        return out
