"""Programmes candidates belong to (docs/adr/0015)."""

from uuid import UUID

from pydantic import BaseModel, Field

PROGRAM_NAME_MAX = 120


class ProgramItem(BaseModel):
    id: UUID
    name: str


class ProgramInput(BaseModel):
    name: str = Field(min_length=1, max_length=PROGRAM_NAME_MAX)


class InstituteLookup(BaseModel):
    found: bool
    name: str | None
