"""Pydantic schemas and domain models for Cozy Corner."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

MessageRole = Literal["user", "assistant", "system"]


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


class MessageCreate(BaseModel):
    role: MessageRole = Field(..., description="Message role: user, assistant, or system")
    content: str = Field(..., min_length=1, description="Message text content")


class MessageResponse(BaseModel):
    id: str = Field(..., description="Unique message UUID")
    conversation_id: str = Field(..., description="Owning conversation UUID")
    role: str = Field(..., description="Message role")
    content: str = Field(..., description="Message text content")
    created_at: str = Field(..., description="Creation timestamp in ISO-8601 UTC")
    updated_at: str = Field(..., description="Last update timestamp in ISO-8601 UTC")
