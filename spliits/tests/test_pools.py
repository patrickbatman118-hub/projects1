# tests/test_pools.py
import pytest
import json
def pool_payload(**overrides):
    payload = {
        "title": "Netflix family plan",
        "description": "Split monthly",
        "total_cost": 600,
        "max_members": 4,
        "category": "Entertainment",   
    }
    return payload | overrides

def error_fields(response):
    return {e["loc"][-1] for e in response.json()["detail"]}

def test_create_pool_requires_auth(client):
    r = client.post("/createpool", json=pool_payload())
    assert r.status_code == 401

@pytest.mark.parametrize("max_members", [0, 1, -5])
def test_create_pool_rejects_too_few_members(auth_client, max_members):
    r = auth_client.post("/createpool", json=pool_payload(max_members=max_members))
    assert r.status_code == 422
    assert error_fields(r) == {"max_members"}
    
    print(json.dumps(r.json(), indent=2, sort_keys=True))

@pytest.mark.parametrize("total_cost", [0, -10])
def test_create_pool_rejects_non_positive_cost(auth_client, total_cost):
    r = auth_client.post("/createpool", json=pool_payload(total_cost=total_cost))
    assert r.status_code == 422
    assert error_fields(r) == {"total_cost"}

def test_create_pool_rejects_garbage_token(client):
    r = client.post('/createpool', json=pool_payload(), headers={"Authorization": "Bearer garbage"})
    assert r.status_code == 401

def test_create_pool_rejects_forbidden_user_without_scopes(auth_client, current_user):
    current_user.scopes = ['']
    r = auth_client.post("/createpool", json=pool_payload())
    assert r.status_code == 403

from sqlalchemy import text

def test_db_session_points_at_test_database(db):
    assert db.execute(text("select current_database()")).scalar() == "spliits_test"

def test_create_pool_success(auth_client, db, current_user):
    r = auth_client.post("/createpool", json=pool_payload())
    assert r.status_code == 200
    print(json.dumps(r.json(), indent=2, sort_keys=True))
    data = r.json()
    assert data["title"] == "Netflix family plan"
    assert data["host_id"] == str(current_user.user_id)
    assert db.execute(text("select * from pools where pool_id = :pool_id"), {"pool_id": data["pool_id"]}).first() is not None
    assert db.execute(text("select * from pool_members where pool_id = :pool_id and user_id = :user_id"), {"pool_id": data["pool_id"], "user_id": current_user.user_id}).first() is not None
    assert db.execute(text("select role,status from pool_members where pool_id = :pool_id"), {"pool_id": data["pool_id"]}).first() == ("host", "accepted")


def test_create_pool_ignores_body_host_id(auth_client, user, make_user, db):
    other = make_user(name="Other User")          # second real user

    r = auth_client.post("/createpool",json=pool_payload(host_id=str(other.user_id)))

    print(json.dumps(r.json(), indent=2, sort_keys=True))
    assert r.status_code == 200
    assert r.json()["host_id"] == str(user.user_id)     

    row = db.execute(text("select host_id from pools where pool_id = :pool_id"), {"pool_id": r.json()["pool_id"]}).first()
    assert row is not None
    assert row.host_id == user.user_id  