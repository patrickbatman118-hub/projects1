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