# app/agent/advisor_agent.py
"""Agent loop using OpenAI-compatible chat-completions with tool calling."""
import json
import logging
from typing import Any
import httpx

from app.config import LLM_BASE_URL, LLM_API_KEY, LLM_MODEL
from app.agent.prompts import SYSTEM_PROMPT
from app.agent.tools import TOOL_SCHEMAS, TOOL_REGISTRY

log = logging.getLogger("advisor")
logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

MAX_STEPS = 5


def _call_llm(messages: list[dict]) -> dict:
    url = f"{LLM_BASE_URL.rstrip('/')}/chat/completions"
    headers = {"Authorization": f"Bearer {LLM_API_KEY}",
               "Content-Type": "application/json"}
    payload = {
        "model": LLM_MODEL,
        "messages": messages,
        "tools": TOOL_SCHEMAS,
        "tool_choice": "auto",
        "temperature": 0.2,
        "keep_alive": -1,
    }
    with httpx.Client(timeout=300.0) as client:
        r = client.post(url, headers=headers, json=payload)
        r.raise_for_status()
        return r.json()


def _execute_tool(tool_call: dict) -> dict:
    name = tool_call["function"]["name"]
    raw_args = tool_call["function"].get("arguments") or "{}"
    try:
        args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
    except json.JSONDecodeError:
        return {"error": f"Invalid JSON args for {name}: {raw_args}"}
    fn = TOOL_REGISTRY.get(name)
    if not fn:
        return {"error": f"Unknown tool: {name}"}
    log.info("🔧 tool=%s args=%s", name, args)
    try:
        result = fn(**args)
    except Exception as e:
        log.exception("Tool %s crashed", name)
        return {"error": f"Tool {name} failed: {e}"}
    log.info("✅ tool=%s result_keys=%s", name,
             list(result.keys()) if isinstance(result, dict) else type(result).__name__)
    return result


def run_agent(user_message: str, history: list[dict] | None = None,
              session_id: str | None = None) -> dict[str, Any]:
    """Run the agent loop. Returns {reply, steps, tool_trace}."""
    messages: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]
    if history:
        messages.extend(history)
    messages.append({"role": "user", "content": user_message})

    tool_trace: list[dict] = []

    for step in range(1, MAX_STEPS + 1):
        try:
            resp = _call_llm(messages)
        except Exception as e:
            log.exception("LLM call failed")
            return {"reply": f"⚠️ Could not reach the AI model: {e}",
                    "steps": step, "tool_trace": tool_trace}

        msg = resp["choices"][0]["message"]
        messages.append(msg)

        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            return {"reply": msg.get("content") or "(no reply)",
                    "steps": step, "tool_trace": tool_trace}

        for tc in tool_calls:
            result = _execute_tool(tc)
            tool_trace.append({
                "step": step,
                "tool": tc["function"]["name"],
                "args": tc["function"].get("arguments"),
            })
            messages.append({
                "role": "tool",
                "tool_call_id": tc["id"],
                "content": json.dumps(result, default=str),
            })

    return {
        "reply": ("I couldn't finish that analysis within my step limit. "
                  "Please ask a more specific question (e.g. one commodity + one market)."),
        "steps": MAX_STEPS,
        "tool_trace": tool_trace,
    }