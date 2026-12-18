from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import ClassVar

from pydantic import BaseModel, ConfigDict


class ItemOut(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: str
    name: str
    type: str
    brand: str
    unit: str
    base_price: Decimal
    sell_price: Decimal
    created_at: datetime
    updated_at: datetime | None


class StockOut(ItemOut):
    quantity: int


class ItemListResponse(BaseModel):
    items: Sequence[ItemOut]
    total: int
    page: int


class ItemStockResponse(BaseModel):
    items: Sequence[StockOut]
    total: int
    page: int


class AddOrEditItemResponse(BaseModel):
    success: str


class ItemAddOrEdit(BaseModel):
    id: str
    name: str
    type: str
    brand: str
    unit: str
    base_price: Decimal
    sell_price: Decimal
