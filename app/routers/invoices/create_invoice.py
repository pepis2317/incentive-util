import secrets
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import insert, select

from app.models.models import Customers, Discounts, InvoiceItems, Invoices, Items, Stock
from app.routers.invoices.schemas import (
    CreateOrEditInvoiceResponse,
    InvoiceAdd,
    InvoiceAddItem,
    StockRow,
)
from app.services.cache_service import increment_async
from app.services.database import SessionDep


async def check_existing_invoice_code(session: SessionDep, invoice_code: str | None):
    existing_result = await session.execute(
        select(Invoices).where(Invoices.invoice_code == invoice_code)
    )
    existing = existing_result.scalar_one_or_none()
    if existing:
        raise HTTPException(
            status_code=400, detail=f"invoice with code {invoice_code} exists"
        )


def check_duplicate_item_id(items: list[InvoiceAddItem]):
    seen_item_ids: set[str] = set()
    for item in items:
        if item.item_id in seen_item_ids:
            raise HTTPException(
                status_code=400, detail=f"duplicate item id {item.item_id}"
            )
        seen_item_ids.add(item.item_id)


async def check_customer_exists(session: SessionDep, customer_id: str):
    customer_exists_result = await session.execute(
        select(Customers).where(Customers.id == customer_id)
    )
    customer_exists = customer_exists_result.scalar_one_or_none()

    if customer_exists is None:
        raise HTTPException(
            status_code=400,
            detail=f"customer {customer_id} does not exist",
        )


async def check_missing_items(session: SessionDep, items: list[InvoiceAddItem]):
    item_ids = {entry.item_id for entry in items}
    item_ids_result = await session.execute(
        select(Items.id).where(Items.id.in_(item_ids))
    )
    found_ids = set(item_ids_result.scalars().all())
    missing = item_ids - found_ids
    if missing:
        raise HTTPException(
            status_code=404,
            detail=f"items not found: {sorted(missing)}",
        )


def validate_discounts(items: list[InvoiceAddItem]):
    seen: set[tuple[str, int]] = set()
    for item in items:
        for discount in item.discounts:
            key = (item.item_id, discount.discount_step)

            if key in seen:
                raise HTTPException(
                    status_code=404,
                    detail=f"found duplicate discount step: {key}",
                )

            if discount.discount_step > 1:
                prev_key = (item.item_id, discount.discount_step - 1)
                if prev_key not in seen:
                    raise HTTPException(
                        status_code=404,
                        detail=f"discount steps must be sequential: {key}",
                    )

            elif discount.discount_step < 1:
                raise HTTPException(
                    status_code=404,
                    detail=f"discount steps must start from 1: {key}",
                )

            seen.add(key)


def apply_discount(item: InvoiceAddItem):
    discounts = item.discounts
    discounted_price = item.price_snapshot
    for discount in discounts:
        if discount.discount_type == "percentage":
            discounted_price -= discounted_price * (discount.discount_value / 100)
        elif discount.discount_type == "flat":
            discounted_price -= discount.discount_value
    return discounted_price


def calculate_discounted_total(items: list[InvoiceAddItem]):
    total = Decimal(0)
    for item in items:
        discounted_price = apply_discount(item)
        total += discounted_price * item.item_quantity
    return total


def make_invoice_code() -> str:
    date = datetime.now(UTC).strftime("%Y%m%d")
    suffix = secrets.token_hex(3).upper()
    return f"INV-{date}-{suffix}"


async def handle_create_invoice(
    session: SessionDep, body: InvoiceAdd
) -> CreateOrEditInvoiceResponse:
    await check_existing_invoice_code(session, body.invoice_code)

    check_duplicate_item_id(body.items)

    await check_customer_exists(session, body.customer_id)

    await check_missing_items(session, body.items)

    validate_discounts(body.items)

    if body.type != "sell_in" and body.type != "sell_out":
        raise HTTPException(
            status_code=400,
            detail=f"invalid invoice type f{body.type}",
        )

    invoice_id_result = await session.execute(
        insert(Invoices)
        .values(
            invoice_code=body.invoice_code or make_invoice_code(),
            customer_id=body.customer_id,
            type=body.type,
            discounted_total=calculate_discounted_total(body.items),
            paid=0,
        )
        .returning(Invoices.id)
    )

    invoice_id = invoice_id_result.scalar_one()

    invoice_items_to_insert = [
        {
            "invoice_id": invoice_id,
            "item_id": item.item_id,
            "quantity": item.item_quantity,
            "price_snapshot": item.price_snapshot,
        }
        for item in body.items
    ]

    invoice_item_ids_result = await session.execute(
        insert(InvoiceItems)
        .values(invoice_items_to_insert)
        .returning(InvoiceItems.id, InvoiceItems.item_id)
    )

    item_to_invoice_item_id: dict[str, int] = {
        item_id: invoice_item_id
        for invoice_item_id, item_id in invoice_item_ids_result.tuples()
    }

    discounts_to_insert = [
        {
            "invoice_item_id": item_to_invoice_item_id[item.item_id],
            "step": discount.discount_step,
            "value": discount.discount_value,
            "type": discount.discount_type,
        }
        for item in body.items
        for discount in item.discounts
    ]

    if discounts_to_insert:
        _ = await session.execute(insert(Discounts), discounts_to_insert)

    item_ids = {i.item_id for i in body.items}
    stock_result = await session.execute(
        select(Stock).where(Stock.item_id.in_(item_ids))
    )
    stock = stock_result.scalars()

    stock_dict = {record.item_id: record for record in stock}

    if body.type == "sell_in":
        stock_to_insert: list[StockRow] = []
        for item in body.items:
            stock_record = stock_dict.get(item.item_id)
            if stock_record is not None:
                stock_record.quantity += item.item_quantity
            else:
                stock_to_insert.append(
                    {"item_id": item.item_id, "quantity": item.item_quantity}
                )
        if stock_to_insert:
            _ = await session.execute(insert(Stock), stock_to_insert)

    else:
        for item in body.items:
            stock_record = stock_dict.get(item.item_id)
            if stock_record is None or stock_record.quantity < item.item_quantity:
                raise HTTPException(
                    status_code=400,
                    detail=f"Not enough inventory for item {item.item_id}",
                )
            stock_record.quantity -= item.item_quantity

    await session.commit()
    _ = await increment_async("invoices:version")
    _ = await increment_async("stock:version")
    return CreateOrEditInvoiceResponse.model_validate({"success": "invoice created"})
