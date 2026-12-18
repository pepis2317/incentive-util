from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import contains_eager

from app.models.models import Items, Stock
from app.routers.items.add_item import handle_add_item
from app.routers.items.delete_item import handle_delete_item
from app.routers.items.edit_item import handle_edit_item
from app.routers.items.list_items import handle_list_items
from app.routers.items.list_items_in_stock import handle_list_item_in_stock
from app.routers.items.schemas import ItemAddOrEdit
from app.services.database import SessionDep

router = APIRouter(prefix="/items", tags=["items"])


@router.get("/")
async def list_items(
    session: SessionDep,
    item_query: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 10,
):
    return await handle_list_items(session, item_query, page, page_size)


@router.get("/stock")
async def list_items_in_stock(
    session: SessionDep,
    item_query: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 10,
):
    return await handle_list_item_in_stock(session, item_query, page, page_size)


@router.put("/")
async def edit_item(session: SessionDep, body: ItemAddOrEdit):
    return await handle_edit_item(session, body)


@router.post("/")
async def add_item(session: SessionDep, body: ItemAddOrEdit):
    return await handle_add_item(session, body)


@router.delete("/")
async def delete_item(session: SessionDep, id: str):
    return await handle_delete_item(session, id)
