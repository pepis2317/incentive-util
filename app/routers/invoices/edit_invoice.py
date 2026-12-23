from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import selectinload
from sqlalchemy.sql import select

from app.models.models import (
    Customers,
    InvoiceItems,
    Invoices,
)
from app.routers.invoices.schemas import (
    CreateOrEditInvoiceResponse,
    InvoiceEdit,
)
from app.services.cache_service import increment_async
from app.services.database import SessionDep
from app.services.round_policy import round_nearest_int
from app.services.update_invoice_snapshot import handle_update_invoice_snapshot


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


def check_amount(paid: Decimal, items: list[InvoiceItems]):
    amount = calculate_discounted_total(items)
    if round_nearest_int(paid) > round_nearest_int(amount):
        raise HTTPException(
            status_code=400,
            detail=f"Unable to pay more than total amount of {amount}",
        )


async def check_existing_code(session: SessionDep, current_id: int, code: str):
    existing_code_result = await session.execute(
        select(Invoices.id).where(
            Invoices.invoice_code == code, Invoices.id != current_id
        )
    )
    existing_code = existing_code_result.first()

    if existing_code is not None:
        raise HTTPException(
            status_code=400,
            detail=f"Invoice code {code} already exists",
        )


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


async def handle_edit_invoice(
    session: SessionDep, body: InvoiceEdit
) -> CreateOrEditInvoiceResponse:

    invoice = await get_invoice(session, body.id)

    check_amount(body.paid, invoice.invoice_items)

    await check_existing_code(session, body.id, body.invoice_code)

    await check_customer_exists(session, body.customer_id)

    await handle_update_invoice_snapshot(session, invoice)

    invoice.invoice_code = body.invoice_code
    invoice.customer_id = body.customer_id
    invoice.paid = body.paid
    await session.commit()

    _ = await increment_async("invoices:version")
    return CreateOrEditInvoiceResponse.model_validate(
        {"success": f"invoice {body.id} has been updated"}
    )
