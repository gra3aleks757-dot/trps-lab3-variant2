"""REST interface for importing, validating and exporting UML class models."""

import json
from contextlib import asynccontextmanager
from io import BytesIO
from typing import Annotated, Literal
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import Depends, FastAPI, HTTPException, Response
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from storage import Base, Model, Project, Validation, database, engine
from uml import generate, import_model, validate

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]
Source = Annotated[str, StringConstraints(min_length=1, max_length=50_000)]
Db = Annotated[Session, Depends(database)]


class Rename(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name


class Import(Rename):
    format: Literal["plantuml", "xmi"]
    source: Source


class ProjectView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str


class ModelView(ProjectView):
    project_id: int
    format: str


class Report(BaseModel):
    model_id: int
    valid: bool
    issues: list[str]


class Export(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: Literal["python", "java"]


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="UML Code Generator — Lab 3", lifespan=lifespan)


def find(db: Session, entity, item_id: int):
    result = db.get(entity, item_id)
    if result is None:
        raise HTTPException(404, "Resource not found")
    return result


@app.get("/health", include_in_schema=False)
def health(db: Db):
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.post("/projects", response_model=ProjectView, status_code=201)
def create_project(body: Rename, db: Db):
    project = Project(name=body.name)
    db.add(project)
    db.commit()
    return project


@app.get("/projects", response_model=list[ProjectView])
def list_projects(db: Db):
    return db.scalars(select(Project).order_by(Project.id)).all()


@app.get("/projects/{project_id}", response_model=ProjectView)
def get_project(project_id: int, db: Db):
    return find(db, Project, project_id)


@app.patch("/projects/{project_id}", response_model=ProjectView)
def rename_project(project_id: int, body: Rename, db: Db):
    project = find(db, Project, project_id)
    project.name = body.name
    db.commit()
    return project


@app.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: int, db: Db):
    db.delete(find(db, Project, project_id))
    db.commit()


@app.post("/projects/{project_id}/models", response_model=ModelView, status_code=201)
def create_model(project_id: int, body: Import, db: Db):
    project = find(db, Project, project_id)
    try:
        import_model(body.source, body.format)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    model = Model(project=project, **body.model_dump())
    db.add(model)
    db.commit()
    return model


@app.get("/projects/{project_id}/models", response_model=list[ModelView])
def list_models(project_id: int, db: Db):
    find(db, Project, project_id)
    return db.scalars(
        select(Model).where(Model.project_id == project_id).order_by(Model.id)
    ).all()


@app.get("/models/{model_id}", response_model=ModelView)
def get_model(model_id: int, db: Db):
    return find(db, Model, model_id)


@app.patch("/models/{model_id}", response_model=ModelView)
def rename_model(model_id: int, body: Rename, db: Db):
    model = find(db, Model, model_id)
    model.name = body.name
    db.commit()
    return model


@app.delete("/models/{model_id}", status_code=204)
def delete_model(model_id: int, db: Db):
    db.delete(find(db, Model, model_id))
    db.commit()


@app.post("/models/{model_id}/validate", response_model=Report)
def validate_model(model_id: int, db: Db):
    model = db.scalar(select(Model).where(Model.id == model_id).with_for_update())
    if model is None:
        raise HTTPException(404, "Resource not found")
    issues = validate(import_model(model.source, model.format))
    report = model.report or Validation(model_id=model.id)
    report.valid = not issues
    report.details = json.dumps(issues)
    model.report = report
    db.commit()
    return Report(model_id=model.id, valid=report.valid, issues=issues)


@app.post(
    "/models/{model_id}/export",
    response_class=Response,
    responses={
        200: {
            "content": {
                "application/zip": {"schema": {"type": "string", "format": "binary"}}
            }
        }
    },
)
def export_model(model_id: int, body: Export, db: Db):
    model = find(db, Model, model_id)
    if model.report is None or not model.report.valid:
        raise HTTPException(409, "Validate this model successfully before export")
    try:
        files = generate(import_model(model.source, model.format), body.language)
    except ValueError as error:
        raise HTTPException(409, str(error)) from error
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        for name, source in files.items():
            archive.writestr(name, source)
    return Response(
        buffer.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="model-{model_id}.zip"'},
    )
