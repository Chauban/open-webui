"""Student teaching labels use current administrator names without changing bindings."""

import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))

from open_webui.models.models import Model
from open_webui.utils import student_model_http
from open_webui.utils.model_identity import internal_model_id
from open_webui.test.apps.webui.routers.test_teaching_trials import (
    UserContext,
    prepare,
    publish,
    student_session,
)
from open_webui.test.apps.webui.routers.test_teaching_trials import (
    education_client as base_education_client,
)
from open_webui.test.apps.webui.routers.test_teaching_trials import (
    env as base_env,
)

education_client = base_education_client
env = base_env


@pytest.fixture
def browser(env, monkeypatch):
    async def authenticated(_request):
        return UserContext.current_user

    monkeypatch.setattr(student_model_http, 'get_optional_verified_user_from_request', authenticated)
    app = FastAPI()
    app.state = env.client.app.state
    app.add_middleware(student_model_http.StudentModelMiddleware)
    app.mount('/', env.client.app)
    return TestClient(app)


def test_student_summary_reads_saved_name_and_administrator_rename(env, browser):
    result = publish(env, prepare(env))
    assert result.status_code == 200, result.text
    sid = student_session(env, result.json()[0])
    url = f'/api/v1/writing-sessions/{sid}/teaching-summary'
    with env.factory() as db:
        model = db.get(Model, 'model-A')
        model.name = '课程助教'
        model.params = {'system': 'PRIVATE_PROMPT'}
        db.commit()

    response = browser.get(url)
    assert response.status_code == 200, response.text
    summary = response.json()
    assert summary['name'] == '课程助教'
    assert internal_model_id(summary['id']) == 'model-A'
    assert 'model-A' not in response.text
    workspace = browser.get(f"/api/v1/assignments/{result.json()[0]['id']}/workspace")
    assert workspace.json()['initial_state']['teaching_summary'] == summary
    assert 'model-A' not in workspace.text
    assert 'PRIVATE_PROMPT' not in response.text

    # The process cache still holds the ID as name; changing the saved name must
    # take effect without republishing the assignment or granting chat access.
    with env.factory() as db:
        db.get(Model, 'model-A').name = '写作伙伴'
        db.commit()
    renamed = browser.get(url).json()
    assert renamed == {**summary, 'name': '写作伙伴'}
    assert env.calls == []

    UserContext.current_user = env.other
    assert env.client.get(url).status_code in (403, 404)


@pytest.mark.parametrize('catalog_name', ['提供方名称', None])
def test_unconfigured_name_is_neutral(env, browser, catalog_name):
    result = publish(env, prepare(env))
    assert result.status_code == 200, result.text
    sid = student_session(env, result.json()[0])
    with env.factory() as db:
        db.delete(db.get(Model, 'model-A'))
        db.commit()
    env.client.app.state.MODELS['model-A']['name'] = catalog_name
    response = browser.get(f'/api/v1/writing-sessions/{sid}/teaching-summary')
    assert response.status_code == 200, response.text
    assert response.json()['name'].startswith('写作助手 ')
    assert internal_model_id(response.json()['id']) == 'model-A'
    assert 'model-A' not in response.text
    assert '提供方名称' not in response.json()['name']


def test_teaching_options_show_original_to_staff_only(env, browser):
    from types import SimpleNamespace

    env.client.app.state.BASE_MODELS = [{'id': 'model-A', 'name': '提供方默认名'}]
    with env.factory() as db:
        db.get(Model, 'model-A').name = '课程助教'
        db.commit()
    for user, route, key in [
        (env.teacher, '/api/v1/teacher/teaching-models', 'models'),
        (SimpleNamespace(id='admin', role='admin'), '/api/v1/admin/teaching-models', 'options'),
    ]:
        UserContext.current_user = user
        options = browser.get(route).json()[key]
        assert next(m['name'] for m in options if m['id'] == 'model-A') == '课程助教（提供方默认名）'
    UserContext.current_user = env.student
    for route in ('/api/v1/teacher/teaching-models', '/api/v1/admin/teaching-models'):
        assert browser.get(route).status_code in (401, 403)
