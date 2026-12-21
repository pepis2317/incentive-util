from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from app.routers.invoices.add_invoice_item import handle_add_invoice_item
from app.routers.invoices.create_invoice import handle_create_invoice
from app.routers.invoices.delete_invoice import handle_delete_invoice
from app.routers.invoices.delete_invoice_item import handle_delete_invoice_item
from app.routers.invoices.edit_invoice import handle_edit_invoice
from app.routers.invoices.edit_invoice_item import handle_edit_invoice_item
from app.routers.invoices.get_invoice_detail import handle_get_invoice_detail
from app.routers.invoices.list_invoices import handle_list_invoices
from app.routers.invoices.list_unpaid_invoices import handle_list_unpaid_invoices
from app.routers.invoices.schemas import (
    EditInvoiceAddItem,
    InvoiceAdd,
    InvoiceEdit,
    InvoiceItemEditRow,
)
from app.services.database import SessionDep

router = APIRouter(prefix="/invoices", tags=["invoices"])


@router.get("/")
async def list_invoices(
    session: SessionDep,
    type: str,
    query: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 10,
):
    return await handle_list_invoices(
        session, type, query, from_date, to_date, page, page_size
    )


@router.get("/unpaid")
async def list_unpaid_invoices(
    session: SessionDep,
    type: str,
    query: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 10,
):
    return await handle_list_unpaid_invoices(
        session, type, query, from_date, to_date, page, page_size
    )


@router.get("/detail")
async def get_invoice_detail(
    session: SessionDep, id: int, item_query: str | None = None
):
    return await handle_get_invoice_detail(session, id, item_query)


@router.post("/")
async def create_invoice(session: SessionDep, body: InvoiceAdd):
    return await handle_create_invoice(session, body)


@router.put("/")
async def edit_invoice(session: SessionDep, body: InvoiceEdit):
    return await handle_edit_invoice(session, body)


@router.put("/add-invoice-item")
async def add_invoice_item(session: SessionDep, body: EditInvoiceAddItem):
    return await handle_add_invoice_item(session, body)


@router.delete("/")
async def delete_invoice(session: SessionDep, id: int):
    return await handle_delete_invoice(session, id)


@router.put("/edit-invoice-item")
async def edit_invoice_item(session: SessionDep, body: InvoiceItemEditRow):
    return await handle_edit_invoice_item(session, body)


@router.delete("/delete-invoice-item")
async def delete_invoice_item(session: SessionDep, id: int):
    return await handle_delete_invoice_item(session, id)
