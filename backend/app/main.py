from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.core.config import settings
from app.db import Base, engine
from app.routers import admin, auth, license, payments, reseller

app = FastAPI(title=settings.app_name)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:8020",
        "http://localhost:8020",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup():
    try:
        Base.metadata.create_all(bind=engine)
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE customers ADD COLUMN IF NOT EXISTS tc_no VARCHAR(20) DEFAULT ''"))
            conn.execute(text("ALTER TABLE customers ADD COLUMN IF NOT EXISTS tax_no VARCHAR(20) DEFAULT ''"))
    except Exception as exc:
        # DB hazır değilse uygulama yine ayağa kalksın; health endpointi erişilebilir kalsın.
        print(f"[startup-warning] Database init skipped: {exc}")


@app.get("/health")
def health():
    return {"ok": True, "env": settings.app_env}


app.include_router(auth.router, prefix="/api/v1")
app.include_router(admin.router, prefix="/api/v1")
app.include_router(reseller.router, prefix="/api/v1")
app.include_router(license.router, prefix="/api/v1")
app.include_router(payments.router, prefix="/api/v1")
