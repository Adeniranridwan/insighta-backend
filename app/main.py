from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import os

from app.database import engine
from app.models import Base
from app.routes import profiles
from app.auth.router import router as auth_router
from app.middleware.rate_limit import RateLimitMiddleware, ApiVersionMiddleware

# Create all tables
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Insighta Labs+ API",
    version="1.0.0",
    description="Profile Intelligence System — Stage 3",
)

# ── Middleware (order matters: outermost runs first) ──────────────────────────
app.add_middleware(RateLimitMiddleware)
app.add_middleware(ApiVersionMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ───────────────────────────────────────────────────────────────────
app.include_router(auth_router)                        # /auth/*  (no version header needed)
app.include_router(profiles.router, prefix="/api")     # /api/profiles/*


# ── Health check ──────────────────────────────────────────────────────────────
@app.get("/health")
def health():
    return {"status": "ok", "version": "1.0.0"}


# ── Global error handler ──────────────────────────────────────────────────────
@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"status": "error", "message": str(exc)},
    )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", 8000))
    )
