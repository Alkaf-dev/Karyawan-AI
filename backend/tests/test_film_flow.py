from __future__ import annotations


def _make_series(client, owner_headers, business, title="Sirah"):
    return client.post(
        "/api/v1/films/series",
        headers=owner_headers,
        json={"business_id": business["id"], "title": title},
    )


def test_new_series_has_the_frame_characters(client, owner_headers, business, other_user):
    from app.services.film_service import DEFAULT_STYLE

    response = _make_series(client, owner_headers, business)
    assert response.status_code in (200, 201), response.text
    body = response.json()
    assert [c["key"] for c in body["characters"]] == ["UMAR", "KAKEK"]
    assert all(c["kind"] == "frame" for c in body["characters"])
    assert body["style"] == DEFAULT_STYLE
    assert body["plan_status"] == "none"

    listing = client.get(f"/api/v1/films/series?business_id={business['id']}", headers=owner_headers)
    assert listing.status_code == 200
    assert listing.json()[0]["episodes"] == []

    denied = client.get(
        f"/api/v1/films/series?business_id={business['id']}", headers=other_user["headers"]
    )
    assert denied.status_code in (403, 404)
    denied_post = client.post(
        "/api/v1/films/series",
        headers=other_user["headers"],
        json={"business_id": business["id"], "title": "x"},
    )
    assert denied_post.status_code in (403, 404)


def test_character_key_must_be_unique_per_series(client, owner_headers, business):
    series = _make_series(client, owner_headers, business).json()
    url = f"/api/v1/films/series/{series['id']}/characters"
    ok = client.post(
        url, headers=owner_headers,
        json={"key": "PEDAGANG", "name": "Pedagang", "kind": "ordinary", "description": "man"},
    )
    assert ok.status_code in (200, 201), ok.text
    dup = client.post(
        url, headers=owner_headers,
        json={"key": "UMAR", "name": "Umar 2", "kind": "ordinary", "description": "boy"},
    )
    assert dup.status_code == 422


def test_forbidden_names_cannot_be_added_as_characters(client, owner_headers, business):
    series = _make_series(client, owner_headers, business).json()
    url = f"/api/v1/films/series/{series['id']}/characters"
    for body in (
        {"key": "NABI_IBRAHIM", "name": "Tokoh", "kind": "companion", "description": "man"},
        {"key": "TOKOH", "name": "Ismail", "kind": "companion", "description": "man"},
        {"key": "TOKOH", "name": "Tokoh", "kind": "companion", "description": "the Prophet Muhammad in white"},
    ):
        assert client.post(url, headers=owner_headers, json=body).status_code == 422
