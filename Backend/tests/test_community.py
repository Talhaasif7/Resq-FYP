"""Community authority, moderation and room delivery regressions."""
from uuid import uuid4

import pytest

from app.db.community import SQLiteCommunityRepository, get_community_repository
from app.models.accounts import AccountApplication, AccountDecision
from app.models.reports import Crisis
from app.services.auth_provider import CurrentUser, get_current_user


@pytest.fixture
def community(app, repository, monkeypatch):
    from app.api import community as api_module
    from app.services.community import PostingLimit

    store = SQLiteCommunityRepository(repository.path)
    app.dependency_overrides[get_community_repository] = lambda: store
    monkeypatch.setattr(api_module, "posting_limit", PostingLimit())
    return store


def approved(accounts, user_id, *, volunteer=False):
    accounts.submit(user_id, "person@example.com", AccountApplication(
        full_name="Community tester", city="Lahore", phone="+923001234567",
        role="volunteer" if volunteer else "citizen",
        cnic="3520212345671" if volunteer else None,
        coverage_area="Lahore" if volunteer else None,
        reason="I can help verify local information" if volunteer else None))
    accounts.decide(user_id, "admin-1", AccountDecision(
        decision="approved", revision=1, reason="Identity independently checked"), admin=True)


def incident(repository):
    report = Crisis(id=str(uuid4()), title="Bridge is blocked", titleUr="پل بند ہے",
                    location="Lahore", locationUr="لاہور", category="floods", severity="high",
                    trustScore=80, verified=True, status="verified", latitude=31.55, longitude=74.34)
    repository.save_report(report, "reporter-1")
    return report


def test_public_threads_and_approved_citizen_answer_without_official_badge(client, app, accounts, community):
    assert client.get("/api/v1/qa/questions").json() == []
    assert client.post("/api/v1/qa/questions", json={"title": "Water near bridge?", "body": "Is the bridge route open now?"}).status_code == 401
    approved(accounts, "qa-citizen")
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(id="qa-citizen")
    question = client.post("/api/v1/qa/questions", json={
        "title": "Water near bridge?", "body": "Is the bridge route open now?"})
    assert question.status_code == 201
    key = question.json()["id"]
    denied = client.post(f"/api/v1/qa/questions/{key}/answers", json={
        "body": "It looks closed", "official_verified": True})
    assert denied.status_code == 403
    answer = client.post(f"/api/v1/qa/questions/{key}/answers", json={"body": "Please check official road updates."})
    assert answer.status_code == 201
    assert answer.json()["authority"] == "citizen"
    assert answer.json()["official_verified"] is False
    thread = client.get("/api/v1/qa/questions").json()[0]
    assert len(thread["answers"]) == 1
    assert "author_id" not in str(thread)


def test_helpful_answer_upvotes_are_idempotent_and_publicly_counted(client, app, accounts, community):
    approved(accounts, "vote-citizen")
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(id="vote-citizen")
    question = client.post("/api/v1/qa/questions", json={
        "title": "Where is clean water?", "body": "Please share a reliable drinking water point."
    }).json()
    answer = client.post(f"/api/v1/qa/questions/{question['id']}/answers",
                         json={"body": "Ask the nearest emergency shelter."}).json()
    url = f"/api/v1/qa/answers/{answer['id']}/upvote"
    assert client.post(url).json() == {"upvotes": 1}
    assert client.post(url).json() == {"upvotes": 1}
    assert client.get("/api/v1/qa/questions").json()[0]["answers"][0]["upvotes"] == 1
    approved(accounts, "second-voter")
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(id="second-voter")
    assert client.post(url).json() == {"upvotes": 2}
    assert client.post(f"/api/v1/qa/answers/{question['id']}/upvote").status_code == 404


def test_verified_volunteer_can_verify_and_hide_but_editable_role_cannot(client, app, accounts, community):
    approved(accounts, "questioner")
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(id="questioner")
    q = client.post("/api/v1/qa/questions", json={
        "title": "Where is safe water?", "body": "Please share verified drinking water points."}).json()
    citizen = CurrentUser(id="questioner", user_metadata={"role": "volunteer", "verification_status": "verified"})
    app.dependency_overrides[get_current_user] = lambda: citizen
    assert client.post(f"/api/v1/qa/questions/{q['id']}/answers", json={
        "body": "Officially verified location", "official_verified": True}).status_code == 403
    approved(accounts, "qa-volunteer")
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        id="qa-volunteer", app_metadata={"role": "volunteer", "verification_status": "verified"})
    answer = client.post(f"/api/v1/qa/questions/{q['id']}/answers", json={
        "body": "Use the city water point near the station.", "official_verified": True})
    assert answer.status_code == 201
    assert answer.json()["authority"] == "volunteer"
    assert answer.json()["official_verified"] is True
    hidden = client.post(f"/api/v1/community/entries/{q['id']}/flag", json={"reason": "Unverified location claim"})
    assert hidden.status_code == 200
    assert client.get("/api/v1/qa/questions").json() == []


def test_chat_requires_active_real_incident_and_broadcasts_persisted_messages(client, app, accounts,
                                                                              repository, community, monkeypatch):
    from app.api import community as api_module
    from app.services.accounts import get_account_access

    approved(accounts, "chat-citizen")
    member = CurrentUser(id="chat-citizen")
    monkeypatch.setattr(api_module, "authenticate_chat", lambda token: get_account_access(member, accounts))
    report = incident(repository)
    with client.websocket_connect(f"/ws/chat/{report.id}") as socket:
        socket.send_json({"type": "auth", "token": "fixture-access-token-long-enough"})
        assert socket.receive_json() == {"type": "history", "messages": []}
        # Presence lets the UI say "You are the only one here".
        assert socket.receive_json() == {"type": "presence", "count": 1}
        socket.send_json({"type": "send", "body": "Is the bridge passable?"})
        message = socket.receive_json()
        assert message["type"] == "message"
        assert message["message"]["authority"] == "citizen"
        assert message["message"]["body"] == "Is the bridge passable?"
        assert "author_id" not in message["message"]
    with client.websocket_connect(f"/ws/chat/{report.id}") as socket:
        socket.send_json({"type": "auth", "token": "fixture-access-token-long-enough"})
        assert len(socket.receive_json()["messages"]) == 1
    demo = report.model_copy(update={"id": str(uuid4()), "source": "demo"})
    repository.save_report(demo, "reporter-1")
    assert community.active_crisis(uuid4()) is None
    assert community.active_crisis(__import__("uuid").UUID(demo.id)) is None


def test_spam_is_blocked_and_nonmoderators_cannot_hide(client, app, accounts, repository, community):
    approved(accounts, "spam-citizen")
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(id="spam-citizen")
    blocked = client.post("/api/v1/qa/questions", json={
        "title": "Where can I help?", "body": "Visit https://example.com for secret info"})
    assert blocked.status_code == 422
    q = client.post("/api/v1/qa/questions", json={
        "title": "Where can I help?", "body": "Please tell me the nearest shelter."}).json()
    assert client.post(f"/api/v1/community/entries/{q['id']}/flag", json={
        "reason": "This is inaccurate"}).status_code == 403


def test_chat_rejects_unapproved_accounts_and_exercise_rooms(client, accounts, repository,
                                                            community, monkeypatch):
    from starlette.websockets import WebSocketDisconnect
    from app.api import community as api_module
    from app.services.accounts import get_account_access

    report = incident(repository)
    monkeypatch.setattr(api_module, "authenticate_chat", lambda token:
                        get_account_access(CurrentUser(id="unapproved-member"), accounts))
    with client.websocket_connect(f"/ws/chat/{report.id}") as socket:
        socket.send_json({"type": "auth", "token": "fixture-access-token-long-enough"})
        with pytest.raises(WebSocketDisconnect) as denied:
            socket.receive_json()
        assert denied.value.code == 1008

    approved(accounts, "approved-room-member")
    member = CurrentUser(id="approved-room-member")
    monkeypatch.setattr(api_module, "authenticate_chat", lambda token: get_account_access(member, accounts))
    demo = report.model_copy(update={"id": str(uuid4()), "source": "demo"})
    repository.save_report(demo, "reporter-1")
    with client.websocket_connect(f"/ws/chat/{demo.id}") as socket:
        socket.send_json({"type": "auth", "token": "fixture-access-token-long-enough"})
        with pytest.raises(WebSocketDisconnect) as denied:
            socket.receive_json()
        assert denied.value.code == 1008


@pytest.mark.skipif(__import__("os").getenv("RESQ_RUN_POSTGIS_TESTS") != "1",
                    reason="Opt-in rollback PostGIS community integration")
def test_postgis_private_community_storage_and_atomic_moderation():
    from sqlalchemy import text
    from test_safe_routing import run_spatial

    async def scenario(session):
        author = (await session.execute(text("SELECT id FROM auth.users ORDER BY created_at LIMIT 1"))).scalar_one_or_none()
        if author is None:
            pytest.skip("No existing authenticated account for FK rollback check")
        report = Crisis(id=str(uuid4()), title="Rollback bridge test", titleUr="پل کی آزمائش",
                        location="Lahore", locationUr="لاہور", category="floods", severity="high",
                        trustScore=80, verified=True, status="verified", latitude=31.55, longitude=74.34)
        await session.execute(text("INSERT INTO public.incidents(id,reporter_id,payload,verified,latitude,longitude) "
            "VALUES(CAST(:id AS uuid),:author,CAST(:payload AS jsonb),true,:lat,:lon)"),
            {"id": report.id, "author": author, "payload": report.model_dump_json(),
             "lat": report.latitude, "lon": report.longitude})
        await session.execute(text("SET LOCAL ROLE service_role"))
        room_id, question_id, answer_id = (str(uuid4()), str(uuid4()), str(uuid4()))
        await session.execute(text("INSERT INTO public.community_entries(id,kind,crisis_id,author_id,body,authority) "
            "VALUES(CAST(:id AS uuid),'chat',CAST(:crisis AS uuid),:author,'Bridge is blocked','citizen')"),
            {"id": room_id, "crisis": report.id, "author": author})
        await session.execute(text("INSERT INTO public.community_entries(id,kind,author_id,title,body,authority) "
            "VALUES(CAST(:id AS uuid),'question',:author,'Where is safe water?','Please share water points.','citizen')"),
            {"id": question_id, "author": author})
        await session.execute(text("INSERT INTO public.community_entries(id,kind,parent_id,author_id,body,authority,official_verified) "
            "VALUES(CAST(:id AS uuid),'answer',CAST(:question AS uuid),:author,'Use the station point.','volunteer',true)"),
            {"id": answer_id, "question": question_id, "author": author})
        assert (await session.execute(text("SELECT official_verified FROM public.community_entries "
            "WHERE id=CAST(:id AS uuid)"), {"id": answer_id})).scalar_one()
        result = (await session.execute(text("SELECT public.moderate_community_entry(CAST(:id AS uuid)," 
            ":author,'Incorrect safety guidance')"), {"id": room_id, "author": author})).scalar_one()
        assert result["kind"] == "chat" and result["crisis_id"] == report.id
        assert (await session.execute(text("SELECT hidden FROM public.community_entries "
            "WHERE id=CAST(:id AS uuid)"), {"id": room_id})).scalar_one()
        assert (await session.execute(text("SELECT count(*) FROM public.community_flags "
            "WHERE entry_id=CAST(:id AS uuid)"), {"id": room_id})).scalar_one() == 1

    run_spatial(scenario)


def test_presence_counts_people_not_connections():
    import asyncio
    from app.services.community import ChatRooms

    async def scenario():
        rooms = ChatRooms()
        async with rooms.subscribe("room", "ali") as first:
            async with rooms.subscribe("room", "ali"):
                async with rooms.subscribe("room", "sara"):
                    assert rooms.participants("room") == 2
            assert rooms.participants("room") == 1
            events = []
            while not first.empty():
                events.append(first.get_nowait())
            assert [event["count"] for event in events] == [1, 1, 2, 1, 1]
        assert rooms.participants("room") == 0
    asyncio.run(scenario())
