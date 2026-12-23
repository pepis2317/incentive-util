from fastapi import HTTPException
from sqlalchemy import select

from app.models.models import Items
from app.routers.items.schemas import AddOrEditItemResponse, ItemAddOrEdit
from app.services.cache_service import increment_async
from app.services.database import SessionDep


async def handle_add_item(
    session: SessionDep, body: ItemAddOrEdit
) -> AddOrEditItemResponse:
    result = await session.execute(select(Items).where(Items.id == body.id))
    existing = result.scalar_one_or_none()

    if existing:
        raise HTTPException(status_code=400, detail=f"Items with id {body.id} exists")

    session.add(
        Items(
            id=body.id,
            name=body.name,
            type=body.type,
            brand=body.brand,
            unit=body.unit,
            base_price=body.base_price,
            sell_price=body.sell_price,
        )
    )
    await session.commit()
    _ = await increment_async("items:version")
    return AddOrEditItemResponse.model_validate(
        {"success": f"added new item {body.id}"}
    )
