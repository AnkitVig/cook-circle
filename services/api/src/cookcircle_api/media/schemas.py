import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Purpose = Literal["avatar", "post", "recipe", "receipt", "chat"]


class UploadRequest(BaseModel):
    purpose: Purpose
    content_type: str = Field(max_length=100)
    byte_size: int = Field(gt=0)


class UploadTarget(BaseModel):
    """Where to send the bytes (D-130).

    Locally this is the API's own `PUT /v1/media/uploads/{id}` and needs the caller's bearer
    token (`auth: "bearer"`). A signed-URL provider can return its URL here with `auth: "none"`
    without changing the client contract.
    """

    method: Literal["PUT"] = "PUT"
    url: str
    headers: dict[str, str]
    auth: Literal["bearer", "none"]
    expires_at: datetime


class UploadCreated(BaseModel):
    id: uuid.UUID
    scan_state: str
    max_bytes: int
    upload: UploadTarget


class UploadAccepted(BaseModel):
    id: uuid.UUID
    scan_state: str


class VariantOut(BaseModel):
    size: int
    width: int
    height: int
    url: str


class MediaOut(BaseModel):
    id: uuid.UUID
    purpose: str
    content_type: str
    scan_state: str
    visibility: str
    width: int | None
    height: int | None
    created_at: datetime
    variants: list[VariantOut]
