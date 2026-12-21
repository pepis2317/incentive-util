import datetime as dt
import decimal
from typing import ClassVar

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    Numeric,
    Text,
    UniqueConstraint,
    cast,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.schema import SchemaItem

epoch_now = cast(func.extract("epoch", func.now()), BigInteger)


class Base(DeclarativeBase):
    metadata: ClassVar[MetaData] = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class Customers(Base):
    __tablename__: str = "customers"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[dt.datetime | None] = mapped_column(
        DateTime(timezone=True), onupdate=func.now()
    )
    invoices: Mapped[list[Invoices]] = relationship(
        "Invoices", back_populates="customer"
    )
    invoice_snapshots: Mapped[list[InvoiceSnapshots]] = relationship(
        "InvoiceSnapshots", back_populates="customer"
    )


class Items(Base):
    __tablename__: str = "items"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    brand: Mapped[str] = mapped_column(Text, nullable=False)
    unit: Mapped[str] = mapped_column(Text, nullable=False)
    base_price: Mapped[decimal.Decimal] = mapped_column(Numeric, nullable=False)
    sell_price: Mapped[decimal.Decimal] = mapped_column(Numeric, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[dt.datetime | None] = mapped_column(
        DateTime(timezone=True), onupdate=func.now()
    )
    invoice_items: Mapped[list[InvoiceItems]] = relationship(
        "InvoiceItems", back_populates="item"
    )
    invoice_item_snapshots: Mapped[list[InvoiceItemSnapshots]] = relationship(
        "InvoiceItemSnapshots", back_populates="item"
    )
    stock: Mapped[list[Stock]] = relationship("Stock", back_populates="item")


class Stock(Base):
    __tablename__: str = "stock"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[str] = mapped_column(ForeignKey("items.id"), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[dt.datetime | None] = mapped_column(
        DateTime(timezone=True), onupdate=func.now()
    )
    item: Mapped[Items] = relationship("Items", back_populates="stock")


class Invoices(Base):
    __tablename__: str = "invoices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    invoice_code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    paid: Mapped[decimal.Decimal] = mapped_column(Numeric, nullable=False)
    discounted_total: Mapped[decimal.Decimal] = mapped_column(Numeric, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[dt.datetime | None] = mapped_column(
        DateTime(timezone=True), onupdate=func.now()
    )

    customer: Mapped[Customers] = relationship("Customers", back_populates="invoices")
    invoice_snapshots: Mapped[list[InvoiceSnapshots]] = relationship(
        "InvoiceSnapshots",
        cascade="all, delete-orphan",
        passive_deletes=True,
        back_populates="invoice",
    )
    invoice_items: Mapped[list[InvoiceItems]] = relationship(
        "InvoiceItems",
        cascade="all, delete-orphan",
        passive_deletes=True,
        back_populates="invoice",
    )


class InvoiceSnapshots(Base):
    __tablename__: str = "invoice_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_id: Mapped[int] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False
    )
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    invoice_code: Mapped[str] = mapped_column(Text, nullable=False)
    paid: Mapped[decimal.Decimal] = mapped_column(Numeric, nullable=False)
    discounted_total: Mapped[decimal.Decimal] = mapped_column(
        Numeric, nullable=False, default=decimal.Decimal(0), server_default=text("0")
    )
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    customer: Mapped[Customers] = relationship(
        "Customers", back_populates="invoice_snapshots"
    )
    invoice: Mapped[Invoices] = relationship(
        "Invoices", back_populates="invoice_snapshots"
    )
    invoice_item_snapshots: Mapped[list[InvoiceItemSnapshots]] = relationship(
        "InvoiceItemSnapshots",
        cascade="all, delete-orphan",
        passive_deletes=True,
        back_populates="invoice_snapshot",
    )


class InvoiceItems(Base):
    __tablename__: str = "invoice_items"
    __table_args__: tuple[SchemaItem, ...] = (
        UniqueConstraint("invoice_id", "item_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_id: Mapped[int] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False
    )
    item_id: Mapped[str] = mapped_column(ForeignKey("items.id"), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    price_snapshot: Mapped[decimal.Decimal] = mapped_column(Numeric, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[dt.datetime | None] = mapped_column(
        DateTime(timezone=True), onupdate=func.now()
    )
    invoice: Mapped[Invoices] = relationship("Invoices", back_populates="invoice_items")
    item: Mapped[Items] = relationship("Items", back_populates="invoice_items")
    discounts: Mapped[list[Discounts]] = relationship(
        "Discounts",
        cascade="all, delete-orphan",
        passive_deletes=True,
        back_populates="invoice_item",
    )


class Discounts(Base):
    __tablename__: str = "discounts"
    __table_args__: tuple[SchemaItem, ...] = (
        UniqueConstraint("invoice_item_id", "step"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_item_id: Mapped[int] = mapped_column(
        ForeignKey("invoice_items.id", ondelete="CASCADE"), nullable=False
    )
    step: Mapped[int] = mapped_column(Integer, nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    value: Mapped[decimal.Decimal] = mapped_column(Numeric, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[dt.datetime | None] = mapped_column(
        DateTime(timezone=True), onupdate=func.now()
    )
    invoice_item: Mapped[InvoiceItems] = relationship(
        "InvoiceItems", back_populates="discounts"
    )


class InvoiceItemSnapshots(Base):
    __tablename__: str = "invoice_item_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_snapshot_id: Mapped[int] = mapped_column(
        ForeignKey("invoice_snapshots.id", ondelete="CASCADE"), nullable=False
    )
    item_id: Mapped[str] = mapped_column(ForeignKey("items.id"), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    price_snapshot: Mapped[decimal.Decimal] = mapped_column(Numeric, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    invoice_snapshot: Mapped[InvoiceSnapshots] = relationship(
        "InvoiceSnapshots", back_populates="invoice_item_snapshots"
    )
    item: Mapped[Items] = relationship("Items", back_populates="invoice_item_snapshots")
    discount_snapshots: Mapped[list[DiscountSnapshots]] = relationship(
        "DiscountSnapshots",
        cascade="all, delete-orphan",
        passive_deletes=True,
        back_populates="invoice_item_snapshot",
    )


class DiscountSnapshots(Base):
    __tablename__: str = "discount_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_item_snapshot_id: Mapped[int] = mapped_column(
        ForeignKey("invoice_item_snapshots.id", ondelete="CASCADE"),
        nullable=False,
    )
    step: Mapped[int] = mapped_column(Integer, nullable=False)
    value: Mapped[decimal.Decimal] = mapped_column(Numeric, nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    invoice_item_snapshot: Mapped[InvoiceItemSnapshots] = relationship(
        "InvoiceItemSnapshots", back_populates="discount_snapshots"
    )
