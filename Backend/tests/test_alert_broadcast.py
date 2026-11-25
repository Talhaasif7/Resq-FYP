import asyncio
from datetime import datetime,timezone
from time import perf_counter
from uuid import uuid4

import pytest
from starlette.websockets import WebSocketDisconnect

from app.db.notifications import SQLiteNotificationRepository
from app.models.reports import Crisis
from app.services.alerts import ConnectionManager,AlertDispatcher


def sample(*,verified=True):
    return Crisis(id=str(uuid4()),title="Verified emergency road closure",titleUr="مصدقہ ہنگامی سڑک کی بندش",
        description="Independent review confirmed the road closure.",location="Lahore",locationUr="لاہور",
        category="security",severity="critical",trustScore=80,verified=verified,status="verified" if verified else "pending",
        latitude=31.52,longitude=74.35)


def test_committed_publication_reaches_socket_under_three_seconds(client,repository,volunteer):
    report=sample(verified=False)
    repository.save_report(report,"other-citizen")
    with client.websocket_connect('/ws/alerts') as socket:
        assert socket.receive_json()['type']=='connected'
        socket.send_text('pong')
        started=perf_counter()
        assert client.post('/verify/vote',json={'report_id':report.id,'action':'upvote'}).status_code==200
        event=socket.receive_json()
        elapsed=perf_counter()-started
        assert event['type']=='alert_published' and event['alert']['id']==report.id
        assert elapsed<3.0
        print({'publication_to_socket_seconds':round(elapsed,4)})


def test_unpublished_reports_never_enter_outbox(repository):
    repository.save_report(sample(verified=False),'citizen')
    assert SQLiteNotificationRepository(repository.path).claim('ws')==[]


def test_outbox_deduplicates_claims_and_acknowledges_per_channel(repository):
    report=sample()
    repository.save_report(report,'citizen')
    store=SQLiteNotificationRepository(repository.path)
    events=store.claim('ws')
    assert len(events)==1
    assert store.claim('ws')==[]
    assert len(store.claim('push'))==1
    store.ack('ws',[events[0]['event_id']])
    with repository.connect() as db:
        db.execute('UPDATE reports SET payload=payload WHERE id=?',(report.id,))
    assert store.claim('ws')==[]


def test_origin_policy_rejects_cross_site_socket(client):
    with pytest.raises(WebSocketDisconnect) as error:
        with client.websocket_connect('/ws/alerts',headers={'origin':'https://untrusted.example'}):
            pass
    assert error.value.code==1008


def test_disconnect_cleanup_and_slow_subscriber_resynchronization():
    async def run():
        manager=ConnectionManager()
        async with manager.subscribe() as queue:
            for _ in range(65):
                await manager.broadcast({'type':'alert_published'})
            assert queue.qsize()==1
            assert queue.get_nowait()['type']=='resync_required'
        assert not manager.clients
    asyncio.run(run())


def test_dispatcher_failure_leaves_event_recoverable(repository):
    repository.save_report(sample(),'citizen')
    store=SQLiteNotificationRepository(repository.path)
    class FailingManager(ConnectionManager):
        async def broadcast(self,event):
            raise RuntimeError('connection failure')
    async def run():
        with pytest.raises(RuntimeError):
            await AlertDispatcher(store,FailingManager()).dispatch_once()
    asyncio.run(run())
    with store.connect() as db:
        db.execute('UPDATE alert_outbox SET ws_lease=0')
    assert len(store.claim('ws'))==1


def browser_subscription(endpoint='https://fcm.googleapis.com/fcm/send/fixture-subscription'):
    """A real P-256 browser key pair and auth secret, as PushManager.subscribe() produces."""
    import base64,os
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key=ec.generate_private_key(ec.SECP256R1())
    raw=key.public_key().public_bytes(serialization.Encoding.X962,serialization.PublicFormat.UncompressedPoint)
    auth=os.urandom(16)
    b64=lambda data: base64.urlsafe_b64encode(data).rstrip(b'=').decode()
    return {'endpoint':endpoint,'expirationTime':None,'keys':{'p256dh':b64(raw),'auth':b64(auth)}},key,auth


def verify_vapid_jwt(token,public_key):
    """Check an ES256 JWT signature (raw r||s) and return its claims."""
    import base64,json
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    decode=lambda part: base64.urlsafe_b64decode(part+'='*(-len(part)%4))
    header,claims,signature=token.split('.')
    raw=decode(signature)
    public_key.verify(encode_dss_signature(int.from_bytes(raw[:32],'big'),int.from_bytes(raw[32:],'big')),
                      f'{header}.{claims}'.encode(),ec.ECDSA(hashes.SHA256()))
    assert json.loads(decode(header))['alg']=='ES256'
    return json.loads(decode(claims))


def test_device_registration_requires_approved_user_and_owner_only_removal(client,citizen,repository,app):
    subscription,_,_=browser_subscription()
    assert client.post('/notifications/device',json={'subscription':subscription,'language':'ur'}).status_code==204
    store=SQLiteNotificationRepository(repository.path)
    token=store.devices()[0]['token']
    store.remove('different-user',token)
    assert store.devices()[0]['language']=='ur'
    # Key order from the browser must not matter for removal.
    reordered={'keys':{'auth':subscription['keys']['auth'],'p256dh':subscription['keys']['p256dh']},'endpoint':subscription['endpoint']}
    assert client.post('/notifications/device/remove',json={'subscription':reordered}).status_code==204
    assert store.devices()==[]


@pytest.mark.parametrize('endpoint',['http://fcm.googleapis.com/fcm/send/x-subscription-id','https://169.254.169.254/latest/meta-data/x',
    'https://localhost:8000/verify/feed-xxxxx','https://evil.example/fcm.googleapis.com/send','https://fcm.googleapis.com:8443/fcm/send/xx'])
def test_device_registration_rejects_non_vendor_push_endpoints(client,citizen,endpoint):
    subscription,_,_=browser_subscription(endpoint)
    assert client.post('/notifications/device',json={'subscription':subscription}).status_code==422


def test_config_without_vapid_keys_is_explicit_local_fallback(client,monkeypatch):
    from app.core.config import settings
    from app.services.push import web_push
    for name in ('WEBPUSH_VAPID_PUBLIC_KEY','WEBPUSH_VAPID_PRIVATE_KEY','WEBPUSH_SUBJECT'):
        monkeypatch.setattr(settings,name,'')
    monkeypatch.setattr(web_push,'vapid',None)
    response=client.get('/notifications/config')
    assert response.status_code==200 and response.json()=={'available':False,'vapid_key':None}


def test_broadcast_projection_strips_unexpected_private_payload_fields(repository):
    import json
    report=sample()
    repository.save_report(report,'citizen')
    with repository.connect() as db:
        event=json.loads(db.execute('SELECT payload FROM alert_outbox').fetchone()[0])
        event['alert']['private_note']='must not reach sockets'
        db.execute('UPDATE alert_outbox SET payload=?',(json.dumps(event),))
    async def run():
        manager=ConnectionManager()
        async with manager.subscribe() as queue:
            await AlertDispatcher(SQLiteNotificationRepository(repository.path),manager).dispatch_once()
            assert 'private_note' not in queue.get_nowait()['alert']
    asyncio.run(run())


def configured_web_push(monkeypatch):
    import base64
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from app.core.config import settings
    from app.services.push import WebPushService
    key=ec.generate_private_key(ec.SECP256R1())
    b64=lambda data: base64.urlsafe_b64encode(data).rstrip(b'=').decode()
    public=key.public_key().public_bytes(serialization.Encoding.X962,serialization.PublicFormat.UncompressedPoint)
    monkeypatch.setattr(settings,'WEBPUSH_VAPID_PUBLIC_KEY',b64(public))
    monkeypatch.setattr(settings,'WEBPUSH_VAPID_PRIVATE_KEY',b64(key.private_numbers().private_value.to_bytes(32,'big')))
    monkeypatch.setattr(settings,'WEBPUSH_SUBJECT','mailto:alerts@example.com')
    provider=WebPushService()
    provider.configure()
    assert provider.available
    return provider,key


def push_event():
    return {'event_id':'fixture-event','published_at':datetime.now(timezone.utc).isoformat(),'alert':sample().model_dump(mode='json')}


def test_web_push_encrypts_bilingual_payload_that_the_browser_can_decrypt(monkeypatch):
    import json
    import http_ece,httpx
    provider,vapid_key=configured_web_push(monkeypatch)
    subscription,browser_key,auth=browser_subscription()
    token=json.dumps({'endpoint':subscription['endpoint'],'keys':subscription['keys']})
    def handle(request):
        assert str(request.url)==subscription['endpoint']
        assert request.headers['content-encoding']=='aes128gcm' and request.headers['ttl']=='120'
        scheme,_,params=request.headers['authorization'].partition(' ')
        fields=dict(part.strip().split('=',1) for part in params.split(','))
        assert scheme=='vapid'
        claims=verify_vapid_jwt(fields['t'],vapid_key.public_key())
        assert claims['aud']=='https://fcm.googleapis.com' and claims['sub']=='mailto:alerts@example.com'
        plain=json.loads(http_ece.decrypt(request.content,private_key=browser_key,auth_secret=auth,version='aes128gcm'))
        assert plain['title']=='مصدقہ ہنگامی سڑک کی بندش' and plain['body']=='لاہور' and plain['event_id']=='fixture-event'
        return httpx.Response(201)
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            return await provider.send(push_event(),{'token':token,'language':'ur'},client)
    assert asyncio.run(run())=='sent'


@pytest.mark.parametrize('status,expected',[(410,'invalid'),(404,'invalid'),(429,'failed'),(500,'failed')])
def test_web_push_classifies_push_service_responses(monkeypatch,status,expected):
    import json,httpx
    provider,_=configured_web_push(monkeypatch)
    subscription,_,_=browser_subscription()
    token=json.dumps({'endpoint':subscription['endpoint'],'keys':subscription['keys']})
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(status))) as client:
            return await provider.send(push_event(),{'token':token,'language':'en'},client)
    assert asyncio.run(run())==expected


def test_web_push_never_contacts_stored_non_vendor_or_legacy_tokens(monkeypatch):
    import httpx
    provider,_=configured_web_push(monkeypatch)
    def handle(request):
        raise AssertionError('must not send')
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            legacy=await provider.send(push_event(),{'token':'legacy-fcm-registration-token-123456','language':'en'},client)
            internal=await provider.send(push_event(),{'token':'{"endpoint":"https://127.0.0.1/x","keys":{"p256dh":"a","auth":"b"}}','language':'en'},client)
            return legacy,internal
    assert asyncio.run(run())==('invalid','invalid')


def test_mismatched_vapid_keys_leave_push_unavailable(monkeypatch):
    from app.core.config import settings
    provider,_=configured_web_push(monkeypatch)
    configured_web_push(monkeypatch)
    monkeypatch.setattr(settings,'WEBPUSH_VAPID_PUBLIC_KEY',settings.WEBPUSH_VAPID_PUBLIC_KEY[:-4]+'AAAA')
    provider.configure()
    assert not provider.available


def test_push_worker_delivers_outbox_event_and_prunes_expired_subscriptions(monkeypatch,repository):
    import json,httpx
    provider,_=configured_web_push(monkeypatch)
    store=SQLiteNotificationRepository(repository.path)
    live,_,_=browser_subscription('https://fcm.googleapis.com/fcm/send/live-subscription')
    gone,_,_=browser_subscription('https://updates.push.services.mozilla.com/wpush/v2/gone-subscription')
    for user,subscription in (('a',live),('b',gone)):
        store.register(user,json.dumps({'endpoint':subscription['endpoint'],'keys':subscription['keys']}),'en')
    repository.save_report(sample(),'citizen')
    calls=[]
    def handle(request):
        calls.append(request.url.host)
        return httpx.Response(410 if 'mozilla' in request.url.host else 201)
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            event=store.claim('push')[0]
            results=await provider.deliver(event,store.devices(),client)
            for device,status in zip(store.devices(),results):
                if status=='invalid':
                    store.invalidate(device['token'])
            store.ack('push',[event['event_id']])
    asyncio.run(run())
    assert sorted(calls)==['fcm.googleapis.com','updates.push.services.mozilla.com']
    assert [json.loads(d['token'])['endpoint'] for d in store.devices()]==[live['endpoint']]
    assert store.claim('push')==[]


@pytest.mark.skipif(__import__('os').getenv('RESQ_RUN_POSTGIS_TESTS')!='1',reason='Opt-in rollback PostGIS outbox')
def test_postgis_publication_trigger_claim_and_ack():
    from pathlib import Path
    from sqlalchemy import text
    from test_safe_routing import run_spatial
    async def scenario(session):
        exists=(await session.execute(text("SELECT to_regclass('public.alert_outbox')"))).scalar_one()
        if exists is None:
            connection=await session.connection()
            raw=await connection.get_raw_connection()
            async with raw.driver_connection.cursor() as cursor:
                await cursor.execute((Path(__file__).parents[1]/'app/db/migrations/07_alert_broadcast.sql').read_text(encoding='utf-8'),prepare=False)
        report=sample()
        report.source='demo'
        report.title='Simulation: rollback publication test'
        await session.execute(text("INSERT INTO public.incidents(id,payload,verified,latitude,longitude,expires_at) "
            "VALUES(CAST(:id AS uuid),CAST(:payload AS jsonb),true,:lat,:lon,now()+interval '1 minute')"),
            {'id':report.id,'payload':report.model_dump_json(),'lat':report.latitude,'lon':report.longitude})
        event=(await session.execute(text("SELECT payload FROM public.alert_outbox WHERE payload->'alert'->>'id'=:id"),{'id':report.id})).scalar_one()
        assert event['type']=='alert_published' and event['alert']['source']=='demo'
        await session.execute(text('SET LOCAL ROLE service_role'))
        events=(await session.execute(text("SELECT public.claim_alert_events('ws')"))).scalars().all()
        assert any(item['event_id']==event['event_id'] for item in events)
        await session.execute(text("SELECT public.ack_alert_events('ws',ARRAY[:id])"),{'id':event['event_id']})
        assert (await session.execute(text('SELECT ws_done FROM public.alert_outbox WHERE event_id=:id'),{'id':event['event_id']})).scalar_one()
    run_spatial(scenario)


def test_direct_notify_reaches_only_the_named_users_with_their_language(monkeypatch,repository):
    import json,httpx,http_ece
    provider,_=configured_web_push(monkeypatch)
    store=SQLiteNotificationRepository(repository.path)
    keys={}
    for user,language in (('responder','ur'),('bystander','en')):
        subscription,key,auth=browser_subscription(f'https://fcm.googleapis.com/fcm/send/{user}-device')
        keys[subscription['endpoint']]=(key,auth)
        store.register(user,json.dumps({'endpoint':subscription['endpoint'],'keys':subscription['keys']}),language)
    received=[]
    def handle(request):
        key,auth=keys[str(request.url)]
        received.append(json.loads(http_ece.decrypt(request.content,private_key=key,auth_secret=auth,version='aes128gcm')))
        return httpx.Response(201)
    message={'event_id':'sos-1','published_at':datetime.now(timezone.utc).isoformat(),'severity':'critical',
             'url':'/responders/sos','en':{'title':'SOS','body':'Open queue'},'ur':{'title':'ایس او ایس','body':'فہرست'}}
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            return await provider.notify(store,message,['responder'],client)
    assert asyncio.run(run())==1
    assert received==[{'event_id':'sos-1','title':'ایس او ایس','body':'فہرست','published_at':message['published_at'],
                       'severity':'critical','url':'/responders/sos'}]
