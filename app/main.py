import fastapi # type: ignore
from sqlalchemy import text # type: ignore
from sqlalchemy.orm import Session # type: ignore

from app.database.connection import get_db
from app.auth.router import router as auth_router
from app.companies.router import router as companies_router
from app.users.router import router as users_router
from app.jobs.router import router as jobs_router
from app.candidates.router import router as candidates_router
from app.interviews.router import router as interviews_router
from app.results.router import router as results_router
from app.dashboard.router import router as dashboard_router
from app.subscriptions.router import router as subscriptions_router
from app.billing.router import router as billing_router
from app.ai.router import router as ai_router
from app.notifications.router import router as notifications_router
from app.audit.router import router as audit_router
from app.analytics.router import router as analytics_router

app = fastapi.FastAPI(
    title="HireIQ Backend API",
    description="Core backend services for HireIQ",
    version="1.0.0"
)


# Register APIs
app.include_router(
    auth_router,
    prefix="/api/v1"
)
app.include_router(companies_router, prefix="/api/v1")
app.include_router(users_router, prefix="/api/v1")
app.include_router(jobs_router, prefix="/api/v1")
app.include_router(candidates_router, prefix="/api/v1")
app.include_router(interviews_router, prefix="/api/v1")
app.include_router(results_router, prefix="/api/v1")
app.include_router(dashboard_router, prefix="/api/v1")
app.include_router(subscriptions_router, prefix="/api/v1")
app.include_router(billing_router, prefix="/api/v1")
app.include_router(ai_router, prefix="/api/v1")
app.include_router(notifications_router, prefix="/api/v1")
app.include_router(audit_router, prefix="/api/v1")
app.include_router(analytics_router, prefix="/api/v1")
@app.get("/")
def root():
    return {
        "success": True,
        "message": "Welcome to HireIQ Backend"
    }


@app.get("/health")
def health():
    return {
        "success": True,
        "message": "HireIQ backend is running"
    }


@app.get("/db-check")
def database_check(db: Session = fastapi.Depends(get_db)):
    db.execute(text("SELECT 1"))

    return {
        "success": True,
        "message": "PostgreSQL connected successfully"
    }

