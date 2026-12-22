
import math

from backend.app.models.commerce import Restaurant


# Mean coordinates of the 20 dataset restaurants in each city.
# Used only when the user has not supplied delivery coordinates.
CITY_CENTRES = {
    "bengaluru": (12.968014, 77.587095),
    "chennai": (13.068930, 80.274672),
    "delhi": (28.622484, 77.214566),
    "hyderabad": (17.389227, 78.480360),
    "mumbai": (19.058968, 72.878222),
    "pune": (18.511590, 73.874473),
}

AVERAGE_SPEED_KMPH = 25
ROAD_DISTANCE_FACTOR = 1.25


def haversine_distance_km(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> float:
    """Calculate straight-line distance between two coordinates."""

    earth_radius_km = 6371.0

    lat1, lon1, lat2, lon2 = map(
        math.radians, [lat1, lon1, lat2, lon2]
    )

    delta_lat = lat2 - lat1
    delta_lon = lon2 - lon1

    a = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1)
        * math.cos(lat2)
        * math.sin(delta_lon / 2) ** 2
    )

    return 2 * earth_radius_km * math.asin(math.sqrt(a))


def calculate_delivery_eta(
    restaurant: Restaurant,
    prep_minutes: int,
    delivery_lat: float | None = None,
    delivery_lng: float | None = None,
) -> dict:
    """
    ETA = preparation time + estimated road travel time.

    If delivery coordinates are unavailable, use the dataset
    city-centre fallback. Road distance is estimated using a
    1.25 multiplier over straight-line distance.
    """

    if (delivery_lat is None) != (delivery_lng is None):
        raise ValueError(
            "Both delivery latitude and longitude must be provided."
        )

    if delivery_lat is None:
        centre = CITY_CENTRES.get(restaurant.city.strip().lower())

        if centre is None:
            raise ValueError(
                f"No fallback coordinates for {restaurant.city}."
            )

        delivery_lat, delivery_lng = centre
        location_source = "city_centre_fallback"
    else:
        location_source = "delivery_coordinates"

    straight_distance = haversine_distance_km(
        restaurant.lat,
        restaurant.lng,
        delivery_lat,
        delivery_lng,
    )

    road_distance = straight_distance * ROAD_DISTANCE_FACTOR

    travel_minutes = math.ceil(
        (road_distance / AVERAGE_SPEED_KMPH) * 60
    )

    total_eta = prep_minutes + travel_minutes

    return {
        "distance_km": round(road_distance, 2),
        "prep_minutes": prep_minutes,
        "travel_minutes": travel_minutes,
        "delivery_eta_minutes": total_eta,
        "location_source": location_source,
    }
