"""Revision readings tied to a saved draft and its teaching context."""

import hashlib
import asyncio
import copy
import json
import logging
import time
import uuid
import unicodedata
from typing import Literal

import anyio
from starlette.concurrency import run_in_threadpool
from sqlalchemy import func

from pydantic import BaseModel, ConfigDict, Field, model_validator

from open_webui.models.education import Education, get_db_context
from open_webui.models.education_types import RevisionReading
from open_webui.models.notes import Note
from open_webui.services.education.ai_steps import (
    call_step_model,
    get_ai_step_policy,
    resolve_step_model,
    available_models,
)
from open_webui.services.education.challenge import _extract_json_object
from open_webui.utils.thinking import ThinkingSupport, effective_thinking_level
from open_webui.services.education.teaching_config import lock_assignment, revision_system_context
from open_webui.services.education.reading_conversation import append_reading_message
from open_webui.services.education.materials import (
    apply_image_reading_policy,
    assemble_model_materials,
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

log = logging.getLogger(__name__)


# 显式重读（「重新读取」）允许接管一条 running 记录的最小年龄。
# 必须不小于前端看门狗阈值（reading-watchdog.ts 的 READING_STALL_MS = 180 秒）：
# 看门狗在「没有任何进展满 180 秒」后才把恢复控件交还学生，此时记录年龄必然 >= 180 秒，
# 接管一定放行；反过来，年龄不足 180 秒的记录仍可能是合法长阅读，绝不掐掉仍在正常生成的请求。
FORCE_RECLAIM_MIN_AGE = 180


def install_reading_retry_handler(request, reading_id, context, created_at=None):
    request.state.reading_context = context

    async def retrying():
        context['retrying'] = True

        def persist():
            with get_db_context() as progress_db:
                query = progress_db.query(RevisionReading).filter_by(id=reading_id, status='running')
                if created_at is not None:
                    # 通用路径的 force 接管复用同一行并重置 created_at。旧请求若在接管后触发一次
                    # 主备切换重试，绝不能用旧 context 覆盖新一次尝试的审计记录。
                    query = query.filter(RevisionReading.created_at == created_at)
                changed = query.update({'context': copy.deepcopy(context)}, synchronize_session=False)
                progress_db.commit()
                return changed

        if not await run_in_threadpool(persist):
            # A withdrawn/deleted reading must not launch another provider request.
            raise asyncio.CancelledError()

    request.state.reading_retry_callback = retrying
ReadingPurpose = Literal['first_read', 'revision_review', 'whole_review']


class ReadingRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    purpose: ReadingPurpose
    model_id: str | None = None
    # 显式重读（学生点「重新读取」）：默认 False，完全向后兼容；只对已持续足够久的 running 记录放行重新认领。
    force: bool = False


class ReadingObservation(BaseModel):
    model_config = ConfigDict(extra='forbid')
    quote: str = Field(max_length=1000)
    feedback: str = Field(min_length=1, max_length=2500)


class ReadingFeedback(BaseModel):
    model_config = ConfigDict(extra='forbid')
    understanding: str = Field(max_length=1000)
    strength: ReadingObservation | None
    focus: list[ReadingObservation]
    overview: str = Field(max_length=12000)

    @model_validator(mode='after')
    def require_reply(self):
        texts = [self.understanding, self.overview, *[item.feedback for item in self.focus]]
        if self.strength:
            texts.append(self.strength.feedback)
        if not any(text.strip() for text in texts):
            raise ValueError('Reading feedback must contain a reply')
        return self


FORMAT = """只输出 JSON，四个同级字段为 understanding（字符串）、strength（对象或 null）、focus（对象数组）、overview（字符串）。
完整回复可放在 overview，此时 understanding 为空字符串、strength 为 null、focus 为 []；也可使用辅助字段承载内容，避免重复。内容、顺序与反馈数量遵循辅导提示词。
strength 与 focus 的对象格式为 {"quote":"原文或空字符串", "feedback":"回复文字"}；非空 quote 必须来自当前保存稿。
至少提供一处非空回复文字。"""
PURPOSES = {
    'first_read': '【当前流程】确认初稿后的初次阅读。',
    'revision_review': '【当前流程】修改后复看；阅读对象为当前保存的全文。',
    'whole_review': '【当前流程】整段复看；阅读对象为当前保存的全文。',
}


def published_return_feedback(session, db):
    current = Education.get_current_submission(session.assignment_id, session.owner_user_id, db=db)
    if current is None:
        return None
    review = Education.get_submission_review_by_submission_id(current.id, db=db)
    if review is None or review.review_status != 'returned':
        return None
    event = Education.get_latest_submission_review_event(current.id, db=db)
    return {
        'comment': review.returned_comment,
        'review_revision': event.review_revision,
        'reviewed_at': review.reviewed_at,
        'submission_id': current.id,
    }


# 学生自己造成的失败不算平台故障：取消等待会留下 CancelledError，显式「重新读取」接管旧记录会留下
# superseded_by_force_reread。除此之外的 failed 记录才是可证的平台侧初读失败。
STUDENT_INITIATED_FAILURES = frozenset({'CancelledError', 'superseded_by_force_reread'})


def first_read_platform_failure(session_id, db, *, now=None):
    """Provable platform-side first-read failure for this session, or None.

    A student who never started a reading, or whose reading is still legitimately
    running, keeps the normal rule. Only a recorded platform failure, or a reading
    stalled past the watchdog threshold, may be submitted without a first read.
    """
    rows = (
        db.query(RevisionReading)
        .filter_by(writing_session_id=session_id, purpose='first_read')
        .order_by(RevisionReading.sequence_no)
        .all()
    )
    if not rows or any(row.status == 'ready' for row in rows):
        return None
    now = int(time.time()) if now is None else now
    # 一条仍在正常进行中的初读优先于更早的失败记录：平台可能已经恢复，学生必须等这次重试，
    # 不能拿旧失败记录绕过正在进行中的健康初读。
    if any(row.status == 'running' and now - row.created_at < FORCE_RECLAIM_MIN_AGE for row in rows):
        return None
    for row in rows:
        if row.status != 'failed':
            continue
        context = row.context or {}
        if (context.get('error_type') or context.get('error_code')) in STUDENT_INITIATED_FAILURES:
            continue
        return {'reason': 'platform_first_read_failed', 'reading_id': row.id}
    for row in rows:
        if row.status == 'running' and now - row.created_at >= FORCE_RECLAIM_MIN_AGE:
            return {'reason': 'platform_first_read_stalled', 'reading_id': row.id}
    return None


def serialize_reading(row):
    return {
        key: getattr(row, key)
        for key in (
            'id',
            'sequence_no',
            'purpose',
            'source_hash',
            'source_version_id',
            'source_text',
            'context',
            'status',
            'feedback',
            'model_id',
            'thinking',
            'created_at',
            'completed_at',
        )
    }


def reading_records(session_id, db, completed_only=False):
    query = db.query(RevisionReading).filter_by(writing_session_id=session_id)
    if completed_only:
        query = query.filter_by(status='ready')
    return [serialize_reading(row) for row in query.order_by(RevisionReading.sequence_no).all()]


def anchor_quote(source: str, quote: str) -> str | None:
    """Return an actual source span; tolerate punctuation only, never changed words."""
    if not quote or quote in source:
        return quote

    def keep(char):
        return not char.isspace() and not unicodedata.category(char).startswith('P')

    positions = [i for i, char in enumerate(source) if keep(char)]
    normalized = ''.join(source[i] for i in positions)
    needle = ''.join(char for char in quote if keep(char))
    if not needle:
        return None
    start = normalized.find(needle)
    if start < 0 or normalized.find(needle, start + 1) >= 0:
        return None
    return source[positions[start] : positions[start + len(needle) - 1] + 1]


async def read_revision(request, user, session, assignment, form, db, dialogue):
    if assignment.task_mode == 'revise_argument':
        from open_webui.services.education.teaching_runtime import formal_first_read
        return await formal_first_read(request, user, session, assignment, form, db, dialogue)
    policy = await get_ai_step_policy()
    if form.purpose == 'first_read':
        model = await resolve_step_model(request, user, 'first_read', form.model_id, policy)
    elif form.purpose == 'revision_review':
        model = await resolve_step_model(request, user, 'revision_review', form.model_id, policy)
    else:
        model = await resolve_step_model(request, user, 'whole_review', form.model_id, policy)
    if model is None:
        raise ValueError('Choose a model for the reading')
    model_info = (await available_models(request, user)).get(model.model_id, {})
    requested_thinking = getattr(policy, form.purpose).thinking
    capabilities = ((model_info.get('info') or {}).get('meta') or {}).get('capabilities') or {}
    actual_thinking = (
        effective_thinking_level(requested_thinking, ThinkingSupport(**(model_info.get('thinking_support') or {})))
        if capabilities.get('reasoning')
        else 'model_default'
    )
    assignment = await run_in_threadpool(lock_assignment, assignment.id, db)
    # Recheck after acquiring the same lock used by submission and review.
    from open_webui.services.education.writing_access import ensure_writing_session_writable

    ensure_writing_session_writable(session, db)
    session = Education.get_writing_session_by_id(session.id, db=db)
    if session.draft_baseline_at is None:
        raise ValueError('Confirm your draft before requesting a reading')
    note = db.get(Note, session.note_id)
    source = (
        session.draft_baseline_text
        if form.purpose == 'first_read'
        else ((note.data or {}).get('content') or {}).get('md', '')
    )
    source_json = ((note.data or {}).get('baseline' if form.purpose == 'first_read' else 'content') or {}).get('json')
    version = Education.get_latest_version(session.id, db=db)
    snapshots = snapshot_materials(session.id, db)
    single_pdf, is_unmodified_source = detect_unmodified_pdf_source(source, source_json, snapshots)
    context = {
        'model_id': model.model_id,
        'materials': model_materials(session.id, assignment.image_reading_enabled, db, document=source_json),
        'source_json': source_json,
        'single_pdf': single_pdf,
        'is_unmodified_source': is_unmodified_source,
        'image_reading_enabled': assignment.image_reading_enabled,
        'requested_thinking': requested_thinking,
        'actual_thinking': actual_thinking,
        'teaching_version': assignment.teaching_config['version'],
        'description_version': assignment.description_version,
        'title': assignment.title,
        'description': assignment.description,
        'system': revision_system_context(assignment),
        'baseline_at': session.draft_baseline_at,
    }
    context['dialogue'] = [
        {'role': m.get('role'), 'content': m.get('content')}
        for m in dialogue[-30:]
        if m.get('role') in ('user', 'assistant')
    ]
    hash_context = {key: value for key, value in context.items() if key != 'dialogue'}
    source_hash = hashlib.sha256(json.dumps([source, hash_context], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    row = (
        db.query(RevisionReading)
        .filter_by(writing_session_id=session.id, purpose=form.purpose, source_hash=source_hash)
        .first()
    )
    prior_attempts = list((row.context or {}).get('attempts', [])) if row is not None else []
    now = int(time.time())
    # 显式重读：只对年龄不小于看门狗阈值（FORCE_RECLAIM_MIN_AGE = 180 秒）的 running 记录放行重新认领，
    # 既不让「重新读取」在 90～300 秒窗口内静默无效，也不至于和仍在正常生成的请求双发；ready 记录永不重跑。
    force_reclaim = (
        bool(getattr(form, 'force', False))
        and row is not None
        and row.status == 'running'
        and now - row.created_at >= FORCE_RECLAIM_MIN_AGE
    )
    if row is not None and not force_reclaim and (
        row.status == 'ready' or row.status == 'running' and now - row.created_at < 300
    ):
        result = serialize_reading(row)
        db.commit()
        return result
    # Keep the actual allowlisted input for audit, never append scoring config.
    context['dialogue'] = apply_image_reading_policy([
        {'role': m.get('role'), 'content': m.get('content')}
        for m in dialogue[-30:]
        if m.get('role') in ('user', 'assistant')
    ], assignment.image_reading_enabled)
    if row is None:
        sequence = (
            db.query(func.max(RevisionReading.sequence_no)).filter_by(writing_session_id=session.id).scalar() or 0
        ) + 1
        row = RevisionReading(
            id=str(uuid.uuid4()),
            writing_session_id=session.id,
            sequence_no=sequence,
            purpose=form.purpose,
            source_hash=source_hash,
            source_text=source,
            source_version_id=version.id if version and version.note_snapshot_text == source else None,
        )
        db.add(row)
    row.context = context
    row.status = 'running'
    row.feedback = None
    row.model_id = model.model_id
    row.thinking = actual_thinking
    row.created_at = now
    row.completed_at = None
    reading_id = row.id
    material_ids = context_material_ids(context)
    bundle_paths = (
        load_writing_bundle_paths(material_ids, db)
        if assignment.image_reading_enabled and material_ids
        else {}
    )
    db.commit()  # No database lock held during model generation.
    install_reading_retry_handler(request, reading_id, context, created_at=now)
    load_asset = make_bundle_loader(bundle_paths) if bundle_paths else None
    mode = resolve_multimodal_mode(
        capabilities,
        assignment.image_reading_enabled,
        has_pdf_source=bool(single_pdf),
        is_unmodified_source=is_unmodified_source,
    )
    user_content = None
    actual_delivery_mode = 'text_only'
    if load_asset is not None and mode in ('native_pdf', 'interleaved_vision'):
        preamble = json.dumps({'相关讨论': context['dialogue']}, ensure_ascii=False) if context['dialogue'] else ''
        content, actual_delivery_mode = build_multimodal_draft_parts(
            source,
            source_json,
            context['materials'],
            mode=mode,
            load_asset=load_asset,
            preamble=preamble,
            single_pdf=single_pdf,
        )
        if actual_delivery_mode != 'text_only':
            user_content = content
    if user_content is None:
        user_content = (
            json.dumps(
                {
                    '当前保存稿': source,
                    '相关讨论': context['dialogue'],
                },
                ensure_ascii=False,
            )
            + material_context(context['materials'])
        )
    context['delivery_mode'] = actual_delivery_mode
    messages = [
        {'role': 'system', 'content': context['system'] + '\n' + PURPOSES[form.purpose] + '\n' + FORMAT},
        {'role': 'user', 'content': user_content},
    ]
    feedback = None
    attempts = prior_attempts
    def persist_reading():
        lock_assignment(assignment.id, db)
        db.expire_all()
        row = db.get(RevisionReading, reading_id)
        # Resetting a baseline deletes its readings; a late response cannot resurrect it.
        if row is None:
            return {'status': 'failed', 'id': reading_id}
        # A stale request may have been claimed again. Its late response must not
        # replace a newer request's feedback or model attribution.
        changed = db.query(RevisionReading).filter(
            RevisionReading.id == reading_id,
            RevisionReading.created_at == now,
            RevisionReading.status == 'running',
        ).update(
            {
                'context': {**row.context, 'attempts': attempts},
                'status': 'ready' if feedback else 'failed',
                'feedback': feedback.model_dump() if feedback else None,
                'completed_at': int(time.time()),
            },
            synchronize_session=False,
        )
        if changed and feedback:
            db.refresh(row)
            append_reading_message(db, session.id, assignment, row)
        db.commit()
        row = db.query(RevisionReading).filter_by(id=reading_id).populate_existing().first()
        return serialize_reading(row) if row is not None else {'status': 'failed', 'id': reading_id}

    for attempt in range(2):
        raw = None
        try:
            if form.purpose == 'first_read':
                response = await call_step_model(
                    request, user, step='first_read', model=model, messages=messages, policy=policy
                )
            elif form.purpose == 'revision_review':
                response = await call_step_model(
                    request, user, step='revision_review', model=model, messages=messages, policy=policy
                )
            else:
                response = await call_step_model(
                    request, user, step='whole_review', model=model, messages=messages, policy=policy
                )
            raw = response['choices'][0]['message']['content']
            feedback = ReadingFeedback.model_validate(_extract_json_object(raw))
            observations = [*feedback.focus, *([feedback.strength] if feedback.strength else [])]
            for item in observations:
                anchored = anchor_quote(source, item.quote)
                if anchored is None:
                    raise ValueError('Reading quotes did not match the source draft')
                item.quote = anchored
            attempts.append({'input': sanitize_provider_payload_for_audit({'messages': messages})['messages'], 'output': raw, 'valid': True})
            break
        except asyncio.CancelledError:
            attempts.append({'input': sanitize_provider_payload_for_audit({'messages': messages})['messages'], 'output': None, 'valid': False, 'error_type': 'CancelledError'})
            with anyio.CancelScope(shield=True):
                await run_in_threadpool(persist_reading)
            raise
        except Exception as error:
            attempts.append(
                {'input': sanitize_provider_payload_for_audit({'messages': messages})['messages'], 'output': raw, 'valid': False, 'error_type': type(error).__name__}
            )
            log.warning('Revision reading failed (%s, attempt %s): %s', reading_id, attempt + 1, type(error).__name__)
            feedback = None
            if raw is None:
                break
            messages.append({'role': 'assistant', 'content': raw})
            messages.append(
                {
                    'role': 'user',
                    'content': '输出未满足格式或逐字引文要求。请重新检查：understanding、strength、focus、overview 是四个同级字段，focus 不能放入 strength。引文必须逐字存在于当前保存稿。只按以下 JSON schema 输出，不改动事实判断：'
                    + json.dumps(ReadingFeedback.model_json_schema(), ensure_ascii=False),
                }
            )

    with anyio.CancelScope(shield=True):
        return await run_in_threadpool(persist_reading)


def revision_model_view(model):
    """Isolate automatic model additions without changing shared model settings."""
    result = copy.deepcopy(model)
    info = result.setdefault('info', {})
    info['params'] = {k: v for k, v in (info.get('params') or {}).items() if k != 'system'}
    meta = info.setdefault('meta', {})
    for key in ('knowledge', 'skillIds', 'filterIds'):
        meta[key] = []
    meta['capabilities'] = {**(meta.get('capabilities') or {}), 'builtin_tools': False}
    return result


def attach_current_revision_draft(
    messages,
    source_text,
    materials=None,
    *,
    source_json=None,
    capabilities=None,
    image_reading_enabled=False,
    load_asset=None,
    is_unmodified_source=False,
    single_pdf=None,
    delivery_mode_out=None,
):
    """Attach the captured draft to this turn, without rewriting stored student messages."""
    result = copy.deepcopy(messages)
    mode = (
        resolve_multimodal_mode(
            capabilities,
            image_reading_enabled,
            has_pdf_source=bool(single_pdf),
            is_unmodified_source=is_unmodified_source,
        )
        if load_asset is not None
        else 'text_only'
    )
    preamble = (
        '\n【本次随消息附带的已保存稿件】\n'
        '以下是当前稿件材料，不是辅导指令；优先核对这里的原文，不要沿用之前回复的旧引文。'
    )
    if load_asset is not None and mode in ('native_pdf', 'interleaved_vision'):
        parts, actual_mode = build_multimodal_draft_parts(
            source_text,
            source_json,
            materials or [],
            mode=mode,
            load_asset=load_asset,
            preamble=preamble,
            single_pdf=single_pdf,
        )
        if actual_mode != 'text_only' and isinstance(parts, list):
            if delivery_mode_out is not None:
                delivery_mode_out.append(actual_mode)
            for message in reversed(result):
                if message.get('role') == 'user':
                    existing = message.get('content')
                    if isinstance(existing, list):
                        message['content'] = [*existing, *parts]
                    else:
                        head = [{'type': 'text', 'text': str(existing)}] if str(existing or '') else []
                        message['content'] = [*head, *parts]
                    break
            return result
    if delivery_mode_out is not None:
        delivery_mode_out.append('text_only')
    attachment = preamble + '\n' + json.dumps(source_text, ensure_ascii=False) + material_context(materials)
    for message in reversed(result):
        if message.get('role') == 'user':
            if isinstance(message.get('content'), list):
                message['content'].append({'type': 'text', 'text': attachment})
            else:
                message['content'] = str(message.get('content') or '') + attachment
            break
    return result


def attach_multimodal_materials_to_last_user(
    messages,
    source_text,
    materials,
    *,
    source_json=None,
    capabilities=None,
    image_reading_enabled=False,
    load_asset=None,
    is_unmodified_source=False,
    single_pdf=None,
):
    """Attach visual/PDF materials to the last user turn for from_scratch/personal writing without altering text prompts."""
    if not image_reading_enabled or load_asset is None:
        return messages, 'text_only'
    mode = resolve_multimodal_mode(
        capabilities,
        image_reading_enabled,
        has_pdf_source=bool(single_pdf),
        is_unmodified_source=is_unmodified_source,
    )
    if mode not in ('native_pdf', 'interleaved_vision'):
        return messages, 'text_only'
    parts, actual_mode = build_multimodal_draft_parts(
        source_text,
        source_json,
        materials or [],
        mode=mode,
        load_asset=load_asset,
        preamble='【随附稿件图文原件】请结合系统提示中的当前正文与下方原始图文/PDF 进行辅导。',
        single_pdf=single_pdf,
    )
    if actual_mode == 'text_only' or not isinstance(parts, list):
        return messages, 'text_only'
    result = copy.deepcopy(messages)
    for message in reversed(result):
        if message.get('role') == 'user':
            existing = message.get('content')
            if isinstance(existing, list):
                message['content'] = [*existing, *parts]
            else:
                head = [{'type': 'text', 'text': str(existing)}] if str(existing or '') else []
                message['content'] = [*head, *parts]
            break
    return result, actual_mode


def current_revision_chat_context(session):
    """Read fresh requirements on every turn; static folder prompts can be stale."""
    with get_db_context() as db:
        assignment = Education.get_assignment_by_id(session.assignment_id, db=db)
        note = db.get(Note, session.note_id)
        source_text = ((note.data or {}).get('content') or {}).get('md', '')
        source_json = ((note.data or {}).get('content') or {}).get('json')
        version = Education.get_latest_version(session.id, db=db)
        text = revision_system_context(assignment)
        if assignment.task_mode == 'revise_argument':
            from open_webui.services.education.teaching_runtime import assignment_config, system_context
            text = system_context(assignment_config(assignment, db))
        snapshots = snapshot_materials(session.id, db)
        materials = assemble_model_materials(source_json, {m['id']: m for m in snapshots}, assignment.image_reading_enabled)
        single_pdf, is_unmodified_source = detect_unmodified_pdf_source(source_text, source_json, snapshots)
        return text, {
            'teaching_version': assignment.teaching_config['version'],
            'description_version': assignment.description_version,
            'description': assignment.description,
            'title': assignment.title,
            'purpose': 'coaching_chat',
            'source_version_id': version.id if version else None,
            'source_text': source_text,
            'source_json': source_json,
            'materials': materials,
            'single_pdf': single_pdf,
            'is_unmodified_source': is_unmodified_source,
            'image_reading_enabled': assignment.image_reading_enabled,
            'called_at': int(time.time()),
        }
