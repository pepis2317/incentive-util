from fastapi import HTTPException
from sqlalchemy import select

from app.models.models import Items
from app.routers.items.schemas import AddOrEditItemResponse, ItemAddOrEdit
from app.services.cache_service import increment_async
from app.services.database import SessionDep


async def handle_edit_item(
    session: SessionDep, body: ItemAddOrEdit
) -> AddOrEditItemResponse:
    item = await session.get(Items, body.id)
    if item is None:
        raise HTTPException(status_code=404, detail=f"Unable to find item {id}")
    item.name = body.name
    item.type = body.type
    item.brand = body.brand
    item.unit = body.unit
    item.base_price = body.base_price
    item.sell_price = body.sell_price
    await session.commit()
    _ = await increment_async("items:version")
    return AddOrEditItemResponse.model_validate(
        {"success": f"item {body.id} has been updated"}
    )
