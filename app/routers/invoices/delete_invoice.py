from fastapi import HTTPException
from sqlalchemy.orm import selectinload
from sqlalchemy.sql import select

from app.models.models import Invoices, Stock
from app.routers.invoices.schemas import CreateOrEditInvoiceResponse
from app.services.cache_service import increment_async
from app.services.database import SessionDep


async def handle_delete_invoice(
    session: SessionDep, id: int
) -> CreateOrEditInvoiceResponse:
    invoice = await session.get(
        Invoices, id, options=[selectinload(Invoices.invoice_items)]
    )

    if invoice is None:
        raise HTTPException(status_code=404, detail=f"Unable to find invoice {id}")

    invoice_type = invoice.type
    if invoice_type not in ("sell_in", "sell_out"):
        raise HTTPException(
            status_code=400, detail=f"Unknown invoice type {invoice_type}"
        )

    qty_by_item: dict[str, int] = {}
    for invoice_item in invoice.invoice_items:
        qty_by_item[invoice_item.item_id] = (
            qty_by_item.get(invoice_item.item_id, 0) + invoice_item.quantity
        )

    stock_rows_result = await session.execute(
        select(Stock)
        .where(Stock.item_id.in_(qty_by_item.keys()))
        .order_by(Stock.item_id)
        .with_for_update()
    )
    stock_rows = stock_rows_result.scalars().all()
    stock_dict = {r.item_id: r for r in stock_rows}

    for item_id, qty in qty_by_item.items():
        stock = stock_dict.get(item_id)
        if stock is None:
            raise HTTPException(
                status_code=400, detail=f"No inventory record for item {item_id}"
            )
        if invoice_type == "sell_in":
            if stock.quantity - qty < 0:
                raise HTTPException(
                    status_code=400,
                    detail=f"Cannot delete invoice {invoice.invoice_code}: item {item_id} has already been sold",
                )
            stock.quantity -= qty
        else:
            stock.quantity += qty

    await session.delete(invoice)
    await session.commit()

    _ = await increment_async("invoices:version")
    _ = await increment_async("stock:version")
    return CreateOrEditInvoiceResponse.model_validate(
        {"success": f"invoice {id} has been deleted"}
    )
