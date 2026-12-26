from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload

from app.models.models import (
    Invoice,
    InvoiceItem,
    InvoiceItemSnapshot,
    InvoiceSnapshot,
    Item,
)
from app.routers.invoices.schemas import InvoiceDetailResponse
from app.services.database import SessionDep


async def handle_get_invoice_detail(
    session: SessionDep, id: int, item_query: str | None = None
) -> InvoiceDetailResponse:
    stmt = (
        select(Invoice)
        .where(Invoice.id == id)
        .options(
            selectinload(Invoice.invoice_items).options(
                selectinload(InvoiceItem.discounts),
                selectinload(InvoiceItem.item),
            ),
            selectinload(Invoice.invoice_snapshots).options(
                selectinload(InvoiceSnapshot.invoice_item_snapshots).options(
                    selectinload(InvoiceItemSnapshot.discount_snapshots),
                    selectinload(InvoiceItemSnapshot.item),
                )
            ),
            selectinload(Invoice.customer),
        )
    )

    if item_query:
        stmt = stmt.where(
            Invoice.invoice_items.any(
                InvoiceItem.item.has(
                    or_(
                        Item.id.contains(item_query, autoescape=True),
                        Item.name.contains(item_query, autoescape=True),
                    )
                )
            )
        )

    result = await session.execute(stmt)
    invoice = result.scalar_one_or_none()
    return InvoiceDetailResponse.model_validate({"invoice": invoice})
