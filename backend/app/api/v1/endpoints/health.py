from fastapi import APIRouter


router = APIRouter(tags=["health"])


@router.get("/health")
def read_health() -> dict[str, str]:
    return {"status": "healthy"}


@router.get("/readiness")
def read_readiness() -> dict[str, object]:
    return {
        "status": "initializing",
        "database": {
            "status": "not_configured",
            "detail": "Database readiness is implemented in a later phase.",
        },
    }
