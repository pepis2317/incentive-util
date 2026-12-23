from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.models.models import InvoiceItems, Invoices, Stock
from app.routers.invoices.schemas import CreateOrEditInvoiceResponse
from app.services.cache_service import increment_async
from app.services.database import SessionDep
from app.services.update_invoice_snapshot import handle_update_invoice_snapshot


async def get_invoice_item(session: SessionDep, id: int):
    invoice_item = await session.get(
        InvoiceItems,
        id,
        options=[
            selectinload(InvoiceItems.invoice).selectinload(Invoices.invoice_items)
        ],
    )

    if invoice_item is None:
        raise HTTPException(status_code=404, detail=f"Unable to find invoice item {id}")
    return invoice_item


async def handle_delete_invoice_item(
    session: SessionDep, id: int
) -> CreateOrEditInvoiceResponse:
    invoice_item = await get_invoice_item(session, id)

    invoice_type = invoice_item.invoice.type

    stock_result = await session.execute(
        select(Stock).where(Stock.item_id == invoice_item.item_id).with_for_update()
    )
    stock = stock_result.scalar_one()

    if invoice_type == "sell_in":
        if stock.quantity - invoice_item.quantity < 0:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot delete {invoice_item.item_id}: items from this invoice were already sold",
            )
        stock.quantity -= invoice_item.quantity
    else:
        stock.quantity += invoice_item.quantity

    await handle_update_invoice_snapshot(session, invoice_item.invoice)
    invoice_item.invoice.updated_at = func.now()
    await session.delete(invoice_item)
    await session.commit()

    _ = await increment_async("invoices:version")
    _ = await increment_async("stock:version")
    return CreateOrEditInvoiceResponse.model_validate(
        {"success": f"transaction record {invoice_item.id} has been deleted"}
    )
