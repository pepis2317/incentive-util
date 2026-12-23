from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .routers import customers, invoices, items, reports

app = FastAPI()

origins = [
    "http://localhost:3000",
    "http://incentive-util-ui.incentive-util-ui.svc.cluster.local",
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(invoices.router)
app.include_router(items.router)
app.include_router(customers.router)
app.include_router(reports.router)
