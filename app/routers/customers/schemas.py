from collections.abc import Sequence
from datetime import datetime
from typing import ClassVar

from pydantic import BaseModel, ConfigDict


class CustomerAddOrEdit(BaseModel):
    id: int
    name: str


class CustomerOut(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: str
    name: str
    created_at: datetime
    updated_at: datetime | None


class CustomerListResponse(BaseModel):
    customers: Sequence[CustomerOut]
    total: int
    page: int


class AddOrEditCustomerResponse(BaseModel):
    success: str
