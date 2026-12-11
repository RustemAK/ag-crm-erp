from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class AIChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, max_length=120)


class AIChatResponse(BaseModel):
    session_id: str
    reply: str
    paused: bool = False
    ai_enabled: bool = True
    lead_created: bool = False
    deal_id: UUID | None = None
    deal_number: str | None = None
    counterparty_id: UUID | None = None
    object_id: UUID | None = None


class AISessionActionRequest(BaseModel):
    session_id: str | None = Field(default=None, max_length=120)


class AISessionActionResponse(BaseModel):
    session_id: str
    status: str


class AIAssistantRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, max_length=120)
    lang: Literal["ru", "kk"] | None = None


class AIAssistantResponse(BaseModel):
    session_id: str
    reply: str
    lang: Literal["ru", "kk"] = "ru"
    ai_enabled: bool = True
    tools_used: list[str] = Field(default_factory=list)
    available_tools: list[str] = Field(default_factory=list)
