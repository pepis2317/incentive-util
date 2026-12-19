from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import Annotated, ClassVar, TypedDict

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

from app.models.models import InvoiceSnapshots
from app.routers.customers.schemas import CustomerOut
from app.routers.items.schemas import ItemOut

MoneyFloat = Annotated[
    Decimal,
    PlainSerializer(lambda v: float(v), return_type=float, when_used="json"),
]


class InvoiceEdit(BaseModel):
    id: int
    invoice_code: str
    customer_id: str
    paid: MoneyFloat


class StockRow(TypedDict):
    item_id: str
    quantity: int


class InvoiceAdd(BaseModel):
    customer_id: str
    invoice_code: str | None
    type: str
    items: list[InvoiceAddItem]


class InvoiceAddItem(BaseModel):
    item_id: str
    item_quantity: int
    price_snapshot: int
    discounts: list[ItemDiscount]


class ItemDiscount(BaseModel):
    discount_type: str
    discount_value: MoneyFloat
    discount_step: int


class EditInvoiceAddItem(BaseModel):
    invoice_id: int
    item_id: str
    price_snapshot: MoneyFloat
    quantity: int
    discounts: list[ItemDiscount]


class InvoiceOut(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    invoice_code: str
    type: str
    customer_name: str
    status: str
    undiscounted_total: MoneyFloat
    discounted_total: MoneyFloat
    created_at: datetime
    updated_at: datetime | None


class InvoiceListResponse(BaseModel):
    invoices: Sequence[InvoiceOut]
    total: int
    page: int


class CreateOrEditInvoiceResponse(BaseModel):
    success: str


class DiscountOut(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    type: str
    step: int
    value: MoneyFloat
    created_at: datetime
    updated_at: datetime | None = None


class InvoiceItemOut(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    invoice_id: int
    item_id: str
    item: ItemOut
    quantity: int
    price_snapshot: MoneyFloat
    created_at: datetime
    updated_at: datetime | None = None
    discounts: list[DiscountOut] = Field(
        default=[], validation_alias="discount_snapshots"
    )


class InvoiceItemSnapshotOut(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    invoice_snapshot_id: int
    item_id: str
    item: ItemOut
    quantity: int
    price_snapshot: MoneyFloat
    created_at: datetime
    discount_snapshots: list[DiscountOut] = Field(
        default=[], validation_alias="discount_snapshots"
    )


class InvoiceSnapshotDetail(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(
        from_attributes=True, populate_by_name=True
    )

    id: int
    invoice_id: int
    invoice_code: str | None
    type: str
    paid: MoneyFloat
    customer_id: str
    created_at: datetime
    items: list[InvoiceItemSnapshotOut] = Field(
        validation_alias="invoice_item_snapshots"
    )


class InvoiceDetail(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(
        from_attributes=True, populate_by_name=True
    )

    id: int
    invoice_code: str | None
    type: str
    paid: MoneyFloat
    customer_id: str
    customer: CustomerOut
    created_at: datetime
    updated_at: datetime | None = None
    items: list[InvoiceItemOut] = Field(validation_alias="invoice_items")
    invoice_snapshots: list[InvoiceSnapshotDetail]


class InvoiceDetailResponse(BaseModel):
    invoice: InvoiceDetail


class DiscountEditRow(BaseModel):
    discount_id: int
    discount_type: str
    discount_value: MoneyFloat


class AddDiscountRow(BaseModel):
    discount_type: str
    discount_value: MoneyFloat


class InvoiceItemEditRow(BaseModel):
    invoice_item_id: int
    price_snapshot: MoneyFloat
    item_id: str
    quantity: int
    discounts: list[DiscountEditRow]
    discounts_to_delete: list[int]
    discounts_to_add: list[AddDiscountRow]
