"""Check a live instance and optionally save generated Python and Java samples."""

import json
import sys
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8083"
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else None


def request(path, status, payload=None):
    if payload is None:
        query = Request(BASE + path)
    else:
        query = Request(
            BASE + path,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
    try:
        response = urlopen(query, timeout=10)
    except HTTPError as error:
        response = error
    with response:
        assert response.status == status, (path, response.status, response.read())
        body = response.read()
        if response.headers.get_content_type() == "application/json":
            return json.loads(body)
        return body


assert request("/health", 200) == {"status": "ok"}
paths = request("/openapi.json", 200)["paths"]
assert (
    sum(len({"get", "post", "patch", "delete"} & ops.keys()) for ops in paths.values())
    == 12
)
project = request("/projects", 201, {"name": "Library"})
example = Path(__file__).resolve().parents[1] / "examples" / "library.puml"
model = request(
    f"/projects/{project['id']}/models",
    201,
    {"name": "Library UML", "format": "plantuml", "source": example.read_text()},
)
route = f"/models/{model['id']}"
request(f"{route}/export", 409, {"language": "python"})
report = request(f"{route}/validate", 200, {})
assert report["valid"] and not report["issues"]
for language, expected in [
    ("python", {"model.py"}),
    ("java", {"Item.java", "Book.java"}),
]:
    data = request(f"{route}/export", 200, {"language": language})
    with ZipFile(BytesIO(data)) as archive:
        assert set(archive.namelist()) == expected
        if language == "python":
            compile(archive.read("model.py"), "model.py", "exec")
        if OUT is not None:
            OUT.mkdir(parents=True, exist_ok=True)
            for name in sorted(expected):
                (OUT / name).write_bytes(archive.read(name))
    print(language, ", ".join(sorted(expected)))

print(
    "HTTP OK: 12 operations, import 201, export before validation 409, validation 200, export 200"
)
