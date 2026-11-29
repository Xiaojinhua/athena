"""Pydantic schemas for Knowledge Bases, Documents, and Hybrid Retrieval."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class KnowledgeBaseCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str = ""
    embedding_model: str = "local-hash-128"
    chunk_size: int = Field(default=512, ge=64, le=4096)
    chunk_overlap: int = Field(default=64, ge=0, le=512)
    retrieval_config: dict[str, Any] = Field(default_factory=dict)


class KnowledgeBaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str
    embedding_model: str
    chunk_size: int
    chunk_overlap: int
    retrieval_config: dict[str, Any]
    created_at: datetime


class DocumentIngestRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1)
    metadata: dict[str, Any] = Field(default_factory=dict)


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kb_id: UUID
    filename: str
    content_hash: str
    status: str
    error_message: str | None
    chunk_count: int
    metadata_json: dict[str, Any]
    created_at: datetime


class RetrieveRequest(BaseModel):
    query: str = Field(min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)


class RetrievedChunk(BaseModel):
    chunk_id: UUID
    document_id: UUID
    kb_id: UUID
    chunk_index: int
    content: str
    score: float
    metadata: dict[str, Any]


class RetrieveResponse(BaseModel):
    query: str
    results: list[RetrievedChunk]
