from typing import Literal

from pydantic import BaseModel, Field


DietType = Literal["veg", "jain", "eggetarian", "nonveg"]


class EvalTokenRequest(BaseModel):
    diet: DietType
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(min_length=2, max_length=80)
    budget: int = Field(default=500, gt=0)


class UserProfileResponse(BaseModel):
    id: int
    diet: str
    allergens: list[str]
    city: str
    budget: int


class EvalTokenResponse(BaseModel):
    token: str
    access_token: str
    token_type: str = "bearer"
    user: UserProfileResponse