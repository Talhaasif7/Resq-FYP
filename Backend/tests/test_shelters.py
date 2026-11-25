import pytest

from app.services.geo import distance_km
from app.services.auth_provider import CurrentUser, get_current_user

# Real Lahore / Islamabad reference points.
LIBERTY = (31.5107, 74.3440)
DATA_DARBAR = (31.5822, 74.3075)
SHAHDARA = (31.6216, 74.2830)
ISLAMABAD = (33.6844, 73.0479)


def shelter(name="Model Town Relief Camp", position=LIBERTY, **extra):
    return {"name": name, "nameUr": "ریلیف کیمپ", "city": "Lahore", "cityUr": "لاہور",
            "address": "Main Boulevard, Gulberg III", "latitude": position[0], "longitude": position[1],
            "capacity": 200, "occupancy": 40, "phone": "+92 42 99231100", "facilities": ["Water", "First aid"], **extra}


@pytest.fixture
def admin(app):
    user = CurrentUser(id="admin-fixture", app_metadata={"role": "admin"})
    app.dependency_overrides[get_current_user] = lambda: user
    return user


def test_distance_matches_known_lahore_islamabad_great_circle():
    assert 265 < distance_km(*LIBERTY, *ISLAMABAD) < 275


def test_admin_creates_updates_and_deactivates_shelters(client, admin):
    created = client.post("/api/v1/admin/shelters", json=shelter())
    assert created.status_code == 201
    record = created.json()
    assert record["active"] and record["facilities"] == ["Water", "First aid"]
    assert [item["id"] for item in client.get("/verify/shelters").json()] == [record["id"]]
    assert "active" not in client.get("/verify/shelters").json()[0]

    updated = client.post(f"/api/v1/admin/shelters/{record['id']}", json=shelter(capacity=300, occupancy=299))
    assert updated.status_code == 200 and updated.json()["capacity"] == 300

    occupancy = client.post(f"/api/v1/admin/shelters/{record['id']}/occupancy", json={"occupancy": 120})
    assert occupancy.status_code == 200 and occupancy.json()["occupancy"] == 120 and occupancy.json()["capacity"] == 300
    assert client.post(f"/api/v1/admin/shelters/{record['id']}/occupancy", json={"occupancy": 301}).status_code == 422

    assert client.post(f"/api/v1/admin/shelters/{record['id']}", json=shelter(active=False)).status_code == 200
    assert client.get("/verify/shelters").json() == []
    assert [item["active"] for item in client.get("/api/v1/admin/shelters").json()] == [False]


def test_unknown_shelter_returns_404(client, admin):
    missing = "00000000-0000-4000-8000-000000000000"
    assert client.post(f"/api/v1/admin/shelters/{missing}", json=shelter()).status_code == 404
    assert client.post(f"/api/v1/admin/shelters/{missing}/occupancy", json={"occupancy": 1}).status_code == 404


@pytest.mark.parametrize("change", [{"occupancy": 201}, {"latitude": 40.0}, {"phone": "call 1122 now"},
                                    {"facilities": ["x" * 41]}, {"unexpected": True}, {"capacity": 0}])
def test_shelter_input_is_validated(client, admin, change):
    assert client.post("/api/v1/admin/shelters", json=shelter(**change)).status_code == 422


def test_non_admins_cannot_manage_shelters(client, volunteer):
    assert client.get("/api/v1/admin/shelters").status_code == 403
    assert client.post("/api/v1/admin/shelters", json=shelter()).status_code == 403


def test_nearby_search_sorts_by_distance_and_expands_radius(client, admin):
    for name, position in (("Shahdara Camp", SHAHDARA), ("Data Darbar Hall", DATA_DARBAR), ("Islamabad Centre", ISLAMABAD)):
        assert client.post("/api/v1/admin/shelters", json=shelter(name, position)).status_code == 201

    near = client.get("/verify/shelters/nearby", params={"lat": LIBERTY[0], "lng": LIBERTY[1]})
    assert near.headers["cache-control"] == "no-store"
    body = near.json()
    assert body["radiusKm"] == 20 and not body["expanded"]
    assert [item["name"] for item in body["shelters"]] == ["Data Darbar Hall", "Shahdara Camp"]
    assert body["shelters"][0]["distanceKm"] < body["shelters"][1]["distanceKm"]

    # Gujranwala: no Lahore shelter within 20 km, both within 100 km.
    far = client.get("/verify/shelters/nearby", params={"lat": 32.1877, "lng": 74.1945}).json()
    assert far["expanded"] and far["radiusKm"] == 100
    assert [item["name"] for item in far["shelters"]] == ["Shahdara Camp", "Data Darbar Hall"]

    # Karachi: nothing within 100 km.
    assert client.get("/verify/shelters/nearby", params={"lat": 24.86, "lng": 67.01}).json() == {
        "radiusKm": 100, "expanded": True, "shelters": []}


def test_nearby_rejects_coordinates_outside_pakistan(client):
    assert client.get("/verify/shelters/nearby", params={"lat": 51.5, "lng": -0.1}).status_code == 422
