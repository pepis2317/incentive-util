from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.models.models import Invoice, InvoiceItem
from app.routers.reports.schemas import SummaryReportResponse
from app.services.database import SessionDep


def apply_discount(item: InvoiceItem):
    discounts = item.discounts
    discounted_price = item.price_snapshot
    for discount in discounts:
        if discount.type == "percentage":
            discounted_price -= discounted_price * (discount.value / 100)
        elif discount.type == "flat":
            discounted_price -= discount.value
    return discounted_price


def calculate_discounted_total(invoice_items: list[InvoiceItem]):
    total = 0
    for item in invoice_items:
        discounted_price = apply_discount(item)
        total += discounted_price * item.quantity
    return total


async def handle_get_summary(
    session: SessionDep, period: date | None = None
) -> SummaryReportResponse:
    ref = period or date.today()
    start = datetime(ref.year, ref.month, 1, tzinfo=timezone.utc)
    end = (start + timedelta(days=32)).replace(day=1)

    invoices_stmt = (
        select(Invoice)
        .options(
            selectinload(Invoice.invoice_items).options(
                selectinload(InvoiceItem.discounts)
            ),
            selectinload(Invoice.customer),
        )
        .where(Invoice.created_at >= start, Invoice.created_at < end)
    )
    rows_result = await session.scalars(
        invoices_stmt.order_by(Invoice.created_at.desc(), Invoice.id)
    )
    rows = rows_result.all()

    sell_out_rows: list[Invoice] = []
    sell_in_rows: list[Invoice] = []
    for r in rows:
        if r.type == "sell_out":
            sell_out_rows.append(r)
        else:
            sell_in_rows.append(r)

    total_sell_out_amount = 0
    total_sell_out_paid = 0

    for row in sell_out_rows:
        total_sell_out_amount += calculate_discounted_total(row.invoice_items)
        total_sell_out_paid += row.paid

    total_sell_in_amount = 0
    total_sell_in_paid = 0

    for row in sell_in_rows:
        total_sell_in_amount += calculate_discounted_total(row.invoice_items)
        total_sell_in_paid += row.paid

    return SummaryReportResponse.model_validate(
        {
            "total_sell_out_amount": total_sell_out_amount,
            "total_sell_out_paid": total_sell_out_paid,
            "total_sell_in_amount": total_sell_in_amount,
            "total_sell_in_paid": total_sell_in_paid,
        }
    )
