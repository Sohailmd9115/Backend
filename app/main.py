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

