"""Scheme 3 tiered multimodal direct reading across formal assignments and teacher trials."""

import asyncio
import copy
import io
import json
import sys
import uuid
import zipfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))

import pytest
from docx import Document
from fpdf import FPDF
from lxml import etree
from open_webui.models.config import Config
from open_webui.models.education import Assignment, Submission
from open_webui.models.models import ModelForm, Models
from open_webui.models.teaching_trials import TeachingCall, TeachingTrialEvent
from open_webui.services.education import materials
from open_webui.services.education import teaching_runtime as runtime
from open_webui.services.education import teaching_trials as trials
from open_webui.test.apps.webui.routers.test_education_smoke import (
    UserContext,
    _reflection_questions,
    _rubric_schema,
    _submit_body,
)
from open_webui.test.apps.webui.routers.test_education_smoke import (
    education_client as base_education_client,
)
from open_webui.test.apps.webui.routers.test_writing_materials import (
    pdf_document,
    picture,
    word_document,
)
from open_webui.test.apps.webui.routers.test_writing_materials import (
    storage as isolated_storage,
)

education_client = base_education_client
storage = isolated_storage

DRAFT = '本段提出一个需要证明的判断，理由和证据之间仍有需要解释的联系。' * 12


def _native_pdf_bytes(text: str = 'This is a pure native PDF academic essay with sufficient length.') -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font('Helvetica', size=12)
    pdf.multi_cell(0, 8, text)
    return bytes(pdf.output())


def _docx_with_chart() -> bytes:
    base = word_document()
    chart_xml = (
        '<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        '<c:chart><c:title><c:tx><c:rich><a:p><a:r><a:t>各年文献引用次数</a:t></a:r></a:p></c:rich></c:tx></c:title>'
        '<c:plotArea><c:barChart><c:ser>'
        '<c:tx><c:strRef><c:strCache><c:pt idx="0"><c:v>期刊引用</c:v></c:pt></c:strCache></c:strRef></c:tx>'
        '<c:cat><c:strRef><c:strCache><c:pt idx="0"><c:v>2022</c:v></c:pt><c:pt idx="1"><c:v>2023</c:v></c:pt></c:strCache></c:strRef></c:cat>'
        '<c:val><c:numRef><c:numCache><c:pt idx="0"><c:v>14</c:v></c:pt><c:pt idx="1"><c:v>29</c:v></c:pt></c:numCache></c:numRef></c:val>'
        '</c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>'
    ).encode('utf-8')
    with zipfile.ZipFile(io.BytesIO(base)) as src:
        entries = {name: src.read(name) for name in src.namelist()}
    rels = etree.fromstring(entries['word/_rels/document.xml.rels'])
    etree.SubElement(
        rels,
        'Relationship',
        {
            'Id': 'rIdChart1',
            'Type': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/chart',
            'Target': 'charts/chart1.xml',
        },
    )
    entries['word/_rels/document.xml.rels'] = etree.tostring(rels)
    doc = etree.fromstring(entries['word/document.xml'])
    p = doc.find(f'.//{{{materials.W}}}p')
    etree.SubElement(
        p,
        '{http://schemas.openxmlformats.org/drawingml/2006/chart}chart',
        {f'{{{materials.R}}}id': 'rIdChart1'},
    )
    entries['word/document.xml'] = etree.tostring(doc)
    entries['word/charts/chart1.xml'] = chart_xml
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as dst:
        for name, content in entries.items():
            dst.writestr(name, content)
    return out.getvalue()


@pytest.fixture
def mm_env(education_client, storage, monkeypatch):
    client, teacher, other, student, _, factory = education_client
    caps = {
        'model-pdf': {'reasoning': True, 'vision': True, 'pdf_input': True},
        'model-vision': {'reasoning': True, 'vision': True, 'pdf_input': False},
        'model-text': {'reasoning': True, 'vision': False, 'pdf_input': False},
    }
    client.app.state.MODELS = {
        mid: {
            'id': mid,
            'name': mid,
            'info': {
                'access_grants': [{'principal_type': 'user', 'principal_id': '*', 'permission': 'read'}],
                'meta': {'capabilities': c},
            },
        }
        for mid, c in caps.items()
    }
    for mid, c in caps.items():
        if not asyncio.run(Models.get_model_by_id(mid)):
            form = ModelForm(
                id=mid,
                name=mid,
                params={},
                meta={'capabilities': c},
                access_grants=[{'principal_type': 'user', 'principal_id': '*', 'permission': 'read'}],
            )
            assert asyncio.run(Models.insert_new_model(form, teacher.id))
    client.app.state.OPENAI_MODELS = {}
    asyncio.run(
        Config.upsert(
            {
                'education.teaching_models': {
                    'model_ids': ['model-pdf', 'model-vision', 'model-text'],
                    'recommended_model_id': 'model-pdf',
                }
            }
        )
    )
    import open_webui.internal.db as internal_db

    monkeypatch.setattr(internal_db, 'SessionLocal', factory)
    monkeypatch.setattr(runtime, 'get_db_context', factory)
    monkeypatch.setattr(trials, 'get_db_context', factory)

    calls = []

    async def provider(request, form_data, user, **kwargs):
        calls.append(copy.deepcopy(form_data))
        runtime.record_provider_request(request, form_data)
        return {
            'id': 'provider-mm',
            'choices': [{'message': {'content': '已完整阅读图文与材料。'}, 'finish_reason': 'stop'}],
            'usage': {'total_tokens': 42},
        }

    monkeypatch.setattr('open_webui.utils.chat.generate_chat_completion', provider)
    monkeypatch.setattr('open_webui.services.education.ai_steps.generate_chat_completion', provider)
    UserContext.current_user = teacher
    classroom = client.post('/api/v1/classrooms', json={'name': '多模态实验班'}).json()['classroom']
    return SimpleNamespace(
        client=client,
        teacher=teacher,
        other=other,
        student=student,
        factory=factory,
        classroom=classroom,
        calls=calls,
    )


def _create_and_publish(env, model_id='model-pdf', *, image_reading_enabled=True):
    UserContext.current_user = env.teacher
    prep = env.client.post(
        '/api/v1/teacher/teaching-preparations',
        json={
            'payload': {
                'assignment': {
                    'title': '多模态论文写作',
                    'description': '请结合图表与文献完成论证',
                    'classroom_ids': [env.classroom['id']],
                    'due_at': 2000000000,
                    'task_mode': 'revise_argument',
                    'score_max': 100,
                    'rubric_schema': _rubric_schema(),
                    'image_reading_enabled': image_reading_enabled,
                },
                'ai': {'prompt': '请先阅读论文图文再提出建议', 'model_id': model_id, 'thinking': 'medium', 'template_version': 1},
            }
        },
    ).json()
    res = env.client.post(
        f'/api/v1/teacher/teaching-preparations/{prep["id"]}/publish',
        json={
            'expected_revision': prep['revision'],
            'idempotency_key': 'pub-' + prep['id'],
            'change_summary': '发布多模态版本',
        },
    )
    assert res.status_code == 200, res.text
    assignment = res.json()[0]
    UserContext.current_user = env.student
    env.client.post('/api/v1/classrooms/join', json={'invite_code': env.classroom['invite_code']})
    workspace = env.client.get(f'/api/v1/assignments/{assignment["id"]}/workspace')
    assert workspace.status_code == 200, workspace.text
    sid = workspace.json()['writing_session']['id']
    return prep, assignment, sid


def test_new_assignment_defaults_image_reading_enabled_true(mm_env):
    UserContext.current_user = mm_env.teacher
    res = mm_env.client.post(
        '/api/v1/assignments',
        json={
            'title': '默认开启识图作业',
            'classroom_ids': [mm_env.classroom['id']],
            'due_at': 2000000000,
            'score_max': 100,
            'rubric_schema': _rubric_schema(),
        },
    )
    assert res.status_code == 200, res.text
    assert res.json()[0]['image_reading_enabled'] is True


def test_l1_native_pdf_l1_to_l2_transition_and_audit_sanitization(mm_env, monkeypatch):
    import open_webui.internal.db as internal_db
    import open_webui.main as main
    from starlette.requests import Request

    _, assignment, sid = _create_and_publish(mm_env, model_id='model-pdf')
    pdf_bytes = pdf_document()
    imported = mm_env.client.post(
        f'/api/v1/writing-sessions/{sid}/import/document',
        files={'file': ('paper.pdf', pdf_bytes, 'application/pdf')},
    )
    assert imported.status_code == 200, imported.text
    body = imported.json()
    mid = body['material']['id']

    # Confirm unmodified imported PDF as draft baseline -> L1 native_pdf on first_read.
    confirmed = mm_env.client.post(
        f'/api/v1/writing-sessions/{sid}/draft-baseline',
        json={
            'text': body['text'],
            'content_json': body['content_json'],
            'materials': [{'id': mid}],
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    reading = mm_env.client.post(f'/api/v1/writing-sessions/{sid}/readings', json={'purpose': 'first_read'})
    assert reading.status_code == 200, reading.text
    assert reading.json()['status'] == 'ready'

    last_user_content = mm_env.calls[-1]['messages'][-1]['content']
    assert isinstance(last_user_content, list)
    file_parts = [p for p in last_user_content if p.get('type') == 'file']
    assert len(file_parts) == 1
    assert file_parts[0]['file']['filename'] == 'paper.pdf'
    assert file_parts[0]['file']['file_data'].startswith('data:application/pdf;base64,')

    with mm_env.factory() as db:
        call = db.query(TeachingCall).filter_by(session_id=sid).one()
        assert call.context['delivery_mode'] == 'native_pdf'
        dumped_call = json.dumps(call.context, ensure_ascii=False)
        assert 'data:application/pdf;base64,' not in dumped_call
        assert '[omitted base64 file:' in dumped_call

    # Edit prose -> L1 automatically transitions to L2 interleaved_vision on coaching chat!
    edited_doc = copy.deepcopy(body['content_json'])
    edited_doc['content'].insert(0, {'type': 'paragraph', 'content': [{'type': 'text', 'text': '学生新增的论证段落。'}]})
    assert mm_env.client.post(f'/api/v1/writing-sessions/{sid}/autosave', json={'content_json': edited_doc}).status_code == 200

    monkeypatch.setattr(internal_db, 'SessionLocal', mm_env.factory)

    async def chat_provider(request, form_data, user):
        mm_env.calls.append(copy.deepcopy(form_data))
        runtime.record_provider_request(request, form_data)
        return {'id': 'chat-1', 'choices': [{'message': {'content': '已看到你新增的段落和配图。'}, 'finish_reason': 'stop'}]}

    monkeypatch.setattr(main, 'chat_completion_handler', chat_provider)
    with mm_env.factory() as db:
        from open_webui.models.chats import Chat
        from open_webui.models.education import Education

        ws = Education.get_writing_session_by_id(sid, db=db)
        folder_id = ws.folder_id
        chat_row = db.query(Chat).filter_by(folder_id=folder_id).first()
        chat_id = chat_row.id if chat_row else None

    req = Request({'type': 'http', 'method': 'POST', 'path': '/api/chat/completions', 'headers': [], 'app': mm_env.client.app})
    chat_res = asyncio.run(
        main.chat_completion(
            req,
            {
                'model': 'model-pdf',
                'folder_id': folder_id,
                **({'chat_id': chat_id} if chat_id else {'parent_id': None}),
                'id': str(uuid.uuid4()),
                'stream': False,
                'messages': [{'role': 'user', 'content': '看看我改过后的段落和图片'}],
            },
            mm_env.student,
            client_request=True,
        )
    )
    assert chat_res
    chat_user_content = mm_env.calls[-1]['messages'][-1]['content']
    assert isinstance(chat_user_content, list)
    assert any(p.get('type') == 'image_url' for p in chat_user_content)
    assert not any(p.get('type') == 'file' for p in chat_user_content)
    assert '学生新增的论证段落。' in json.dumps(chat_user_content, ensure_ascii=False)

    # Submit and verify frozen submission evidence has NO raw base64 blobs.
    sub_res = mm_env.client.post(
        f'/api/v1/assignments/{assignment["id"]}/submit',
        json={
            **_submit_body(sid, '学生新增的论证段落。\n' + body['text']),
            'final_content_json': edited_doc,
        },
    )
    assert sub_res.status_code == 200, sub_res.text
    with mm_env.factory() as db:
        sub = db.get(Submission, sub_res.json()['submission_id'])
        dumped_stats = json.dumps(sub.stats_json, ensure_ascii=False)
        assert 'data:image/' not in dumped_stats
        assert 'data:application/pdf;base64,' not in dumped_stats


def test_text_only_native_pdf_still_triggers_l1_when_pdf_input_enabled(mm_env):
    _, _, sid = _create_and_publish(mm_env, model_id='model-pdf')
    pdf_bytes = _native_pdf_bytes()
    imported = mm_env.client.post(
        f'/api/v1/writing-sessions/{sid}/import/document',
        files={'file': ('pure-text.pdf', pdf_bytes, 'application/pdf')},
    ).json()
    assert imported['material']['blocks'] == []
    assert mm_env.client.post(
        f'/api/v1/writing-sessions/{sid}/draft-baseline',
        json={'text': imported['text'], 'content_json': imported['content_json'], 'materials': [{'id': imported['material']['id']}]},
    ).status_code == 200
    reading = mm_env.client.post(f'/api/v1/writing-sessions/{sid}/readings', json={'purpose': 'first_read'})
    assert reading.status_code == 200, reading.text
    content = mm_env.calls[-1]['messages'][-1]['content']
    assert isinstance(content, list)
    assert any(p.get('type') == 'file' and p['file']['filename'] == 'pure-text.pdf' for p in content)


def test_l2_interleaved_for_vision_model_and_l3_text_only_for_non_vision(mm_env):
    # Vision-only model (e.g., DeepSeek multimodal without native PDF file part) gets L2 image_url parts.
    _, _, sid_v = _create_and_publish(mm_env, model_id='model-vision')
    imported_v = mm_env.client.post(
        f'/api/v1/writing-sessions/{sid_v}/import/document',
        files={'file': ('paper.pdf', pdf_document(), 'application/pdf')},
    ).json()
    assert mm_env.client.post(
        f'/api/v1/writing-sessions/{sid_v}/draft-baseline',
        json={'text': imported_v['text'], 'content_json': imported_v['content_json'], 'materials': [{'id': imported_v['material']['id']}]},
    ).status_code == 200
    assert mm_env.client.post(f'/api/v1/writing-sessions/{sid_v}/readings', json={'purpose': 'first_read'}).status_code == 200
    content_v = mm_env.calls[-1]['messages'][-1]['content']
    assert isinstance(content_v, list)
    assert any(p.get('type') == 'image_url' for p in content_v)
    assert not any(p.get('type') == 'file' for p in content_v)

    # Text-only model gets L3 plain string without image_url or file parts.
    _, _, sid_t = _create_and_publish(mm_env, model_id='model-text')
    imported_t = mm_env.client.post(
        f'/api/v1/writing-sessions/{sid_t}/import/document',
        files={'file': ('paper.docx', word_document(), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')},
    ).json()
    assert mm_env.client.post(
        f'/api/v1/writing-sessions/{sid_t}/draft-baseline',
        json={'text': imported_t['text'], 'content_json': imported_t['content_json'], 'materials': [{'id': imported_t['material']['id']}]},
    ).status_code == 200
    assert mm_env.client.post(f'/api/v1/writing-sessions/{sid_t}/readings', json={'purpose': 'first_read'}).status_code == 200
    content_t = mm_env.calls[-1]['messages'][-1]['content']
    assert isinstance(content_t, str)
    assert 'data:image/' not in content_t


def test_word_chart_extraction_preserves_docx_and_hides_derived_pdf_asset(mm_env):
    docx_bytes = _docx_with_chart()
    parsed = materials.parse_document('chart.docx', docx_bytes)
    assert parsed.needs_derived_pdf is True
    chart_blocks = [b for b in parsed.blocks if b.kind == 'chart']
    assert len(chart_blocks) == 1
    assert chart_blocks[0].status == 'read'
    assert '各年文献引用次数' in chart_blocks[0].text
    assert '柱状图' in chart_blocks[0].text
    assert '2022=14' in chart_blocks[0].text

    _, _, sid = _create_and_publish(mm_env, model_id='model-vision')
    imported = mm_env.client.post(
        f'/api/v1/writing-sessions/{sid}/import/document',
        files={'file': ('chart.docx', docx_bytes, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')},
    ).json()
    mid = imported['material']['id']
    assert mm_env.client.get(f'/api/v1/writing-materials/{mid}/assets/original').content == docx_bytes
    assert mm_env.client.get(f'/api/v1/writing-materials/{mid}/assets/derived.pdf').status_code == 404

    assert mm_env.client.put(
        f'/api/v1/writing-sessions/{sid}/pending-draft',
        json={'content_json': imported['content_json'], 'materials': [{'id': mid}], 'expected_revision': 0},
    ).status_code == 200
    exported = mm_env.client.post(
        f'/api/v1/writing-sessions/{sid}/export/word',
        json={'content_json': imported['content_json'], 'pending': True},
    )
    assert exported.status_code == 200
    assert exported.headers['content-type'] == 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'


def test_trial_workbench_multimodal_import_acl_and_parallel_comparison(mm_env):
    prep, _, _ = _create_and_publish(mm_env, model_id='model-pdf')
    UserContext.current_user = mm_env.teacher
    work = mm_env.client.post(
        '/api/v1/teacher/teaching-workbenches',
        json={'preparation_id': prep['id']},
    ).json()

    # Import scanned PDF (no text, image-only) and standalone image.
    scan_bytes = pdf_document(scan=True)
    imported_scan = mm_env.client.post(
        f'/api/v1/teacher/teaching-workbenches/{work["id"]}/import-sample',
        files={'file': ('scan.pdf', scan_bytes, 'application/pdf')},
    )
    assert imported_scan.status_code == 200, imported_scan.text
    scan_body = imported_scan.json()
    assert scan_body['image_count'] == 1
    assert scan_body['has_native_pdf'] is True
    mid = scan_body['material']['id']

    # Teacher asset access & strict isolation.
    assert mm_env.client.get(f'/api/v1/teacher/teaching-trial-materials/{mid}/assets/original').content == scan_bytes
    assert mm_env.client.get(f'/api/v1/teacher/teaching-trial-materials/{mid}/assets/derived.pdf').status_code == 404
    UserContext.current_user = mm_env.other
    assert mm_env.client.get(f'/api/v1/teacher/teaching-trial-materials/{mid}/assets/original').status_code == 404
    UserContext.current_user = mm_env.teacher

    # Compare model-pdf (L1 native_pdf) vs model-vision (L2 interleaved_vision) on the same sample!
    payload = copy.deepcopy(work['payload'])
    payload['sample'] = scan_body['text']
    payload['sample_json'] = scan_body['content_json']
    payload['sample_material_ids'] = [mid]
    payload['candidates'].append({**payload['candidates'][0], 'model_id': 'model-vision'})
    saved_work = mm_env.client.put(
        f'/api/v1/teacher/teaching-workbenches/{work["id"]}',
        json={'expected_revision': work['revision'], 'payload': payload},
    ).json()
    group = mm_env.client.post(
        f'/api/v1/teacher/teaching-workbenches/{work["id"]}/comparisons',
        json={'expected_revision': saved_work['revision'], 'idempotency_key': str(uuid.uuid4())},
    ).json()
    assert len(group['trials']) == 2

    pdf_trial, vision_trial = group['trials']
    for trial_row in (pdf_trial, vision_trial):
        res = mm_env.client.post(
            f'/api/v1/teacher/teaching-trials/{trial_row["id"]}/actions',
            json={
                'expected_sequence': 0,
                'idempotency_key': str(uuid.uuid4()),
                'action': 'confirm',
                'text': payload['sample'],
                'content_json': payload['sample_json'],
            },
        )
        assert res.status_code == 200, res.text

    pdf_call = [c for c in mm_env.calls if c['model'] == 'model-pdf'][-1]
    vision_call = [c for c in mm_env.calls if c['model'] == 'model-vision'][-1]
    assert any(p.get('type') == 'file' for p in pdf_call['messages'][-1]['content'])
    assert any(p.get('type') == 'image_url' for p in vision_call['messages'][-1]['content'])
    assert not any(p.get('type') == 'file' for p in vision_call['messages'][-1]['content'])

    # Edit trial draft prose and follow up -> model-pdf switches to L2 interleaved_vision and saves sanitized audit!
    edited = copy.deepcopy(payload['sample_json'])
    edited['content'].insert(0, {'type': 'paragraph', 'content': [{'type': 'text', 'text': '教师补充修改的样稿段落。'}]})
    save_res = mm_env.client.post(
        f'/api/v1/teacher/teaching-trials/{pdf_trial["id"]}/actions',
        json={
            'expected_sequence': 1,
            'idempotency_key': str(uuid.uuid4()),
            'action': 'save',
            'text': '教师补充修改的样稿段落。',
            'content_json': edited,
        },
    )
    assert save_res.status_code == 200, save_res.text
    chat_res = mm_env.client.post(
        f'/api/v1/teacher/teaching-trials/{pdf_trial["id"]}/actions',
        json={
            'expected_sequence': 2,
            'idempotency_key': str(uuid.uuid4()),
            'action': 'coaching_chat',
            'text': '看看我补充这段之后怎么样？',
        },
    )
    assert chat_res.status_code == 200, chat_res.text
    latest_pdf_call = [c for c in mm_env.calls if c['model'] == 'model-pdf'][-1]
    assert any(p.get('type') == 'image_url' for p in latest_pdf_call['messages'][-1]['content'])
    assert not any(p.get('type') == 'file' for p in latest_pdf_call['messages'][-1]['content'])

    with mm_env.factory() as db:
        events = db.query(TeachingTrialEvent).filter_by(trial_id=pdf_trial['id']).all()
        dumped_events = json.dumps([e.call for e in events if e.call], ensure_ascii=False)
        assert 'data:application/pdf;base64,' not in dumped_events
        assert 'data:image/' not in dumped_events
