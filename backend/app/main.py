"""HP DLP — FastAPI ilovasi."""
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .database import init_db
from . import licensing
from .routers import ingest, dashboard, auth_router, users, updates, messenger, media, live, employees, control, reports

# Production'da zaif/standart sirlar bilan server ishga tushmaydi (import paytida — eng erta)
settings.enforce()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    # Litsenziyani tekshirish (offline imzolangan; yo'q bo'lsa DEV rejimi — crash yo'q)
    licensing.refresh(
        settings.license_file, settings.license_pubkey,
        bind_hardware=settings.license_bind_hardware,
        dev_max_agents=settings.license_dev_max_agents,
    )
    yield


# Production'da API xaritasi (/docs, /openapi.json) ochiq qoldirilmaydi
_docs = {} if not settings.is_production else {"docs_url": None, "redoc_url": None, "openapi_url": None}
app = FastAPI(title="HP DLP API", version="0.7.0", lifespan=lifespan, **_docs)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_list,
    allow_credentials=False,            # token Authorization sarlavhasida — cookie kerak emas
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key"],
    expose_headers=["X-Frame-Seq", "X-Frame-Age", "X-Frame-Stale", "Content-Disposition"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("Cache-Control", "no-store")
    return resp


app.include_router(auth_router.router)
app.include_router(users.router)
app.include_router(updates.router)
app.include_router(ingest.router)
app.include_router(dashboard.router)
app.include_router(reports.router)           # hisobotlar + eksport (csv/xlsx/pdf)
app.include_router(messenger.router)
app.include_router(control.router)           # masofadan bloklash / tarmoqdan ajratish
app.include_router(control.agent_router)
app.include_router(employees.router)         # xodimlar, qurilmani o'tkazish
app.include_router(live.agent_router)       # jonli kuzatuv: agent kadr yuboradi
app.include_router(live.router)             # jonli kuzatuv: panel
app.include_router(media.router)        # skrinshot/fayllar — faqat imzolangan havola orqali

os.makedirs(settings.media_dir, exist_ok=True)
# DIQQAT: /media endi ochiq mount qilinmaydi (oldin har kim token'siz fayllarni ocha olardi).


@app.get("/health")
def health():
    return {"status": "ok"}
