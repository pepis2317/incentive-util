from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload
from sqlalchemy.sql import insert

from app.models.models import (
    Discounts,
    InvoiceItems,
    Invoices,
    Items,
    Stock,
)
from app.routers.invoices.schemas import (
    CreateOrEditInvoiceResponse,
    EditInvoiceAddItem,
    ItemDiscount,
)
from app.services.cache_service import increment_async
from app.services.database import SessionDep
from app.services.update_invoice_snapshot import handle_update_invoice_snapshot


async def get_invoice(session: SessionDep, id: int):
    invoice = await session.get(
        Invoices,
        id,
        options=[
            selectinload(Invoices.invoice_items).selectinload(InvoiceItems.discounts)
        ],
    )

    if invoice is None:
        raise HTTPException(status_code=404, detail=f"Unable to find invoice {id}")
    return invoice


def check_duplicate_items(invoice_items: list[InvoiceItems], item_id: str):
    invoice_item_ids = {invoice_item.item_id for invoice_item in invoice_items}
    if item_id in invoice_item_ids:
        raise HTTPException(
            status_code=400,
            detail=f"Invoice already has item {item_id}",
        )


async def check_item_exists(session: SessionDep, item_id: str):
    item_exists_result = await session.execute(select(Items).where(Items.id == item_id))
    item_exists = item_exists_result.scalar_one_or_none()

    if item_exists == None:
        raise HTTPException(
            status_code=400,
            detail=f"Item {item_id} does not exist",
        )


def check_invalid_discounts(discounts: list[ItemDiscount]):
    seen: set[int] = set()
    for discount in discounts:
        key = discount.discount_step

        if key in seen:
            raise HTTPException(
                status_code=404,
                detail=f"found duplicate discount step: {key}",
            )

        if discount.discount_step > 1:
            prev_key = discount.discount_step - 1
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


def update_stock_sell_in(
    session: SessionDep, item_id: str, quantity: int, stock: Stock | None
):
    if stock is None:
        session.add(Stock(item_id=item_id, quantity=quantity))
    else:
        stock.quantity += quantity


def update_stock_sell_out(item_id: str, quantity: int, stock: Stock | None):
    if stock is None:
        raise HTTPException(
            status_code=400, detail=f"No stock record for item {item_id}"
        )
    if stock.quantity - quantity < 0:
        raise HTTPException(
            status_code=400, detail=f"Insufficient stock for item {item_id}"
        )
    else:
        stock.quantity -= quantity


async def handle_add_invoice_item(
    session: SessionDep, body: EditInvoiceAddItem
) -> CreateOrEditInvoiceResponse:
    invoice = await get_invoice(session, body.invoice_id)

    if invoice.invoice_items:
        check_duplicate_items(invoice.invoice_items, body.item_id)

    await check_item_exists(session, body.item_id)

    check_invalid_discounts(body.discounts)

    invoice_type = invoice.type
    if invoice_type not in ("sell_in", "sell_out"):
        raise HTTPException(
            status_code=400, detail=f"Unknown invoice type {invoice_type}"
        )

    stock_result = await session.execute(
        select(Stock).where(Stock.item_id == body.item_id).with_for_update()
    )

    stock = stock_result.scalar_one_or_none()

    if invoice_type == "sell_in":
        update_stock_sell_in(session, body.item_id, body.quantity, stock)
    else:
        update_stock_sell_out(body.item_id, body.quantity, stock)

    await handle_update_invoice_snapshot(session, invoice)

    invoice_item_id_result = await session.execute(
        insert(InvoiceItems)
        .values(
            invoice_id=body.invoice_id,
            item_id=body.item_id,
            quantity=body.quantity,
            price_snapshot=body.price_snapshot,
        )
        .returning(InvoiceItems.id)
    )
    invoice_item_id = invoice_item_id_result.scalar_one()

    discounts_to_insert = [
        {
            "invoice_item_id": invoice_item_id,
            "step": discount.discount_step,
            "value": discount.discount_value,
            "type": discount.discount_type,
        }
        for discount in body.discounts
    ]

    if discounts_to_insert:
        _ = await session.execute(insert(Discounts).values(discounts_to_insert))
    invoice.updated_at = func.now()
    await session.commit()

    _ = await increment_async("invoices:version")
    _ = await increment_async("stock:version")
    return CreateOrEditInvoiceResponse.model_validate(
        {"success": f"added new record for invoice {body.invoice_id}"}
    )
