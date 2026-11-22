"""Rooms can be placed in a building / wing / floor and moved between them."""
from tests.test_org_admin_access import client, headers, session_factory, world  # noqa: F401


def base(world):
    return f"/api/v1/organizations/{world['org']}"


def make_tree(client, world):
    h = headers(world["admin"])
    building = client.post(f"{base(world)}/buildings", json={"name": "Tower A"}, headers=h)
    assert building.status_code == 201, building.text
    bid = building.json()["id"]
    block = client.post(f"{base(world)}/buildings/{bid}/blocks", json={"name": "East wing"}, headers=h)
    assert block.status_code == 201, block.text
    floor = client.post(
        f"{base(world)}/buildings/{bid}/floors",
        json={"floor_number": 2, "floor_label": "Second", "block_id": block.json()["id"]},
        headers=h,
    )
    assert floor.status_code == 201, floor.text
    return bid, block.json()["id"], floor.json()["id"]


def test_create_space_on_floor_and_see_it_in_tree(client, world) -> None:
    bid, blk, fid = make_tree(client, world)
    h = headers(world["admin"])
    created = client.post(
        f"{base(world)}/spaces",
        json={"name": "Room 201", "room_type": "ACCOMMODATION", "capacity": 2, "floor_id": fid},
        headers=h,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert (body["building_id"], body["block_id"], body["floor_id"]) == (bid, blk, fid)

    tree = client.get(f"{base(world)}/buildings/{bid}/tree", headers=h)
    assert tree.status_code == 200
    assert "Room 201" in tree.text


def test_move_and_clear_location(client, world) -> None:
    bid, _blk, fid = make_tree(client, world)
    h = headers(world["admin"])
    room = world["room"]
    moved = client.patch(f"{base(world)}/spaces/{room}", json={"floor_id": fid}, headers=h)
    assert moved.status_code == 200, moved.text
    assert moved.json()["building_id"] == bid and moved.json()["floor_id"] == fid

    building_only = client.patch(f"{base(world)}/spaces/{room}", json={"building_id": bid}, headers=h)
    assert building_only.json()["floor_id"] is None and building_only.json()["building_id"] == bid

    cleared = client.patch(f"{base(world)}/spaces/{room}", json={"building_id": None}, headers=h)
    assert cleared.status_code == 200
    assert cleared.json()["building_id"] is None and cleared.json()["floor_id"] is None


def test_location_must_belong_to_the_organization(client, world) -> None:
    h = headers(world["admin"])
    other = headers(world["other_admin"])
    ob = client.post(f"/api/v1/organizations/{world['other']}/buildings", json={"name": "Elsewhere"}, headers=other)
    assert ob.status_code == 201
    of = client.post(
        f"/api/v1/organizations/{world['other']}/buildings/{ob.json()['id']}/floors",
        json={"floor_number": 1}, headers=other,
    )
    assert of.status_code == 201
    for payload in ({"floor_id": of.json()["id"]}, {"building_id": ob.json()["id"]}):
        response = client.patch(f"{base(world)}/spaces/{world['room']}", json=payload, headers=h)
        assert response.status_code == 422, (payload, response.text)
    assert client.patch(
        f"{base(world)}/spaces/{world['room']}", json={"floor_id": 1}, headers=headers(world["resident"])
    ).status_code in {403, 404}
