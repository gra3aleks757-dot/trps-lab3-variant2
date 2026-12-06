from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from main import app
from storage import engine

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
METHODS = {"get", "post", "patch", "delete"}


@pytest.fixture
def client():
    with TestClient(app) as service:
        yield service


def project(client):
    response = client.post("/projects", json={"name": "Library"})
    assert response.status_code == 201
    return response.json()["id"]


def upload(client, project_id, style, source):
    return client.post(
        f"/projects/{project_id}/models",
        json={"name": "Library UML", "format": style, "source": source},
    )


def test_openapi_and_health(client):
    assert client.get("/health").json() == {"status": "ok"}
    paths = client.get("/openapi.json").json()["paths"]
    assert "/health" not in paths
    assert sum(len(METHODS & ops.keys()) for ops in paths.values()) == 12


@pytest.mark.parametrize("style,suffix", [("plantuml", "puml"), ("xmi", "xmi")])
def test_import_validate_export(client, style, suffix):
    project_id = project(client)
    imported = upload(
        client, project_id, style, (EXAMPLES / f"library.{suffix}").read_text()
    )
    assert imported.status_code == 201
    model_id = imported.json()["id"]
    url = f"/models/{model_id}"
    assert client.post(f"{url}/export", json={"language": "python"}).status_code == 409
    report = client.post(f"{url}/validate").json()
    assert report == {"model_id": model_id, "valid": True, "issues": []}
    assert client.post(f"{url}/validate").json() == report

    response = client.post(f"{url}/export", json={"language": "python"})
    assert (
        response.status_code == 200
        and response.headers["content-type"] == "application/zip"
    )
    with ZipFile(BytesIO(response.content)) as archive:
        code = archive.read("model.py").decode()
        assert "class Book(Item):" in code and "def summary(self) -> str:" in code
        compile(code, "model.py", "exec")

    response = client.post(f"{url}/export", json={"language": "java"})
    assert response.status_code == 200
    with ZipFile(BytesIO(response.content)) as archive:
        assert set(archive.namelist()) == {"Item.java", "Book.java"}
        assert b"class Book extends Item" in archive.read("Book.java")
        assert b"public String summary()" in archive.read("Book.java")


def test_semantic_errors_block_export(client):
    project_id = project(client)
    source = "class A {\n  wrong: Missing\n}\nclass B\nA <|-- B\nB <|-- A"
    entry = upload(client, project_id, "plantuml", source).json()
    url = f"/models/{entry['id']}"
    response = client.post(f"{url}/validate")
    assert response.status_code == 200
    assert not response.json()["valid"]
    issues = response.json()["issues"]
    assert any("unknown type" in issue for issue in issues)
    assert any("inheritance cycle" in issue for issue in issues)
    assert client.post(f"{url}/export", json={"language": "java"}).status_code == 409


def test_bad_requests(client):
    project_id = project(client)
    assert client.post("/projects", json={"name": "   "}).status_code == 422
    assert client.get("/projects/-1").status_code == 404
    assert client.get("/models/-1").status_code == 404
    assert upload(client, project_id, "xmi", "<malformed").status_code == 422
    assert upload(client, project_id, "plantuml", "class A {").status_code == 422


def test_crud_and_storage(client):
    project_id = project(client)
    projects = "/projects"
    url = f"{projects}/{project_id}"
    assert client.patch(url, json={"name": "Renamed"}).json()["name"] == "Renamed"
    assert client.get(url).json()["name"] == "Renamed"
    assert project_id in {row["id"] for row in client.get(projects).json()}
    model_id = upload(client, project_id, "plantuml", "class A").json()["id"]
    model_url = f"/models/{model_id}"
    assert client.get(model_url).json()["project_id"] == project_id
    assert client.patch(model_url, json={"name": "Changed"}).json()["name"] == "Changed"
    engine.dispose()
    assert client.get(f"{url}/models").json()[0]["name"] == "Changed"
    assert client.post(f"{model_url}/validate").json()["valid"]
    assert client.delete(model_url).status_code == 204
    assert client.get(model_url).status_code == 404
    second = upload(client, project_id, "plantuml", "class B").json()["id"]
    assert client.delete(url).status_code == 204
    assert client.get(f"/models/{second}").status_code == 404
