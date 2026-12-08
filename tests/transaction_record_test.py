from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from app.models import (
    Customers,
    DiscountRecords,
    Inventory,
    Invoices,
    InvoiceSnapshots,
    Items,
    TransactionRecords,
)

URL = "transaction-records/edit-transaction-record"
ITEMS = ("ITEM-A", "ITEM-B", "ITEM-C")


def make_item(item_id):
    return Items(
        id=item_id,
        name=f"Item {item_id}",
        type="general",
        brand="Brand",
        unit="pcs",
        base_price=Decimal("40000"),
        sell_price=Decimal("50000"),
    )


def discount_edit(discount_id):
    return {
        "discount_record_id": discount_id,
        "discount_type": "percent",
        "discount_value": "15",
    }


@pytest.fixture
def seed(session):
    customer = Customers(id="CUST-1", name="Test Customer")
    item_a = make_item("ITEM-A")
    item_b = make_item("ITEM-B")
    item_c = make_item("ITEM-C")

    invoice = Invoices(customer=customer, type="sell_in", transaction_id="TX-1")

    record_a = TransactionRecords(
        invoice=invoice, item=item_a, quantity=1, price_snapshot=Decimal("50000")
    )
    record_b = TransactionRecords(
        invoice=invoice, item=item_b, quantity=2, price_snapshot=Decimal("30000")
    )

    disc_a1 = DiscountRecords(
        transaction_record=record_a, step=1, type="percent", value=Decimal("10")
    )
    disc_a2 = DiscountRecords(
        transaction_record=record_a, step=2, type="amount", value=Decimal("1000")
    )
    disc_b1 = DiscountRecords(
        transaction_record=record_b, step=1, type="percent", value=Decimal("5")
    )

    session.add_all([invoice, item_c, disc_a1, disc_a2, disc_b1])
    session.add_all(
        [
            Inventory(item_id="ITEM-A", quantity=1),
            Inventory(item_id="ITEM-B", quantity=2),
        ]
    )
    session.commit()

    return SimpleNamespace(
        record_a=record_a,
        record_b=record_b,
        item_c=item_c,
        disc_a1=disc_a1,
        disc_a2=disc_a2,
        disc_b1=disc_b1,
    )


@pytest.fixture
def make_record(session):
    """One invoice with one record for ITEM-A, plus the given inventory rows."""

    def _make(*, invoice_type, quantity, inventory):
        customer = Customers(id="CUST-1", name="Test Customer")
        items = {i: make_item(i) for i in ITEMS}
        invoice = Invoices(customer=customer, type=invoice_type, transaction_id="TX-1")
        record = TransactionRecords(
            invoice=invoice,
            item=items["ITEM-A"],
            quantity=quantity,
            price_snapshot=Decimal("50000"),
        )
        session.add_all([record, *items.values()])
        session.add_all(Inventory(item_id=i, quantity=q) for i, q in inventory.items())
        session.commit()
        return record

    return _make


def stock(session):
    """Current inventory per item, read fresh from the database."""
    session.expire_all()
    rows = session.execute(select(Inventory.item_id, Inventory.quantity)).all()
    return dict(rows)


def payload(record, **overrides):
    data = {
        "record_id": record.id,
        "price_snapshot": "50000",
        "item_id": record.item_id,
        "quantity": 1,
        "discounts": [],
        "discounts_to_delete": [],
        "discounts_to_add": [],
    }
    data.update(overrides)
    return data


def test_returns_404_when_record_missing(client):
    response = client.put(
        URL,
        json={
            "record_id": 999,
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


def test_returns_400_for_unknown_invoice_type(client, session):
    customer = Customers(id="CUST-1", name="customer")
    session.add(customer)
    session.commit()

    invoice = Invoices(
        customer_id=customer.id,
        type="refund",
        transaction_id="TX-1",
    )
    session.add(invoice)
    session.commit()

    record = TransactionRecords(
        invoice_id=invoice.id,
        item_id="1",
        quantity=1,
        price_snapshot=50000,
    )
    session.add(record)
    session.commit()

    response = client.put(
        URL,
        json={
            "record_id": record.id,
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


def test_returns_400_when_item_does_not_exist(client, seed):
    response = client.put(URL, json=payload(seed.record_a, item_id="NOPE"))

    assert response.status_code == 400
    assert response.json()["detail"] == "Item NOPE does not exist"


def test_returns_400_when_item_already_on_invoice(client, seed):
    # record_a tries to switch to ITEM-B, which record_b already uses
    response = client.put(URL, json=payload(seed.record_a, item_id="ITEM-B"))

    assert response.status_code == 400
    assert response.json()["detail"] == "Item already exists in this invoice"


def test_keeping_same_item_is_not_a_duplicate(client, seed):
    # the record's own item must not count as a collision
    response = client.put(URL, json=payload(seed.record_a, item_id="ITEM-A"))

    assert response.json().get("detail") != "Item already exists in this invoice"


def test_switching_to_item_not_on_invoice_is_allowed(client, seed):
    response = client.put(URL, json=payload(seed.record_a, item_id="ITEM-C"))

    assert response.json().get("detail") != "Item already exists in this invoice"


# --- missing discounts --------------------------------------------------------


def test_returns_404_when_deleting_unknown_discount(client, seed):
    response = client.put(URL, json=payload(seed.record_a, discounts_to_delete=[999]))

    assert response.status_code == 404
    assert response.json()["detail"] == "discounts [999] not found on this record"


def test_returns_404_when_editing_unknown_discount(client, seed):
    response = client.put(
        URL, json=payload(seed.record_a, discounts=[discount_edit(999)])
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "discounts [999] not found on this record"


def test_returns_404_for_discount_belonging_to_another_record(client, seed):
    # disc_b1 exists, but on record_b, not record_a
    other_id = seed.disc_b1.id
    response = client.put(
        URL, json=payload(seed.record_a, discounts_to_delete=[other_id])
    )

    assert response.status_code == 404
    assert (
        response.json()["detail"] == f"discounts [{other_id}] not found on this record"
    )


def test_404_lists_all_missing_discounts_sorted(client, seed):
    response = client.put(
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


def test_returns_400_when_discount_both_deleted_and_edited(client, seed):
    disc_id = seed.disc_a1.id
    response = client.put(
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
def test_inventory_after_edit(
    client,
    session,
    make_record,
    invoice_type,
    start,
    old_qty,
    new_item,
    new_qty,
    expected,
):
    record = make_record(invoice_type=invoice_type, quantity=old_qty, inventory=start)

    response = client.put(URL, json=payload(record, item_id=new_item, quantity=new_qty))

    assert response.status_code == 200, response.json()
    assert stock(session) == expected


# --- rejected edits leave inventory untouched ---------------------------------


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
def test_rejected_edit_leaves_inventory_unchanged(
    client,
    session,
    make_record,
    invoice_type,
    start,
    old_qty,
    new_item,
    new_qty,
    detail,
):
    record = make_record(invoice_type=invoice_type, quantity=old_qty, inventory=start)

    response = client.put(URL, json=payload(record, item_id=new_item, quantity=new_qty))

    assert response.status_code == 400
    assert response.json()["detail"] == detail
    assert stock(session) == start


def assert_invariant(session):
    session.expire_all()

    def totals(invoice_type):
        rows = session.execute(
            select(TransactionRecords.item_id, func.sum(TransactionRecords.quantity))
            .join(Invoices)
            .where(Invoices.type == invoice_type)
            .group_by(TransactionRecords.item_id)
        ).all()
        return dict(rows)

    sell_in, sell_out = totals("sell_in"), totals("sell_out")
    inventory = stock(session)

    for item in set(sell_in) | set(sell_out) | set(inventory):
        assert inventory.get(item, 0) + sell_out.get(item, 0) == sell_in.get(item, 0), (
            item
        )


def test_invariant_holds_across_edits(client, session):
    customer = Customers(id="CUST-1", name="Test Customer")
    items = {i: make_item(i) for i in ITEMS}

    buy = Invoices(customer=customer, type="sell_in", transaction_id="TX-IN")
    sell = Invoices(customer=customer, type="sell_out", transaction_id="TX-OUT")

    buy_a = TransactionRecords(
        invoice=buy, item=items["ITEM-A"], quantity=10, price_snapshot=Decimal("40000")
    )
    buy_b = TransactionRecords(
        invoice=buy, item=items["ITEM-B"], quantity=6, price_snapshot=Decimal("40000")
    )
    sell_a = TransactionRecords(
        invoice=sell, item=items["ITEM-A"], quantity=4, price_snapshot=Decimal("50000")
    )

    session.add_all([buy_a, buy_b, sell_a, *items.values()])
    session.add_all(
        [
            Inventory(item_id="ITEM-A", quantity=6),
            Inventory(item_id="ITEM-B", quantity=6),
        ]
    )
    session.commit()
    assert_invariant(session)

    edits = [
        lambda: payload(buy_a, quantity=8),  # buy fewer A
        lambda: payload(sell_a, item_id="ITEM-B", quantity=3),  # sale was actually B
        lambda: payload(buy_a, quantity=8, item_id="ITEM-C"),  # purchase was actually C
        lambda: payload(sell_a, quantity=6),  # sell more B
    ]
    for make_body in edits:
        response = client.put(URL, json=make_body())
        assert response.status_code == 200, response.json()
        assert_invariant(session)

    # a rejected edit must not break it either
    response = client.put(URL, json=payload(sell_a, quantity=100))
    assert response.status_code == 400
    assert_invariant(session)


def discounts_of(session, record):
    session.expire_all()
    rows = (
        session.execute(
            select(DiscountRecords)
            .where(DiscountRecords.transaction_record_id == record.id)
            .order_by(DiscountRecords.step)
        )
        .scalars()
        .all()
    )
    return [(d.step, d.type, d.value) for d in rows]


def add_row(discount_type, value):
    return {"discount_type": discount_type, "discount_value": value}


def test_updates_record_fields(client, session, seed):
    response = client.put(
        URL,
        json=payload(
            seed.record_a, item_id="ITEM-C", quantity=3, price_snapshot="45000"
        ),
    )

    assert response.status_code == 200, response.json()
    session.expire_all()
    assert seed.record_a.item_id == "ITEM-C"
    assert seed.record_a.quantity == 3
    assert seed.record_a.price_snapshot == Decimal("45000")
    assert seed.record_a.updated_at is not None
    assert seed.record_a.invoice.updated_at is not None


# --- discounts ------------------------------------------------------------------


def test_edits_discount(client, session, seed):
    response = client.put(
        URL,
        json=payload(
            seed.record_a,
            discounts=[
                {
                    "discount_record_id": seed.disc_a1.id,
                    "discount_type": "amount",
                    "discount_value": "2500",
                }
            ],
        ),
    )

    assert response.status_code == 200, response.json()
    assert discounts_of(session, seed.record_a) == [
        (1, "amount", Decimal("2500")),
        (2, "amount", Decimal("1000")),
    ]


def test_delete_renumbers_remaining_discounts(client, session, seed):
    disc_a2_id = seed.disc_a2.id
    response = client.put(
        URL, json=payload(seed.record_a, discounts_to_delete=[seed.disc_a1.id])
    )

    assert response.status_code == 200, response.json()
    assert discounts_of(session, seed.record_a) == [(1, "amount", Decimal("1000"))]
    # renumbered in place, not deleted and recreated
    assert session.get(DiscountRecords, disc_a2_id).step == 1


def test_added_discounts_are_appended_in_order(client, session, seed):
    response = client.put(
        URL,
        json=payload(
            seed.record_a,
            discounts_to_add=[
                add_row("percent", "20"),
                add_row("amount", "500"),
            ],
        ),
    )

    assert response.status_code == 200, response.json()
    assert discounts_of(session, seed.record_a) == [
        (1, "percent", Decimal("10")),
        (2, "amount", Decimal("1000")),
        (3, "percent", Decimal("20")),
        (4, "amount", Decimal("500")),
    ]


def test_delete_then_add_leaves_no_gap(client, session, seed):
    # the case that depends on flushing before the max(step) query
    response = client.put(
        URL,
        json=payload(
            seed.record_a,
            discounts_to_delete=[seed.disc_a1.id],
            discounts_to_add=[add_row("percent", "20")],
        ),
    )

    assert response.status_code == 200, response.json()
    assert discounts_of(session, seed.record_a) == [
        (1, "amount", Decimal("1000")),
        (2, "percent", Decimal("20")),
    ]


def test_delete_all_then_add_starts_at_step_one(client, session, seed):
    response = client.put(
        URL,
        json=payload(
            seed.record_a,
            discounts_to_delete=[seed.disc_a1.id, seed.disc_a2.id],
            discounts_to_add=[add_row("percent", "20")],
        ),
    )

    assert response.status_code == 200, response.json()
    assert discounts_of(session, seed.record_a) == [(1, "percent", Decimal("20"))]


def test_edit_delete_and_add_together(client, session, seed):
    response = client.put(
        URL,
        json=payload(
            seed.record_a,
            discounts=[
                {
                    "discount_record_id": seed.disc_a2.id,
                    "discount_type": "percent",
                    "discount_value": "7",
                }
            ],
            discounts_to_delete=[seed.disc_a1.id],
            discounts_to_add=[add_row("amount", "300")],
        ),
    )

    assert response.status_code == 200, response.json()
    assert discounts_of(session, seed.record_a) == [
        (1, "percent", Decimal("7")),
        (2, "amount", Decimal("300")),
    ]


def test_other_records_discounts_untouched(client, session, seed):
    response = client.put(
        URL,
        json=payload(
            seed.record_a,
            discounts_to_delete=[seed.disc_a1.id],
            discounts_to_add=[add_row("percent", "20")],
        ),
    )

    assert response.status_code == 200, response.json()
    assert discounts_of(session, seed.record_b) == [(1, "percent", Decimal("5"))]


# --- snapshots ------------------------------------------------------------------


def snapshot_contents(snapshot):
    """{item_id: (quantity, price, [(step, type, value), ...])}"""
    return {
        trs.item_id: (
            trs.quantity,
            trs.price_snapshot,
            sorted((d.step, d.type, d.value) for d in trs.discount_record_snapshots),
        )
        for trs in snapshot.transaction_record_snapshots
    }


def all_snapshots(session):
    session.expire_all()
    return (
        session.execute(select(InvoiceSnapshots).order_by(InvoiceSnapshots.id))
        .scalars()
        .all()
    )


def test_snapshot_captures_state_before_edit(client, session, seed):
    invoice = seed.record_a.invoice
    response = client.put(
        URL,
        json=payload(
            seed.record_a,
            quantity=1,
            price_snapshot="45000",
            discounts_to_delete=[seed.disc_a1.id],
        ),
    )

    assert response.status_code == 200, response.json()
    [snapshot] = all_snapshots(session)

    assert snapshot.invoice_id == invoice.id
    assert snapshot.transaction_id == "TX-1"
    assert snapshot.customer_id == "CUST-1"
    assert snapshot.type == "sell_in"

    # every record on the invoice, with its values from before the edit
    assert snapshot_contents(snapshot) == {
        "ITEM-A": (
            1,
            Decimal("50000"),
            [
                (1, "percent", Decimal("10")),
                (2, "amount", Decimal("1000")),
            ],
        ),
        "ITEM-B": (
            2,
            Decimal("30000"),
            [
                (1, "percent", Decimal("5")),
            ],
        ),
    }


def test_each_edit_creates_a_new_snapshot(client, session, seed):
    first = client.put(URL, json=payload(seed.record_a, price_snapshot="45000"))
    second = client.put(URL, json=payload(seed.record_a, price_snapshot="40000"))

    assert first.status_code == second.status_code == 200
    snapshots = all_snapshots(session)
    assert len(snapshots) == 2
    # the second snapshot records the result of the first edit
    assert snapshot_contents(snapshots[0])["ITEM-A"][1] == Decimal("50000")
    assert snapshot_contents(snapshots[1])["ITEM-A"][1] == Decimal("45000")


def test_rejected_edit_creates_no_snapshot(client, session, seed):
    response = client.put(URL, json=payload(seed.record_a, item_id="NOPE"))

    assert response.status_code == 400
    assert all_snapshots(session) == []
