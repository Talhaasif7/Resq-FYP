"""Approved-member incident rooms and public emergency Q&A."""
import asyncio
import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.core.config import settings
from app.db.accounts import get_account_repository
from app.db.community import CommunityRepository, get_community_repository
from app.models.community import AnswerInput, ChatInput, CommunityEntry, ModerationInput, QuestionInput, QuestionThread
from app.services.accounts import AccountAccess, get_account_access
from app.services.auth_provider import CurrentUser, auth_request
from app.services.community import chat_rooms, posting_limit, require_approved, require_moderator, role_for, screen_text
from app.services.rate_limit import RateLimiter


router = APIRouter(tags=["community"])


def authenticate_chat(token: str) -> AccountAccess:
    user = CurrentUser.model_validate(auth_request("GET", "user", token=token))
    return get_account_access(user, get_account_repository())


@router.get("/api/v1/qa/questions", response_model=list[QuestionThread])
async def questions(repository: CommunityRepository = Depends(get_community_repository)):
    return await asyncio.to_thread(repository.questions)


@router.post("/api/v1/qa/questions", response_model=CommunityEntry, status_code=201)
async def add_question(data: QuestionInput, access: AccountAccess = Depends(get_account_access),
                       repository: CommunityRepository = Depends(get_community_repository)):
    require_approved(access)
    title = screen_text(data.title, minimum=8, maximum=140, kind="answer")
    # The relevance model sees the whole question once.
    body = screen_text(data.body, minimum=12, maximum=2000, kind="answer")
    screen_text(f"{title}. {body}", minimum=8, maximum=2200, kind="question")
    await posting_limit.check(access.user.id, "question")
    return await asyncio.to_thread(repository.add_question, access.user.id, title, body, role_for(access))


@router.post("/api/v1/qa/questions/{question_id}/answers", response_model=CommunityEntry, status_code=201)
async def add_answer(question_id: UUID, data: AnswerInput, access: AccountAccess = Depends(get_account_access),
                     repository: CommunityRepository = Depends(get_community_repository)):
    require_approved(access)
    authority = role_for(access)
    if data.official_verified and authority == "citizen":
        raise HTTPException(403, "Only verified volunteers and administrators may verify an answer.")
    body = screen_text(data.body, minimum=3, maximum=2000, kind="answer")
    await posting_limit.check(access.user.id, "answer")
    try:
        return await asyncio.to_thread(repository.add_answer, question_id, access.user.id,
                                       body, authority, data.official_verified)
    except LookupError:
        raise HTTPException(404, "Question not found.") from None


@router.post("/api/v1/qa/answers/{answer_id}/upvote")
async def upvote_answer(answer_id: UUID, request: Request, access: AccountAccess = Depends(get_account_access),
                        repository: CommunityRepository = Depends(get_community_repository)):
    require_approved(access)
    limiter: RateLimiter = request.app.state.rate_limiter
    await limiter.check("answer-vote-user", access.user.id, 30)
    try:
        count = await asyncio.to_thread(repository.upvote_answer, answer_id, access.user.id)
    except LookupError:
        raise HTTPException(404, "Answer not found.") from None
    return {"upvotes": count}


@router.post("/api/v1/community/entries/{entry_id}/flag")
async def flag_entry(entry_id: UUID, data: ModerationInput,
                     access: AccountAccess = Depends(get_account_access),
                     repository: CommunityRepository = Depends(get_community_repository)):
    require_moderator(access)
    result = await asyncio.to_thread(repository.flag_and_hide, entry_id, access.user.id, data.reason)
    if result is None:
        raise HTTPException(404, "Community entry not found.")
    if result["kind"] == "chat" and result["crisis_id"]:
        chat_rooms.broadcast(str(result["crisis_id"]), {"type": "hidden", "id": str(entry_id)})
    return {"status": "hidden"}


@router.websocket("/ws/chat/{crisis_id}")
async def chat(socket: WebSocket, crisis_id: UUID,
               repository: CommunityRepository = Depends(get_community_repository)):
    origin = socket.headers.get("origin")
    if origin and origin not in settings.CORS_ORIGINS:
        await socket.close(code=1008)
        return
    await socket.accept()
    try:
        first = await asyncio.wait_for(socket.receive_text(), 8)
        if len(first) > 8192:
            await socket.close(code=1008)
            return
        frame = json.loads(first)
        if not isinstance(frame, dict) or frame.get("type") != "auth" or not isinstance(frame.get("token"), str):
            await socket.close(code=1008)
            return
        token = frame["token"]
        if not 20 <= len(token) <= 8000:
            await socket.close(code=1008)
            return
        access = await asyncio.to_thread(authenticate_chat, token)
        require_approved(access)
        if not await asyncio.to_thread(repository.active_crisis, crisis_id):
            await socket.close(code=1008)
            return
    except (TimeoutError, ValueError, ValidationError, HTTPException):
        await socket.close(code=1008)
        return
    except WebSocketDisconnect:
        return
    except Exception:
        await socket.close(code=1011)
        return

    async with chat_rooms.subscribe(str(crisis_id), access.user.id) as queue:
        async def send():
            history = await asyncio.to_thread(repository.room, crisis_id)
            await socket.send_json({"type": "history", "messages": [m.model_dump(mode="json") for m in history]})
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), 15)
                except TimeoutError:
                    event = {"type": "ping"}
                await asyncio.wait_for(socket.send_json(event), 2)
                if event["type"] == "resync_required":
                    await socket.close(code=1013)
                    return

        async def receive():
            while True:
                raw = await asyncio.wait_for(socket.receive_text(), 40)
                if raw == "pong":
                    continue
                if len(raw) > 2048:
                    await socket.send_json({"type": "error", "code": "INVALID_MESSAGE"})
                    continue
                try:
                    data = ChatInput.model_validate_json(raw)
                    fresh_access = await asyncio.to_thread(authenticate_chat, token)
                    require_approved(fresh_access)
                    if not await asyncio.to_thread(repository.active_crisis, crisis_id):
                        await socket.send_json({"type": "error", "code": "ROOM_CLOSED"})
                        await socket.close(code=1008)
                        return
                    body = screen_text(data.body, minimum=2, maximum=500)
                    await posting_limit.check(fresh_access.user.id, "chat")
                    limiter: RateLimiter = socket.app.state.rate_limiter
                    await limiter.check("chat-user", fresh_access.user.id, 10)
                    await limiter.check("chat-ip", socket.client.host if socket.client else "unknown", 10)
                    message = await asyncio.to_thread(repository.add_chat, crisis_id, fresh_access.user.id,
                                                      body, role_for(fresh_access))
                except (ValidationError, ValueError):
                    await socket.send_json({"type": "error", "code": "INVALID_MESSAGE"})
                    continue
                except HTTPException as exc:
                    code = "RATE_LIMITED" if exc.status_code == 429 else (
                        "FILTERED" if exc.status_code == 422 else "NOT_ALLOWED")
                    await socket.send_json({"type": "error", "code": code})
                    continue
                chat_rooms.broadcast(str(crisis_id), {"type": "message", "message": message.model_dump(mode="json")})

        tasks = [asyncio.create_task(send()), asyncio.create_task(receive())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            try:
                await socket.close()
            except (RuntimeError, WebSocketDisconnect):
                pass
