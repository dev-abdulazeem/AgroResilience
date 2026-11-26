from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.db import get_db
from app.models.user import TokenPair, User, UserLogin, UserRegister
from app.services.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])
bearer = HTTPBearer(auto_error=False)


def user_doc_to_model(doc: dict) -> User:
    doc["id"] = str(doc.pop("_id"))
    return User(**doc)


async def get_current_user_id(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> str:
    """JWT dependency used by protected routes (e.g. farms router)."""
    if credentials is None:
        raise HTTPException(status_code=401, detail="Missing Authorization header")
    user_id = decode_token(credentials.credentials, expected_type="access")
    if user_id is None:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return user_id


@router.post("/register", status_code=201)
async def register(payload: UserRegister):
    db = get_db()

    if not payload.agreed_terms:
        raise HTTPException(status_code=422, detail="You must agree to the Terms and Privacy Policy")

    # Email + phone must be unique
    existing = await db.users.find_one({
        "$or": [
            {"email": payload.email.lower()},
            *([{"phone": payload.phone}] if payload.phone else []),
        ]
    })
    if existing:
        field = "email" if existing.get("email") == payload.email.lower() else "phone"
        raise HTTPException(status_code=409, detail=f"An account with this {field} already exists")

    now = datetime.now(timezone.utc)
    doc = {
        "full_name": payload.full_name,
        "phone": payload.phone,
        "email": payload.email.lower(),
        "password_hash": hash_password(payload.password),
        "role": payload.role,
        "farm_state": payload.farm_state,
        "agreed_terms": payload.agreed_terms,
        "agreed_at": now,
        "created_at": now,
    }
    inserted = await db.users.insert_one(doc)
    doc["_id"] = inserted.inserted_id
    user = user_doc_to_model(doc)

    return {
        "user": user,
        "tokens": TokenPair(
            access_token=create_access_token(user.id),
            refresh_token=create_refresh_token(user.id),
        ),
    }


@router.post("/login")
async def login(payload: UserLogin):
    db = get_db()
    identifier = payload.identifier.strip()

    doc = await db.users.find_one({
        "$or": [
            {"email": identifier.lower()},
            {"phone": identifier},
        ]
    })
    if not doc or not verify_password(payload.password, doc["password_hash"]):
        raise HTTPException(status_code=401, detail="Incorrect email/phone or password")

    user = user_doc_to_model(doc)
    return {
        "user": user,
        "tokens": TokenPair(
            access_token=create_access_token(user.id, keep_signed_in=payload.keep_signed_in),
            refresh_token=create_refresh_token(user.id),
        ),
    }


@router.post("/refresh")
async def refresh(payload: dict):
    """Body: {"refresh_token": "..."} → new access token."""
    refresh_token = payload.get("refresh_token", "")
    user_id = decode_token(refresh_token, expected_type="refresh")
    if user_id is None:
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token")

    db = get_db()
    doc = await db.users.find_one({"_id": user_id}) if False else None
    # user_id from JWT is the hex string; users are stored with ObjectId
    from bson import ObjectId
    if not ObjectId.is_valid(user_id):
        raise HTTPException(status_code=401, detail="Invalid refresh token")
    doc = await db.users.find_one({"_id": ObjectId(user_id)})
    if not doc:
        raise HTTPException(status_code=401, detail="User no longer exists")

    return {
        "access_token": create_access_token(user_id),
        "token_type": "bearer",
    }


@router.get("/me")
async def me(user_id: str = Depends(get_current_user_id)):
    from bson import ObjectId
    db = get_db()
    if not ObjectId.is_valid(user_id):
        raise HTTPException(status_code=401, detail="Invalid token")
    doc = await db.users.find_one({"_id": ObjectId(user_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="User not found")
    return user_doc_to_model(doc)