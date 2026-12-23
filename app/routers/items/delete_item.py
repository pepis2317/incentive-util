from fastapi.exceptions import HTTPException

from app.models.models import Items
from app.routers.items.schemas import AddOrEditItemResponse
from app.services.cache_service import increment_async
from app.services.database import SessionDep


async def handle_delete_item(session: SessionDep, id: str) -> AddOrEditItemResponse:
    item = await session.get(Items, id)
    if item is None:
        raise HTTPException(status_code=404, detail=f"Unable to find invoice {id}")
    await session.delete(item)
    await session.commit()
    _ = await increment_async("items:version")
    return AddOrEditItemResponse.model_validate(
        {"success": f"item {id} has been deleted"}
    )
