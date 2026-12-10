import decimal
from typing import Optional

from sqlalchemy import ForeignKey, Integer, Numeric, Text, UniqueConstraint, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Customers(Base):
    __tablename__ = "customers"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("unixepoch()")
    )
    updated_at: Mapped[Optional[int]] = mapped_column(Integer)

    invoices: Mapped[list["Invoices"]] = relationship(
        "Invoices", back_populates="customer"
    )
    invoice_snapshots: Mapped[list["InvoiceSnapshots"]] = relationship(
        "InvoiceSnapshots", back_populates="customer"
    )


class Items(Base):
    __tablename__ = "items"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    brand: Mapped[str] = mapped_column(Text, nullable=False)
    unit: Mapped[str] = mapped_column(Text, nullable=False)
    base_price: Mapped[decimal.Decimal] = mapped_column(Numeric, nullable=False)
    sell_price: Mapped[decimal.Decimal] = mapped_column(Numeric, nullable=False)
    created_at: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("unixepoch()")
    )
    updated_at: Mapped[Optional[int]] = mapped_column(Integer)

    transaction_records: Mapped[list["TransactionRecords"]] = relationship(
        "TransactionRecords", back_populates="item"
    )
    transaction_record_snapshots: Mapped[list["TransactionRecordSnapshots"]] = (
        relationship("TransactionRecordSnapshots", back_populates="item")
    )
    inventory: Mapped[list["Inventory"]] = (
        relationship("Inventory", back_populates="item")
    )

class Inventory(Base):
    __tablename__ = "inventory"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[str] = mapped_column(ForeignKey("items.id"), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("unixepoch()")
    )
    updated_at: Mapped[Optional[int]] = mapped_column(Integer)

    item: Mapped["Items"] = relationship("Items", back_populates="inventory")

class Invoices(Base):
    __tablename__ = "invoices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    transaction_id: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("unixepoch()")
    )
    updated_at: Mapped[Optional[int]] = mapped_column(Integer)

    customer: Mapped["Customers"] = relationship("Customers", back_populates="invoices")
    invoice_snapshots: Mapped[list["InvoiceSnapshots"]] = relationship(
        "InvoiceSnapshots",
        cascade="all, delete-orphan",
        passive_deletes=True,
        back_populates="invoice",
    )
    transaction_records: Mapped[list["TransactionRecords"]] = relationship(
        "TransactionRecords",
        cascade="all, delete-orphan",
        passive_deletes=True,
        back_populates="invoice",
    )


class InvoiceSnapshots(Base):
    __tablename__ = "invoice_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_id: Mapped[int] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False
    )
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    transaction_id: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("unixepoch()")
    )

    customer: Mapped["Customers"] = relationship(
        "Customers", back_populates="invoice_snapshots"
    )
    invoice: Mapped["Invoices"] = relationship(
        "Invoices", back_populates="invoice_snapshots"
    )
    transaction_record_snapshots: Mapped[list["TransactionRecordSnapshots"]] = (
        relationship(
            "TransactionRecordSnapshots",
            cascade="all, delete-orphan",
            passive_deletes=True,
            back_populates="invoice_snapshot",
        )
    )


class TransactionRecords(Base):
    __tablename__ = "transaction_records"
    __table_args__ = (UniqueConstraint("invoice_id", "item_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_id: Mapped[int] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False
    )
    item_id: Mapped[str] = mapped_column(ForeignKey("items.id"), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    price_snapshot: Mapped[decimal.Decimal] = mapped_column(Numeric, nullable=False)
    created_at: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("unixepoch()")
    )
    updated_at: Mapped[Optional[int]] = mapped_column(Integer)

    invoice: Mapped["Invoices"] = relationship(
        "Invoices", back_populates="transaction_records"
    )
    item: Mapped["Items"] = relationship("Items", back_populates="transaction_records")
    discount_records: Mapped[list["DiscountRecords"]] = relationship(
        "DiscountRecords",
        cascade="all, delete-orphan",
        passive_deletes=True,
        back_populates="transaction_record",
    )


class DiscountRecords(Base):
    __tablename__ = "discount_records"
    __table_args__ = (UniqueConstraint("transaction_record_id", "step"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    transaction_record_id: Mapped[int] = mapped_column(
        ForeignKey("transaction_records.id", ondelete="CASCADE"), nullable=False
    )
    step: Mapped[int] = mapped_column(Integer, nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    value: Mapped[decimal.Decimal] = mapped_column(Numeric, nullable=False)
    created_at: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("unixepoch()")
    )
    updated_at: Mapped[Optional[int]] = mapped_column(Integer)

    transaction_record: Mapped["TransactionRecords"] = relationship(
        "TransactionRecords", back_populates="discount_records"
    )


class TransactionRecordSnapshots(Base):
    __tablename__ = "transaction_record_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_snapshot_id: Mapped[int] = mapped_column(
        ForeignKey("invoice_snapshots.id", ondelete="CASCADE"), nullable=False
    )
    item_id: Mapped[str] = mapped_column(ForeignKey("items.id"), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    price_snapshot: Mapped[decimal.Decimal] = mapped_column(Numeric, nullable=False)
    created_at: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("unixepoch()")
    )

    invoice_snapshot: Mapped["InvoiceSnapshots"] = relationship(
        "InvoiceSnapshots", back_populates="transaction_record_snapshots"
    )
    item: Mapped["Items"] = relationship(
        "Items", back_populates="transaction_record_snapshots"
    )
    discount_record_snapshots: Mapped[list["DiscountRecordSnapshots"]] = relationship(
        "DiscountRecordSnapshots",
        cascade="all, delete-orphan",
        passive_deletes=True,
        back_populates="transaction_record_snapshot",
    )


class DiscountRecordSnapshots(Base):
    __tablename__ = "discount_record_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    transaction_record_snapshot_id: Mapped[int] = mapped_column(
        ForeignKey("transaction_record_snapshots.id", ondelete="CASCADE"),
        nullable=False,
    )
    step: Mapped[int] = mapped_column(Integer, nullable=False)
    value: Mapped[decimal.Decimal] = mapped_column(Numeric, nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("unixepoch()")
    )

    transaction_record_snapshot: Mapped["TransactionRecordSnapshots"] = relationship(
        "TransactionRecordSnapshots", back_populates="discount_record_snapshots"
    )
