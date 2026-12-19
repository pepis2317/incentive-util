from datetime import date

from fastapi import APIRouter

from app.routers.reports.get_summary import handle_get_summary
from app.services.database import SessionDep

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/")
async def get_summary(session: SessionDep, period: date | None = None):
    return await handle_get_summary(session, period)
