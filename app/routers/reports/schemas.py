from decimal import Decimal

from pydantic import BaseModel


class SummaryReportResponse(BaseModel):
    total_sell_out_amount: Decimal
    total_sell_out_paid: Decimal
    total_sell_in_amount: Decimal
    total_sell_in_paid: Decimal
