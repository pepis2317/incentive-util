from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated

from fastapi import Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from app.models.models import Customers, InvoiceItems, Invoices
from app.routers.invoices.schemas import InvoiceListResponse
from app.services.cache_keys import list_unpaid_invoices_key
from app.services.cache_service import get_async, set_async
from app.services.database import SessionDep
from app.services.round_policy import round_nearest_int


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


def determine_status(paid: Decimal, invoice_items: list[InvoiceItems]):
    total = calculate_discounted_total(invoice_items)
    if round_nearest_int(paid) >= round_nearest_int(total):
        return "Paid"
    return "Unpaid"


async def handle_list_unpaid_invoices(
    session: SessionDep,
    type: str,
    query: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 10,
) -> InvoiceListResponse:
    version = await get_async("invoices:version", type_=int) or 0
    key = f"v{version}:" + list_unpaid_invoices_key(
        type, query, from_date, to_date, page, page_size
    )
    cached = await get_async(key, type_=InvoiceListResponse)

    if cached:
        return cached

    stmt = (
        select(Invoices)
        .options(
            selectinload(Invoices.invoice_items).options(
                selectinload(InvoiceItems.item),
                selectinload(InvoiceItems.discounts),
            ),
            selectinload(Invoices.customer),
        )
        .where(
            Invoices.type == type,
            func.round(Invoices.paid) < func.round(Invoices.discounted_total),
        )
    )
    if query:
        stmt = stmt.join(Invoices.customer).where(
            or_(
                Invoices.invoice_code.icontains(query, autoescape=True),
                Customers.name.icontains(query, autoescape=True),
            )
        )

    if from_date:
        stmt = stmt.where(Invoices.created_at >= from_date)

    if to_date:
        stmt = stmt.where(Invoices.created_at < to_date + timedelta(days=1))

    total = await session.scalar(select(func.count()).select_from(stmt.subquery()))

    result = await session.scalars(
        stmt.order_by(Invoices.created_at.desc(), Invoices.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = result.all()

    invoices = [
        {
            "id": row.id,
            "invoice_code": row.invoice_code,
            "type": row.type,
            "customer_name": row.customer.name,
            "status": determine_status(row.paid, row.invoice_items),
            "paid": row.paid,
            "undiscounted_total": calculate_undiscounted_total(row.invoice_items),
            "discounted_total": calculate_discounted_total(row.invoice_items),
            "created_at": row.created_at,
            "updated_at": row.updated_at,
        }
        for row in rows
    ]
    response = InvoiceListResponse.model_validate(
        {"invoices": invoices, "total": total, "page": page}
    )
    await set_async(key, response, timedelta(minutes=5))
    return response
