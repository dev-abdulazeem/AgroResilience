from datetime import datetime, timezone

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UserRole(str):
    # kept as plain str values for flexibility; the UI has "I AM A" = Farmer
    FARMER = "farmer"
    AGRONOMIST = "agronomist"
    ADMIN = "admin"


class UserRegister(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=20)
    email: str = Field(min_length=5, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    role: str = Field(default=UserRole.FARMER)
    farm_state: str | None = Field(default=None, max_length=60)
    agreed_terms: bool


class UserLogin(BaseModel):
    identifier: str  # email or phone
    password: str
    keep_signed_in: bool = False


class User(BaseModel):
    id: str
    full_name: str
    phone: str | None = None
    email: str
    role: str
    farm_state: str | None = None
    agreed_terms: bool
    agreed_at: datetime
    created_at: datetime = Field(default_factory=utcnow)


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"