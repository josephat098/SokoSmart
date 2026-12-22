# app/api/whatsapp.py
"""Meta WhatsApp Cloud API webhook.

Expects a GET for verification and a POST for incoming messages.
Configure your WhatsApp Business webhook URL to:
    https://<your-host>/api/webhook/whatsapp
"""
import os
import httpx
from fastapi import APIRouter, Request, HTTPException, Query
from app.agent.advisor_agent import run_agent

router = APIRouter(prefix="/api/webhook", tags=["whatsapp"])

WA_VERIFY_TOKEN = os.getenv("WA_VERIFY_TOKEN", "shamba_verify_123")
WA_ACCESS_TOKEN = os.getenv("WA_ACCESS_TOKEN", "")
WA_PHONE_ID     = os.getenv("WA_PHONE_ID", "")


@router.get("/whatsapp")
def verify(hub_mode: str = Query(alias="hub.mode"),
           hub_challenge: str = Query(alias="hub.challenge"),
           hub_verify_token: str = Query(alias="hub.verify_token")):
    if hub_mode == "subscribe" and hub_verify_token == WA_VERIFY_TOKEN:
        return int(hub_challenge)
    raise HTTPException(403, "verification failed")


@router.post("/whatsapp")
async def incoming(request: Request):
    data = await request.json()
    try:
        entry = data["entry"][0]
        change = entry["changes"][0]["value"]
        messages = change.get("messages")
        if not messages:
            return {"status": "ignored"}
        msg = messages[0]
        from_number = msg["from"]
        text = msg.get("text", {}).get("body", "")
    except (KeyError, IndexError):
        return {"status": "ignored"}

    result = run_agent(text)
    # Format for WhatsApp: bolding with *text*, bullets with • 
    reply = result["reply"][:4000]

    if WA_ACCESS_TOKEN and WA_PHONE_ID:
        url = f"https://graph.facebook.com/v20.0/{WA_PHONE_ID}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "to": from_number,
            "type": "text",
            "text": {"body": reply},
        }
        try:
            with httpx.Client(timeout=20) as c:
                c.post(url, headers={"Authorization": f"Bearer {WA_ACCESS_TOKEN}"},
                       json=payload)
        except Exception as e:
            print(f"WhatsApp send failed: {e}")

    return {"status": "ok", "reply": reply}