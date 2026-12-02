import datetime
import time
from collections import OrderedDict
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, insert, or_, select
from sqlalchemy.orm import Session

from app.services.database import engine

from ..models import Customers

router = APIRouter(prefix="/customers", tags=["customers"])


class CustomerAddOrEdit(BaseModel):
    id: str
    name: str


class EditCustomerType(BaseModel):
    id: int
    name: str


class CustomersCacheQuery(BaseModel):
    model_config = ConfigDict(frozen=True)
    customer_query: str
    page: int
    page_size: int


def get_session():
    with Session(engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]

MAX_CACHE_SIZE = 100
TTL_SECONDS = 60 * 5
customers_cache: OrderedDict[CustomersCacheQuery, tuple[float, dict]] = OrderedDict()


def update_customers_cache(
    query: CustomersCacheQuery, customers: list[Customers], total: int
):
    if query not in customers_cache and len(customers_cache) >= MAX_CACHE_SIZE:
        customers_cache.popitem(last=False)
    customers_cache[query] = (
        time.monotonic(),
        {
            "customers": customers,
            "total": total,
        },
    )
    customers_cache.move_to_end(query)


def get_customers_cache(query: CustomersCacheQuery):
    entry = customers_cache.get(query)
    if entry is None:
        return None
    ts, cached = entry
    if time.monotonic() - ts > TTL_SECONDS:
        del customers_cache[query]
        return None
    customers_cache.move_to_end(query)
    return {
        "customers": cached["customers"],
        "total": cached["total"],
        "page": query.page,
    }


@router.get("/")
def list_customers(
    session: SessionDep,
    customer_query: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 10,
):
    query = CustomersCacheQuery(
        customer_query=customer_query or "", page=page, page_size=page_size
    )
    cached = get_customers_cache(query)
    if cached is not None:
        return cached

    stmt = select(Customers)
    if customer_query:
        stmt = stmt.where(
            or_(
                Customers.id.icontains(customer_query, autoescape=True),
                Customers.name.icontains(customer_query, autoescape=True),
            )
        )
    total = session.scalar(select(func.count()).select_from(stmt.subquery()))

    rows = session.scalars(
        stmt.order_by(Customers.created_at.desc(), Customers.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    update_customers_cache(query, rows, total)

    return {"customers": rows, "total": total, "page": page}


@router.post("/")
def add_customer(session: SessionDep, body: CustomerAddOrEdit):
    existing_user = session.get(Customers, body.id)

    if existing_user is not None:
        raise HTTPException(status_code=400, detail=f"{body.id} already exists")

    session.execute(insert(Customers).values(id=body.id, name=body.name))
    session.commit()
    customers_cache.clear()
    return {"success": f"added new customer {body.id}"}


@router.put("/")
def edit_customer(session: SessionDep, body: CustomerAddOrEdit):
    existing_user = session.get(Customers, body.id)

    if existing_user is None:
        raise HTTPException(status_code=404, detail=f"{body.id} not found")

    existing_user.name = body.name
    existing_user.updated_at = datetime.datetime.now().timestamp()
    session.commit()
    customers_cache.clear()
    return {"success": f"updated {body.id}"}
