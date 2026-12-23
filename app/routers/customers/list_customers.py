from datetime import timedelta
from typing import Annotated

from fastapi import Query
from sqlalchemy import func, or_, select

from app.models.models import Customers
from app.routers.customers.schemas import CustomerListResponse
from app.services.cache_keys import list_customers_key
from app.services.cache_service import get_async, set_async
from app.services.database import SessionDep


async def handle_list_customers(
    session: SessionDep,
    customer_query: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 10,
) -> CustomerListResponse:
    version = await get_async("customers:version", type_=int) or 0
    key = f"v{version}:" + list_customers_key(customer_query, page, page_size)
    cached = await get_async(key, type_=CustomerListResponse)

    if cached:
        return cached

    stmt = select(Customers)
    if customer_query:
        stmt = stmt.where(
            or_(
                Customers.id.icontains(customer_query, autoescape=True),
                Customers.name.icontains(customer_query, autoescape=True),
            )
        )

    total = await session.scalar(select(func.count()).select_from(stmt.subquery()))

    result = await session.scalars(
        stmt.order_by(Customers.created_at.desc(), Customers.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    customers = result.all()

    response = CustomerListResponse.model_validate(
        {"customers": customers, "total": total or 0, "page": page}
    )
    await set_async(key, response, timedelta(minutes=5))
    return response
