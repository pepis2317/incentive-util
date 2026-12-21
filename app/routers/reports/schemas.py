from pydantic import BaseModel

from app.routers.invoices.schemas import MoneyFloat


class SummaryReportResponse(BaseModel):
    total_sell_out_amount: MoneyFloat
    total_sell_out_paid: MoneyFloat
    total_sell_in_amount: MoneyFloat
    total_sell_in_paid: MoneyFloat
