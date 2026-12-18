from typing import Annotated

from fastapi import APIRouter, Query

from app.routers.customers.add_customer import handle_add_customer
from app.routers.customers.edit_customer import handle_edit_customer
from app.routers.customers.list_customers import handle_list_customers
from app.routers.customers.schemas import CustomerAddOrEdit
from app.services.database import SessionDep

router = APIRouter(prefix="/customers", tags=["customers"])


@router.get("/")
async def list_customers(
    session: SessionDep,
    customer_query: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 10,
):
    return await handle_list_customers(session, customer_query, page, page_size)


@router.post("/")
async def add_customer(session: SessionDep, body: CustomerAddOrEdit):
    return await handle_add_customer(session, body)


@router.put("/")
async def edit_customer(session: SessionDep, body: CustomerAddOrEdit):
    return await handle_edit_customer(session, body)
