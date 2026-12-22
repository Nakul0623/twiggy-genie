
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models.commerce import User
from backend.app.security.dependencies import get_current_user
from backend.app.services.catalog import (
    search_restaurants,
    get_restaurant_menu
)

router = APIRouter(
    prefix="/api/restaurants",
    tags=["Restaurants"]
)


@router.get("/search")
def search_restaurants_api(
    query: str | None = None,
    cuisine: str | None = None,
    min_rating: float = Query(default=0, ge=0, le=5),
    open_only: bool = True,
    max_delivery_eta: int | None = Query(
        default=None,
        ge=1,
        le=300
    ),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    results = search_restaurants(
        db=db,
        user=current_user,
        query=query,
        cuisine=cuisine,
        min_rating=min_rating,
        open_only=open_only,
        max_delivery_eta=max_delivery_eta
    )

    return {
        "city": current_user.city,
        "count": len(results),
        "restaurants": results
    }


@router.get("/{restaurant_id}/menu")
def restaurant_menu_api(
    restaurant_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    menu = get_restaurant_menu(
        db=db,
        restaurant_id=restaurant_id,
        user=current_user
    )

    if menu is None:
        raise HTTPException(
            status_code=404,
            detail="Restaurant not found in your city"
        )

    return menu
