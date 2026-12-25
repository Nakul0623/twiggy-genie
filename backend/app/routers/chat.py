
import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend.app.models.commerce import User
from backend.app.security.dependencies import get_current_user

from agent.mcp_client import GenieMCPClient
from agent.web_chat import WebGenieSession, WebTwiggyGenie


router = APIRouter(prefix="/api/chat", tags=["Chat"])

# In-memory sessions, isolated by authenticated user ID.
user_sessions: dict[int, WebGenieSession] = {}


class ChatMessage(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    delivery_address: str | None = Field(
        default=None,
        max_length=500,
    )


def get_user_session(user_id: int) -> WebGenieSession:
    if user_id not in user_sessions:
        user_sessions[user_id] = WebGenieSession()

    return user_sessions[user_id]

@router.post("/reset")
async def reset_chat(
    current_user: User = Depends(get_current_user),
):
    session = get_user_session(current_user.id)

    async with session.lock:
        session.history.clear()

        session.last_dish_id = None
        session.last_restaurant_id = None

        session.known_dish_ids.clear()
        session.menu_dishes.clear()
        session.menu_restaurant_id = None

        session.pending_preview = None
        session.pending_address = None
        session.pending_replacement = None
        session.pending_cancel_order = False

        session.cart_items.clear()

    return {
        "status": "success",
        "message": "A new conversation has been started."
    }

@router.post("/stream")
async def chat_stream(
    body: ChatMessage,
    request: Request,
    current_user: User = Depends(get_current_user),
):
    authorization = request.headers.get("Authorization", "")

    if not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="Authentication token is required.",
        )

    token = authorization.split(" ", 1)[1].strip()

    if not token:
        raise HTTPException(
            status_code=401,
            detail="Authentication token is missing.",
        )

    session = get_user_session(current_user.id)
    session.diet = (current_user.diet or "").strip().lower()

    session.allergens = [
        str(allergen).strip().lower().replace(" ", "_")
        for allergen in (current_user.allergens or [])
    ]

    # Refresh authenticated profile for every chat request.
    allergens = current_user.allergens or []

    session.profile_context = (
        f"City: {current_user.city}\n"
        f"Diet: {current_user.diet}\n"
        f"Allergens: "
        f"{', '.join(allergens) if allergens else 'None specified'}\n"
        f"Default budget: ₹{current_user.default_budget}"
    )

    session.diet = current_user.diet
    session.allergens = list(current_user.allergens or [])

    async def event_stream():
        client = GenieMCPClient(token)

        try:
            async with session.lock:
                await client.connect()

                genie = WebTwiggyGenie(
                    client,
                    session,
                )

                events = await genie.process_message(
                    body.message,
                    delivery_address=body.delivery_address,
                )

                for event in events:
                    if await request.is_disconnected():
                        break

                    yield (
                        "data: "
                        + json.dumps(
                            event,
                            ensure_ascii=False,
                        )
                        + "\n\n"
                    )

                yield (
                    "data: "
                    + json.dumps({"type": "done"})
                    + "\n\n"
                )

        except Exception:
            yield (
                "data: "
                + json.dumps({
                    "type": "error",
                    "message": (
                        "The chat service is temporarily unavailable. "
                        "Please try again."
                    ),
                })
                + "\n\n"
            )

        finally:
            try:
                await client.close()
            except Exception:
                pass

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
