"""请求体体积治理与存稿错误码：图片内联上限、出站字节预算、413 不重发、409 错误码与构建号。"""

import asyncio
import json
import logging
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))

from open_webui.routers import openai
from open_webui.services.education import save_diagnostics as diagnostics
from open_webui.test.apps.webui.routers.test_revision_coaching import DRAFT, setup
from open_webui.test.apps.webui.routers.test_transient_retry import FakeResponse
from open_webui.test.apps.webui.routers.test_writing_materials import education_client as base_education_client
from open_webui.utils import files as files_utils
from open_webui.utils import middleware
from open_webui.utils.retry import is_transient_status, send_with_retry

education_client = base_education_client

OK = {'choices': [{'message': {'content': 'Result'}}]}


# --- 上游 413 不重发 ---------------------------------------------------------


def test_upstream_413_is_never_retried():
    assert is_transient_status(413) is False
    calls = {'sent': 0, 'released': []}

    async def send():
        calls['sent'] += 1
        return FakeResponse(413)

    async def release(response):
        calls['released'].append(response.status)

    response = asyncio.run(send_with_retry(send, release, label='t', deadline=60.0))
    assert response.status == 413
    assert calls['sent'] == 1
    assert calls['released'] == []


# --- 普通对话图片内联上限 ----------------------------------------------------


def test_image_budget_rejects_extra_images_and_bytes():
    budget = files_utils.ImageInlineBudget(2, 10)
    budget.claim_image()
    budget.add_bytes(6)
    budget.claim_image()
    with pytest.raises(HTTPException) as bytes_error:
        budget.add_bytes(5)
    assert bytes_error.value.status_code == 413
    assert '总大小超过上限' in bytes_error.value.detail
    with pytest.raises(HTTPException) as count_error:
        budget.claim_image()
    assert count_error.value.status_code == 413
    assert '数量超过上限' in count_error.value.detail


def _stored_image(tmp_path, monkeypatch, size):
    path = tmp_path / 'photo.png'
    path.write_bytes(b'x' * size)
    file = SimpleNamespace(id='file-1', user_id='student', path='photo.png', meta={'content_type': 'image/png'})

    async def get_file_by_id(_id):
        return file

    monkeypatch.setattr(files_utils.Files, 'get_file_by_id', get_file_by_id)
    monkeypatch.setattr(files_utils.Storage, 'get_file', lambda _path: str(path))
    return SimpleNamespace(id='student', role='user')


def test_file_inline_aborts_before_reading_the_whole_file(tmp_path, monkeypatch):
    user = _stored_image(tmp_path, monkeypatch, 3 * 1024 * 1024)
    budget = files_utils.ImageInlineBudget(16, 1024 * 1024)
    with pytest.raises(HTTPException) as error:
        asyncio.run(files_utils.get_image_base64_from_file_id('file-1', user=user, budget=budget))
    assert error.value.status_code == 413
    # 读到超限就停,不会把 3 MiB 整张读完。
    assert budget.used < 3 * 1024 * 1024


def test_file_inline_within_budget_returns_data_url(tmp_path, monkeypatch):
    user = _stored_image(tmp_path, monkeypatch, 1024)
    budget = files_utils.ImageInlineBudget(16, 8 * 1024 * 1024)
    result = asyncio.run(files_utils.get_image_base64_from_file_id('file-1', user=user, budget=budget))
    assert result.startswith('data:image/png;base64,')
    assert budget.count == 1 and budget.used == 1024


def _image_form(count):
    return {
        'messages': [
            {
                'role': 'user',
                'content': [{'type': 'image_url', 'image_url': {'url': f'file-{index}'}} for index in range(count)],
            }
        ]
    }


def test_chat_images_stop_at_the_count_limit(monkeypatch):
    attempts = []

    async def fake_resolve(url, user=None, budget=None):
        attempts.append(url)
        budget.claim_image()
        return f'data:image/png;base64,{url}'

    monkeypatch.setattr(middleware, 'get_image_base64_from_url', fake_resolve)
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            middleware.convert_url_images_to_base64(_image_form(40), user=SimpleNamespace(id='s', role='user'))
        )
    assert error.value.status_code == 413
    # 第 17 张就中止,不会把 40 张全读一遍。
    assert len(attempts) == 17


def test_chat_images_stop_at_the_cumulative_byte_limit(monkeypatch):
    attempts = []

    async def fake_resolve(url, user=None, budget=None):
        attempts.append(url)
        budget.claim_image()
        budget.add_bytes(9 * 1024 * 1024)
        return f'data:image/png;base64,{url}'

    monkeypatch.setattr(middleware, 'get_image_base64_from_url', fake_resolve)
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            middleware.convert_url_images_to_base64(_image_form(10), user=SimpleNamespace(id='s', role='user'))
        )
    assert error.value.status_code == 413
    assert len(attempts) == 3


# --- 出站 JSON 请求体字节预算 ------------------------------------------------


@pytest.fixture
def outbound(monkeypatch):
    api_config = {}
    sent = []
    request = SimpleNamespace(
        state=SimpleNamespace(reading_context={}),
        app=SimpleNamespace(state=SimpleNamespace(OPENAI_MODELS={'primary': {'id': 'primary', 'urlIdx': 0}})),
    )

    async def lookup(model_id, **kwargs):
        return None

    async def connection(index):
        return 'https://provider.example/v1', 'key-0', api_config

    async def headers(request, url, key, *args, **kwargs):
        return {'Authorization': f'Bearer {key}'}, {}

    async def enabled(*args, **kwargs):
        return True

    async def permitted(*args, **kwargs):
        return None

    class Session:
        async def request(self, **kwargs):
            sent.append(kwargs)
            return FakeResponse(200, OK)

    async def session():
        return Session()

    monkeypatch.setattr(openai.Models, 'get_model_by_id', lookup)
    monkeypatch.setattr(openai.Config, 'get', enabled)
    monkeypatch.setattr(openai, 'check_model_access', permitted)
    monkeypatch.setattr(openai, 'get_openai_connection', connection)
    monkeypatch.setattr(openai, 'get_headers_and_cookies', headers)
    monkeypatch.setattr(openai, 'get_session', session)
    monkeypatch.setattr('open_webui.utils.model_health.save_call', AsyncMock())
    body = {
        'model': 'primary',
        'stream': False,
        'metadata': {'capability_probe': True},
        'messages': [{'role': 'user', 'content': 'x' * 4096}],
    }
    return SimpleNamespace(
        request=request,
        user=SimpleNamespace(id='student', role='user'),
        body=body,
        sent=sent,
        api_config=api_config,
    )


def run_outbound(r):
    return asyncio.run(openai.generate_chat_completion(r.request, r.body, r.user))


def test_outbound_payload_over_budget_returns_413_without_sending(outbound, monkeypatch):
    monkeypatch.setattr(openai, 'OPENAI_MAX_PAYLOAD_BYTES', 1024)
    with pytest.raises(HTTPException) as error:
        run_outbound(outbound)
    assert error.value.status_code == 413
    assert '体积超过上限' in error.value.detail
    assert not outbound.sent


def test_connection_max_payload_bytes_overrides_the_default(outbound, monkeypatch):
    monkeypatch.setattr(openai, 'OPENAI_MAX_PAYLOAD_BYTES', 1024)
    outbound.api_config['max_payload_bytes'] = 65536
    assert run_outbound(outbound) == OK
    assert len(outbound.sent) == 1


def test_payload_within_budget_is_sent_once(outbound, monkeypatch):
    monkeypatch.setattr(openai, 'OPENAI_MAX_PAYLOAD_BYTES', 48 * 1024 * 1024)
    assert run_outbound(outbound) == OK
    assert len(outbound.sent) == 1
    assert json.loads(outbound.sent[0]['data'])['model'] == 'primary'


def test_non_timeout_connection_error_is_redacted_by_role(outbound, monkeypatch):
    from open_webui.constants import ERROR_MESSAGES
    from open_webui.utils.model_fallback import UNAVAILABLE_FOR_NON_ADMIN

    async def broken_session():
        raise RuntimeError('connection reset by peer')

    monkeypatch.setattr(openai, 'get_session', broken_session)

    with pytest.raises(HTTPException) as student_error:
        run_outbound(outbound)
    assert student_error.value.status_code == 500
    # 学生与教师只看得到中文「暂时不可用」，不把上游英文品牌串露给学生。
    assert student_error.value.detail == UNAVAILABLE_FOR_NON_ADMIN
    assert 'Open WebUI' not in student_error.value.detail

    outbound.user = SimpleNamespace(id='admin', role='admin')
    with pytest.raises(HTTPException) as admin_error:
        run_outbound(outbound)
    assert admin_error.value.detail == ERROR_MESSAGES.SERVER_CONNECTION_ERROR


# --- 存稿 409 错误码 ---------------------------------------------------------


def test_pending_draft_conflict_reports_error_code(education_client):
    client, teacher, _, student, _, _ = education_client
    _, sid, _ = setup(client, teacher, student, 'revise_argument')
    assert client.delete(f'/api/v1/writing-sessions/{sid}/draft-baseline').status_code == 200
    result = client.put(
        f'/api/v1/writing-sessions/{sid}/pending-draft',
        json={'content_json': {'type': 'doc', 'content': []}, 'materials': [], 'expected_revision': 3},
    )
    assert result.status_code == 409, result.text
    assert result.headers['x-writing-error-code'] == 'draft_revision_conflict'


def test_draft_baseline_conflict_reports_error_code(education_client):
    client, teacher, _, student, _, _ = education_client
    _, sid, _ = setup(client, teacher, student, 'revise_argument')
    assert client.delete(f'/api/v1/writing-sessions/{sid}/draft-baseline').status_code == 200
    document = {'type': 'doc', 'content': [{'type': 'paragraph', 'content': [{'type': 'text', 'text': DRAFT}]}]}
    saved = client.put(
        f'/api/v1/writing-sessions/{sid}/pending-draft',
        json={'content_json': document, 'materials': [], 'expected_revision': 0},
    )
    assert saved.status_code == 200, saved.text
    conflict = client.post(
        f'/api/v1/writing-sessions/{sid}/draft-baseline',
        json={'content_json': document, 'expected_draft_revision': 99},
    )
    assert conflict.status_code == 409, conflict.text
    assert conflict.headers['x-writing-error-code'] == 'draft_revision_conflict'


def test_resubmitting_first_draft_reports_error_code(education_client):
    client, teacher, _, student, _, _ = education_client
    _, sid, _ = setup(client, teacher, student, 'revise_argument')
    result = client.post(f'/api/v1/writing-sessions/{sid}/draft-baseline', json={'text': DRAFT})
    assert result.status_code == 409, result.text
    assert result.headers['x-writing-error-code'] == 'baseline_already_submitted'


# --- 诊断构建号 -------------------------------------------------------------


def test_diagnostics_build_prefers_deployment_id_over_stale_hash():
    import importlib

    import open_webui.env as env_module

    original_deployment = env_module.DEPLOYMENT_ID
    original_hash = env_module.WEBUI_BUILD_HASH
    try:
        env_module.DEPLOYMENT_ID = 'deployment-abc123'
        env_module.WEBUI_BUILD_HASH = 'stale-hash'
        importlib.reload(diagnostics)
        assert diagnostics.BUILD_ID == 'deployment-abc123'
        env_module.DEPLOYMENT_ID = ''
        importlib.reload(diagnostics)
        assert diagnostics.BUILD_ID == 'stale-hash'
    finally:
        env_module.DEPLOYMENT_ID = original_deployment
        env_module.WEBUI_BUILD_HASH = original_hash
        importlib.reload(diagnostics)


def test_rejected_save_logs_the_deployment_build(education_client, caplog):
    client, teacher, _, student, _, _ = education_client
    _, sid, _ = setup(client, teacher, student, 'revise_argument')
    with caplog.at_level(logging.WARNING):
        result = client.post(f'/api/v1/writing-sessions/{sid}/autosave', json={'content_json': 'NOT_A_DOCUMENT'})
    assert result.status_code == 422
    expected = re.sub(r'[^A-Za-z0-9._-]', '', diagnostics.BUILD_ID)[:80]
    assert f'build={expected}' in caplog.text


# --- 部署脚本不得破坏环境文件属主 -------------------------------------------


def test_deploy_script_rewrites_env_file_in_place_without_sed_i():
    script = (Path(__file__).resolve().parents[6] / 'deploy' / 'remote.sh').read_text(encoding='utf-8')
    # 只看真正会执行的命令，注释里提到 sed -i 不算。
    commands = [line.split('#', 1)[0] for line in script.splitlines()]
    # sed -i 会换新 inode、属主变成 root:root，User=rightwrite 的 migrate.sh / backup.sh 就读不到环境文件。
    assert not any('sed -i' in line for line in commands)
    assert any('cat "$tmp" > "$ENV_FILE"' in line for line in commands)
    assert any('as_app test -r "$ENV_FILE"' in line for line in commands)


def _deploy_commands():
    script = (Path(__file__).resolve().parents[6] / 'deploy' / 'remote.sh').read_text(encoding='utf-8')
    return [line.split('#', 1)[0] for line in script.splitlines()]


def _deploy_branch(commands, marker):
    """从含 marker 的那一行起，到第一个闭合的 fi 行为止（不含）。"""
    start = next(index for index, line in enumerate(commands) if marker in line)
    stop = next(index for index in range(start + 1, len(commands)) if commands[index].strip() == 'fi')
    return commands[start:stop]


def test_deploy_script_keeps_the_only_intact_copy_when_the_overwrite_fails():
    commands = _deploy_commands()
    # backup.sh 不备份环境文件；cat > $ENV_FILE 中途失败会把环境文件截断，
    # 失败分支必须留住 $tmp 这份唯一完整副本并打印路径，否则站点起不来又没有任何回滚依据。
    assert sum('rm -f "$tmp"' in line for line in commands) == 3  # EXIT trap + sed 失败分支 + 成功分支
    branch = _deploy_branch(commands, 'cat "$tmp" > "$ENV_FILE"')
    failure = next(index for index, line in enumerate(branch) if '环境文件覆写失败' in line)
    assert '$tmp' in branch[failure]
    # 失败分支必须先解除 EXIT trap，否则 exit 1 会把唯一完整副本删掉。
    assert any('trap - EXIT' in line for line in branch[: failure + 1])
    tail = branch[failure:]
    assert not any('rm -f "$tmp"' in line for line in tail)
    assert any(line.strip().startswith('fail ') and '$tmp' in line for line in tail)
    # 只打印路径，绝不打印环境文件内容。
    assert not any('cat "$tmp"' in line and 'echo' in line for line in commands)


def test_deploy_script_does_not_offer_a_broken_tmp_for_rollback_when_sed_fails():
    commands = _deploy_commands()
    # sed 失败时 $ENV_FILE 未被改动、$tmp 是空或残缺文件：必须删掉它并明说环境文件没被动过，
    # 绝不能像 cat 失败那样提示「可用 $tmp 人工回滚」，否则运维会把坏副本覆盖回完好的环境文件。
    branch = _deploy_branch(commands, '> "$tmp"')
    assert any('rm -f "$tmp"' in line for line in branch)
    assert any(line.strip().startswith('fail ') and '未被改动' in line for line in branch)
    assert not any('回滚' in line for line in branch)
    assert not any('trap - EXIT' in line for line in branch)


def test_byte_budget_env_enforces_the_connection_level_floor(monkeypatch):
    import open_webui.env as env_module

    default = 48 * 1024 * 1024
    # 把 48 MiB 误写成 48 字节：不能照单全收，否则该实例所有对话请求都 413。
    for raw in ('48', '512', '1023'):
        monkeypatch.setenv('OPENAI_MAX_PAYLOAD_BYTES', raw)
        assert env_module._positive_int_env('OPENAI_MAX_PAYLOAD_BYTES', default, minimum=1024) == default
    monkeypatch.setenv('OPENAI_MAX_PAYLOAD_BYTES', '1024')
    assert env_module._positive_int_env('OPENAI_MAX_PAYLOAD_BYTES', default, minimum=1024) == 1024
    # 不传 minimum 时行为不变（仍只拒绝 <= 0）。
    monkeypatch.setenv('OPENAI_MAX_PAYLOAD_BYTES', '48')
    assert env_module._positive_int_env('OPENAI_MAX_PAYLOAD_BYTES', default) == 48


def test_byte_budget_constants_declare_the_floor():
    import inspect

    import open_webui.env as env_module

    source = inspect.getsource(env_module)
    assert (
        "CHAT_IMAGE_INLINE_MAX_BYTES = _positive_int_env('CHAT_IMAGE_INLINE_MAX_BYTES', 24 * 1024 * 1024, minimum=1024)"
        in source
    )
    assert (
        "OPENAI_MAX_PAYLOAD_BYTES = _positive_int_env('OPENAI_MAX_PAYLOAD_BYTES', 48 * 1024 * 1024, minimum=1024)"
        in source
    )


def test_underscore_separated_integers_are_not_treated_as_typos(monkeypatch):
    import open_webui.env as env_module

    # Python 的 int() 接受下划线写法，1_6 就是 16，不该被当成写错而回退默认值。
    monkeypatch.setenv('CHAT_IMAGE_INLINE_MAX_COUNT', '1_6')
    assert env_module._positive_int_env('CHAT_IMAGE_INLINE_MAX_COUNT', 16) == 16


# --- 整型环境变量与连接级预算的健壮性 ----------------------------------------


@pytest.mark.parametrize('raw', ['16张', 'abc', '', ' ', '1.5', '0', '-1'])
def test_image_budget_env_falls_back_on_invalid_values(monkeypatch, raw):
    import open_webui.env as env_module

    monkeypatch.setenv('CHAT_IMAGE_INLINE_MAX_COUNT', raw)
    assert env_module._positive_int_env('CHAT_IMAGE_INLINE_MAX_COUNT', 16) == 16


def test_image_budget_env_accepts_valid_and_missing_values(monkeypatch):
    import open_webui.env as env_module

    monkeypatch.setenv('CHAT_IMAGE_INLINE_MAX_COUNT', ' 32 ')
    assert env_module._positive_int_env('CHAT_IMAGE_INLINE_MAX_COUNT', 16) == 32
    monkeypatch.delenv('CHAT_IMAGE_INLINE_MAX_COUNT', raising=False)
    assert env_module._positive_int_env('CHAT_IMAGE_INLINE_MAX_COUNT', 16) == 16


@pytest.mark.parametrize('raw', [0, '0', -1, '-1', 1.5, True, False, '1e6', 512, '512', [], {}])
def test_invalid_connection_payload_budget_falls_back_to_default(outbound, monkeypatch, raw):
    monkeypatch.setattr(openai, 'OPENAI_MAX_PAYLOAD_BYTES', 48 * 1024 * 1024)
    outbound.api_config['max_payload_bytes'] = raw
    assert run_outbound(outbound) == OK
    assert len(outbound.sent) == 1


# --- 客户端内联 data: 图片同样计入预算 ---------------------------------------


def _inline_form(count, payload='A' * 4000):
    return {
        'messages': [
            {
                'role': 'user',
                'content': [
                    {'type': 'image_url', 'image_url': {'url': f'data:image/png;base64,{payload}'}}
                    for _ in range(count)
                ],
            }
        ]
    }


def test_inline_data_images_count_towards_the_image_limit():
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            middleware.convert_url_images_to_base64(_inline_form(20), user=SimpleNamespace(id='s', role='user'))
        )
    assert error.value.status_code == 413
    assert '数量超过上限' in error.value.detail


def test_inline_data_image_bytes_count_towards_the_byte_limit(monkeypatch):
    monkeypatch.setattr('open_webui.env.CHAT_IMAGE_INLINE_MAX_BYTES', 1024)
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            middleware.convert_url_images_to_base64(_inline_form(1), user=SimpleNamespace(id='s', role='user'))
        )
    assert error.value.status_code == 413
    assert '总大小超过上限' in error.value.detail


def test_inline_data_images_within_budget_pass_through():
    result = asyncio.run(
        middleware.convert_url_images_to_base64(
            _inline_form(2, 'A' * 400), user=SimpleNamespace(id='s', role='user')
        )
    )
    assert result['messages'][0]['content'][0]['image_url']['url'].startswith('data:image/png;base64,')
