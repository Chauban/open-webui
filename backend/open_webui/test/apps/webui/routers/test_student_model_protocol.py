"""Exercise the HTTP and Socket.IO payloads as seen by a student browser."""

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))

from open_webui.utils import student_model_http as transport
from open_webui.utils.model_identity import internal_model_id, public_model_id, staff_model_label

MID = 'internal/vendor-v2'
ORIGINAL = 'Provider Default Label'
ALIAS = '课程助教'


@pytest.fixture
def protocol(monkeypatch):
    import open_webui.main as main

    app = FastAPI()
    app.add_middleware(transport.StudentModelMiddleware)
    model = {
        'id': MID,
        'name': ALIAS,
        'owned_by': 'openai',
        'openai': {'id': MID, 'name': ORIGINAL},
        'info': {'name': ALIAS, 'meta': {'capabilities': {'vision': True}, 'fallback_model_id': 'secret-backup'}},
    }
    app.state.MODELS = {MID: model}
    app.state.BASE_MODELS = [{'id': MID, 'name': ORIGINAL}]
    calls = []

    async def identity(request):
        return SimpleNamespace(id='test', role=request.headers.get('audience', 'student'))

    monkeypatch.setattr(transport, 'get_optional_verified_user_from_request', identity)
    monkeypatch.setattr(transport, 'get_education_role', AsyncMock(side_effect=lambda user: user.role))
    monkeypatch.setattr(main, 'get_all_models', AsyncMock(return_value=[model]))
    monkeypatch.setattr(main, 'get_filtered_models', AsyncMock(return_value=[model]))
    monkeypatch.setattr(main.Config, 'get', AsyncMock(return_value=None))

    @app.get('/api/models')
    async def catalog(request: Request):
        return await main.get_models(request, user=await identity(request))

    @app.post('/api/chat/completions')
    async def chat(request: Request):
        body = await request.json()
        calls.append(body)
        event = {'id': MID, 'model': MID, 'provider': ORIGINAL, 'choices': [{'delta': {'content': '第一句。'}}]}
        line = ('data: ' + json.dumps(event, ensure_ascii=False) + '\r\n\r\ndata: [DONE]\n\n').encode()

        async def chunks():
            for i in range(0, len(line), 7):
                yield line[i : i + 7]

        return StreamingResponse(chunks(), media_type='text/event-stream', headers={'X-Upstream-Model': MID})

    @app.get('/api/v1/chats/history')
    def history():
        return {'models': [MID], 'messages': [{'model': MID, 'modelName': ORIGINAL, 'content': '我的原文'}]}

    @app.get('/api/v1/chats/all')
    def export_history():
        raw = (json.dumps(history()) + '\n') * 2
        return StreamingResponse(iter((raw[:13], raw[13:])), media_type='application/x-ndjson')

    @app.get('/api/v1/models/model')
    def model_by_id(id: str):
        assert id == MID
        return model

    @app.get('/api/config')
    def config():
        return {'features': {'enable_direct_connections': True}, 'default_models': MID, 'default_pinned_models': MID}

    with TestClient(app) as client:
        yield client, calls, model


def test_student_catalog_chat_history_and_config(protocol):
    client, calls, model = protocol
    for path in ('/api/models', '/openai/models'):
        response = client.get(path)
        assert response.status_code == 200
        (item,) = response.json()['data']
        assert item['name'] == ALIAS
        assert item['info']['meta'] == {'capabilities': {'vision': True}}
        assert all(secret not in response.text for secret in (MID, ORIGINAL, 'secret-backup', 'display_name'))
    reference = item['id']
    assert internal_model_id(reference) == MID
    assert client.get('/api/config').json() == {
        'features': {'enable_direct_connections': False},
        'default_models': reference,
        'default_pinned_models': reference,
    }
    redirect = client.get('/api/v1/models/model/', params={'id': reference}, follow_redirects=False)
    assert redirect.status_code == 307
    assert redirect.headers['location'].endswith(f'/api/v1/models/model?id={reference}')
    assert client.get(redirect.headers['location']).json()['name'] == ALIAS
    history = client.get('/api/v1/chats/history').json()
    assert history == {
        'models': [reference],
        'messages': [{'model': reference, 'modelName': ALIAS, 'content': '我的原文'}],
    }
    exported = client.get('/api/v1/chats/all')
    assert [json.loads(line) for line in exported.text.splitlines()] == [history, history]
    request = {
        'model': reference,
        'message_ids': [{'model_id': reference, 'message_id': 'm'}],
        'model_item': item,
        'messages': [{'role': 'user', 'content': '我的原文'}],
    }
    response = client.post('/api/chat/completions', json=request)
    assert response.status_code == 200
    assert 'x-upstream-model' not in response.headers
    assert MID not in response.text and ORIGINAL not in response.text
    lines = response.text.splitlines()
    chunk = json.loads(lines[0].removeprefix('data: '))
    assert chunk.pop('id').startswith('chatcmpl-')
    assert chunk == {'model': reference, 'choices': [{'delta': {'content': '第一句。'}}]}
    assert 'data: [DONE]' in lines
    assert calls[0] == {
        **request,
        'model': MID,
        'message_ids': [{'model_id': MID, 'message_id': 'm'}],
        'model_item': {},
    }
    for invalid in (MID, reference[:-3], 'rw-model-AAAA'):
        assert client.post('/api/chat/completions', json={'model': invalid}).status_code == 400
    assert len(calls) == 1
    for audience in ('teacher', 'admin'):
        staff = client.get('/api/models', headers={'audience': audience}).json()['data'][0]
        assert staff['display_name'] == f'{ALIAS}（{ORIGINAL}）'
        assert staff['id'] == MID and staff['name'] == ALIAS
    assert 'display_name' not in model


def test_default_and_preset_names():
    defaults = {MID: ORIGINAL}
    assert staff_model_label({'id': MID, 'name': ORIGINAL}, defaults) == ORIGINAL
    assert (
        staff_model_label({'id': 'preset', 'name': ALIAS, 'info': {'base_model_id': MID}}, defaults)
        == f'{ALIAS}（{ORIGINAL}）'
    )


def test_socket_fanout_and_callback_apply_recipient_view(monkeypatch):
    from engineio.packet import MESSAGE, Packet
    from open_webui.socket.main import sio
    from socketio.packet import EVENT

    student = 'student-test'
    monkeypatch.setitem(sio.student_connections, student, None)
    direct = AsyncMock()
    broadcast = AsyncMock()
    monkeypatch.setattr(sio.eio, 'send', direct)
    monkeypatch.setattr(sio.eio, 'send_packet', broadcast)
    packet = sio.packet_class(EVENT, data=['events', {'selected_model_id': MID}], id=17)
    shared = Packet(MESSAGE, packet.encode())
    asyncio.run(sio._send_eio_packet(student, shared))
    public = sio.packet_class(encoded_packet=broadcast.await_args.args[1].data)
    assert public.data[1] == {'selected_model_id': public_model_id(MID)}
    asyncio.run(sio._send_packet(student, packet))
    public = sio.packet_class(encoded_packet=direct.await_args.args[1])
    assert public.id == 17 and public.data[1] == {'selected_model_id': public_model_id(MID)}
    asyncio.run(sio._send_eio_packet('staff-test', shared))
    assert broadcast.await_args.args[1].data == packet.encode()


def test_feedback_and_structured_mentions_round_trip_without_changing_prose():
    from open_webui.utils.student_model_view import StudentModelView, incoming

    view = StudentModelView({MID: {'id': MID, 'info': {'name': ALIAS}}}, {MID: ORIGINAL})
    value = {
        'meta': {'base_models': {MID: 'private-base'}},
        'content': f'请 <@M:{MID}|{ORIGINAL}> 阅读。',
        'reflection_questions': [{'id': 'q', 'text': '选一个', 'choices': ['甲', '乙']}],
    }
    public = view.outgoing(value)
    assert MID not in str(public) and ORIGINAL not in str(public) and 'private-base' not in str(public)
    restored = incoming(public)
    assert restored == {**value, 'content': f'请 <@M:{MID}|{ALIAS}> 阅读。'}
