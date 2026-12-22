# app/api/chat.py
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.agent.advisor_agent import run_agent

router = APIRouter(prefix="/api", tags=["chat"])


class ChatIn(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)
    history: list[dict] | None = None
    session_id: str | None = None


class ChatOut(BaseModel):
    reply: str
    steps: int
    tool_trace: list[dict]


@router.post("/chat", response_model=ChatOut)
def chat(payload: ChatIn):
    if not payload.message.strip():
        raise HTTPException(400, "message cannot be empty")
    return run_agent(payload.message, payload.history, payload.session_id)