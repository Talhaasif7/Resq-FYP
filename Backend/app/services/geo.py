"""Small geodesy helpers shared by shelters, duplicates and SOS."""
import math


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance; within 0.5% of PostGIS geography at these ranges."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((phi2 - phi1) / 2) ** 2
         + math.cos(phi1) * math.cos(phi2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2)
    return 6371.0088 * 2 * math.asin(math.sqrt(a))
