from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload

from app.models.models import (
    InvoiceItems,
    InvoiceItemSnapshots,
    Invoices,
    InvoiceSnapshots,
    Items,
)
from app.routers.invoices.schemas import InvoiceDetailResponse
from app.services.database import SessionDep


async def handle_get_invoice_detail(
    session: SessionDep, id: int, item_query: str | None = None
) -> InvoiceDetailResponse:
    stmt = (
        select(Invoices)
        .where(Invoices.id == id)
        .options(
            selectinload(Invoices.invoice_items).options(
                selectinload(InvoiceItems.discounts),
                selectinload(InvoiceItems.item),
            ),
            selectinload(Invoices.invoice_snapshots).options(
                selectinload(InvoiceSnapshots.invoice_item_snapshots).options(
                    selectinload(InvoiceItemSnapshots.discount_snapshots),
                    selectinload(InvoiceItemSnapshots.item),
                )
            ),
            selectinload(Invoices.customer),
        )
    )

    if item_query:
        stmt = stmt.where(
            Invoices.invoice_items.any(
                InvoiceItems.item.has(
                    or_(
                        Items.id.contains(item_query, autoescape=True),
                        Items.name.contains(item_query, autoescape=True),
                    )
                )
            )
        )

    result = await session.execute(stmt)
    invoice = result.scalar_one_or_none()
    return InvoiceDetailResponse.model_validate({"invoice": invoice})
