"""Database mapping for projects and immutable UML source revisions."""

import os
from collections.abc import Iterator

from sqlalchemy import ForeignKey, String, Text, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+psycopg://uml:uml@localhost:5432/uml"
)
engine = create_engine(DATABASE_URL, pool_pre_ping=True)

if engine.dialect.name == "sqlite":

    @event.listens_for(engine, "connect")
    def sqlite_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    models: Mapped[list["Model"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, back_populates="project"
    )


class Model(Base):
    __tablename__ = "models"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    format: Mapped[str] = mapped_column(String(12))
    source: Mapped[str] = mapped_column(Text)
    project: Mapped[Project] = relationship(back_populates="models")
    report: Mapped["Validation | None"] = relationship(
        cascade="all, delete-orphan", passive_deletes=True
    )


class Validation(Base):
    __tablename__ = "validations"

    model_id: Mapped[int] = mapped_column(
        ForeignKey("models.id", ondelete="CASCADE"), primary_key=True
    )
    valid: Mapped[bool]
    details: Mapped[str] = mapped_column(Text)


def database() -> Iterator[Session]:
    with Session(engine, expire_on_commit=False) as session:
        yield session
