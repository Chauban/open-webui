"""One captured configuration and request builder for formal and trial teaching.

Only trusted resource adapters may install a binding on request.state. Nothing
in the client request (including metadata) grants model access.
"""

import asyncio
import copy
import hashlib
import json
import logging
import time
import uuid
from functools import lru_cache
from pathlib import Path

import anyio
from fastapi import HTTPException
from sqlalchemy import func
from starlette.concurrency import run_in_threadpool

from open_webui.models.config import Config
from open_webui.models.education import Education, get_db_context
from open_webui.models.models import Models
from open_webui.models.notes import Note
from open_webui.models.teaching_trials import (
    FOLLOW_UP_KEYS,
    AssignmentAiRevision,
    TeachingCall,
    TeachingModelPolicy,
)
from open_webui.services.education.ai_steps import available_models
from open_webui.utils.model_identity import default_model_names, original_model_name, staff_model_name
from open_webui.services.education.teaching_config import lock_assignment
from open_webui.services.education.materials import (
    apply_image_reading_policy,
    build_multimodal_draft_parts,
    context_material_ids,
    detect_unmodified_pdf_source,
    load_writing_bundle_paths,
    make_bundle_loader,
    material_context,
    model_materials,
    resolve_multimodal_mode,
    sanitize_provider_payload_for_audit,
    snapshot_materials,
)

EXECUTION_VERSION = 'argument-teaching-2026-12-16.multimodal-1'
# Explicit public generation fields; credentials and arbitrary headers cannot be frozen.
GENERATION_KEYS = frozenset(
    (
        'temperature',
        'top_p',
        'top_k',
        'min_p',
        'seed',
        'max_tokens',
        'max_completion_tokens',
        'frequency_penalty',
        'presence_penalty',
        'stop',
    )
)


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()
    ).hexdigest()


@lru_cache(maxsize=1)
def execution_version():
    """Version of this worker's implementation, fixed for its request lifetime."""
    root = Path(__file__).resolve().parents[2]
    paths = (
        'services/education/teaching_runtime.py',
        'services/education/materials.py',
        'services/education/teaching_filters.py',
        'services/education/teaching_search.py',
        'services/education/revision_reading.py',
        'services/education/ai_steps.py',
        'utils/thinking.py',
        'utils/model_fallback.py',
        'utils/middleware.py',
        'utils/chat.py',
        'routers/openai.py',
    )
    digest = hashlib.sha256(b''.join((root / path).read_bytes() for path in paths)).hexdigest()[:16]
    return f'{EXECUTION_VERSION}:{digest}'


async def model_policy():
    return TeachingModelPolicy.model_validate(await Config.get('education.teaching_models', {}))


async def resolve_binding(request, user, candidate):
    return await resolve_model_binding(request, user, candidate.model_id, await model_policy())


async def resolve_follow_up_binding(request, user, model_id):
    """A follow-up model is authorized exactly like the main teaching model."""
    return await resolve_model_binding(request, user, model_id, await model_policy())


def is_public_teaching_model(model, settings):
    if not model or model.get('pipe') or model.get('pipeline') or model.get('owned_by') == 'arena':
        return False
    return bool(settings and settings.is_active and any(
        grant.principal_type == 'user' and grant.principal_id == '*' and grant.permission == 'read'
        for grant in settings.access_grants
    ))


async def public_teaching_models(request, user):
    available = await available_models(request, user)
    settings = await Models.get_all_models()
    defaults = default_model_names(request)
    return {
        item.id: {**available[item.id], 'name': staff_model_name(item.name, original_model_name(available[item.id], defaults))}
        for item in settings if is_public_teaching_model(available.get(item.id), item)
    }


async def resolve_model_binding(request, user, model_id, policy):
    if model_id not in policy.model_ids:
        raise HTTPException(409, 'This model is not authorized for teaching')
    models = await available_models(request, user)
    model = models.get(model_id)
    info = await Models.get_model_by_id(model_id)
    if not is_public_teaching_model(model, info):
        raise HTTPException(409, 'Teaching model is unavailable; choose and publish another model')
    meta = info.meta.model_dump()
    base_id = info.base_model_id or model_id
    base = models.get(base_id)
    if not base:
        raise HTTPException(409, 'Teaching base model is unavailable')
    params = {
        **(await Config.get('models.default_params', {}) or {}),
        **(info.params.model_dump() if info and info.params else {}),
    }
    params = {k: v for k, v in params.items() if k in GENERATION_KEYS and v is not None}
    # Hash routing configuration, never store URL, credentials, auth headers or keys.
    connection = (getattr(request.app.state, 'OPENAI_MODELS', {}) or {}).get(base_id, base)
    idx = connection.get('urlIdx')
    route = {'base_model_id': base_id, 'url_index': idx}
    if idx is not None:
        from open_webui.routers.openai import get_openai_connection

        url, _, api_config = await get_openai_connection(idx)
        route['connection_hash'] = fingerprint(
            {
                'url': url,
                **{
                    k: api_config.get(k)
                    for k in ('prefix_id', 'api_type', 'api_version', 'provider', 'connection_type', 'thinking_format')
                },
            }
        )
    from open_webui.env import ENABLE_PLUGINS
    from open_webui.models.functions import Functions
    from open_webui.routers.pipelines import get_sorted_filters

    functions = await Functions.get_global_filter_functions() if ENABLE_PLUGINS else []
    valves = await Functions.get_function_valves_by_ids([f.id for f in functions]) if functions else {}
    filter_fingerprint = fingerprint(
        {
            'functions': [f.model_dump() for f in functions],
            'valves': valves,
            'pipelines': get_sorted_filters(model_id, models),
        }
    )
    from open_webui.utils.model_fallback import resolve_fallback
    fallback = await resolve_fallback(request, user, info)
    return {
        **({'fallback': fallback} if fallback else {}),
        'model_id': model_id,
        'base_model_id': base_id,
        'workspace_model': info is not None,
        'route': route,
        'params': params,
        'filter_fingerprint': filter_fingerprint,
        'thinking_support': model.get('thinking_support') or {},
        'thinking_format': model.get('thinking_format'),
        'capabilities': {k: v for k, v in (meta.get('capabilities') or {}).items() if k in ('reasoning', 'vision', 'pdf_input')},
    }


async def validate_binding(request, user, config, *, check_execution=True):
    if check_execution and config['execution_version'] != execution_version():
        raise HTTPException(409, 'Teaching execution rules changed; start a new teaching trial')
    from open_webui.models.teaching_trials import AiCandidate

    current = await resolve_binding(request, user, AiCandidate.model_validate(config['ai']))
    binding = config['binding']
    # A teaching revision fixes the model and teaching behavior. Administrator
    # transport settings are captured per call, without republishing assignments.
    if any(current[k] != binding[k] for k in ('model_id', 'base_model_id', 'filter_fingerprint')):
        raise HTTPException(409, 'Teaching model configuration changed; publish a new teaching version')
    return current


async def validate_step_binding(request, user, config, purpose, *, check_execution=True):
    """Validate the published configuration, then resolve the binding that serves this step.

    The main binding stays authoritative: a revoked or changed main model still blocks the
    call. A follow-up model is resolved against the same teaching whitelist, so an
    unauthorized or withdrawn follow-up model is rejected instead of silently ignored.
    """
    current = await validate_binding(request, user, config, check_execution=check_execution)
    if not is_follow_up_step(config, purpose):
        return current
    return await resolve_follow_up_binding(request, user, config['ai']['follow_up_model_id'])


def config_fingerprint(config):
    # Optional follow-up routing only joins the fingerprint once a teacher sets it, so
    # historical configurations keep byte-identical fingerprints and trial coverage.
    ai = {key: value for key, value in config['ai'].items() if key not in FOLLOW_UP_KEYS or value is not None}
    return fingerprint(
        {'ai': ai}
        | {k: config[k] for k in ('binding', 'title', 'description', 'description_version', 'execution_version')}
        | {'validation_environment': config.get('validation_environment')}
    )


# 追问对话是唯一可以换模型的一步；初读 / 改稿复看 / 整段复看始终用主模型与主思考档位。
FOLLOW_UP_STEP = 'coaching_chat'


def is_follow_up_step(config, purpose) -> bool:
    return purpose == FOLLOW_UP_STEP and bool((config.get('ai') or {}).get('follow_up_model_id'))


def step_ai(config, purpose):
    """The AI settings that actually serve this step, main settings unchanged otherwise."""
    ai = copy.deepcopy(config['ai'])
    if purpose != FOLLOW_UP_STEP:
        return ai
    if ai.get('follow_up_model_id'):
        ai['model_id'] = ai['follow_up_model_id']
    if ai.get('follow_up_thinking_level'):
        ai['thinking'] = ai['follow_up_thinking_level']
    return ai


def actual_thinking(config):
    from open_webui.utils.thinking import ThinkingSupport, effective_thinking_level

    if not config['binding']['capabilities'].get('reasoning'):
        return 'model_default'
    return effective_thinking_level(config['ai']['thinking'], ThinkingSupport(**config['binding']['thinking_support']))


def assignment_config(assignment, db):
    revision = (
        db.get(AssignmentAiRevision, assignment.current_ai_revision_id) if assignment.current_ai_revision_id else None
    )
    if revision is None or revision.assignment_id != assignment.id:
        raise HTTPException(409, 'The teacher must publish an AI teaching configuration for this assignment')
    return {
        **copy.deepcopy(revision.config),
        'ai_revision_id': revision.id,
        'ai_revision': revision.revision,
        'title': assignment.title,
        'description': assignment.description or '',
        'description_version': assignment.description_version,
        'change_summary': revision.change_summary,
        # The business revision freezes prompt/model settings, not server code.
        # New formal calls record the actual worker version without rewriting v1.
        'execution_version': execution_version(),
    }


def system_context(config):
    return '\n\n'.join(
        (
            config['ai']['prompt'],
            '【本次作业信息】',
            f'标题：{config["title"]}\n{config["description"]}',
        )
    )


def build_messages(
    config,
    stage,
    source,
    dialogue,
    materials=None,
    image_reading_enabled=False,
    *,
    source_json=None,
    load_asset=None,
    is_unmodified_source=False,
    single_pdf=None,
    capabilities=None,
    delivery_mode_out=None,
):
    from open_webui.services.education.revision_reading import (
        FORMAT,
        PURPOSES,
        attach_current_revision_draft,
    )

    history = [
        {'role': m['role'], 'content': m.get('content') or ''}
        for m in dialogue
        if m.get('role') in ('user', 'assistant')
    ]
    history = apply_image_reading_policy(history, image_reading_enabled)
    system = system_context(config)
    caps = capabilities if capabilities is not None else ((config.get('binding') or {}).get('capabilities') or {})
    if stage == 'first_read':
        mode = resolve_multimodal_mode(
            caps,
            image_reading_enabled,
            has_pdf_source=bool(single_pdf),
            is_unmodified_source=is_unmodified_source,
        )
        if load_asset is not None and mode in ('native_pdf', 'interleaved_vision'):
            preamble = json.dumps({'相关讨论': history}, ensure_ascii=False) if history else ''
            content, actual_mode = build_multimodal_draft_parts(
                source,
                source_json,
                materials or [],
                mode=mode,
                load_asset=load_asset,
                preamble=preamble,
                single_pdf=single_pdf,
            )
            if actual_mode != 'text_only':
                if delivery_mode_out is not None:
                    delivery_mode_out.append(actual_mode)
                return [
                    {'role': 'system', 'content': system + '\n' + PURPOSES[stage] + '\n' + FORMAT},
                    {'role': 'user', 'content': content},
                ]
        if delivery_mode_out is not None:
            delivery_mode_out.append('text_only')
        return [
            {'role': 'system', 'content': system + '\n' + PURPOSES[stage] + '\n' + FORMAT},
            {
                'role': 'user',
                'content': json.dumps({'当前保存稿': source, '相关讨论': history}, ensure_ascii=False) + material_context(materials),
            },
        ]
    return [
        {'role': 'system', 'content': system},
        *attach_current_revision_draft(
            history,
            source,
            materials,
            source_json=source_json,
            capabilities=caps,
            image_reading_enabled=image_reading_enabled,
            load_asset=load_asset,
            is_unmodified_source=is_unmodified_source,
            single_pdf=single_pdf,
            delivery_mode_out=delivery_mode_out,
        ),
    ]


def install_binding(request, config, evidence, current_binding):
    # Internal retries/tool rounds share one transport snapshot. A new request
    # takes current routes and capabilities but keeps the published generation
    # parameters, prompt and logical model. Never mutate the published config.
    if getattr(request.state, 'teaching_evidence', None) is evidence:
        return request.state.teaching_binding
    effective = copy.deepcopy(config)
    purpose = evidence.get('purpose')
    follow_up = is_follow_up_step(config, purpose)
    # 只设追问思考档位、没设追问模型时，这一步同样被分层路由过；证据里必须如实记为 True，
    # 否则审计者会误判「没有做任何分层路由」。生成参数仍只在换模型时改用追问模型自己的参数。
    follow_up_routed = follow_up or (
        purpose == FOLLOW_UP_STEP and bool((config.get('ai') or {}).get('follow_up_thinking_level'))
    )
    effective['ai'] = step_ai(config, purpose)
    effective['binding'] = copy.deepcopy(current_binding)
    # A rerouted follow-up step has no published generation parameters of its own;
    # the follow-up model's own captured parameters are the only ones that apply.
    if not follow_up:
        effective['binding']['params'] = copy.deepcopy(config['binding']['params'])
    request.state.teaching_binding = effective
    request.state.teaching_evidence = evidence
    request.state.education_revision_context = True
    evidence['config'] = copy.deepcopy(effective)
    evidence['fingerprint'] = config_fingerprint(effective)
    evidence['requested_thinking'] = effective['ai']['thinking']
    evidence['actual_thinking'] = actual_thinking(effective)
    evidence['routing'] = {
        'purpose': purpose,
        'model_id': effective['ai']['model_id'],
        'thinking': effective['ai']['thinking'],
        'follow_up': follow_up_routed,
    }
    return effective


def authorized_binding(request, model_id):
    config = getattr(request.state, 'teaching_binding', None)
    return config if config and config['ai']['model_id'] == model_id else None


def record_provider_request(request, payload):
    evidence = getattr(request.state, 'teaching_evidence', None)
    if evidence is not None:
        # Provider payload contains no connection secrets; allowlist nevertheless.
        filtered = {
            k: v
            for k, v in payload.items()
            if k
            in GENERATION_KEYS
            | {
                'model',
                'messages',
                'input',
                'instructions',
                'stream',
                'reasoning',
                'reasoning_effort',
                'thinking',
                'enable_thinking',
                'max_output_tokens',
                'response_format',
                'tools',
                'tool_choice',
            }
        }
        attempt = {
            'request': sanitize_provider_payload_for_audit(filtered),
            'started_at': int(time.time()),
        }
        evidence.setdefault('attempts', []).append(attempt)
        return attempt


def _session_chat(session, db):
    from open_webui.models.chats import Chat

    return db.query(Chat).filter_by(folder_id=session.folder_id, user_id=session.owner_user_id).one_or_none()


def active_conversation_section(session, db):
    """The section whose messages currently reach the model, or None."""
    from open_webui.services.education.conversation_sections import normalized_sections

    chat = _session_chat(session, db)
    sections = normalized_sections(chat)
    return sections[-1] if sections else None


def saved_dialogue(session, db):
    """Capture the real conversation chain, never client-supplied assistant history.

    Only messages created after the latest section marker reach the model. The whole
    chain stays in the database for the student and for the teacher's process replay.
    """
    from open_webui.models.chat_messages import ChatMessage
    from open_webui.services.education.conversation_sections import latest_boundary

    chat = _session_chat(session, db)
    if chat is None or not chat.current_message_id:
        return []
    prefix = f'{chat.id}-'
    messages = {row.id.removeprefix(prefix): row for row in db.query(ChatMessage).filter_by(chat_id=chat.id).all()}
    current = chat.current_message_id.removeprefix(prefix)
    boundary = latest_boundary(chat)
    seen, chain = set(), []
    while current:
        if current in seen or current not in messages:
            raise HTTPException(409, 'The saved conversation chain is incomplete')
        seen.add(current)
        row = messages[current]
        if row.role == 'user' or row.role == 'assistant' and row.done and not row.error:
            chain.append({'id': current, 'role': row.role, 'content': row.content or ''})
        current = row.parent_id.removeprefix(prefix) if row.parent_id else None
    chain.reverse()
    if boundary:
        # A marker that is no longer on the chain keeps the full history rather than
        # silently sending an empty conversation.
        index = next((position for position, item in enumerate(chain) if item['id'] == boundary), None)
        if index is not None:
            chain = chain[index + 1 :]
    return [{'role': item['role'], 'content': item['content']} for item in chain]


def capture_formal(session, request_key, stage, db, *, user, user_text=None):
    assignment = lock_assignment(session.assignment_id, db)
    from open_webui.routers.education import _ensure_assignment_access

    if session.owner_user_id != user.id or _ensure_assignment_access(user, assignment, db) not in ('student', 'admin'):
        raise HTTPException(403, 'Student access to this writing session is required')
    from open_webui.services.education.writing_access import ensure_writing_session_writable

    ensure_writing_session_writable(session, db)
    session = Education.get_writing_session_by_id(session.id, db=db)
    if session.draft_baseline_at is None:
        raise HTTPException(409, 'Confirm your draft before chatting with the AI')
    old = db.query(TeachingCall).filter_by(session_id=session.id, request_key=request_key).first()
    if old:
        raise HTTPException(409, 'This request has already been accepted; reload the conversation')
    running = db.query(TeachingCall).filter_by(session_id=session.id, status='running').first()
    if running:
        raise HTTPException(409, 'An AI request is already running in this writing session')
    config = assignment_config(assignment, db)
    note = db.get(Note, session.note_id)
    source = (
        session.draft_baseline_text if stage == 'first_read' else ((note.data or {}).get('content') or {}).get('md', '')
    )
    source_json = ((note.data or {}).get('baseline' if stage == 'first_read' else 'content') or {}).get('json')
    version = Education.get_latest_version(session.id, db=db)
    previous = (
        db.query(TeachingCall)
        .filter_by(session_id=session.id, status='ready')
        .order_by(TeachingCall.sequence.desc())
        .first()
    )
    sequence = (db.query(func.max(TeachingCall.sequence)).filter_by(session_id=session.id).scalar() or 0) + 1
    snapshots = snapshot_materials(session.id, db)
    single_pdf, is_unmodified_source = detect_unmodified_pdf_source(source, source_json, snapshots)
    context = {
        'config': config,
        'materials': model_materials(session.id, assignment.image_reading_enabled, db, document=source_json),
        'single_pdf': single_pdf,
        'is_unmodified_source': is_unmodified_source,
        'image_reading_enabled': assignment.image_reading_enabled,
        'ai_revision_id': config['ai_revision_id'],
        'ai_revision': config['ai_revision'],
        'source_text': source,
        'source_json': source_json,
        'source_version_id': version.id if version and version.note_snapshot_text == source else None,
        'previous_text': previous.context['source_text'] if previous else session.draft_baseline_text,
        'purpose': stage,
        'description_version': assignment.description_version,
        'teaching_version': config['ai']['template_version'],
        'called_at': int(time.time()),
        'fingerprint': config_fingerprint(config),
        'attempts': [],
    }
    context.update(requested_thinking=config['ai']['thinking'], actual_thinking=actual_thinking(config))
    context['dialogue'] = [] if stage == 'first_read' else saved_dialogue(session, db)
    context['conversation_section'] = active_conversation_section(session, db)
    if user_text is not None:
        context['dialogue'].append({'role': 'user', 'content': user_text})
    context['dialogue'] = apply_image_reading_policy(context['dialogue'], assignment.image_reading_enabled)
    context['sample_fingerprint'] = fingerprint([stage, source, context['materials'], assignment.image_reading_enabled, context['previous_text'], context['dialogue']])
    context['sequence'] = sequence
    call = TeachingCall(
        id=str(uuid.uuid4()),
        session_id=session.id,
        assignment_id=assignment.id,
        revision_id=config['ai_revision_id'],
        request_key=request_key,
        status='running',
        context=context,
        sequence=sequence,
        created_at=int(time.time()),
    )
    context['call_id'] = call.id
    call.context = copy.deepcopy(context)
    db.add(call)
    db.commit()
    return config, context


def finish_formal(context, status):
    with get_db_context() as db:
        call = db.get(TeachingCall, context['call_id'])
        if call is None:
            return
        lock_assignment(call.assignment_id, db)
        call = db.get(TeachingCall, context['call_id'])
        if call.status == 'running':
            call.context = copy.deepcopy(context)
            call.status = status
            call.completed_at = int(time.time())
            db.commit()


async def observe_formal_response(response, context):
    from starlette.responses import StreamingResponse

    if not isinstance(response, StreamingResponse):
        if isinstance(response, dict):
            context['response'] = copy.deepcopy(response)
            context['generation_status'] = 'ready'
        else:
            context['generation_status'] = 'failed'
        return response

    async def observe():
        chunks = []
        status = 'failed'
        try:
            async for chunk in response.body_iterator:
                chunks.append(chunk.decode() if isinstance(chunk, bytes) else chunk)
                yield chunk
            status = 'ready'
        finally:
            context['response_stream'] = ''.join(chunks)
            context['generation_status'] = status

    return StreamingResponse(
        observe(),
        status_code=response.status_code,
        headers=dict(response.headers),
        media_type=response.media_type,
        background=response.background,
    )


async def complete_formal_response(response, context):
    from starlette.responses import StreamingResponse

    if not isinstance(response, StreamingResponse):
        await run_in_threadpool(finish_formal, context, context.get('generation_status', 'failed'))
        return response

    async def completed_stream():
        try:
            async for chunk in response.body_iterator:
                yield chunk
        finally:
            await run_in_threadpool(finish_formal, context, context.get('generation_status', 'failed'))

    return StreamingResponse(
        completed_stream(),
        status_code=response.status_code,
        headers=dict(response.headers),
        media_type=response.media_type,
        background=response.background,
    )


def frozen_evidence(session_id, db):
    from open_webui.models.teaching_trials import FrozenTeachingEvidence

    calls = (
        db.query(TeachingCall).filter_by(session_id=session_id, status='ready').order_by(TeachingCall.sequence).all()
    )
    revision_ids = {call.revision_id for call in calls}
    revisions = (
        db.query(AssignmentAiRevision).filter(AssignmentAiRevision.id.in_(revision_ids)).all() if revision_ids else []
    )
    return FrozenTeachingEvidence.model_validate(
        {
            'schema_version': '2026-11-07.1',
            'revisions': [
                {k: copy.deepcopy(getattr(r, k)) for k in ('id', 'revision', 'config', 'change_summary', 'created_at')}
                for r in revisions
            ],
            'calls': [
                {
                    k: copy.deepcopy(getattr(c, k))
                    for k in ('id', 'revision_id', 'status', 'sequence', 'context', 'created_at', 'completed_at')
                }
                for c in calls
            ],
        }
    ).model_dump(exclude_none=True)


async def execute(request, user, config, context, messages, stream=False):
    # Configuration was captured by an authorized adapter. An internal retry
    # keeps that snapshot; safety revocation and routing validity still apply.
    current_binding = await validate_step_binding(
        request, user, config, context.get('purpose'), check_execution=False
    )
    config = install_binding(request, config, context, current_binding)
    from open_webui.services.education.ai_steps import call_captured_model

    return await call_captured_model(request, user, context['purpose'], config, messages, stream=stream)


def first_read_messages(
    config,
    source_text,
    stage,
    dialogue,
    materials=None,
    *,
    source_json=None,
    load_asset=None,
    is_unmodified_source=False,
    single_pdf=None,
    image_reading_enabled=False,
    capabilities=None,
    delivery_mode_out=None,
):
    from open_webui.services.education.revision_reading import PURPOSES

    history = [
        {'role': m['role'], 'content': m.get('content') or ''}
        for m in dialogue
        if m.get('role') in ('user', 'assistant')
    ]
    caps = capabilities if capabilities is not None else ((config.get('binding') or {}).get('capabilities') or {})
    mode = resolve_multimodal_mode(
        caps,
        image_reading_enabled,
        has_pdf_source=bool(single_pdf),
        is_unmodified_source=is_unmodified_source,
    )
    user_content = None
    if load_asset is not None and mode in ('native_pdf', 'interleaved_vision'):
        preamble = json.dumps({'相关讨论': history}, ensure_ascii=False) if history else ''
        content, actual_mode = build_multimodal_draft_parts(
            source_text,
            source_json,
            materials or [],
            mode=mode,
            load_asset=load_asset,
            preamble=preamble,
            single_pdf=single_pdf,
        )
        if actual_mode != 'text_only':
            user_content = content
            if delivery_mode_out is not None:
                delivery_mode_out.append(actual_mode)
    if user_content is None:
        if delivery_mode_out is not None:
            delivery_mode_out.append('text_only')
        user_content = (
            json.dumps(
                {
                    '当前保存稿': source_text,
                    '相关讨论': history,
                },
                ensure_ascii=False,
            )
            + material_context(materials)
        )
    return [
        {
            'role': 'system',
            'content': system_context(config)
            + '\n'
            + PURPOSES[stage]
            + '\n直接输出面向学生的反馈正文，可使用 Markdown 排版；无需为平台包裹 JSON 字段。',
        },
        {
            'role': 'user',
            'content': user_content,
        },
    ]


def finalize_first_read_output(context, raw, *, finish_reason=None, usage=None, provider_id=None):
    from open_webui.models.teaching_trials import TeachingTextFeedback

    output = {
        'raw': raw,
        'usage': usage,
        'provider_id': provider_id,
        'finish_reason': finish_reason,
        'valid': False,
    }
    context.setdefault('outputs', []).append(output)
    if finish_reason in ('length', 'content_filter', 'tool_calls', 'function_call'):
        context['error_code'] = 'incomplete_response'
        raise ValueError('Teaching model did not complete a visible reply')
    if not isinstance(raw, str) or not raw.strip():
        context['error_code'] = 'empty_response'
        raise ValueError('Teaching model returned no visible reply')
    # Preserve the full response verbatim; no JSON repair, extraction or quote rewriting.
    feedback = TeachingTextFeedback(overview=raw)
    output['valid'] = True
    return feedback.model_dump()


async def execute_first_read(request, user, config, context, dialogue, *, load_asset=None):
    context['output_contract'] = 'markdown-v1'
    if load_asset is None:
        load_asset = context.pop('_load_asset', None)
    else:
        context.pop('_load_asset', None)
    material_ids = context_material_ids(context)
    if load_asset is None and context.get('image_reading_enabled') and material_ids:
        bundle_paths = await run_in_threadpool(load_writing_bundle_paths, material_ids)
        load_asset = make_bundle_loader(bundle_paths)
    delivery_mode_out = []
    messages = first_read_messages(
        config,
        context['source_text'],
        context['purpose'],
        dialogue,
        context.get('materials'),
        source_json=context.get('source_json'),
        load_asset=load_asset,
        is_unmodified_source=bool(context.get('is_unmodified_source', False)),
        single_pdf=context.get('single_pdf'),
        image_reading_enabled=bool(context.get('image_reading_enabled')),
        delivery_mode_out=delivery_mode_out,
    )
    context['delivery_mode'] = delivery_mode_out[0] if delivery_mode_out else 'text_only'
    response = await execute(request, user, config, context, messages)
    choice = (response.get('choices') or [{}])[0]
    raw = (choice.get('message') or {}).get('content')
    return finalize_first_read_output(
        context,
        raw,
        finish_reason=choice.get('finish_reason'),
        usage=response.get('usage'),
        provider_id=response.get('id'),
    )


def _finish_cancelled_reading(context):
    """Close this interrupted call atomically, without reviving a withdrawn reading."""
    from open_webui.models.education_types import RevisionReading

    with get_db_context() as db:
        call = db.get(TeachingCall, context['call_id'])
        if call is None:
            return
        lock_assignment(call.assignment_id, db)
        db.expire_all()
        call = db.get(TeachingCall, context['call_id'])
        if call is None or call.status != 'running':
            return
        completed_at = int(time.time())
        call.context = copy.deepcopy(context)
        call.status = 'failed'
        call.completed_at = completed_at
        reading = db.get(RevisionReading, call.id)
        if reading is not None and reading.status == 'running':
            reading.context = copy.deepcopy(context)
            reading.status = 'failed'
            reading.completed_at = completed_at
        db.commit()


async def notify_model_unavailable(assignment, db):
    from open_webui.models.education import EducationNotification
    from open_webui.socket.main import emit_to_users

    # Called under the assignment lock before an AI call has been created.
    notice_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f'teaching-model-unavailable:{assignment.current_ai_revision_id}'))
    if db.get(EducationNotification, notice_id):
        return
    payload = {'assignment_id': assignment.id, 'assignment_title': assignment.title}
    kind = 'teaching_model_unavailable'
    db.add(
        EducationNotification(
            id=notice_id, user_id=assignment.teacher_id, type=kind, payload_json=payload, created_at=int(time.time())
        )
    )
    db.commit()
    try:
        await emit_to_users('education:notification', {'type': kind, 'payload': payload}, [assignment.teacher_id])
    except Exception:
        logging.getLogger(__name__).exception('Could not emit teaching model availability notification')


async def formal_first_read(request, user, session, assignment, form, db, dialogue):
    from sqlalchemy import func

    from open_webui.models.education_types import RevisionReading
    from open_webui.services.education.reading_conversation import append_reading_message
    from open_webui.services.education.revision_reading import FORCE_RECLAIM_MIN_AGE, serialize_reading

    # Existing successful reads deduplicate by full effective configuration and input.
    assignment = await run_in_threadpool(lock_assignment, assignment.id, db)
    config = assignment_config(assignment, db)
    from open_webui.services.education.writing_access import ensure_writing_session_writable

    ensure_writing_session_writable(session, db)
    note = db.get(Note, session.note_id)
    source = (
        session.draft_baseline_text
        if form.purpose == 'first_read'
        else ((note.data or {}).get('content') or {}).get('md', '')
    )
    # Initial reading remains the initial reading after it becomes a chat message.
    relevant_dialogue = [] if form.purpose == 'first_read' else saved_dialogue(session, db)
    request_key = fingerprint([config_fingerprint(config), form.purpose, source,
        model_materials(session.id, assignment.image_reading_enabled, db), assignment.image_reading_enabled, relevant_dialogue])
    # Reuse the most recent attempt for these exact inputs, including explicit retries.
    old = (
        db.query(TeachingCall)
        .filter(
            TeachingCall.session_id == session.id,
            (TeachingCall.request_key == request_key) | TeachingCall.request_key.startswith(request_key + ':'),
        )
        .order_by(TeachingCall.sequence.desc())
        .first()
    )
    if old and old.status in ('ready', 'running'):
        reading = db.get(RevisionReading, old.id)
        if reading:
            # 显式重读：只对年龄不小于看门狗阈值（FORCE_RECLAIM_MIN_AGE = 180 秒）的 running 记录放行
            # 重新认领；ready 记录永远复用，绝不覆盖已完成的结果。
            reclaim = (
                bool(getattr(form, 'force', False))
                and old.status == 'running'
                and int(time.time()) - reading.created_at >= FORCE_RECLAIM_MIN_AGE
            )
            if not reclaim:
                result = serialize_reading(reading)
                db.commit()
                return result
            # 显式重读接管：把陈旧的 running 记录留档为失败，既不让它继续挡住本会话的后续请求，
            # 也不让它的迟到响应覆盖新一次阅读；记录本身保留，审计链完整。
            # 失败原因必须写进记录：只改 status 的话，审计链上读不出「这条为什么是 failed」。
            finished_at = int(time.time())
            superseded_reason = {'error_type': 'superseded_by_force_reread', 'superseded_at': finished_at}
            old.context = {**(old.context or {}), **superseded_reason}
            old.status = 'failed'
            old.completed_at = finished_at
            reading.context = {**(reading.context or {}), **superseded_reason}
            reading.status = 'failed'
            reading.completed_at = finished_at
            db.commit()
    # Keep failed evidence and give the next attempt its own idempotency key.
    if old:
        request_key += ':' + str(uuid.uuid4())
    try:
        await validate_binding(request, user, config)
    except HTTPException as error:
        if error.status_code == 409:
            await notify_model_unavailable(assignment, db)
        raise
    config, context = capture_formal(session, request_key, form.purpose, db, user=user)
    reading = RevisionReading(
        id=context['call_id'],
        writing_session_id=session.id,
        sequence_no=(
            db.query(func.max(RevisionReading.sequence_no)).filter_by(writing_session_id=session.id).scalar() or 0
        )
        + 1,
        purpose=form.purpose,
        source_hash=request_key,
        source_version_id=context['source_version_id'],
        source_text=context['source_text'],
        context=copy.deepcopy(context),
        status='running',
        model_id=config['ai']['model_id'],
        thinking=context['actual_thinking'],
        created_at=context['called_at'],
    )
    db.add(reading)
    material_ids = context_material_ids(context)
    bundle_paths = (
        load_writing_bundle_paths(material_ids, db)
        if context.get('image_reading_enabled') and material_ids
        else {}
    )
    db.commit()
    from open_webui.services.education.revision_reading import install_reading_retry_handler
    install_reading_retry_handler(request, reading.id, context, created_at=reading.created_at)
    feedback = None
    if bundle_paths:
        context['_load_asset'] = make_bundle_loader(bundle_paths)
    try:
        feedback = await execute_first_read(request, user, config, context, relevant_dialogue)
        context['status'] = 'ready'
    except asyncio.CancelledError:
        context['status'] = 'failed'
        context['error_type'] = 'CancelledError'
        # The request's cancellation must not cancel the database finalization too.
        with anyio.CancelScope(shield=True):
            await run_in_threadpool(_finish_cancelled_reading, context)
        raise
    except Exception as error:
        context['status'] = 'failed'
        context['error_type'] = type(error).__name__
    finally:
        context.pop('_load_asset', None)
    await run_in_threadpool(lock_assignment, assignment.id, db)
    reading = db.get(RevisionReading, context['call_id'])
    call = db.get(TeachingCall, context['call_id'])
    if reading and call and call.status == 'running':
        call.context = copy.deepcopy(context)
        call.status = context['status']
        call.completed_at = int(time.time())
        reading.context = copy.deepcopy(context)
        reading.thinking = context['actual_thinking']
        reading.status = context['status']
        reading.feedback = feedback
        reading.completed_at = call.completed_at
        if feedback:
            # Submission freezes independently; no writes to frozen submissions here.
            append_reading_message(db, session.id, assignment, reading)
        db.commit()
    return serialize_reading(reading) if reading else {'status': 'failed', 'id': context['call_id']}
