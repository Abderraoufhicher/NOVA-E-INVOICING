from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from . import config
from .db import Base, SessionLocal, engine
from .models import Company
from .routers import admin, auth, core, documents, finance

app = FastAPI(title="NOVA E-Invoicing API", version="1.0.0",
              description="Independent multi-tenant invoicing SaaS. "
                          "UBL XML generation only; no government submission.")

app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS,
                   allow_origin_regex=config.CORS_ORIGIN_REGEX or None,
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response


@app.middleware("http")
async def tenant_hostname(request: Request, call_next):
    """Resolve {slug}.<BASE_DOMAIN> to a tenant. Unknown workspace -> 404.
    Plain hosts (localhost, testserver, IPs) carry no tenant constraint."""
    host = (request.headers.get("host") or "").split(":")[0].lower()
    base = config.BASE_DOMAIN.lower()
    request.state.tenant_company_id = None
    if host.endswith("." + base):
        slug = host[: -(len(base) + 1)]
        if slug and "." not in slug and slug not in config.RESERVED_SLUGS:
            db = SessionLocal()
            try:
                company = db.query(Company).filter_by(slug=slug).first()
            finally:
                db.close()
            if not company:
                if request.url.path.startswith("/api/") and \
                        not request.url.path.startswith("/api/workspaces/"):
                    return JSONResponse({"detail": "Workspace not found"}, status_code=404)
            else:
                request.state.tenant_company_id = company.id
                request.state.tenant_slug = slug
    return await call_next(request)


@app.get("/health")
def health():
    """Readiness check: report healthy only when the database accepts queries."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    return {"status": "ok", "service": "nova-e-invoicing", "database": "ok"}


app.include_router(auth.router)
app.include_router(core.router)
app.include_router(documents.router)
app.include_router(finance.router)
app.include_router(admin.router)


def init_db():
    Base.metadata.create_all(bind=engine)


if __name__ == "__main__":
    import uvicorn
    init_db()
    uvicorn.run(app, host="0.0.0.0", port=8000)
