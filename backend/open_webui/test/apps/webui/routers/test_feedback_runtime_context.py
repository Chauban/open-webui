"""点踩自动附带的脱敏运行上下文快照：归属校验、字段边界、绝不阻塞提交。"""

import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from open_webui.models.chats import ChatForm, Chats
from open_webui.models.education import EducationNotification
from open_webui.models.feedbacks import FeedbackForm
from open_webui.routers import evaluations
from open_webui.utils.auth import get_verified_user
from open_webui.test.apps.webui.routers.test_education_smoke import education_client, UserContext

SECRET_BODY = '这是学生正文，绝不能进快照'
SECRET_ERROR = 'upstream said: sk-live-should-never-be-stored'


def seed_chat(chat_id, user_id, messages):
    """按真实读写路径建一条会话，供快照读取（归属校验仍然生效）。"""
    history = {'currentId': messages[-1]['id'], 'messages': {m['id']: m for m in messages}}
    asyncio.run(
        Chats.insert_new_chat(chat_id, user_id, ChatForm(chat={'title': 't', 'history': history}))
    )


def snapshot(form_data, user):
    return asyncio.run(evaluations.build_feedback_runtime_context(form_data, user))


# --- 纯函数边界：只留非敏感元数据 -------------------------------------------


def test_message_facts_keep_only_non_sensitive_metadata():
    messages = {
        'u1': {'id': 'u1', 'role': 'user', 'content': SECRET_BODY, 'timestamp': 1000},
        'a1': {
            'id': 'a1',
            'role': 'assistant',
            'parentId': 'u1',
            'content': SECRET_BODY,
            'model': 'isolated-model',
            'timestamp': 1007,
            'error': {'type': 'UpstreamTimeout', 'content': SECRET_ERROR},
        },
    }
    facts = evaluations._message_runtime_facts(messages['a1'], messages)
    assert facts == {
        'model_id': 'isolated-model',
        'has_error': True,
        'error_type': 'UpstreamTimeout',
        'latency_ms': 7000,
    }
    # 错误原文、正文一律不入库。
    assert SECRET_ERROR not in repr(facts)
    assert SECRET_BODY not in repr(facts)


def test_message_facts_without_error_or_parent_stay_empty():
    messages = {'a1': {'id': 'a1', 'role': 'assistant', 'model': 'm', 'timestamp': 10}}
    facts = evaluations._message_runtime_facts(messages['a1'], messages)
    assert facts['has_error'] is False and facts['error_type'] is None and facts['latency_ms'] is None


def test_message_facts_never_produce_negative_latency():
    messages = {
        'u1': {'id': 'u1', 'role': 'user', 'timestamp': 2000},
        'a1': {'id': 'a1', 'role': 'assistant', 'parentId': 'u1', 'timestamp': 1000},
    }
    assert evaluations._message_runtime_facts(messages['a1'], messages)['latency_ms'] is None


def test_non_string_error_type_is_reduced_to_unknown():
    messages = {'a1': {'id': 'a1', 'role': 'assistant', 'error': {'type': {'nested': SECRET_ERROR}}}}
    assert evaluations._message_runtime_facts(messages['a1'], messages)['error_type'] == 'unknown'


# --- 真实数据库：归属校验与通知标志 -----------------------------------------


def test_snapshot_reads_only_the_users_own_message(education_client):
    client, teacher, _, student, outsider, factory = education_client
    seed_chat(
        'own-chat',
        student.id,
        [
            {'id': 'u1', 'role': 'user', 'content': SECRET_BODY, 'timestamp': 1000},
            {
                'id': 'a1',
                'role': 'assistant',
                'parentId': 'u1',
                'content': SECRET_BODY,
                'model': 'isolated-model',
                'timestamp': 1003,
            },
        ],
    )

    own = snapshot(FeedbackForm(type='rating', meta={'chat_id': 'own-chat', 'message_id': 'a1'}), student)
    assert own['model_id'] == 'isolated-model'
    assert own['has_error'] is False
    assert own['latency_ms'] == 3000

    # 别人的会话读不到任何运行元数据，也就不会成为越权探测通道。
    other = snapshot(FeedbackForm(type='rating', meta={'chat_id': 'own-chat', 'message_id': 'a1'}), outsider)
    assert other == {
        'model_id': None,
        'has_error': False,
        'error_type': None,
        'latency_ms': None,
        'teaching_model_unavailable_recently': False,
    }


def test_snapshot_flags_only_the_users_own_recent_teaching_model_unavailable(education_client):
    client, teacher, _, student, outsider, factory = education_client
    now = int(time.time())
    with factory() as db:
        db.add(
            EducationNotification(
                id='old-notice',
                user_id=student.id,
                type='teaching_model_unavailable',
                payload_json={},
                created_at=now - 3600,
            )
        )
        db.commit()
    form = FeedbackForm(type='rating', meta={})
    # 本人 10 分钟之外的旧通知不算。
    assert snapshot(form, student)['teaching_model_unavailable_recently'] is False

    with factory() as db:
        db.add(
            EducationNotification(
                id='other-fresh-notice',
                user_id=teacher.id,
                type='teaching_model_unavailable',
                payload_json={'assignment_title': SECRET_BODY},
                created_at=now - 60,
            )
        )
        db.commit()
    # 他人近 10 分钟内的通知绝不能影响本人快照（跨用户泄露）。
    assert snapshot(form, student)['teaching_model_unavailable_recently'] is False
    assert snapshot(form, teacher)['teaching_model_unavailable_recently'] is True

    with factory() as db:
        db.add(
            EducationNotification(
                id='own-fresh-notice',
                user_id=student.id,
                type='teaching_model_unavailable',
                payload_json={'assignment_title': SECRET_BODY},
                created_at=now - 60,
            )
        )
        db.commit()
    # 只有本人近 10 分钟内的通知才置真。
    assert snapshot(form, student)['teaching_model_unavailable_recently'] is True
    assert snapshot(form, outsider)['teaching_model_unavailable_recently'] is False


def test_snapshot_never_stores_payload_or_body(education_client):
    client, teacher, _, student, outsider, factory = education_client
    now = int(time.time())
    seed_chat(
        'secret-chat',
        student.id,
        [
            {'id': 'u1', 'role': 'user', 'content': SECRET_BODY, 'timestamp': 1000},
            {
                'id': 'a1',
                'role': 'assistant',
                'parentId': 'u1',
                'content': SECRET_BODY,
                'model': 'isolated-model',
                'timestamp': 1002,
                'error': {'type': 'UpstreamTimeout', 'content': SECRET_ERROR},
            },
        ],
    )
    with factory() as db:
        db.add(
            EducationNotification(
                id='secret-notice',
                user_id=teacher.id,
                type='teaching_model_unavailable',
                payload_json={'assignment_title': SECRET_BODY},
                created_at=now,
            )
        )
        db.commit()
    result = snapshot(
        FeedbackForm(type='rating', meta={'chat_id': 'secret-chat', 'message_id': 'a1'}), student
    )
    assert SECRET_BODY not in repr(result)
    assert SECRET_ERROR not in repr(result)


def test_snapshot_falls_back_safely_on_broken_meta(education_client):
    client, teacher, _, student, outsider, factory = education_client
    for meta in (None, {}, {'chat_id': 12345}, {'chat_id': 'no-such-chat', 'message_id': 'nope'}):
        assert snapshot(FeedbackForm(type='rating', meta=meta), student)['model_id'] is None


def test_snapshot_survives_a_broken_database(monkeypatch, education_client):
    client, teacher, _, student, outsider, factory = education_client

    def explode(*args, **kwargs):
        raise RuntimeError('database is gone')

    monkeypatch.setattr(evaluations, 'get_async_db_context', explode)
    # 快照只是诊断辅助：读不到也必须给出全空快照，绝不能让点踩提交失败。
    assert snapshot(FeedbackForm(type='rating', meta={'chat_id': 'x', 'message_id': 'y'}), student) == {
        'model_id': None,
        'has_error': False,
        'error_type': None,
        'latency_ms': None,
        'teaching_model_unavailable_recently': False,
    }


# --- 端到端：创建反馈时自动附加快照 -----------------------------------------


def test_create_feedback_attaches_runtime_context(education_client):
    client, teacher, _, student, outsider, factory = education_client
    seed_chat(
        'api-chat',
        student.id,
        [
            {'id': 'u1', 'role': 'user', 'content': SECRET_BODY, 'timestamp': 1000},
            {
                'id': 'a1',
                'role': 'assistant',
                'parentId': 'u1',
                'content': SECRET_BODY,
                'model': 'isolated-model',
                'timestamp': 1004,
            },
        ],
    )

    app = FastAPI()
    app.include_router(evaluations.router, prefix='/api/v1/evaluations')

    def override_verified_user():
        if UserContext.current_user is None:
            raise HTTPException(status_code=401, detail='Missing test user')
        return UserContext.current_user

    app.dependency_overrides[get_verified_user] = override_verified_user
    UserContext.current_user = student
    with TestClient(app) as api:
        response = api.post(
            '/api/v1/evaluations/feedback',
            json={
                'type': 'rating',
                'data': {'rating': -1, 'model_id': 'isolated-model'},
                'meta': {'chat_id': 'api-chat', 'message_id': 'a1'},
            },
        )
    assert response.status_code == 200, response.text
    context = response.json()['meta']['runtime_context']
    assert context['model_id'] == 'isolated-model'
    assert context['latency_ms'] == 4000
    assert SECRET_BODY not in response.text
