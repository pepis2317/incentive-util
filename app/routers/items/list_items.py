from typing import Annotated

from fastapi import Query
from sqlalchemy import func, or_, select

from app.models.models import Items
from app.routers.items.schemas import ItemListResponse
from app.services.database import SessionDep


async def handle_list_items(
    session: SessionDep,
    item_query: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 10,
) -> ItemListResponse:
    stmt = select(Items)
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
    items = result.all()
    return ItemListResponse.model_validate(
        {"items": items, "total": total or 0, "page": page}
    )
