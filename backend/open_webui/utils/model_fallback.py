"""Administrator-authorized, single-hop transport fallback. Never carries credentials."""

import hashlib
import json
import logging
from urllib.parse import urlsplit

from fastapi import HTTPException
from open_webui.models.models import Models

log = logging.getLogger(__name__)

# 学生与教师只看得到「暂时不可用」;完整排障步骤只给管理员。
UNAVAILABLE_FOR_NON_ADMIN = '模型暂时不可用，请稍后重试；如仍失败，请联系老师。'


def unavailable_detail(user, admin_detail: str) -> str:
    return admin_detail if getattr(user, 'role', None) == 'admin' else UNAVAILABLE_FOR_NON_ADMIN


def connection_fingerprint(url, config):
    return hashlib.sha256(
        json.dumps(
            {
                'url': url,
                **{
                    k: config.get(k)
                    for k in ('prefix_id', 'api_type', 'api_version', 'provider', 'thinking_format', 'auth_type')
                },
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()


async def provider_route(request, user, model_id):
    from open_webui.routers.openai import get_all_models, get_openai_connection

    models = request.app.state.OPENAI_MODELS
    if model_id not in models:
        catalog = await get_all_models(request, user=user)
        models = {model['id']: model for model in catalog['data']}
        request.app.state.OPENAI_MODELS = models
    model = models.get(model_id)
    info = await Models.get_model_by_id(model_id)
    if (
        not model
        or model.get('urlIdx') is None
        or model.get('pipe')
        or model.get('pipeline')
        or model.get('direct')
        or (info and (not info.is_active or info.base_model_id))
    ):
        raise HTTPException(400, unavailable_detail(user, '备用模型必须是已启用的服务端直连模型。'))
    url, _, config = await get_openai_connection(model['urlIdx'])
    if not config.get('enable', True):
        raise HTTPException(400, unavailable_detail(user, '备用模型连接已停用。'))
    # These routes use OpenAI chat/responses adapters, not native Anthropic or pipelines.
    from open_webui.utils.anthropic import is_anthropic_url

    if is_anthropic_url(url):
        raise HTTPException(400, unavailable_detail(user, '备用线路暂不支持原生 Anthropic 接口。'))
    route = {
        'model_id': model_id,
        'capabilities': {
            k: v for k, v in ((info.meta.capabilities if info else None) or {}).items() if k in ('reasoning', 'vision', 'pdf_input')
        },
        'connection_hash': connection_fingerprint(url, config),
    }
    return route, model, info, url


async def resolve_fallback(request, user, source_info):
    target = source_info.meta.fallback_model_id if source_info else None
    if not target:
        return None
    try:
        route, _, _, _ = await provider_route(request, user, target)
    except HTTPException as error:
        # 历史配置里的备用模型已停用 / 被删 / 连接失效:主模型仍可用时不该阻断正常请求,
        # 本次降级为不使用备用。管理员在后台保存配置时的校验仍然严格(走 validate_model_fallback)。
        log.warning('Skipping unusable fallback model %s (status %s)', target, error.status_code)
        return None
    return route


async def validate_model_fallback(request, user, form, previous=None, db=None):
    target = form.meta.fallback_model_id
    old = previous.meta.fallback_model_id if previous else None
    if user.role != 'admin':
        if target != old or (target and previous and form.base_model_id != previous.base_model_id):
            raise HTTPException(403, '只有管理员可以配置备用模型。')
        return
    if not target:
        return
    primary = form.base_model_id or form.id
    if target in (form.id, primary):
        raise HTTPException(400, '备用模型不能是当前模型。')
    _, _, _, primary_url = await provider_route(request, user, primary)
    _, _, _, backup_url = await provider_route(request, user, target)
    if primary_url.rstrip('/') == backup_url.rstrip('/'):
        raise HTTPException(400, '请选择另一家供应商的模型作为备用。')
    seen = {form.id, primary}
    cursor = target
    while cursor:
        if cursor in seen:
            raise HTTPException(400, '备用模型配置不能形成循环。')
        seen.add(cursor)
        item = await Models.get_model_by_id(cursor, db=db)
        cursor = item.meta.fallback_model_id if item else None


async def fallback_options(request, user):
    from open_webui.utils.model_identity import staff_model_name
    from open_webui.routers.openai import get_all_models, get_openai_connection

    catalog = await get_all_models(request, user=user)
    saved = {m.id: m for m in await Models.get_base_models()}
    options = []
    connections = {}
    for model in catalog['data']:
        model_id = model['id']
        info = saved.get(model_id)
        if model.get('urlIdx') is None or model.get('pipe') or model.get('pipeline') or model.get('direct'):
            continue
        if info and (not info.is_active or info.base_model_id):
            continue
        index = model['urlIdx']
        if index not in connections:
            connections[index] = await get_openai_connection(index)
        url, _, config = connections[index]
        from open_webui.utils.anthropic import is_anthropic_url

        if not config.get('enable', True) or is_anthropic_url(url):
            continue
        options.append(
            {
                'id': model_id,
                'name': staff_model_name(info.name, model.get('name') or model_id) if info else model.get('name') or model_id,
                'provider': urlsplit(url).hostname or '',
                'connection': model['urlIdx'],
            }
        )
    return options


async def notify_retry(request, metadata, *, done=False):
    callback = getattr(request.state, 'reading_retry_callback', None)
    if callback and not done:
        await callback()
    if metadata and all(metadata.get(k) for k in ('user_id', 'chat_id', 'message_id')):
        from open_webui.socket.main import get_event_emitter

        try:
            emitter = await get_event_emitter(metadata)
            await emitter(
                {
                    'type': 'status',
                    'data': {
                        'action': 'model_fallback',
                        'description': '响应较慢，正在自动重试……',
                        'done': done,
                        'hidden': done,
                    },
                }
            )
        except Exception as error:
            log.warning('Could not publish fallback progress: %s', type(error).__name__)
