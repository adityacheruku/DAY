from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from day_backend.main import app


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as active_client:
        yield active_client


def test_healthz_serves_exact_json_after_lifespan_startup(client: TestClient) -> None:
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["content-type"].split(";")[0] == "application/json"


def test_healthz_rejects_unsupported_method(client: TestClient) -> None:
    response = client.post("/healthz")

    assert response.status_code == 405
    assert {method.strip() for method in response.headers["allow"].split(",")} == {
        "GET"
    }


@pytest.mark.parametrize(
    "path", ["/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"]
)
def test_runtime_documentation_routes_are_disabled(
    client: TestClient, path: str
) -> None:
    assert client.get(path).status_code == 404


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", "/v1/plans"), ("POST", "/v1/auth/google"), ("GET", "/v1/me")],
)
def test_product_routes_are_absent(
    client: TestClient, method: str, path: str
) -> None:
    assert client.request(method, path).status_code == 404


def test_generated_schema_contains_only_operational_health() -> None:
    schema = app.openapi()

    assert set(schema["paths"]) == {"/healthz"}
    assert set(schema["paths"]["/healthz"]) == {"get"}
