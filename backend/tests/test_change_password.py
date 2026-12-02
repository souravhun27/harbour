"""Changing your password while signed in."""

from tests.test_invitations import PASSWORD, bearer, client, session_factory, world  # noqa: F401


def change(client, headers, current, new):
    return client.post(
        "/api/v1/auth/change-password",
        json={"current_password": current, "new_password": new},
        headers=headers,
    )


def test_change_password_signs_out_other_devices_and_keeps_this_one(client, world):
    signed_in = client.post("/api/v1/auth/login", json={"email": "resident@example.test", "password": PASSWORD})
    old_session = {"Authorization": "Bearer " + signed_in.json()["access_token"]}
    response = change(client, old_session, PASSWORD, "a-brand-new-password-42")
    assert response.status_code == 200
    fresh = {"Authorization": "Bearer " + response.json()["access_token"]}

    assert client.get("/api/v1/auth/me", headers=fresh).status_code == 200
    assert client.get("/api/v1/auth/me", headers=old_session).status_code == 401
    login = client.post("/api/v1/auth/login", json={"email": "resident@example.test", "password": "a-brand-new-password-42"})
    assert login.status_code == 200
    assert client.post("/api/v1/auth/login", json={"email": "resident@example.test", "password": PASSWORD}).status_code == 401


def test_wrong_current_password_or_weak_new_one_is_refused(client, world):
    headers = bearer(world["resident"])
    wrong = change(client, headers, "not-my-password", "a-brand-new-password-42")
    assert wrong.status_code == 400
    assert wrong.json()["detail"] == "Your current password is incorrect."
    assert change(client, headers, PASSWORD, "short").status_code == 422
    assert change(client, headers, PASSWORD, PASSWORD).status_code == 400
    assert client.post("/api/v1/auth/change-password", json={"current_password": PASSWORD, "new_password": "x" * 20}).status_code == 401
