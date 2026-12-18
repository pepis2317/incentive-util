from decimal import Decimal
from typing import TypedDict

from sqlalchemy.sql import insert

from app.models.models import (
    DiscountSnapshots,
    InvoiceItemSnapshots,
    Invoices,
    InvoiceSnapshots,
)
from app.services.database import SessionDep


class DiscountSnapshotRow(TypedDict):
    invoice_item_snapshot_id: int
    step: int
    value: Decimal
    type: str


async def handle_update_invoice_snapshot(session: SessionDep, invoice: Invoices):
    invoice_snapshot_id_result = await session.execute(
        insert(InvoiceSnapshots)
        .values(
            invoice_id=invoice.id,
            invoice_code=invoice.invoice_code,
            customer_id=invoice.customer_id,
            type=invoice.type,
            paid=invoice.paid,
        )
        .returning(InvoiceSnapshots.id)
    )
    invoice_snapshot_id = invoice_snapshot_id_result.scalar_one()

    invoice_item_snapshots = [
        {
            "invoice_snapshot_id": invoice_snapshot_id,
            "item_id": record.item_id,
            "quantity": record.quantity,
            "price_snapshot": record.price_snapshot,
        }
        for record in invoice.invoice_items
    ]

    if invoice_item_snapshots:
        inserted_invoice_item_snapshots_result = await session.execute(
            insert(InvoiceItemSnapshots)
            .values(invoice_item_snapshots)
            .returning(InvoiceItemSnapshots)
        )
        inserted_invoice_item_snapshots = (
            inserted_invoice_item_snapshots_result.scalars().all()
        )

        item_discount_map = {
            transaction.item_id: transaction.discounts
            for transaction in invoice.invoice_items
        }

        discount_snapshots: list[DiscountSnapshotRow] = []
        for snapshot in inserted_invoice_item_snapshots:
            discounts = item_discount_map[snapshot.item_id]
            for discount in discounts:
                discount_snapshots.append(
                    {
                        "invoice_item_snapshot_id": snapshot.id,
                        "step": discount.step,
                        "value": discount.value,
                        "type": discount.type,
                    }
                )

        if discount_snapshots:
            _ = await session.execute(
                insert(DiscountSnapshots).values(discount_snapshots)
            )
