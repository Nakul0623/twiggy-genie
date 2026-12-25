
import secrets
from uuid import uuid4
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models.commerce import User
from backend.app.schemas.user import (
    EvalTokenRequest,
    EvalTokenResponse,
    UserProfileResponse
)
from backend.app.security.auth import (
    hash_password,
    verify_password,
    create_access_token
)
from backend.app.security.dependencies import get_current_user


# Existing evaluation API
router = APIRouter(prefix="/api/eval", tags=["Authentication"])

# New signup/login API
auth_router = APIRouter(prefix="/api/auth", tags=["Authentication"])


DietType = Literal["veg", "jain", "eggetarian", "nonveg"]


class SignupRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    city: str = Field(min_length=2, max_length=80)
    diet: DietType = "veg"
    allergens: list[str] = Field(default_factory=list)
    default_budget: int = Field(default=500, gt=0)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


@auth_router.post("/signup")
def signup(
    data: SignupRequest,
    db: Session = Depends(get_db)
):
    email = str(data.email).strip().lower()

    existing_user = db.query(User).filter(
        User.email == email
    ).first()

    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists."
        )

    user = User(
        email=email,
        password_hash=hash_password(data.password),
        name=data.name.strip(),
        city=data.city.strip(),
        diet=data.diet,
        allergens=[
            allergen.strip().lower()
            for allergen in data.allergens
            if allergen.strip()
        ],
        default_budget=data.default_budget,
        is_active=True
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id)

    return {
        "success": True,
        "message": "Account created successfully.",
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "city": user.city,
            "diet": user.diet,
            "allergens": user.allergens,
            "budget": user.default_budget
        }
    }


@auth_router.post("/login")
def login(
    data: LoginRequest,
    db: Session = Depends(get_db)
):
    email = str(data.email).strip().lower()

    user = db.query(User).filter(
        User.email == email
    ).first()

    if (
        user is None
        or not user.is_active
        or not verify_password(data.password, user.password_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password."
        )

    token = create_access_token(user.id)

    return {
        "success": True,
        "message": "Login successful.",
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "city": user.city,
            "diet": user.diet,
            "allergens": user.allergens,
            "budget": user.default_budget
        }
    }


@router.post("/token", response_model=EvalTokenResponse)
def create_eval_token(
    profile: EvalTokenRequest,
    db: Session = Depends(get_db)
):
    # Create a completely new user for every evaluation request.
    user = User(
        email=f"eval-{uuid4().hex}@twiggy.local",
        password_hash=hash_password(secrets.token_urlsafe(32)),
        name="Evaluation User",
        city=profile.city.strip(),
        diet=profile.diet,
        allergens=[
            allergen.strip().lower()
            for allergen in profile.allergens
            if allergen.strip()
        ],
        default_budget=profile.budget
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id)

    return EvalTokenResponse(
        token=token,
        access_token=token,
        user=UserProfileResponse(
            id=user.id,
            diet=user.diet,
            allergens=user.allergens,
            city=user.city,
            budget=user.default_budget
        )
    )


@router.get("/profile/me")
def get_my_profile(
    current_user: User = Depends(get_current_user)
):
    return {
        "id": current_user.id,
        "name": current_user.name,
        "email": current_user.email,
        "diet": current_user.diet,
        "allergens": current_user.allergens,
        "city": current_user.city,
        "budget": current_user.default_budget
    }
