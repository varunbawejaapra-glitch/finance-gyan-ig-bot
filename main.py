import json
import os
import random
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv
from fastapi import FastAPI, Request, Response

load_dotenv()

app = FastAPI(title="Finance Gyan - Free Instagram Comment & DM Automation")

VERIFY_TOKEN = os.getenv("META_VERIFY_TOKEN", "my_secret_verify_token")
ACCESS_TOKEN = os.getenv("META_ACCESS_TOKEN", "")
GRAPH_API_VERSION = "v21.0"
RULES_FILE = Path(__file__).parent / "rules.json"


def load_rules() -> list[dict[str, Any]]:
    """Load keyword trigger rules from rules.json."""
    if not RULES_FILE.exists():
        return []
    with open(RULES_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def pick_message(rule: dict[str, Any], list_key: str, single_key: str, username: str) -> str:
    """Pick a random message variation if a list is provided, otherwise use the single string."""
    options = rule.get(list_key)
    if isinstance(options, list) and options:
        template = random.choice(options)
    else:
        template = rule.get(single_key, "")
    return template.replace("{username}", username)


def reply_to_comment(comment_id: str, message: str) -> dict:
    """Post a public reply directly under the user's comment."""
    url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{comment_id}/replies"
    headers = {"Authorization": f"Bearer {ACCESS_TOKEN}"}
    payload = {"message": message}
    resp = requests.post(url, json=payload, headers=headers, timeout=10)
    return resp.json()


def send_private_dm(ig_account_id: str, comment_id: str, message: str) -> dict:
    """Send a Private Reply (DM) triggered by a comment using Meta's Private Replies API."""
    url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{ig_account_id}/messages"
    headers = {"Authorization": f"Bearer {ACCESS_TOKEN}"}
    payload = {
        "recipient": {"comment_id": comment_id},
        "message": {"text": message},
    }
    resp = requests.post(url, json=payload, headers=headers, timeout=10)
    return resp.json()


@app.get("/")
async def health_check():
    """Simple health check endpoint for free hosting providers like Render."""
    return {"status": "ok", "service": "finance-gyan-ig-bot"}


@app.get("/webhook")
async def verify_webhook(request: Request):
    """Verify the webhook URL with Meta Developer Portal."""
    params = request.query_params
    mode = params.get("hub.mode")
    token = params.get("hub.verify_token")
    challenge = params.get("hub.challenge")

    if mode == "subscribe" and token == VERIFY_TOKEN and challenge:
        return Response(content=challenge, media_type="text/plain")

    return Response(content="Forbidden", status_code=403)


@app.post("/webhook")
async def handle_webhook(request: Request):
    """Receive Instagram comment events and trigger randomized auto-replies + DMs."""
    data = await request.json()

    if data.get("object") != "instagram":
        return {"status": "ignored"}

    rules = load_rules()

    for entry in data.get("entry", []):
        ig_account_id = entry.get("id")

        for change in entry.get("changes", []):
            if change.get("field") != "comments":
                continue

            value = change.get("value", {})
            comment_id = value.get("id")
            comment_text = value.get("text", "").lower()
            from_user = value.get("from", {})
            commenter_id = from_user.get("id")
            username = from_user.get("username", "there")

            # Prevent infinite loops by ignoring our own account's replies
            if not comment_id or commenter_id == ig_account_id:
                continue

            # Check keyword rules
            for rule in rules:
                keywords = [kw.lower() for kw in rule.get("keywords", [])]
                if any(kw in comment_text for kw in keywords):
                    public_msg = pick_message(rule, "public_replies", "public_reply", username)
                    if public_msg:
                        reply_to_comment(comment_id, public_msg)

                    dm_msg = pick_message(rule, "private_dms", "private_dm", username)
                    if dm_msg and ig_account_id:
                        send_private_dm(ig_account_id, comment_id, dm_msg)

                    break

    return {"status": "EVENT_RECEIVED"}
