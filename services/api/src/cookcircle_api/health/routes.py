from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: str


@router.get("/v1/health", operation_id="getHealth")
async def health() -> HealthResponse:
    return HealthResponse(status="ok")
