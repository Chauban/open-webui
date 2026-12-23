"""Batch 2: per-step model routing, platform-failure submission and conversation sections."""

import asyncio
import copy
import sys
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))

import pytest
from sqlalchemy import func

from open_webui.models.chat_messages import ChatMessage
from open_webui.models.chats import Chat
from open_webui.models.education import Education, Submission
from open_webui.models.education_types import RevisionReading
from open_webui.models.teaching_trials import (
    AiCandidate,
    AssignmentAiRevision,
    DraftAiCandidate,
    TeachingCall,
)
from open_webui.services.education import teaching_runtime as runtime
from open_webui.services.education.conversation_sections import normalized_sections
from open_webui.test.apps.webui.routers.test_education_smoke import UserContext
from open_webui.test.apps.webui.routers.test_revision_coaching import (
    DRAFT,
    complete_first_read,
    setup,
    submit,
)
from open_webui.test.apps.webui.routers.test_teaching_trials import (
    education_client as base_education_client,
    env as base_env,
    payload,
    prepare,
    publish,
    student_session,
)

education_client = base_education_client
env = base_env

BASE_AI = {
    'prompt': '完整教师提示词',
    'model_id': 'model-A',
    'thinking': 'medium',
    'template_version': 1,
    'web_search': False,
}


# --------------------------------------------------------------------------------------
# W2.3 按任务分层模型路由
# --------------------------------------------------------------------------------------


def test_follow_up_routing_is_optional_and_keeps_historical_payloads():
    assert AiCandidate(**BASE_AI).model_dump() == BASE_AI
    assert DraftAiCandidate(**BASE_AI).model_dump() == BASE_AI
    assert AiCandidate.model_validate(BASE_AI).model_dump() == BASE_AI

    routed = AiCandidate(**BASE_AI, follow_up_model_id='model-B', follow_up_thinking_level='off')
    assert routed.model_dump()['follow_up_model_id'] == 'model-B'
    assert routed.model_dump()['follow_up_thinking_level'] == 'off'

    with pytest.raises(Exception):
        AiCandidate(**BASE_AI, follow_up_model_id='')
    with pytest.raises(Exception):
        AiCandidate(**BASE_AI, follow_up_thinking_level='turbo')
    with pytest.raises(Exception):
        AiCandidate(**BASE_AI, unknown_field='x')


def test_config_fingerprint_ignores_absent_follow_up_routing():
    config = {
        'ai': dict(BASE_AI),
        'binding': {'model_id': 'model-A'},
        'title': '题目',
        'description': '要求',
        'description_version': 1,
        'execution_version': 'v1',
        'validation_environment': 'env',
    }
    plain = runtime.config_fingerprint(config)

    explicit_none = copy.deepcopy(config)
    explicit_none['ai'].update(follow_up_model_id=None, follow_up_thinking_level=None)
    assert runtime.config_fingerprint(explicit_none) == plain

    routed = copy.deepcopy(config)
    routed['ai']['follow_up_model_id'] = 'model-B'
    assert runtime.config_fingerprint(routed) != plain


def test_only_follow_up_chat_is_rerouted():
    config = {
        'ai': {**BASE_AI, 'follow_up_model_id': 'model-B', 'follow_up_thinking_level': 'off'},
    }
    assert runtime.step_ai(config, 'first_read')['model_id'] == 'model-A'
    assert runtime.step_ai(config, 'first_read')['thinking'] == 'medium'
    assert runtime.step_ai(config, 'whole_review')['model_id'] == 'model-A'
    assert runtime.step_ai(config, 'revision_review')['thinking'] == 'medium'

    chat = runtime.step_ai(config, 'coaching_chat')
    assert chat['model_id'] == 'model-B'
    assert chat['thinking'] == 'off'

    assert runtime.is_follow_up_step(config, 'coaching_chat') is True
    assert runtime.is_follow_up_step(config, 'first_read') is False
    assert runtime.is_follow_up_step({'ai': dict(BASE_AI)}, 'coaching_chat') is False

    # Only a thinking level, without a separate model, still applies to follow-up chat.
    same_model = {'ai': {**BASE_AI, 'follow_up_thinking_level': 'off'}}
    assert runtime.step_ai(same_model, 'coaching_chat')['model_id'] == 'model-A'
    assert runtime.step_ai(same_model, 'coaching_chat')['thinking'] == 'off'


def test_install_binding_records_the_step_routing():
    config = {
        'ai': {**BASE_AI, 'follow_up_model_id': 'model-B', 'follow_up_thinking_level': 'off'},
        'binding': {
            'model_id': 'model-A',
            'params': {'temperature': 0.2},
            'capabilities': {'reasoning': True},
            'thinking_support': {},
        },
        'title': '题目',
        'description': '要求',
        'description_version': 1,
        'execution_version': 'v1',
        'validation_environment': 'env',
    }
    follow_up_binding = {
        'model_id': 'model-B',
        'params': {'temperature': 0.7},
        'capabilities': {'reasoning': True},
        'thinking_support': {},
    }
    original = copy.deepcopy(config)

    chat_request = SimpleNamespace(state=SimpleNamespace())
    chat_evidence = {'purpose': 'coaching_chat', 'attempts': []}
    installed = runtime.install_binding(chat_request, config, chat_evidence, follow_up_binding)
    assert installed['ai']['model_id'] == 'model-B'
    assert installed['ai']['thinking'] == 'off'
    # A rerouted step has no published generation parameters of its own.
    assert installed['binding']['params'] == {'temperature': 0.7}
    assert chat_evidence['routing'] == {
        'purpose': 'coaching_chat',
        'model_id': 'model-B',
        'thinking': 'off',
        'follow_up': True,
    }
    assert chat_evidence['requested_thinking'] == 'off'
    assert chat_evidence['config']['ai']['model_id'] == 'model-B'
    assert config == original

    read_request = SimpleNamespace(state=SimpleNamespace())
    read_evidence = {'purpose': 'first_read', 'attempts': []}
    installed = runtime.install_binding(read_request, config, read_evidence, dict(config['binding']))
    assert installed['ai']['model_id'] == 'model-A'
    assert installed['binding']['params'] == {'temperature': 0.2}
    assert read_evidence['routing'] == {
        'purpose': 'first_read',
        'model_id': 'model-A',
        'thinking': 'medium',
        'follow_up': False,
    }


def test_unauthorized_follow_up_model_is_rejected_at_publication(env):
    data = payload(env)
    data['ai']['follow_up_model_id'] = 'model-Z'
    prepared = prepare(env, data)
    assert publish(env, prepared).status_code == 409


def test_first_read_keeps_the_main_model_when_follow_up_is_configured(env):
    data = payload(env)
    data['ai']['follow_up_model_id'] = 'model-B'
    data['ai']['follow_up_thinking_level'] = 'off'
    assignment = publish(env, prepare(env, data)).json()[0]
    sid = student_session(env, assignment)
    reading = env.client.post(f'/api/v1/writing-sessions/{sid}/readings', json={'purpose': 'first_read'})
    assert reading.status_code == 200, reading.text
    assert reading.json()['model_id'] == 'model-A'
    assert env.calls[-1]['model'] == 'model-A'
    with env.factory() as db:
        call = db.query(TeachingCall).filter_by(session_id=sid, status='ready').one()
        assert call.context['routing'] == {
            'purpose': 'first_read',
            'model_id': 'model-A',
            'thinking': 'medium',
            'follow_up': False,
        }
        frozen = runtime.frozen_evidence(sid, db)
        assert frozen['calls'][0]['context']['config']['ai']['model_id'] == 'model-A'


def test_formal_follow_up_chat_uses_the_follow_up_model(env, monkeypatch):
    import open_webui.internal.db as internal_db
    import open_webui.main as main
    from starlette.requests import Request

    data = payload(env)
    data['ai']['follow_up_model_id'] = 'model-B'
    data['ai']['follow_up_thinking_level'] = 'off'
    published = publish(env, prepare(env, data))
    assert published.status_code == 200, published.text
    assignment = published.json()[0]
    sid = student_session(env, assignment)
    monkeypatch.setattr(internal_db, 'SessionLocal', env.factory)

    seen = {}

    async def provider(request, form_data, user, **kwargs):
        seen['binding'] = request.state.teaching_binding['ai']['model_id']
        runtime.record_provider_request(request, form_data)
        return {'choices': [{'message': {'content': '追问回复'}, 'finish_reason': 'stop'}]}

    monkeypatch.setattr(main, 'chat_completion_handler', provider)
    with env.factory() as db:
        folder_id = Education.get_writing_session_by_id(sid, db=db).folder_id
    request = Request(
        {'type': 'http', 'method': 'POST', 'path': '/api/chat/completions', 'headers': [], 'app': env.client.app}
    )
    body = {
        'model': 'model-A',
        'parent_id': None,
        'stream': False,
        'folder_id': folder_id,
        'id': str(uuid.uuid4()),
        'messages': [{'role': 'user', 'content': '我不同意这个判断。'}],
        'user_message': {
            'id': str(uuid.uuid4()),
            'role': 'user',
            'content': '我不同意这个判断。',
            'parentId': None,
        },
    }
    assert asyncio.run(main.chat_completion(request, body, env.student, client_request=True))
    assert seen['binding'] == 'model-B'

    with env.factory() as db:
        chat_call = (
            db.query(TeachingCall).filter_by(session_id=sid, status='ready').order_by(TeachingCall.sequence).all()[-1]
        )
        assert chat_call.context['purpose'] == 'coaching_chat'
        assert chat_call.context['routing'] == {
            'purpose': 'coaching_chat',
            'model_id': 'model-B',
            'thinking': 'off',
            'follow_up': True,
        }
        assert chat_call.context['config']['ai']['model_id'] == 'model-B'
        assert chat_call.context['config']['ai']['thinking'] == 'off'
        frozen = runtime.frozen_evidence(sid, db)
        assert frozen['calls'][0]['context']['config']['ai']['model_id'] == 'model-B'
        # 已发布的作业配置本身不被改写。
        revision = db.get(AssignmentAiRevision, assignment['current_ai_revision_id'])
        assert revision.config['ai']['model_id'] == 'model-A'
        assert revision.config['ai']['follow_up_model_id'] == 'model-B'


def test_teacher_ai_settings_and_student_summary_expose_the_follow_up_model(env):
    data = payload(env)
    data['ai']['follow_up_model_id'] = 'model-B'
    data['ai']['follow_up_thinking_level'] = 'off'
    assignment = publish(env, prepare(env, data)).json()[0]
    UserContext.current_user = env.teacher
    settings = env.client.get(f'/api/v1/teacher/assignments/{assignment["id"]}/ai-settings').json()
    steps = {step['key']: step for step in settings['steps']}
    assert steps['coaching_chat']['model_id'] == 'model-B'
    assert steps['coaching_chat']['thinking'] == 'off'
    assert steps['first_read']['model_id'] == 'model-A'
    assert steps['whole_review']['model_id'] == 'model-A'
    assert settings['coaching_thinking']['level'] == 'off'

    sid = student_session(env, assignment)
    summary = env.client.get(f'/api/v1/writing-sessions/{sid}/teaching-summary').json()
    assert summary['id'] == 'model-A'
    assert summary['follow_up'] == {'id': 'model-B', 'name': 'model-B'}


def test_admin_model_settings_list_the_follow_up_model(env):
    from open_webui.services.education import teaching_model_settings

    data = payload(env)
    data['ai']['follow_up_model_id'] = 'model-B'
    publish(env, prepare(env, data))
    with env.factory() as db:
        snapshot = teaching_model_settings.settings_snapshot(db)
    assert snapshot['assignments'][0]['model_id'] == 'model-A'
    assert snapshot['assignments'][0]['follow_up_model_id'] == 'model-B'


def test_published_config_without_follow_up_stays_byte_identical(env):
    assignment = publish(env, prepare(env)).json()[0]
    with env.factory() as db:
        revision = db.get(AssignmentAiRevision, assignment['current_ai_revision_id'])
        assert set(revision.config['ai']) == {
            'prompt',
            'model_id',
            'thinking',
            'template_version',
            'web_search',
        }


# --------------------------------------------------------------------------------------
# W2.5 平台故障时允许无初读提交
# --------------------------------------------------------------------------------------


def add_reading(factory, sid, *, status, created_at=None, error_type=None, sequence_no=1):
    with factory() as db:
        row = RevisionReading(
            id=str(uuid.uuid4()),
            writing_session_id=sid,
            sequence_no=sequence_no,
            purpose='first_read',
            source_hash=str(uuid.uuid4()),
            source_text=DRAFT,
            context={'error_type': error_type} if error_type else {},
            status=status,
            model_id='isolated-model',
            thinking='model_default',
            created_at=int(time.time()) if created_at is None else created_at,
        )
        db.add(row)
        db.commit()
        return row.id


@pytest.mark.parametrize(
    'state,expected',
    [
        ('never_read', 409),
        ('running_fresh', 409),
        ('student_cancelled', 409),
        ('student_reread', 409),
        ('platform_failed', 200),
        ('running_stalled', 200),
    ],
)
def test_submit_without_first_read_needs_a_provable_platform_failure(
    education_client, monkeypatch, state, expected
):
    client, teacher, _, student, _, factory = education_client
    assignment, sid, _ = setup(client, teacher, student)
    now = int(time.time())
    if state == 'running_fresh':
        add_reading(factory, sid, status='running', created_at=now - 10)
    elif state == 'running_stalled':
        add_reading(factory, sid, status='running', created_at=now - 200)
    elif state == 'platform_failed':
        add_reading(factory, sid, status='failed', error_type='RuntimeError')
    elif state == 'student_cancelled':
        add_reading(factory, sid, status='failed', error_type='CancelledError')
    elif state == 'student_reread':
        add_reading(factory, sid, status='failed', error_type='superseded_by_force_reread')

    # 客户端单方面声明不能绕过初读硬规则。
    assert submit(client, assignment, sid).status_code == 409
    result = submit(client, assignment, sid, allow_without_first_read=True)
    assert result.status_code == expected, result.text
    with factory() as db:
        if expected == 409:
            assert db.query(Submission).count() == 0
        else:
            frozen = db.get(Submission, result.json()['submission_id']).stats_json
            assert frozen['first_read_bypass']['not_student_fault'] is True
            assert frozen['first_read_bypass']['reason'] == (
                'platform_first_read_stalled' if state == 'running_stalled' else 'platform_first_read_failed'
            )
            assert frozen['first_read_bypass']['reading_id']
            assert frozen['revision_readings'] == []


def test_completed_first_read_never_records_a_bypass(education_client, monkeypatch):
    client, teacher, _, student, _, factory = education_client
    assignment, sid, _ = setup(client, teacher, student)
    complete_first_read(client, sid, monkeypatch)
    result = submit(client, assignment, sid, allow_without_first_read=True)
    assert result.status_code == 200, result.text
    with factory() as db:
        frozen = db.get(Submission, result.json()['submission_id']).stats_json
        assert 'first_read_bypass' not in frozen


def test_workspace_and_teacher_queue_report_the_bypass(education_client, monkeypatch):
    client, teacher, _, student, _, factory = education_client
    assignment, sid, _ = setup(client, teacher, student)
    workspace = client.get(f'/api/v1/assignments/{assignment["id"]}/workspace').json()
    assert workspace['can_submit_without_first_read'] is False
    assert workspace['first_read_bypass_reason'] is None

    add_reading(factory, sid, status='failed', error_type='RuntimeError')
    workspace = client.get(f'/api/v1/assignments/{assignment["id"]}/workspace').json()
    assert workspace['can_submit_without_first_read'] is True
    assert workspace['first_read_bypass_reason'] == 'platform_first_read_failed'

    assert submit(client, assignment, sid, allow_without_first_read=True).status_code == 200
    UserContext.current_user = teacher
    queue = client.get('/api/v1/teacher/review', params={'assignment_id': assignment['id']}).json()['items']
    assert queue[0]['first_read_bypass']['not_student_fault'] is True


# --------------------------------------------------------------------------------------
# W2.6c 单对话内分节对话
# --------------------------------------------------------------------------------------


def chat_body(title='Conversation'):
    return {
        'title': title,
        'history': {'messages': {}, 'currentId': None},
        'messages': [],
    }


def seed_dialogue(factory, chat_id, turns, prefix='m'):
    """Append a linear user/assistant chain; returns the bare message ids."""
    with factory() as db:
        chat = db.get(Chat, chat_id)
        # New messages continue the existing chain, exactly like a real follow-up turn.
        ids, parent = [], chat.current_message_id
        existing_max = (
            db.query(func.max(ChatMessage.created_at)).filter_by(chat_id=chat_id).scalar() or 0
        )
        now = max(int(time.time()), existing_max)
        for index, (role, content) in enumerate(turns, start=1):
            bare = f'{prefix}{index}'
            db.add(
                ChatMessage(
                    id=f'{chat_id}-{bare}',
                    chat_id=chat_id,
                    user_id=chat.user_id,
                    role=role,
                    parent_id=parent,
                    content=content,
                    done=True,
                    created_at=now + index,
                    updated_at=now + index,
                )
            )
            ids.append(bare)
            parent = bare
        chat.current_message_id = f'{chat_id}-{ids[-1]}'
        db.commit()
        return ids


def open_conversation(client, factory, sid):
    with factory() as db:
        folder = Education.get_writing_session_by_id(sid, db=db).folder_id
    created = client.post('/api/v1/chats/new', json={'chat': chat_body(), 'folder_id': folder})
    assert created.status_code == 200, created.text
    return created.json()['id']


def test_section_endpoint_requires_ownership_and_a_conversation(education_client):
    client, teacher, other, student, outsider, factory = education_client
    _, sid, _ = setup(client, teacher, student)
    path = f'/api/v1/writing-sessions/{sid}/conversation-sections'
    assert client.post(path).status_code == 409

    UserContext.current_user = other
    assert client.post(path).status_code == 403
    UserContext.current_user = outsider
    assert client.post(path).status_code == 403


def test_sections_trim_model_context_and_keep_every_historical_message(education_client):
    client, teacher, _, student, _, factory = education_client
    _, sid, _ = setup(client, teacher, student)
    chat_id = open_conversation(client, factory, sid)
    ids = seed_dialogue(
        factory,
        chat_id,
        [
            ('user', '第一段提问'),
            ('assistant', '第一段回答'),
            ('user', '第二段提问'),
            ('assistant', '第二段回答'),
        ],
    )

    with factory() as db:
        session = Education.get_writing_session_by_id(sid, db=db)
        assert [m['content'] for m in runtime.saved_dialogue(session, db)] == [
            '第一段提问',
            '第一段回答',
            '第二段提问',
            '第二段回答',
        ]
        assert runtime.active_conversation_section(session, db) is None

    opened = client.post(f'/api/v1/writing-sessions/{sid}/conversation-sections')
    assert opened.status_code == 200, opened.text
    section = opened.json()['section']
    assert section['index'] == 1
    assert section['after_message_id'] == ids[-1]

    # 同一界标不能重复开新段落。
    assert client.post(f'/api/v1/writing-sessions/{sid}/conversation-sections').status_code == 409

    with factory() as db:
        session = Education.get_writing_session_by_id(sid, db=db)
        # 新分节还没有消息：发给模型的历史为空，只剩本轮新提问与当前正文。
        assert runtime.saved_dialogue(session, db) == []
        assert runtime.active_conversation_section(session, db)['id'] == section['id']
        # 历史消息一条不少。
        assert db.query(ChatMessage).filter_by(chat_id=chat_id).count() == 4

    seed_dialogue(factory, chat_id, [('user', '新段落提问'), ('assistant', '新段落回答')], prefix='n')
    with factory() as db:
        assert db.get(ChatMessage, f'{chat_id}-n1').parent_id == f'{chat_id}-{ids[-1]}'
    # 上一条链仍然完整，新消息接在旧链尾部。
    with factory() as db:
        session = Education.get_writing_session_by_id(sid, db=db)
        assert [m['content'] for m in runtime.saved_dialogue(session, db)] == ['新段落提问', '新段落回答']
        assert db.query(ChatMessage).filter_by(chat_id=chat_id).count() == 6
        chat = db.get(Chat, chat_id)
        assert normalized_sections(chat)[0]['after_message_id'] == ids[-1]

    # 教师过程回放仍能看到完整、未删节的时间线，并带分节界标。
    from open_webui.services.education.analysis import get_prompt_timeline

    with factory() as db:
        session = Education.get_writing_session_by_id(sid, db=db)
        timeline = asyncio.run(get_prompt_timeline(session, db))
    assert [m['content'] for m in timeline] == [
        '第一段提问',
        '第一段回答',
        '第二段提问',
        '第二段回答',
        '新段落提问',
        '新段落回答',
    ]
    assert [m.get('section_index') for m in timeline] == [None, None, None, None, 1, None]


def test_reviewed_assignment_refuses_new_sections(education_client, monkeypatch):
    client, teacher, _, student, _, factory = education_client
    assignment, sid, _ = setup(client, teacher, student, scoring='total')
    chat_id = open_conversation(client, factory, sid)
    seed_dialogue(factory, chat_id, [('user', '提问'), ('assistant', '回答')])
    complete_first_read(client, sid, monkeypatch)
    submitted = submit(client, assignment, sid)
    assert submitted.status_code == 200, submitted.text
    UserContext.current_user = teacher
    review = client.post(
        f'/api/v1/teacher/submissions/{submitted.json()["submission_id"]}/review',
        json={'score': 90, 'review_status': 'reviewed', 'overall_comment': '已发布'},
    )
    assert review.status_code == 200, review.text
    UserContext.current_user = student
    assert client.post(f'/api/v1/writing-sessions/{sid}/conversation-sections').status_code == 409


def seed_raw_message(factory, chat_id, *, bare, role, content, parent_id, done=True, error=False):
    """Append one message with an explicit completion state; returns the bare id."""
    with factory() as db:
        chat = db.get(Chat, chat_id)
        now = int(time.time())
        db.add(
            ChatMessage(
                id=f'{chat_id}-{bare}',
                chat_id=chat_id,
                user_id=chat.user_id,
                role=role,
                parent_id=parent_id,
                content=content,
                done=done,
                error=error,
                created_at=now,
                updated_at=now,
            )
        )
        chat.current_message_id = f'{chat_id}-{bare}'
        db.commit()
        return bare


def test_workspace_exposes_persisted_sections(education_client):
    client, teacher, _, student, _, factory = education_client
    assignment, sid, _ = setup(client, teacher, student)
    chat_id = open_conversation(client, factory, sid)
    ids = seed_dialogue(factory, chat_id, [('user', '提问'), ('assistant', '回答')])
    client.post(f'/api/v1/writing-sessions/{sid}/conversation-sections')
    workspace = client.get(f'/api/v1/assignments/{assignment["id"]}/workspace').json()
    assert workspace['conversation_sections'] == [
        {
            'id': workspace['conversation_sections'][0]['id'],
            'index': 1,
            'after_message_id': ids[-1],
            'created_at': workspace['conversation_sections'][0]['created_at'],
        }
    ]


# --------------------------------------------------------------------------------------
# 第 1 轮返工：M-1 / M-2 / L-1 / L-6
# --------------------------------------------------------------------------------------


def test_fresh_retry_blocks_the_bypass_of_an_older_platform_failure(education_client):
    from open_webui.services.education.revision_reading import first_read_platform_failure

    client, teacher, _, student, _, factory = education_client
    assignment, sid, _ = setup(client, teacher, student)
    now = int(time.time())
    # 历史上有一次平台失败，学生随后发起的健康重试仍在进行中。
    add_reading(factory, sid, status='failed', error_type='RuntimeError', sequence_no=1, created_at=now - 600)
    add_reading(factory, sid, status='running', sequence_no=2, created_at=now - 10)

    with factory() as db:
        assert first_read_platform_failure(sid, db) is None
    workspace = client.get(f'/api/v1/assignments/{assignment["id"]}/workspace').json()
    assert workspace['can_submit_without_first_read'] is False
    assert workspace['first_read_bypass_reason'] is None
    assert submit(client, assignment, sid, allow_without_first_read=True).status_code == 409
    with factory() as db:
        assert db.query(Submission).count() == 0


def test_follow_up_thinking_level_alone_counts_as_layered_routing():
    config = {
        'ai': {**BASE_AI, 'follow_up_thinking_level': 'off'},
        'binding': {
            'model_id': 'model-A',
            'params': {'temperature': 0.2},
            'capabilities': {'reasoning': True},
            'thinking_support': {},
        },
        'title': '题目',
        'description': '要求',
        'description_version': 1,
        'execution_version': 'v1',
        'validation_environment': 'env',
    }

    chat_request = SimpleNamespace(state=SimpleNamespace())
    chat_evidence = {'purpose': 'coaching_chat', 'attempts': []}
    installed = runtime.install_binding(chat_request, config, chat_evidence, dict(config['binding']))
    assert installed['ai']['model_id'] == 'model-A'
    assert installed['ai']['thinking'] == 'off'
    # 没有换模型：已发布的生成参数仍然生效。
    assert installed['binding']['params'] == {'temperature': 0.2}
    assert chat_evidence['routing'] == {
        'purpose': 'coaching_chat',
        'model_id': 'model-A',
        'thinking': 'off',
        'follow_up': True,
    }

    read_request = SimpleNamespace(state=SimpleNamespace())
    read_evidence = {'purpose': 'first_read', 'attempts': []}
    runtime.install_binding(read_request, config, read_evidence, dict(config['binding']))
    assert read_evidence['routing']['follow_up'] is False
    assert read_evidence['routing']['thinking'] == 'medium'


def test_from_scratch_assignment_refuses_conversation_sections(education_client):
    client, teacher, _, student, _, factory = education_client
    _, sid, _ = setup(client, teacher, student, mode='from_scratch')
    chat_id = open_conversation(client, factory, sid)
    seed_dialogue(factory, chat_id, [('user', '提问'), ('assistant', '回答')])

    refused = client.post(f'/api/v1/writing-sessions/{sid}/conversation-sections')
    assert refused.status_code == 409, refused.text
    assert 'revision' in refused.json()['detail']
    with factory() as db:
        assert normalized_sections(db.get(Chat, chat_id)) == []


def test_section_needs_at_least_one_valid_message(education_client):
    client, teacher, _, student, _, factory = education_client
    _, sid, _ = setup(client, teacher, student)
    chat_id = open_conversation(client, factory, sid)

    # 对话里还没有任何消息：拒绝空开段。
    refused = client.post(f'/api/v1/writing-sessions/{sid}/conversation-sections')
    assert refused.status_code == 409, refused.text
    with factory() as db:
        assert normalized_sections(db.get(Chat, chat_id)) == []

    # 只有一条出错/未完成的助手消息：有效链为空，同样拒绝。
    seed_raw_message(
        factory,
        chat_id,
        bare='e1',
        role='assistant',
        content='出错的回复',
        parent_id=None,
        done=False,
        error=True,
    )
    assert client.post(f'/api/v1/writing-sessions/{sid}/conversation-sections').status_code == 409
    with factory() as db:
        assert normalized_sections(db.get(Chat, chat_id)) == []


def test_section_boundary_falls_back_to_the_nearest_valid_chain_message(education_client):
    client, teacher, _, student, _, factory = education_client
    _, sid, _ = setup(client, teacher, student)
    chat_id = open_conversation(client, factory, sid)
    ids = seed_dialogue(factory, chat_id, [('user', '第一段提问'), ('assistant', '第一段回答')])
    # 当前消息是一条出错的助手回复：界标必须回退到最近的、有效链上的消息。
    seed_raw_message(
        factory,
        chat_id,
        bare='e1',
        role='assistant',
        content='出错的回复',
        parent_id=f'{chat_id}-{ids[-1]}',
        done=False,
        error=True,
    )

    opened = client.post(f'/api/v1/writing-sessions/{sid}/conversation-sections')
    assert opened.status_code == 200, opened.text
    assert opened.json()['section']['after_message_id'] == ids[-1]

    with factory() as db:
        session = Education.get_writing_session_by_id(sid, db=db)
        # 界标落在有效链上：新段落还没有消息，发给模型的历史为空。
        assert runtime.saved_dialogue(session, db) == []
        assert db.query(ChatMessage).filter_by(chat_id=chat_id).count() == 3
