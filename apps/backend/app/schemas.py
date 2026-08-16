"""Pydantic schemas and domain models for Cozy Corner."""

from __future__ import annotations

from pydantic import BaseModel, Field


class WorkspaceCreate(BaseModel):
    name: str = Field(..., min_length=1, description="Workspace display name")


class WorkspaceResponse(BaseModel):
    id: str = Field(..., description="Unique workspace UUID")
    name: str = Field(..., description="Workspace display name")
    created_at: str = Field(..., description="Creation timestamp in ISO-8601 UTC")
    updated_at: str = Field(..., description="Last update timestamp in ISO-8601 UTC")


class ConversationCreate(BaseModel):
    title: str = Field(..., min_length=1, description="Conversation display title")


class ConversationResponse(BaseModel):
    id: str = Field(..., description="Unique conversation UUID")
    workspace_id: str = Field(..., description="Owning workspace UUID")
    title: str = Field(..., description="Conversation display title")
    created_at: str = Field(..., description="Creation timestamp in ISO-8601 UTC")
    updated_at: str = Field(..., description="Last update timestamp in ISO-8601 UTC")
