import secrets
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from app.models.models import (
    InvoiceItems,
    InvoiceItemSnapshots,
    Invoices,
    InvoiceSnapshots,
    Items,
)
from app.services.database import SessionDep

router = APIRouter(prefix="/invoices", tags=["invoices"])


class InvoiceEdit(BaseModel):
    id: int
    transaction_id: str
    customer_id: str
    status: str


class InvoiceAdd(BaseModel):
    customer_id: str
    transaction_id: str | None
    type: str
    items: list[InvoiceAddItem]


class InvoiceAddItem(BaseModel):
    item_id: str
    item_quantity: int
    price_snapshot: int
    discounts: list[ItemDiscount]


class ItemDiscount(BaseModel):
    discount_type: str
    discount_value: Decimal
    discount_step: int


class EditInvoiceAddItem(BaseModel):
    invoice_id: int
    item_id: str
    price_snapshot: Decimal
    quantity: int
    discounts: list[ItemDiscount]


def calculate_undiscounted_total(invoice_items: list[InvoiceItems]):
    total = 0
    for item in invoice_items:
        total += item.price_snapshot * item.quantity
    return total


def apply_discount(invoice_item: InvoiceItems):
    discounts = invoice_item.discounts
    discounted_price = invoice_item.price_snapshot
    for discount in discounts:
        if discount.type == "percentage":
            discounted_price -= discounted_price * (discount.value / 100)
        elif discount.type == "flat":
            discounted_price -= discount.value
    return discounted_price


def calculate_discounted_total(invoice_items: list[InvoiceItems]):
    total = 0
    for item in invoice_items:
        discounted_price = apply_discount(item)
        total += discounted_price * item.quantity
    return total


def determine_status(paid: Decimal, invoice_items: list[InvoiceItems]):
    total = calculate_discounted_total(invoice_items)
    if total == paid:
        return "Paid"
    return "Unpaid"


def make_invoice_code() -> str:
    date = datetime.now(UTC).strftime("%Y%m%d")
    suffix = secrets.token_hex(3).upper()
    return f"INV-{date}-{suffix}"


@router.get("/")
async def list_invoices(
    session: SessionDep,
    type: str,
    invoice_code_query: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 10,
):
    stmt = (
        select(Invoices)
        .options(
            selectinload(Invoices.invoice_items).options(
                selectinload(InvoiceItems.item),
                selectinload(InvoiceItems.discounts),
            ),
            selectinload(Invoices.customer),
        )
        .where(Invoices.type == type)
    )
    if invoice_code_query:
        stmt = stmt.where(
            Invoices.invoice_code.contains(invoice_code_query, autoescape=True)
        )

    if from_date:
        stmt = stmt.where(Invoices.created_at >= from_date)

    if to_date:
        stmt = stmt.where(Invoices.created_at < to_date + timedelta(days=1))

    total = await session.scalar(select(func.count()).select_from(stmt.subquery()))

    result = await session.scalars(
        stmt.order_by(Invoices.created_at.desc(), Invoices.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = result.all()

    invoices = [
        {
            "id": row.id,
            "invoice_code": row.invoice_code,
            "type": row.type,
            "customer_name": row.customer.name,
            "status": determine_status(row.paid, row.invoice_items),
            "undiscounted_total": calculate_undiscounted_total(row.invoice_items),
            "discounted_total": calculate_discounted_total(row.invoice_items),
            "created_at": row.created_at,
            "updated_at": row.updated_at,
        }
        for row in rows
    ]
    return {"invoices": invoices, "total": total, "page": page}


@router.get("/detail")
async def get_invoice_detail(
    session: SessionDep, id: int, item_query: str | None = None
):
    stmt = (
        select(Invoices)
        .where(Invoices.id == id)
        .options(
            selectinload(Invoices.invoice_items).options(
                selectinload(InvoiceItems.discounts),
                selectinload(InvoiceItems.item),
            ),
            selectinload(Invoices.invoice_snapshots).options(
                selectinload(InvoiceSnapshots.invoice_item_snapshots).options(
                    selectinload(InvoiceItemSnapshots.discount_snapshots),
                    selectinload(InvoiceItemSnapshots.item),
                )
            ),
            selectinload(Invoices.customer),
        )
    )

    if item_query:
        stmt = stmt.where(
            Invoices.invoice_items.any(
                InvoiceItems.item.has(
                    or_(
                        Items.id.contains(item_query, autoescape=True),
                        Items.name.contains(item_query, autoescape=True),
                    )
                )
            )
        )

    result = await session.execute(stmt)
    invoice = result.scalar_one_or_none()
    return {"invoice": invoice}


# @router.post("/")
# def create_invoice(session: SessionDep, body: InvoiceAdd):
#     existing = session.execute(
#         select(Invoices).where(Invoices.transaction_id == body.transaction_id)
#     ).scalar_one_or_none()
#
#     if existing:
#         raise HTTPException(
#             status_code=400, detail=f"invoice with id {body.transaction_id} exists"
#         )
#
#     seen_item_ids = set()
#     for item in body.items:
#         if item.item_id in seen_item_ids:
#             raise HTTPException(
#                 status_code=400, detail=f"duplicate item id {item.item_id}"
#             )
#         seen_item_ids.add(item.item_id)
#
#     customer_exists = session.execute(
#         select(Customers).where(Customers.id == body.customer_id)
#     ).scalar_one_or_none()
#
#     if customer_exists is None:
#         raise HTTPException(
#             status_code=400,
#             detail=f"customer {body.customer_id} does not exist",
#         )
#
#     item_ids = {entry.item_id for entry in body.items}
#
#     found_ids = set(
#         session.execute(select(Items.id).where(Items.id.in_(item_ids))).scalars().all()
#     )
#
#     missing = item_ids - found_ids
#
#     if missing:
#         raise HTTPException(
#             status_code=404,
#             detail=f"items not found: {sorted(missing)}",
#         )
#
#     seen = set()
#     for item in body.items:
#         for discount in item.discounts:
#             key = (item.item_id, discount.discount_step)
#
#             if key in seen:
#                 raise HTTPException(
#                     status_code=404,
#                     detail=f"found duplicate discount step: {key}",
#                 )
#
#             if discount.discount_step > 1:
#                 prev_key = (item.item_id, discount.discount_step - 1)
#                 if prev_key not in seen:
#                     raise HTTPException(
#                         status_code=404,
#                         detail=f"discount steps must be sequential: {key}",
#                     )
#             elif discount.discount_step < 1:
#                 raise HTTPException(
#                     status_code=404,
#                     detail=f"discount steps must start from 1: {key}",
#                 )
#
#             seen.add(key)
#     if body.type != "sell_in" and body.type != "sell_out":
#         raise HTTPException(
#             status_code=400,
#             detail=f"invalid invoice type f{body.type}",
#         )
#
#     invoice_id = session.execute(
#         insert(Invoices)
#         .values(
#             transaction_id=body.transaction_id or make_transaction_id(),
#             customer_id=body.customer_id,
#             type=body.type,
#             status="unpaid",
#         )
#         .returning(Invoices.id)
#     ).scalar_one()
#
#     transaction_records_to_insert = [
#         {
#             "invoice_id": invoice_id,
#             "item_id": item.item_id,
#             "quantity": item.item_quantity,
#             "price_snapshot": item.price_snapshot,
#         }
#         for item in body.items
#     ]
#
#     transaction_record_ids = session.execute(
#         insert(TransactionRecords)
#         .values(transaction_records_to_insert)
#         .returning(TransactionRecords.id, TransactionRecords.item_id)
#     )
#
#     item_to_record_id = {row.item_id: row.id for row in transaction_record_ids}
#
#     discounts_to_insert = [
#         {
#             "transaction_record_id": item_to_record_id[item.item_id],
#             "step": discount.discount_step,
#             "value": discount.discount_value,
#             "type": discount.discount_type,
#         }
#         for item in body.items
#         for discount in item.discounts
#     ]
#     if discounts_to_insert:
#         session.execute(insert(DiscountRecords).values(discounts_to_insert))
#
#     item_ids = {i.item_id for i in body.items}
#     inventory_records = session.execute(
#         select(Inventory).where(Inventory.item_id.in_(item_ids))
#     ).scalars()
#     inventory_records_dict = {record.item_id: record for record in inventory_records}
#     if body.type == "sell_in":
#         inventory_to_insert = []
#         for item in body.items:
#             inventory_record = inventory_records_dict.get(item.item_id)
#             if inventory_record is not None:
#                 inventory_records_dict[item.item_id].quantity += item.item_quantity
#             else:
#                 inventory_to_insert.append(
#                     {"item_id": item.item_id, "quantity": item.item_quantity}
#                 )
#         if inventory_to_insert:
#             session.execute(insert(Inventory), inventory_to_insert)
#
#     else:
#         for item in body.items:
#             inventory_record = inventory_records_dict.get(item.item_id)
#             if (
#                 inventory_record is None
#                 or inventory_record.quantity < item.item_quantity
#             ):
#                 raise HTTPException(
#                     status_code=400,
#                     detail=f"Not enough inventory for item {item.item_id}",
#                 )
#
#             inventory_record.quantity -= item.item_quantity
#             inventory_record.updated_at = int(datetime.now().timestamp())
#     session.commit()
#     return {"success": "invoice created"}
#
#
# @router.put("/")
# def edit_invoice(session: SessionDep, body: InvoiceEdit):
#     if body.status != "unpaid" and body.status != "paid":
#         raise HTTPException(
#             status_code=400,
#             detail="Status must be 'paid' or 'unpaid'",
#         )
#
#     invoice = session.get(
#         Invoices,
#         body.id,
#         options=[
#             selectinload(Invoices.transaction_records).selectinload(
#                 TransactionRecords.discount_records
#             )
#         ],
#     )
#
#     if invoice is None:
#         raise HTTPException(status_code=404, detail=f"Unable to find invoice {body.id}")
#
#     existing_transaction = session.execute(
#         select(Invoices.id).where(
#             Invoices.transaction_id == body.transaction_id,
#             Invoices.id != body.id,  # exclude the invoice being updated
#         )
#     ).first()
#
#     if existing_transaction is not None:
#         raise HTTPException(
#             status_code=400,
#             detail=f"Transaction id {body.transaction_id} already exists",
#         )
#
#     invoice_snapshot_id = session.execute(
#         insert(InvoiceSnapshots)
#         .values(
#             invoice_id=body.id,
#             transaction_id=invoice.transaction_id,
#             customer_id=invoice.customer_id,
#             type=invoice.type,
#             status=invoice.status,
#         )
#         .returning(InvoiceSnapshots.id)
#     ).scalar_one()
#
#     transaction_record_snapshots = [
#         {
#             "invoice_snapshot_id": invoice_snapshot_id,
#             "item_id": record.item_id,
#             "quantity": record.quantity,
#             "price_snapshot": record.price_snapshot,
#         }
#         for record in invoice.transaction_records
#     ]
#
#     if transaction_record_snapshots:
#         inserted_tr_snapshots = (
#             session.execute(
#                 insert(TransactionRecordSnapshots)
#                 .values(transaction_record_snapshots)
#                 .returning(TransactionRecordSnapshots)
#             )
#             .scalars()
#             .all()
#         )
#
#         item_discount_map = {
#             transaction.item_id: transaction.discount_records
#             for transaction in invoice.transaction_records
#         }
#
#         discount_record_snapshots = []
#         for snapshot in inserted_tr_snapshots:
#             discounts = item_discount_map[snapshot.item_id]
#             for discount in discounts:
#                 discount_record_snapshots.append(
#                     {
#                         "transaction_record_snapshot_id": snapshot.id,
#                         "step": discount.step,
#                         "value": discount.value,
#                         "type": discount.type,
#                     }
#                 )
#         if discount_record_snapshots:
#             session.execute(
#                 insert(DiscountRecordSnapshots).values(discount_record_snapshots)
#             )
#
#     invoice.transaction_id = body.transaction_id
#     invoice.customer_id = body.customer_id
#     invoice.status = body.status
#     invoice.updated_at = int(datetime.now().timestamp())
#     session.commit()
#
#     return {"success": f"invoice {body.id} has been updated"}
#
#
# @router.put("/add-transaction-record-item")
# def add_transaction_record_item(session: SessionDep, body: EditInvoiceAddItem):
#     invoice = session.get(
#         Invoices,
#         body.invoice_id,
#         options=[
#             selectinload(Invoices.transaction_records).selectinload(
#                 TransactionRecords.discount_records
#             )
#         ],
#     )
#
#     if invoice is None:
#         raise HTTPException(status_code=404, detail=f"Unable to find invoice {id}")
#
#     records = invoice.transaction_records
#
#     if records:
#         invoice_item_ids = {record.item_id for record in records}
#         if body.item_id in invoice_item_ids:
#             raise HTTPException(
#                 status_code=400,
#                 detail=f"Invoice already has item {body.item_id}",
#             )
#
#     item_exists = session.execute(
#         select(Items).where(Items.id == body.item_id)
#     ).scalar_one_or_none()
#
#     if item_exists == None:
#         raise HTTPException(
#             status_code=400,
#             detail=f"Item {body.item_id} does not exist",
#         )
#
#     seen = set()
#     for discount in body.discounts:
#         key = discount.discount_step
#
#         if key in seen:
#             raise HTTPException(
#                 status_code=404,
#                 detail=f"found duplicate discount step: {key}",
#             )
#
#         if discount.discount_step > 1:
#             prev_key = discount.discount_step - 1
#             if prev_key not in seen:
#                 raise HTTPException(
#                     status_code=404,
#                     detail=f"discount steps must be sequential: {key}",
#                 )
#         elif discount.discount_step < 1:
#             raise HTTPException(
#                 status_code=404,
#                 detail=f"discount steps must start from 1: {key}",
#             )
#
#         seen.add(key)
#
#     invoice_type = invoice.type
#     if invoice_type not in ("sell_in", "sell_out"):
#         raise HTTPException(
#             status_code=400, detail=f"Unknown invoice type {invoice_type}"
#         )
#
#     inventory = session.execute(
#         select(Inventory).where(Inventory.item_id == body.item_id).with_for_update()
#     ).scalar_one_or_none()
#
#     if invoice_type == "sell_in":
#         if inventory is None:
#             session.add(Inventory(item_id=body.item_id, quantity=body.quantity))
#         else:
#             inventory.quantity += body.quantity
#     else:
#         if inventory is None:
#             raise HTTPException(
#                 status_code=400, detail=f"No inventory record for item {body.item_id}"
#             )
#         if inventory.quantity - body.quantity < 0:
#             raise HTTPException(
#                 status_code=400, detail=f"Insufficient stock for item {body.item_id}"
#             )
#         else:
#             inventory.quantity -= body.quantity
#             inventory.updated_at = int(datetime.now().timestamp())
#
#     invoice_snapshot_id = session.execute(
#         insert(InvoiceSnapshots)
#         .values(
#             invoice_id=body.invoice_id,
#             transaction_id=invoice.transaction_id,
#             customer_id=invoice.customer_id,
#             type=invoice.type,
#             status=invoice.status,
#         )
#         .returning(InvoiceSnapshots.id)
#     ).scalar_one()
#
#     transaction_record_snapshots = [
#         {
#             "invoice_snapshot_id": invoice_snapshot_id,
#             "item_id": record.item_id,
#             "quantity": record.quantity,
#             "price_snapshot": record.price_snapshot,
#         }
#         for record in invoice.transaction_records
#     ]
#
#     if transaction_record_snapshots:
#         inserted_tr_snapshots = (
#             session.execute(
#                 insert(TransactionRecordSnapshots)
#                 .values(transaction_record_snapshots)
#                 .returning(TransactionRecordSnapshots)
#             )
#             .scalars()
#             .all()
#         )
#
#         item_discount_map = {
#             transaction.item_id: transaction.discount_records
#             for transaction in invoice.transaction_records
#         }
#
#         discount_record_snapshots = []
#         for snapshot in inserted_tr_snapshots:
#             discounts = item_discount_map[snapshot.item_id]
#             for discount in discounts:
#                 discount_record_snapshots.append(
#                     {
#                         "transaction_record_snapshot_id": snapshot.id,
#                         "step": discount.step,
#                         "value": discount.value,
#                         "type": discount.type,
#                     }
#                 )
#
#         if discount_record_snapshots:
#             session.execute(
#                 insert(DiscountRecordSnapshots).values(discount_record_snapshots)
#             )
#
#     transaction_record_id = session.execute(
#         insert(TransactionRecords)
#         .values(
#             invoice_id=body.invoice_id,
#             item_id=body.item_id,
#             quantity=body.quantity,
#             price_snapshot=body.price_snapshot,
#         )
#         .returning(TransactionRecords.id)
#     ).scalar_one()
#
#     discounts_to_insert = [
#         {
#             "transaction_record_id": transaction_record_id,
#             "step": discount.discount_step,
#             "value": discount.discount_value,
#             "type": discount.discount_type,
#         }
#         for discount in body.discounts
#     ]
#
#     if discounts_to_insert:
#         session.execute(insert(DiscountRecords).values(discounts_to_insert))
#
#     session.commit()
#
#     return {"success": f"added new record for invoice {body.invoice_id}"}
#
#
# @router.delete("/")
# def delete_invoice(session: SessionDep, id: int):
#     invoice = session.get(
#         Invoices, id, options=[selectinload(Invoices.transaction_records)]
#     )
#     if invoice is None:
#         raise HTTPException(status_code=404, detail=f"Unable to find invoice {id}")
#
#     invoice_type = invoice.type
#     if invoice_type not in ("sell_in", "sell_out"):
#         raise HTTPException(
#             status_code=400, detail=f"Unknown invoice type {invoice_type}"
#         )
#
#     # Total quantity per item (robust even if an item appears twice)
#     qty_by_item: dict[str, int] = {}
#     for rec in invoice.transaction_records:
#         qty_by_item[rec.item_id] = qty_by_item.get(rec.item_id, 0) + rec.quantity
#
#     inventory_rows = (
#         session.execute(
#             select(Inventory)
#             .where(Inventory.item_id.in_(qty_by_item.keys()))
#             .order_by(Inventory.item_id)
#             .with_for_update()
#         )
#         .scalars()
#         .all()
#     )
#     inventory = {r.item_id: r for r in inventory_rows}
#
#     # Validate everything before mutating anything
#     for item_id, qty in qty_by_item.items():
#         inv = inventory.get(item_id)
#         if inv is None:
#             raise HTTPException(
#                 status_code=400, detail=f"No inventory record for item {item_id}"
#             )
#         if invoice_type == "sell_in" and inv.quantity - qty < 0:
#             raise HTTPException(
#                 status_code=400,
#                 detail=f"Cannot delete invoice {invoice.transaction_id}: item {item_id} has already been sold",
#             )
#
#     now = int(datetime.now().timestamp())
#     for item_id, qty in qty_by_item.items():
#         inv = inventory[item_id]
#         if invoice_type == "sell_in":
#             inv.quantity -= qty
#         else:
#             inv.quantity += qty
#         inv.updated_at = now
#
#     session.delete(invoice)
#     session.commit()
#
#     return {"success": f"invoice {id} has been deleted"}
