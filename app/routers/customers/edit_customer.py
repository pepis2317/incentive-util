from fastapi import HTTPException

from app.models.models import Customers
from app.routers.customers.schemas import AddOrEditCustomerResponse, CustomerAddOrEdit
from app.services.cache_service import increment_async
from app.services.database import SessionDep


async def handle_edit_customer(
    session: SessionDep, body: CustomerAddOrEdit
) -> AddOrEditCustomerResponse:
    existing_user = await session.get(Customers, body.id)

    if existing_user is None:
        raise HTTPException(status_code=404, detail=f"{body.id} not found")

    existing_user.name = body.name
    await session.commit()
    _ = await increment_async("customers:version")
    return AddOrEditCustomerResponse.model_validate(
        {"success": f"updated customer {body.id}"}
    )
