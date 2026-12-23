"""Batch 3: 本轮已讨论问题台账，唯一持久化在 Chat.meta，不删改任何消息。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))

from open_webui.models.chats import Chat
from open_webui.services.education.discussion_ledger import MAX_ITEMS, normalized_ledger
from open_webui.test.apps.webui.routers.test_batch2_wave2 import open_conversation
from open_webui.test.apps.webui.routers.test_education_smoke import UserContext
from open_webui.test.apps.webui.routers.test_revision_coaching import (
    complete_first_read,
    setup,
    submit,
)
from open_webui.test.apps.webui.routers.test_teaching_trials import (
    education_client as base_education_client,
)

education_client = base_education_client


def _path(sid):
    return f'/api/v1/writing-sessions/{sid}/discussion-ledger'


def test_ledger_requires_ownership_and_a_conversation(education_client):
    client, teacher, other, student, outsider, _ = education_client
    _, sid, _ = setup(client, teacher, student)
    path = _path(sid)
    # 还没有对话：不能凭空记台账。
    assert client.post(path, json={'summary': '理由和证据之间需要解释'}).status_code == 409
    UserContext.current_user = other
    assert client.post(path, json={'summary': '别人的要点'}).status_code == 403
    assert client.get(path).status_code == 403
    UserContext.current_user = outsider
    assert client.post(path, json={'summary': '别人的要点'}).status_code == 403
    UserContext.current_user = student


def test_ledger_persists_in_chat_meta_and_survives_reload(education_client):
    client, teacher, _, student, _, factory = education_client
    assignment, sid, _ = setup(client, teacher, student)
    chat_id = open_conversation(client, factory, sid)
    path = _path(sid)

    created = client.post(path, json={'summary': '理由和证据之间需要解释', 'source': 'first_read'})
    assert created.status_code == 200, created.text
    item = created.json()['discussion_ledger'][0]
    assert item['status'] == 'open'
    assert item['source'] == 'first_read'

    patched = client.patch(
        f"{path}/{item['id']}",
        json={'status': 'resolved', 'note': '已补上一句解释'},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()['discussion_ledger'][0]['status'] == 'resolved'

    workspace = client.get(f"/api/v1/assignments/{assignment['id']}/workspace").json()
    assert workspace['discussion_ledger'][0]['note'] == '已补上一句解释'
    with factory() as db:
        stored = normalized_ledger(db.get(Chat, chat_id))
        assert [entry['id'] for entry in stored] == [item['id']]

    removed = client.delete(f"{path}/{item['id']}")
    assert removed.status_code == 200, removed.text
    assert client.get(path).json()['discussion_ledger'] == []
    assert client.patch(f"{path}/{item['id']}", json={'status': 'open'}).status_code == 404


def test_ledger_rejects_bad_payloads_and_enforces_the_item_limit(education_client):
    client, teacher, _, student, _, factory = education_client
    _, sid, _ = setup(client, teacher, student)
    open_conversation(client, factory, sid)
    path = _path(sid)

    assert client.post(path, json={'summary': '   '}).status_code == 422
    assert client.post(path, json={'summary': 'x' * 301}).status_code == 422
    assert client.post(path, json={'summary': '要点', 'note': 'y' * 301}).status_code == 422
    assert client.post(path, json={'summary': '要点', 'unknown': 1}).status_code == 422
    created = client.post(path, json={'summary': '要点', 'source': 'not-a-source'})
    assert created.status_code == 200, created.text
    assert created.json()['discussion_ledger'][0]['source'] == 'manual'
    item_id = created.json()['discussion_ledger'][0]['id']
    assert client.patch(f'{path}/{item_id}', json={'status': 'unknown'}).status_code == 422

    for index in range(MAX_ITEMS - 1):
        assert client.post(path, json={'summary': f'要点 {index}'}).status_code == 200
    assert len(client.get(path).json()['discussion_ledger']) == MAX_ITEMS
    assert client.post(path, json={'summary': '超出上限'}).status_code == 409


def test_reviewed_assignment_keeps_the_ledger_read_only(education_client, monkeypatch):
    client, teacher, _, student, _, factory = education_client
    assignment, sid, _ = setup(client, teacher, student, scoring='total')
    open_conversation(client, factory, sid)
    path = _path(sid)
    assert client.post(path, json={'summary': '提交前记一条'}).status_code == 200
    complete_first_read(client, sid, monkeypatch)
    submitted = submit(client, assignment, sid)
    assert submitted.status_code == 200, submitted.text
    UserContext.current_user = teacher
    review = client.post(
        f"/api/v1/teacher/submissions/{submitted.json()['submission_id']}/review",
        json={'score': 90, 'review_status': 'reviewed', 'overall_comment': '已发布'},
    )
    assert review.status_code == 200, review.text
    UserContext.current_user = student
    assert client.post(path, json={'summary': '批改后还想改'}).status_code == 409
    # 已批改只读：读取仍然可用，历史台账不被清空。
    assert len(client.get(path).json()['discussion_ledger']) == 1
