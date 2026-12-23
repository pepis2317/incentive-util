import hashlib
import json
from datetime import date

APP_PREFIX = "iu-api"


def list_items_key(
    item_query: str | None = None,
    page: int = 1,
    page_size: int = 10,
) -> str:
    raw = json.dumps(
        {
            "item_query": item_query.strip().lower()
            if item_query is not None
            else None,
            "page": page,
            "page_size": page_size,
        },
        separators=(",", ":"),
    )
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest().upper()
    return f"{APP_PREFIX}:list-items:{digest}"


def list_items_in_stock_key(
    item_query: str | None = None, page: int = 1, page_size: int = 10
) -> str:
    raw = json.dumps(
        {
            "item_query": item_query.strip().lower()
            if item_query is not None
            else None,
            "page": page,
            "page_size": page_size,
        },
        separators=(",", ":"),
    )
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest().upper()
    return f"{APP_PREFIX}:list-items-in-stock:{digest}"


def list_customers_key(
    customer_query: str | None = None, page: int = 1, page_size: int = 10
) -> str:
    raw = json.dumps(
        {
            "customer_query": customer_query.strip().lower()
            if customer_query is not None
            else None,
            "page": page,
            "page_size": page_size,
        },
        separators=(",", ":"),
    )
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest().upper()
    return f"{APP_PREFIX}:list-customers:{digest}"


def list_invoices_key(
    type: str,
    query: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    page: int = 1,
    page_size: int = 10,
) -> str:
    raw = json.dumps(
        {
            "type": type,
            "query": query.strip().lower() if query is not None else None,
            "from_date": from_date.isoformat() if from_date is not None else None,
            "to_date": to_date.isoformat() if to_date is not None else None,
            "page": page,
            "page_size": page_size,
        },
        separators=(",", ":"),
    )
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest().upper()
    return f"{APP_PREFIX}:list-invoices:{digest}"


def list_unpaid_invoices_key(
    type: str,
    query: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    page: int = 1,
    page_size: int = 10,
) -> str:
    raw = json.dumps(
        {
            "type": type,
            "query": query.strip().lower() if query is not None else None,
            "from_date": from_date.isoformat() if from_date is not None else None,
            "to_date": to_date.isoformat() if to_date is not None else None,
            "page": page,
            "page_size": page_size,
        },
        separators=(",", ":"),
    )
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest().upper()
    return f"{APP_PREFIX}:list-unpaid-invoices:{digest}"
