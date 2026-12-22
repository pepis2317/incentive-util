from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from decimal import Decimal
from types import SimpleNamespace
from typing import Any, TypedDict, cast

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session, selectinload

from app.models.models import (
    Customers,
    Discounts,
    InvoiceItemSnapshots,
    InvoiceItems,
    Invoices,
    InvoiceSnapshots,
    Items,
    Stock,
)
from app.routers.invoices.schemas import DiscountEditRow, InvoiceAddItem

URL = "invoices/edit-invoice-item"
ITEMS = ("ITEM-A", "ITEM-B", "ITEM-C")


def make_item(item_id: str):
    return Items(
        id=item_id,
        name=f"Item {item_id}",
        type="general",
        brand="Brand",
        unit="pcs",
        base_price=Decimal(40000),
        sell_price=Decimal(50000),
    )


def discount_edit(discount_id: int) -> dict[str, Any]:
    return DiscountEditRow(
        discount_id=discount_id,
        discount_type="percent",
        discount_value=Decimal(15),
    ).model_dump(mode="json")


class EditResponse(TypedDict, total=False):
    success: str  # from CreateOrEditInvoiceResponse
    detail: str  # from HTTPException


@dataclass
class Seed:
    record_a: InvoiceItems
    record_b: InvoiceItems
    item_c: Items
    disc_a1: Discounts
    disc_a2: Discounts
    disc_b1: Discounts


@pytest_asyncio.fixture
async def seed(session: AsyncSession):
    customer = Customers(id="CUST-1", name="Test Customer")
    item_a = make_item("ITEM-A")
    item_b = make_item("ITEM-B")
    item_c = make_item("ITEM-C")

    invoice = Invoices(
        id=1,
        customer=customer,
        type="sell_in",
        invoice_code="TX-1",
        paid=0,
        discounted_total=72500,
    )

    record_a = InvoiceItems(
        invoice=invoice,
        invoice_id=1,
        item=item_a,
        quantity=1,
        price_snapshot=Decimal(50000),
    )
    record_b = InvoiceItems(
        invoice=invoice,
        invoice_id=1,
        item=item_b,
        quantity=2,
        price_snapshot=Decimal(30000),
    )

    disc_a1 = Discounts(
        invoice_item=record_a, step=1, type="percent", value=Decimal(10)
    )
    disc_a2 = Discounts(invoice_item=record_a, step=2, type="flat", value=Decimal(1000))
    disc_b1 = Discounts(invoice_item=record_b, step=1, type="percent", value=Decimal(5))

    session.add_all([invoice, item_c, disc_a1, disc_a2, disc_b1])
    session.add_all(
        [
            Stock(item_id="ITEM-A", quantity=1),
            Stock(item_id="ITEM-B", quantity=2),
        ]
    )
    await session.commit()

    return SimpleNamespace(
        record_a=record_a,
        record_b=record_b,
        item_c=item_c,
        disc_a1=disc_a1,
        disc_a2=disc_a2,
        disc_b1=disc_b1,
    )


def apply_discount(item: InvoiceAddItem):
    discounts = item.discounts
    discounted_price = item.price_snapshot
    for discount in discounts:
        if discount.discount_type == "percentage":
            discounted_price -= discounted_price * (discount.discount_value / 100)
        elif discount.discount_type == "flat":
            discounted_price -= discount.discount_value
    return discounted_price


def calculate_discounted_total(items: list[InvoiceAddItem]):
    total = Decimal(0)
    for item in items:
        discounted_price = apply_discount(item)
        total += discounted_price * item.item_quantity
    return total


@pytest_asyncio.fixture
async def make_record(session: AsyncSession):
    """One invoice with one record for ITEM-A, plus the given inventory rows."""

    async def _make(
        invoice_type: str,
        quantity: int,
        stock: dict[str, int],
        discounts: list[Discounts] | None = None,
    ) -> InvoiceItems:
        customer = Customers(id="CUST-1", name="Test Customer")
        items = {i: make_item(i) for i in ITEMS}
        price = Decimal(50000)
        line: Any = SimpleNamespace(
            price_snapshot=price,
            item_quantity=quantity,
            discounts=discounts or [],
        )
        discounted_total = calculate_discounted_total([line])
        invoice = Invoices(
            customer=customer,
            type=invoice_type,
            invoice_code="TX-1",
            paid=0,
            discounted_total=discounted_total,
        )
        record = InvoiceItems(
            invoice=invoice,
            item=items["ITEM-A"],
            quantity=quantity,
            price_snapshot=price,
        )
        session.add_all([record, *items.values()])
        session.add_all(Stock(item_id=i, quantity=q) for i, q in stock.items())
        await session.commit()
        session.expunge_all()
        return record

    return _make


async def stock(session: AsyncSession) -> dict[str, int]:
    rows = await session.execute(select(Stock.item_id, Stock.quantity))
    return {item_id: quantity for item_id, quantity in rows}


def payload(record: InvoiceItems, **overrides: Any):
    data: dict[str, int | str | list[Any]] = {
        "invoice_item_id": record.id,
        "price_snapshot": "50000",
        "item_id": record.item_id,
        "quantity": 1,
        "discounts": [],
        "discounts_to_delete": [],
        "discounts_to_add": [],
    }
    data.update(overrides)
    return data


@pytest.mark.asyncio
async def test_returns_404_when_record_missing(client: AsyncClient):
    response = await client.put(
        URL,
        json={
            "invoice_item_id": 999,
            "price_snapshot": 50000,
            "item_id": "1",
            "quantity": 1,
            "discounts": [],
            "discounts_to_delete": [],
            "discounts_to_add": [],
        },
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Unable to find record 999"


@pytest.mark.asyncio
async def test_returns_400_for_unknown_invoice_type(
    client: AsyncClient, session: AsyncSession
):
    customer = Customers(id="CUST-1", name="customer")
    session.add(customer)
    await session.commit()

    item = Items(
        id="1",
        name="1",
        type="1",
        brand="1",
        unit="1",
        base_price=50000,
        sell_price=50000,
    )
    session.add(item)
    await session.commit()

    invoice = Invoices(
        customer_id=customer.id,
        type="refund",
        paid=0,
        discounted_total=50000,
        invoice_code="TX-1",
        invoice_items=[],
    )
    session.add(invoice)
    await session.commit()

    record = InvoiceItems(
        invoice_id=invoice.id,
        item_id="1",
        quantity=1,
        price_snapshot=50000,
    )
    session.add(record)
    await session.commit()

    record_id = record.id
    session.expunge_all()

    response = await client.put(
        URL,
        json={
            "invoice_item_id": record_id,
            "price_snapshot": 50000,
            "item_id": "1",
            "quantity": 1,
            "discounts": [],
            "discounts_to_delete": [],
            "discounts_to_add": [],
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Unknown invoice type refund"


# --- item checks -------------------------------------------------------------


@pytest.mark.asyncio
async def test_returns_400_when_item_does_not_exist(client: AsyncClient, seed: Seed):
    response = await client.put(URL, json=payload(seed.record_a, item_id="NOPE"))

    assert response.status_code == 400
    assert response.json()["detail"] == "Item NOPE does not exist"


@pytest.mark.asyncio
async def test_returns_400_when_item_already_on_invoice(
    client: AsyncClient, seed: Seed
):
    # record_a tries to switch to ITEM-B, which record_b already uses
    response = await client.put(URL, json=payload(seed.record_a, item_id="ITEM-B"))

    assert response.status_code == 400
    assert response.json()["detail"] == "Invoice already has item ITEM-B"


@pytest.mark.asyncio
async def test_keeping_same_item_is_not_a_duplicate(client: AsyncClient, seed: Seed):
    # the record's own item must not count as a collision
    response = await client.put(URL, json=payload(seed.record_a, item_id="ITEM-A"))

    body = cast(EditResponse, response.json())
    assert body.get("detail") != "Invoice already has item ITEM-A"


@pytest.mark.asyncio
async def test_switching_to_item_not_on_invoice_is_allowed(
    client: AsyncClient, seed: Seed
):
    response = await client.put(URL, json=payload(seed.record_a, item_id="ITEM-C"))

    body = cast(EditResponse, response.json())
    assert body.get("detail") != "Invoice already has item ITEM-C"


# --- missing discounts --------------------------------------------------------


@pytest.mark.asyncio
async def test_returns_404_when_deleting_unknown_discount(
    client: AsyncClient, seed: Seed
):
    response = await client.put(
        URL, json=payload(seed.record_a, discounts_to_delete=[999])
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "discounts [999] not found on this record"


@pytest.mark.asyncio
async def test_returns_404_when_editing_unknown_discount(
    client: AsyncClient, seed: Seed
):
    response = await client.put(
        URL, json=payload(seed.record_a, discounts=[discount_edit(999)])
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "discounts [999] not found on this record"


@pytest.mark.asyncio
async def test_returns_404_for_discount_belonging_to_another_record(
    client: AsyncClient, seed: Seed
):
    # disc_b1 exists, but on record_b, not record_a
    other_id = seed.disc_b1.id
    response = await client.put(
        URL, json=payload(seed.record_a, discounts_to_delete=[other_id])
    )

    assert response.status_code == 404
    assert (
        response.json()["detail"] == f"discounts [{other_id}] not found on this record"
    )


@pytest.mark.asyncio
async def test_404_lists_all_missing_discounts_sorted(client: AsyncClient, seed: Seed):
    response = await client.put(
        URL,
        json=payload(
            seed.record_a,
            discounts_to_delete=[1000],
            discounts=[discount_edit(999)],
        ),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "discounts [999, 1000] not found on this record"


# --- overlap ------------------------------------------------------------------
@pytest.mark.asyncio
async def test_returns_400_when_discount_both_deleted_and_edited(
    client: AsyncClient, seed: Seed
):
    disc_id = seed.disc_a1.id
    response = await client.put(
        URL,
        json=payload(
            seed.record_a,
            discounts_to_delete=[disc_id],
            discounts=[discount_edit(disc_id)],
        ),
    )

    assert response.status_code == 400
    assert (
        response.json()["detail"]
        == f"discounts [{disc_id}] are both deleted and edited"
    )


# --- successful edits ---------------------------------------------------------


@pytest.mark.parametrize(
    "invoice_type, start, old_qty, new_item, new_qty, expected",
    [
        # sell_in: inventory moves with the purchased quantity
        ("sell_in", {"ITEM-A": 10}, 5, "ITEM-A", 8, {"ITEM-A": 13}),
        ("sell_in", {"ITEM-A": 10}, 5, "ITEM-A", 2, {"ITEM-A": 7}),
        ("sell_in", {"ITEM-A": 3}, 5, "ITEM-A", 2, {"ITEM-A": 0}),  # boundary
        (
            "sell_in",
            {"ITEM-A": 10, "ITEM-B": 3},
            5,
            "ITEM-B",
            5,
            {"ITEM-A": 5, "ITEM-B": 8},
        ),
        (
            "sell_in",
            {"ITEM-A": 10},
            5,
            "ITEM-C",
            4,
            {"ITEM-A": 5, "ITEM-C": 4},
        ),  # row created
        (
            "sell_in",
            {"ITEM-A": 5},
            5,
            "ITEM-C",
            4,
            {"ITEM-A": 0, "ITEM-C": 4},
        ),  # boundary
        # sell_out: inventory moves opposite to the sold quantity
        ("sell_out", {"ITEM-A": 10}, 5, "ITEM-A", 8, {"ITEM-A": 7}),
        ("sell_out", {"ITEM-A": 10}, 5, "ITEM-A", 2, {"ITEM-A": 13}),
        ("sell_out", {"ITEM-A": 2}, 5, "ITEM-A", 7, {"ITEM-A": 0}),  # exactly all stock
        (
            "sell_out",
            {"ITEM-A": 10, "ITEM-B": 4},
            5,
            "ITEM-B",
            3,
            {"ITEM-A": 15, "ITEM-B": 1},
        ),
        (
            "sell_out",
            {"ITEM-A": 10, "ITEM-B": 4},
            5,
            "ITEM-B",
            4,
            {"ITEM-A": 15, "ITEM-B": 0},
        ),  # boundary
    ],
)
@pytest.mark.asyncio
async def test_inventory_after_edit(
    client: AsyncClient,
    session: AsyncSession,
    make_record: Callable[..., Awaitable[InvoiceItems]],
    invoice_type: str,
    start: dict[str, int],
    old_qty: int,
    new_item: str,
    new_qty: int,
    expected: dict[str, int],
):
    record = await make_record(invoice_type, old_qty, start)

    response = await client.put(
        URL, json=payload(record, item_id=new_item, quantity=new_qty)
    )

    assert response.status_code == 200, response.json()
    assert await stock(session) == expected


# --- rejected edits leave inventory untouched ---------------------------------
#
#
@pytest.mark.parametrize(
    "invoice_type, start, old_qty, new_item, new_qty, detail",
    [
        (
            "sell_in",
            {"ITEM-A": 2},
            5,
            "ITEM-A",
            2,
            "Cannot reduce item ITEM-A: units from this invoice were already sold",
        ),
        (
            "sell_in",
            {"ITEM-A": 2},
            5,
            "ITEM-C",
            5,
            "Cannot reduce item ITEM-A: units from this invoice were already sold",
        ),
        ("sell_in", {}, 5, "ITEM-A", 5, "No inventory record for item ITEM-A"),
        (
            "sell_out",
            {"ITEM-A": 2},
            5,
            "ITEM-A",
            8,
            "Insufficient stock for item ITEM-A",
        ),
        (
            "sell_out",
            {"ITEM-A": 10, "ITEM-B": 2},
            5,
            "ITEM-B",
            3,
            "Insufficient stock for item ITEM-B",
        ),
        (
            "sell_out",
            {"ITEM-A": 10},
            5,
            "ITEM-C",
            1,
            "No inventory record for item ITEM-C",
        ),
        ("sell_out", {}, 5, "ITEM-A", 5, "No inventory record for item ITEM-A"),
    ],
)
@pytest.mark.asyncio
async def test_rejected_edit_leaves_inventory_unchanged(
    client: AsyncClient,
    session: AsyncSession,
    make_record: Callable[..., Awaitable[InvoiceItems]],
    invoice_type: str,
    start: dict[str, int],
    old_qty: int,
    new_item: str,
    new_qty: int,
    detail: str,
):
    record = await make_record(invoice_type, old_qty, start)

    response = await client.put(
        URL, json=payload(record, item_id=new_item, quantity=new_qty)
    )

    assert response.status_code == 400
    assert response.json()["detail"] == detail
    assert await stock(session) == start


@pytest.mark.asyncio
async def assert_invariant(session: AsyncSession):
    session.expunge_all()

    async def totals(invoice_type: str):
        rows_result = await session.execute(
            select(InvoiceItems.item_id, func.sum(InvoiceItems.quantity))
            .join(Invoices)
            .where(Invoices.type == invoice_type)
            .group_by(InvoiceItems.item_id)
        )
        rows = rows_result.all()
        return dict(rows)

    sell_in, sell_out = await totals("sell_in"), await totals("sell_out")
    inventory = await stock(session)

    for item in set(sell_in) | set(sell_out) | set(inventory):
        assert inventory.get(item, 0) + sell_out.get(item, 0) == sell_in.get(item, 0), (
            item
        )


@pytest.mark.asyncio
async def test_invariant_holds_across_edits(client: AsyncClient, session: AsyncSession):
    customer = Customers(id="CUST-1", name="Test Customer")
    items = {i: make_item(i) for i in ITEMS}

    buy = Invoices(
        customer=customer,
        type="sell_in",
        invoice_code="TX-IN",
        paid=0,
        discounted_total=0,
    )
    sell = Invoices(
        customer=customer,
        type="sell_out",
        invoice_code="TX-OUT",
        paid=0,
        discounted_total=0,
    )

    buy_a = InvoiceItems(
        invoice=buy, item=items["ITEM-A"], quantity=10, price_snapshot=Decimal(40000)
    )
    buy_b = InvoiceItems(
        invoice=buy, item=items["ITEM-B"], quantity=6, price_snapshot=Decimal(40000)
    )
    sell_a = InvoiceItems(
        invoice=sell, item=items["ITEM-A"], quantity=4, price_snapshot=Decimal(50000)
    )

    session.add_all([buy_a, buy_b, sell_a, *items.values()])
    session.add_all(
        [
            Stock(item_id="ITEM-A", quantity=6),
            Stock(item_id="ITEM-B", quantity=6),
        ]
    )
    await session.commit()
    await assert_invariant(session)
    edits = [
        (buy_a, {"quantity": 8}),
        (sell_a, {"item_id": "ITEM-B", "quantity": 3}),
        (buy_a, {"quantity": 8, "item_id": "ITEM-C"}),
        (sell_a, {"item_id": "ITEM-B", "quantity": 6}),
    ]
    for record, changes in edits:
        response = await client.put(URL, json=payload(record, **changes))
        assert response.status_code == 200, response.json()
        await assert_invariant(session)

    response = await client.put(
        URL, json=payload(sell_a, item_id="ITEM-B", quantity=100)
    )
    assert response.status_code == 400
    await assert_invariant(session)


@pytest.mark.asyncio
async def discounts_of(session: AsyncSession, record: InvoiceItems):
    record_id = record.id  # read before touching the session
    session.expunge_all()
    rows_result = await session.execute(
        select(Discounts)
        .where(Discounts.invoice_item_id == record_id)
        .order_by(Discounts.step)
    )
    return [(d.step, d.type, d.value) for d in rows_result.scalars().all()]


def add_row(discount_type: str, value: str):
    return {"discount_type": discount_type, "discount_value": value}


@pytest.mark.asyncio
async def test_updates_record_fields(
    client: AsyncClient, session: AsyncSession, seed: Seed
):
    response = await client.put(
        URL,
        json=payload(
            seed.record_a, item_id="ITEM-C", quantity=3, price_snapshot="45000"
        ),
    )

    assert response.status_code == 200, response.json()
    record = await session.get(
        InvoiceItems,
        seed.record_a.id,
        options=[selectinload(InvoiceItems.invoice)],
        populate_existing=True,
    )
    assert record is not None
    assert record.item_id == "ITEM-C"
    assert record.quantity == 3
    assert record.price_snapshot == Decimal(45000)
    assert record.updated_at is not None
    assert record.invoice.updated_at is not None


# # --- discounts ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_edits_discount(client: AsyncClient, session: AsyncSession, seed: Seed):
    response = await client.put(
        URL,
        json=payload(
            seed.record_a,
            discounts=[
                {
                    "discount_id": seed.disc_a1.id,
                    "discount_type": "flat",
                    "discount_value": "2500",
                }
            ],
        ),
    )

    assert response.status_code == 200, response.json()
    assert await discounts_of(session, seed.record_a) == [
        (1, "flat", Decimal(2500)),
        (2, "flat", Decimal(1000)),
    ]


@pytest.mark.asyncio
async def test_delete_renumbers_remaining_discounts(
    client: AsyncClient, session: AsyncSession, seed: Seed
):
    disc_a2_id = seed.disc_a2.id
    response = await client.put(
        URL, json=payload(seed.record_a, discounts_to_delete=[seed.disc_a1.id])
    )

    assert response.status_code == 200, response.json()
    assert await discounts_of(session, seed.record_a) == [(1, "flat", Decimal(1000))]
    # renumbered in place, not deleted and recreated
    disc_a2 = await session.get(Discounts, disc_a2_id)
    assert disc_a2 is not None
    assert disc_a2.step == 1


@pytest.mark.asyncio
async def test_delete_and_add_discount_updates_total(
    client: AsyncClient, session: AsyncSession
):
    items = {i: make_item(i) for i in ITEMS}
    old = Discounts(step=1, type="flat", value=Decimal(5000))
    kept = Discounts(step=2, type="flat", value=Decimal(1000))
    invoice = Invoices(
        customer=Customers(id="CUST-1", name="Test Customer"),
        type="sell_out",
        invoice_code="TX-1",
        paid=0,
        discounted_total=Decimal(88000),  # (50000 - 5000 - 1000) * 2
    )
    record = InvoiceItems(
        invoice=invoice,
        item=items["ITEM-A"],
        quantity=2,
        price_snapshot=Decimal(50000),
        discounts=[old, kept],
    )
    session.add_all([record, *items.values(), Stock(item_id="ITEM-A", quantity=5)])
    await session.commit()
    invoice_id, old_id = invoice.id, old.id
    session.expunge_all()

    response = await client.put(
        URL,
        json=payload(
            record,
            quantity=2,
            discounts_to_delete=[old_id],
            discounts_to_add=[add_row("percentage", "10")],
        ),
    )

    assert response.status_code == 200, response.json()
    assert await discounts_of(session, record) == [
        (1, "flat", Decimal(1000)),
        (2, "percentage", Decimal(10)),
    ]

    updated = await session.get(Invoices, invoice_id)
    assert updated is not None
    # (50000 - 1000) less 10%, times 2
    assert updated.discounted_total == Decimal(88200)


@pytest.mark.asyncio
async def test_added_discounts_are_appended_in_order(
    client: AsyncClient, session: AsyncSession, seed: Seed
):
    response = await client.put(
        URL,
        json=payload(
            seed.record_a,
            discounts_to_add=[add_row("percent", "20"), add_row("flat", "500")],
        ),
    )

    assert response.status_code == 200, response.json()
    assert await discounts_of(session, seed.record_a) == [
        (1, "percent", Decimal(10)),
        (2, "flat", Decimal(1000)),
        (3, "percent", Decimal(20)),
        (4, "flat", Decimal(500)),
    ]


@pytest.mark.asyncio
async def test_delete_then_add_leaves_no_gap(
    client: AsyncClient, session: AsyncSession, seed: Seed
):
    # the case that depends on flushing before the max(step) query
    response = await client.put(
        URL,
        json=payload(
            seed.record_a,
            discounts_to_delete=[seed.disc_a1.id],
            discounts_to_add=[add_row("percent", "20")],
        ),
    )

    assert response.status_code == 200, response.json()
    assert await discounts_of(session, seed.record_a) == [
        (1, "flat", Decimal(1000)),
        (2, "percent", Decimal(20)),
    ]


@pytest.mark.asyncio
async def test_delete_all_then_add_starts_at_step_one(
    client: AsyncClient, session: AsyncSession, seed: Seed
):
    response = await client.put(
        URL,
        json=payload(
            seed.record_a,
            discounts_to_delete=[seed.disc_a1.id, seed.disc_a2.id],
            discounts_to_add=[add_row("percent", "20")],
        ),
    )

    assert response.status_code == 200, response.json()
    assert await discounts_of(session, seed.record_a) == [(1, "percent", Decimal(20))]


@pytest.mark.asyncio
async def test_edit_delete_and_add_together(
    client: AsyncClient, session: AsyncSession, seed: Seed
):
    response = await client.put(
        URL,
        json=payload(
            seed.record_a,
            discounts=[
                {
                    "discount_id": seed.disc_a2.id,
                    "discount_type": "percent",
                    "discount_value": "7",
                }
            ],
            discounts_to_delete=[seed.disc_a1.id],
            discounts_to_add=[add_row("flat", "300")],
        ),
    )

    assert response.status_code == 200, response.json()
    assert await discounts_of(session, seed.record_a) == [
        (1, "percent", Decimal(7)),
        (2, "flat", Decimal(300)),
    ]


@pytest.mark.asyncio
async def test_other_records_discounts_untouched(
    client: AsyncClient, session: AsyncSession, seed: Seed
):
    response = await client.put(
        URL,
        json=payload(
            seed.record_a,
            discounts_to_delete=[seed.disc_a1.id],
            discounts_to_add=[add_row("percent", "20")],
        ),
    )

    assert response.status_code == 200, response.json()
    assert await discounts_of(session, seed.record_b) == [(1, "percent", Decimal(5))]


# --- snapshots ------------------------------------------------------------------


def snapshot_contents(snapshot: InvoiceSnapshots):
    """{item_id: (quantity, price, [(step, type, value), ...])}"""
    return {
        trs.item_id: (
            trs.quantity,
            trs.price_snapshot,
            sorted((d.step, d.type, d.value) for d in trs.discount_snapshots),
        )
        for trs in snapshot.invoice_item_snapshots
    }


@pytest.mark.asyncio
async def all_snapshots(session: AsyncSession):
    session.expunge_all()
    result = await session.execute(
        select(InvoiceSnapshots)
        .options(
            selectinload(InvoiceSnapshots.invoice_item_snapshots).selectinload(
                InvoiceItemSnapshots.discount_snapshots
            )
        )
        .order_by(InvoiceSnapshots.id)
    )
    return result.scalars().all()


@pytest.mark.asyncio
async def test_snapshot_captures_state_before_edit(
    client: AsyncClient, session: AsyncSession, seed: Seed
):
    invoice = seed.record_a.invoice
    response = await client.put(
        URL,
        json=payload(
            seed.record_a,
            quantity=1,
            price_snapshot="45000",
            discounts_to_delete=[seed.disc_a1.id],
        ),
    )

    assert response.status_code == 200, response.json()
    [snapshot] = await all_snapshots(session)

    assert snapshot.invoice_id == invoice.id
    assert snapshot.invoice_code == "TX-1"
    assert snapshot.customer_id == "CUST-1"
    assert snapshot.type == "sell_in"

    # every record on the invoice, with its values from before the edit
    assert snapshot_contents(snapshot) == {
        "ITEM-A": (
            1,
            Decimal(50000),
            [
                (1, "percent", Decimal(10)),
                (2, "flat", Decimal(1000)),
            ],
        ),
        "ITEM-B": (
            2,
            Decimal(30000),
            [
                (1, "percent", Decimal(5)),
            ],
        ),
    }


@pytest.mark.asyncio
async def test_each_edit_creates_a_new_snapshot(
    client: AsyncClient, session: AsyncSession, seed: Seed
):
    first = await client.put(URL, json=payload(seed.record_a, price_snapshot="45000"))
    second = await client.put(URL, json=payload(seed.record_a, price_snapshot="40000"))

    assert first.status_code == second.status_code == 200
    snapshots = await all_snapshots(session)
    assert len(snapshots) == 2
    # the second snapshot records the result of the first edit
    assert snapshot_contents(snapshots[0])["ITEM-A"][1] == Decimal(50000)
    assert snapshot_contents(snapshots[1])["ITEM-A"][1] == Decimal(45000)


@pytest.mark.asyncio
async def test_rejected_edit_creates_no_snapshot(
    client: AsyncClient, session: AsyncSession, seed: Seed
):
    response = await client.put(URL, json=payload(seed.record_a, item_id="NOPE"))

    assert response.status_code == 400
    assert await all_snapshots(session) == []


# --- update discounted_total ------------------------------------------------------------------
@pytest.mark.asyncio
async def test_edit_recalculates_discounted_total(
    client: AsyncClient, session: AsyncSession
):
    items = {i: make_item(i) for i in ITEMS}
    disc_a = Discounts(step=1, type="flat", value=Decimal(1000))
    disc_b = Discounts(step=1, type="percentage", value=Decimal(10))
    invoice = Invoices(
        customer=Customers(id="CUST-1", name="Test Customer"),
        type="sell_out",
        invoice_code="TX-1",
        paid=0,
        discounted_total=0,  # deliberately wrong, so it must be recalculated
    )
    record_a = InvoiceItems(
        invoice=invoice,
        item=items["ITEM-A"],
        quantity=2,
        price_snapshot=Decimal(50000),
        discounts=[disc_a],
    )
    record_b = InvoiceItems(
        invoice=invoice,
        item=items["ITEM-B"],
        quantity=3,
        price_snapshot=Decimal(30000),
        discounts=[disc_b],
    )
    session.add_all([record_a, record_b, *items.values()])
    session.add(Stock(item_id="ITEM-A", quantity=5))
    await session.commit()
    invoice_id, disc_a_id = invoice.id, disc_a.id
    session.expunge_all()

    response = await client.put(
        URL,
        json=payload(
            record_a,
            quantity=4,
            price_snapshot="45000",
            discounts=[
                {
                    "discount_id": disc_a_id,
                    "discount_type": "flat",
                    "discount_value": "1000",
                }
            ],
        ),
    )

    assert response.status_code == 200, response.json()
    updated = await session.get(Invoices, invoice_id)
    assert updated is not None
    # A: (45000 - 1000) * 4 = 176000
    # B: (30000 - 10%) * 3 = 81000
    assert updated.discounted_total == Decimal(257000)
