"""Tests for API native PDF input probing and LibreOffice worker isolation."""

import asyncio
import base64
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from open_webui.internal import db as internal_db
from open_webui.models.access_grants import AccessGrants
from open_webui.models.models import ModelForm, ModelMeta, ModelParams, Models
from open_webui.routers import openai
from open_webui.routers.models import router as models_router
from open_webui.services.education import materials
from open_webui.test.apps.webui.routers.test_model_fallback import routing as base_routing
from open_webui.test.apps.webui.routers.test_model_health import records as health_records
from open_webui.test.util.database import migrated_database
from open_webui.utils.auth import get_current_user
from pypdf import PdfReader
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from starlette.responses import JSONResponse

routing = base_routing
records = health_records


@pytest.fixture
def probe_env(monkeypatch):
    with migrated_database() as url:
        async_url = url.replace('sqlite:///', 'sqlite+aiosqlite:///', 1)
        async_engine = create_async_engine(async_url, poolclass=NullPool)
        async_factory = async_sessionmaker(async_engine, expire_on_commit=False)
        monkeypatch.setattr(internal_db, 'AsyncSessionLocal', async_factory)

        admin = SimpleNamespace(id='admin-1', role='admin', email='admin@example.com', name='Admin')
        teacher = SimpleNamespace(id='teacher-1', role='user', email='teacher@example.com', name='Teacher')
        holder = {'user': admin}

        async def _override_session():
            async with async_factory() as session:
                yield session

        app = FastAPI()
        app.include_router(models_router, prefix='/api/v1/models')
        app.dependency_overrides[internal_db.get_async_session] = _override_session
        app.dependency_overrides[get_current_user] = lambda: holder['user']
        app.state.MODELS = {
            'gemini-pro': {'id': 'gemini-pro', 'name': 'Gemini Pro'},
            'deepseek-chat': {'id': 'deepseek-chat', 'name': 'DeepSeek Chat'},
        }

        calls = []

        async def fake_chat(request, form_data, user, **kwargs):
            calls.append((form_data, kwargs))
            content = form_data['messages'][-1]['content']
            file_part = next(p for p in content if p.get('type') == 'file')
            pdf_bytes = base64.b64decode(file_part['file']['file_data'].split(',', 1)[1])
            pdf_text = ''.join((page.extract_text() or '') for page in PdfReader(io.BytesIO(pdf_bytes)).pages)
            code = pdf_text.split('PDF PROBE CODE:', 1)[1].strip()
            mode = form_data['model']
            if mode == 'gemini-pro':
                return {'choices': [{'message': {'content': code}}]}
            if mode == 'deepseek-chat':
                return {'choices': [{'message': {'content': 'NO_PDF'}}]}
            return JSONResponse(status_code=400, content={'error': {'message': 'file part not supported'}})

        monkeypatch.setattr('open_webui.utils.chat.generate_chat_completion', fake_chat)

        yield SimpleNamespace(
            client=TestClient(app),
            app=app,
            holder=holder,
            admin=admin,
            teacher=teacher,
            calls=calls,
        )
        asyncio.run(async_engine.dispose())


def test_probe_supported_and_preserves_public_access_grants(probe_env):
    async def seed():
        await Models.insert_new_model(
            ModelForm(
                id='gemini-pro',
                name='Gemini Pro',
                meta=ModelMeta(capabilities={'vision': True, 'pdf_input': False}),
                params=ModelParams(),
                access_grants=[{'principal_type': 'user', 'principal_id': '*', 'permission': 'read'}],
            ),
            'admin-1',
        )

    asyncio.run(seed())

    res = probe_env.client.post(
        '/api/v1/models/model/probe-pdf-input',
        json={'id': 'gemini-pro', 'save': True},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body['supported'] is True
    assert body['status'] == 'supported'
    assert body['saved'] is True

    form_data, kwargs = probe_env.calls[-1]
    assert kwargs['bypass_filter'] is True
    assert kwargs['bypass_system_prompt'] is True
    assert form_data['metadata'] == {'disable_fallback': True, 'capability_probe': True}

    updated = asyncio.run(Models.get_model_by_id('gemini-pro'))
    assert updated.meta.capabilities['pdf_input'] is True
    assert updated.meta.capabilities['vision'] is True
    assert updated.meta.model_dump()['pdf_input_probe']['status'] == 'supported'
    grants = asyncio.run(AccessGrants.get_grants_by_resource('model', 'gemini-pro'))
    assert any(g.principal_type == 'user' and g.principal_id == '*' and g.permission == 'read' for g in grants)


def test_probe_silent_ignore_and_provider_error(probe_env):
    ignored = probe_env.client.post(
        '/api/v1/models/model/probe-pdf-input',
        json={'id': 'deepseek-chat', 'name': 'DeepSeek Chat', 'save': True},
    )
    assert ignored.status_code == 200, ignored.text
    assert ignored.json()['supported'] is False
    assert ignored.json()['status'] == 'ignored'
    stored = asyncio.run(Models.get_model_by_id('deepseek-chat'))
    assert stored is not None
    assert stored.meta.capabilities['pdf_input'] is False

    probe_env.app.state.MODELS['bad-gateway'] = {'id': 'bad-gateway', 'name': 'Bad Gateway'}
    rejected = probe_env.client.post(
        '/api/v1/models/model/probe-pdf-input',
        json={'id': 'bad-gateway', 'save': False},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()['supported'] is False
    assert rejected.json()['status'] == 'rejected'
    assert 'file part not supported' in rejected.json()['detail']


def test_probe_requires_admin(probe_env):
    probe_env.holder['user'] = probe_env.teacher
    res = probe_env.client.post(
        '/api/v1/models/model/probe-pdf-input',
        json={'id': 'gemini-pro'},
    )
    assert res.status_code in (401, 403)


def test_probe_bypasses_fallback_and_health_recorder(routing, records):
    routing.outcomes[:] = [TimeoutError()]
    body = {
        **routing.body,
        'metadata': {'disable_fallback': True, 'capability_probe': True},
    }
    with pytest.raises(HTTPException) as exc:
        asyncio.run(openai.generate_chat_completion(routing.request, body, routing.user))
    # 探针禁用备用线路时走主线路直发：超时同样统一成中文 504，不再返回上游英文 500。
    assert exc.value.status_code == 504
    assert exc.value.detail == '模型响应超时，请稍后重试。'
    assert [json.loads(req['data'])['model'] for req in routing.sent] == ['primary']
    assert records == []


def test_libreoffice_uses_isolated_profile_dir(monkeypatch):
    seen_cmd = []

    monkeypatch.setattr(materials.shutil, 'which', lambda name: '/usr/bin/soffice' if name == 'soffice' else None)

    def fake_run(cmd, **kwargs):
        seen_cmd.append(cmd)
        outdir = Path(cmd[cmd.index('--outdir') + 1])
        (outdir / 'document.pdf').write_bytes(b'%PDF-1.4\n%%EOF')
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(materials.subprocess, 'run', fake_run)
    pdf = materials.try_convert_docx_to_pdf(b'fake-docx-bytes')
    assert pdf == b'%PDF-1.4\n%%EOF'
    assert len(seen_cmd) == 1
    assert any(arg.startswith('-env:UserInstallation=file://') for arg in seen_cmd[0])
