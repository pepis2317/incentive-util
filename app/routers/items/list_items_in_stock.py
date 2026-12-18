from typing import Annotated

from fastapi import Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import contains_eager

from app.models.models import Items, Stock
from app.routers.items.schemas import ItemStockResponse
from app.services.database import SessionDep


async def handle_list_item_in_stock(
    session: SessionDep,
    item_query: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 10,
) -> ItemStockResponse:
    stmt = select(Stock).join(Stock.item).options(contains_eager(Stock.item))
    if item_query:
        stmt = stmt.where(
            or_(
                Items.id.icontains(item_query, autoescape=True),
                Items.name.icontains(item_query, autoescape=True),
            )
        )

    total = await session.scalar(select(func.count()).select_from(stmt.subquery()))

    result = await session.scalars(
        stmt.order_by(Items.created_at.desc(), Items.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = result.all()

    items = [
        {
            "id": row.item.id,
            "name": row.item.name,
            "quantity": row.quantity,
            "type": row.item.type,
            "brand": row.item.brand,
            "unit": row.item.unit,
            "base_price": row.item.base_price,
            "sell_price": row.item.sell_price,
            "created_at": row.created_at,
            "updated_at": row.updated_at,
        }
        for row in rows
    ]
    return ItemStockResponse.model_validate(
        {"items": items, "total": total or 0, "page": page}
    )
