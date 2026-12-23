from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import joinedload, selectinload
from sqlalchemy.sql import func, insert

from app.models.models import Discounts, InvoiceItems, Invoices, Items, Stock
from app.routers.invoices.schemas import (
    CreateOrEditInvoiceResponse,
    DiscountEditRow,
    InvoiceItemEditRow,
)
from app.services.cache_service import increment_async
from app.services.database import SessionDep
from app.services.update_invoice_snapshot import handle_update_invoice_snapshot


async def get_invoice_item(session: SessionDep, id: int):
    invoice_item = await session.get(
        InvoiceItems,
        id,
        options=[
            joinedload(InvoiceItems.invoice)
            .selectinload(Invoices.invoice_items)
            .selectinload(InvoiceItems.discounts),
            joinedload(InvoiceItems.discounts),
        ],
    )
    if invoice_item is None:
        raise HTTPException(status_code=404, detail=f"Unable to find record {id}")
    return invoice_item


async def check_item_exists(session: SessionDep, item_id: str):
    item_exists_result = await session.execute(select(Items).where(Items.id == item_id))
    item_exists = item_exists_result.scalar_one_or_none()

    if item_exists == None:
        raise HTTPException(
            status_code=400,
            detail=f"Item {item_id} does not exist",
        )


def check_missing_discounts(
    discounts: list[Discounts],
    discounts_to_delete: list[int],
    discounts_to_edit: list[DiscountEditRow],
):
    existing_ids = {d.id for d in discounts}
    missing = (
        set(discounts_to_delete) | {r.discount_id for r in discounts_to_edit}
    ) - existing_ids
    if missing:
        raise HTTPException(
            status_code=404,
            detail=f"discounts {sorted(missing)} not found on this record",
        )


def check_overlapping_discounts(
    discounts_to_delete: list[int], discounts_to_edit: list[DiscountEditRow]
):
    overlap = set(discounts_to_delete) & {r.discount_id for r in discounts_to_edit}
    if overlap:
        raise HTTPException(
            status_code=400,
            detail=f"discounts {sorted(overlap)} are both deleted and edited",
        )


def calculate_undiscounted_total(invoice_items: list[InvoiceItems]):
    total = 0
    for item in invoice_items:
        total += item.price_snapshot * item.quantity
    return total


def apply_discount(invoice_item: InvoiceItems):
    discounts = invoice_item.discounts
    discounted_price = invoice_item.price_snapshot
    for discount in discounts:
        if discount.type == "percentage":
            discounted_price -= discounted_price * (discount.value / 100)
        elif discount.type == "flat":
            discounted_price -= discount.value
    return discounted_price


def calculate_discounted_total(invoice_items: list[InvoiceItems]):
    total = Decimal(0)
    for item in invoice_items:
        discounted_price = apply_discount(item)
        total += discounted_price * item.quantity
    return total


def check_duplicate_items(invoice_items: list[InvoiceItems], item_id: str):
    invoice_item_ids = {invoice_item.item_id for invoice_item in invoice_items}
    if item_id in invoice_item_ids:
        raise HTTPException(
            status_code=400,
            detail=f"Invoice already has item {item_id}",
        )


async def handle_edit_invoice_item(session: SessionDep, body: InvoiceItemEditRow):
    invoice_item = await get_invoice_item(session, body.invoice_item_id)
    await check_item_exists(session, body.item_id)
    other_invoice_items = [
        item
        for item in invoice_item.invoice.invoice_items
        if item.id != body.invoice_item_id
    ]
    check_duplicate_items(other_invoice_items, body.item_id)

    check_missing_discounts(
        invoice_item.discounts, body.discounts_to_delete, body.discounts
    )
    check_overlapping_discounts(body.discounts_to_delete, body.discounts)

    invoice_type = invoice_item.invoice.type
    if invoice_type not in ("sell_in", "sell_out"):
        raise HTTPException(
            status_code=400, detail=f"Unknown invoice type {invoice_type}"
        )

    previous_item_id = invoice_item.item_id
    new_item_id = body.item_id

    stock_rows_result = await session.execute(
        select(Stock)
        .where(Stock.item_id.in_({previous_item_id, new_item_id}))
        .order_by(Stock.item_id)
        .with_for_update()
    )

    stock_rows = stock_rows_result.scalars().all()
    stock_dict = {s.item_id: s for s in stock_rows}
    previous_stock = stock_dict.get(previous_item_id)
    if previous_stock is None:
        raise HTTPException(
            status_code=400, detail=f"No inventory record for item {previous_item_id}"
        )

    new_stock = stock_dict.get(new_item_id)

    if invoice_type == "sell_in":
        previous_stock.quantity -= invoice_item.quantity

        if new_stock is None:
            new_stock = Stock(item_id=new_item_id, quantity=0)
            session.add(new_stock)

        new_stock.quantity += body.quantity

        if previous_stock.quantity < 0:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot reduce item {previous_item_id}: units from this invoice were already sold",
            )
    else:
        previous_stock.quantity += invoice_item.quantity

        if new_stock is None:
            raise HTTPException(
                status_code=400, detail=f"No inventory record for item {new_item_id}"
            )

        if new_stock.quantity < body.quantity:
            raise HTTPException(
                status_code=400, detail=f"Insufficient stock for item {new_item_id}"
            )

        new_stock.quantity -= body.quantity

    await handle_update_invoice_snapshot(session, invoice_item.invoice)

    invoice_item.quantity = body.quantity
    invoice_item.item_id = new_item_id
    invoice_item.price_snapshot = body.price_snapshot
    invoice_item.invoice.updated_at = func.now()
    discounts_by_id = {d.id: d for d in invoice_item.discounts}
    ids_to_delete = set(body.discounts_to_delete)
    _ = await session.execute(
        delete(Discounts)
        .where(Discounts.id.in_(ids_to_delete))
        .where(Discounts.invoice_item_id == invoice_item.id)
    )

    await session.flush()

    for row in body.discounts:
        discount = discounts_by_id[row.discount_id]
        discount.type = row.discount_type
        discount.value = row.discount_value
        discount.updated_at = func.now()

    remaining = sorted(
        (d for d in discounts_by_id.values() if d.id not in ids_to_delete),
        key=lambda d: d.step,
    )
    for new_step, discount in enumerate(remaining, start=1):
        discount.step = new_step

    latest_step_result = await session.execute(
        select(func.coalesce(func.max(Discounts.step), 0)).where(
            Discounts.invoice_item_id == body.invoice_item_id
        )
    )
    latest_step = latest_step_result.scalar_one()

    discounts_to_insert = [
        {
            "invoice_item_id": body.invoice_item_id,
            "step": latest_step + step,
            "value": discount.discount_value,
            "type": discount.discount_type,
        }
        for step, discount in enumerate(body.discounts_to_add, start=1)
    ]

    if discounts_to_insert:
        _ = await session.execute(insert(Discounts).values(discounts_to_insert))

    await session.flush()
    await session.refresh(invoice_item, ["discounts"])

    invoice_item.invoice.discounted_total = calculate_discounted_total(
        invoice_item.invoice.invoice_items
    )
    await session.commit()

    _ = await increment_async("invoices:version")
    _ = await increment_async("stock:version")
    return CreateOrEditInvoiceResponse.model_validate(
        {"success": f"transaction record {body.invoice_item_id} has been updated"}
    )
