"""Isolated trial storage adapter. Never creates students, assignments or submissions."""

import copy
import json
import time
import uuid

from fastapi import HTTPException
from sqlalchemy import update
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse

from open_webui.models.education import get_db_context
from open_webui.models.teaching_comparisons import TeachingTrialMaterial
from open_webui.models.teaching_trials import TeachingPreparation, TeachingTrialEvent, TeachingTrialSession
from open_webui.services.education.materials import (
    assemble_model_materials,
    detect_unmodified_pdf_source,
    make_bundle_loader,
    material_view,
)
from open_webui.services.education.reading_conversation import reading_reply
from open_webui.services.education.teaching_preparations import (
    authorize_preparation,
    check_revision,
    owned,
    resolve_preparation,
)
from open_webui.services.education.teaching_runtime import (
    actual_thinking,
    build_messages,
    config_fingerprint,
    execute,
    execute_first_read,
    finalize_first_read_output,
    fingerprint,
    first_read_messages,
    validate_binding,
    validate_step_binding,
)
from open_webui.services.education.writing_context import normalize_draft_paragraphs
from open_webui.services.education.writing_document import (
    DocumentValidationError,
    document_refs,
    document_text,
    text_document,
    validate_document,
    walk_document,
)


def serialize_trial(row, db):
    events = db.query(TeachingTrialEvent).filter_by(trial_id=row.id).order_by(TeachingTrialEvent.sequence).all()
    return {
        **{
            k: copy.deepcopy(getattr(row, k))
            for k in (
                'id',
                'preparation_id',
                'config',
                'fingerprint',
                'sequence',
                'state',
                'source_trial_id',
                'source_sequence',
                'created_at',
            )
        },
        'events': [
            {k: copy.deepcopy(getattr(event, k)) for k in ('id', 'sequence', 'action', 'state', 'call', 'created_at')}
            for event in events
        ],
    }


def assignment_trial_summaries(assignment_id, user, db):
    from open_webui.models.teaching_trials import AssignmentAiRevision

    preparation_ids = {
        row.preparation_id for row in db.query(AssignmentAiRevision).filter_by(assignment_id=assignment_id).all()
    }
    preparation_ids.update(
        row.id for row in db.query(TeachingPreparation).filter_by(assignment_id=assignment_id, owner_id=user.id).all()
    )
    if not preparation_ids:
        return []
    rows = (
        db.query(TeachingTrialSession)
        .filter(
            TeachingTrialSession.owner_id == user.id,
            TeachingTrialSession.preparation_id.in_(preparation_ids),
        )
        .order_by(TeachingTrialSession.created_at.desc())
        .all()
    )
    return [{'id': row.id, 'created_at': row.created_at, 'model_id': row.config['ai']['model_id']} for row in rows]


async def create_trial(request, user, form, db):
    preparation = await run_in_threadpool(owned, TeachingPreparation, form.preparation_id, user, db, lock=True)
    check_revision(preparation, form.expected_revision)
    config = await resolve_preparation(request, user, preparation, db)
    await validate_binding(request, user, config)
    if not config['title'].strip() or not config['description'].strip():
        raise HTTPException(400, 'Title and assignment requirements are required for a trial')
    state = {
        'baseline': None,
        'baseline_json': None,
        'draft': '',
        'draft_json': None,
        'material_ids': [],
        'image_reading_enabled': bool(preparation.payload['assignment'].get('image_reading_enabled', True)),
        'dialogue': [],
        'previous_text': '',
        'status': 'draft',
        'running_event_id': None,
    }
    if form.reuse_sample_from_trial_id:
        source = owned(TeachingTrialSession, form.reuse_sample_from_trial_id, user, db)
        state['draft'] = source.state['draft']
        state['draft_json'] = copy.deepcopy(source.state.get('draft_json'))
        state['material_ids'] = list(source.state.get('material_ids') or [])
        state['image_reading_enabled'] = bool(source.state.get('image_reading_enabled', state['image_reading_enabled']))
    if form.source_trial_id:
        source = owned(TeachingTrialSession, form.source_trial_id, user, db)
        event = db.query(TeachingTrialEvent).filter_by(trial_id=source.id, sequence=form.source_sequence).first()
        if not event or event.state.get('running_event_id'):
            raise HTTPException(409, 'Choose a completed trial node')
        state = copy.deepcopy(event.state)
        state['status'] = 'active' if state['baseline'] is not None else 'draft'
        state['running_event_id'] = None
    state['draft_min_chars'] = preparation.payload['assignment'].get('draft_min_chars', 0)
    trial = TeachingTrialSession(
        id=str(uuid.uuid4()),
        owner_id=user.id,
        preparation_id=preparation.id,
        config=config,
        fingerprint=config_fingerprint(config),
        sequence=0,
        state=state,
        source_trial_id=form.source_trial_id,
        source_sequence=form.source_sequence,
        created_at=int(time.time()),
    )
    db.add(trial)
    db.commit()
    return serialize_trial(trial, db)


def finish_trial(trial_id, event_id, context, reply, feedback=None):
    with get_db_context() as db:
        db.execute(update(TeachingTrialSession).where(TeachingTrialSession.id == trial_id).values(id=trial_id))
        db.expire_all()
        trial = db.get(TeachingTrialSession, trial_id)
        event = db.get(TeachingTrialEvent, event_id)
        if not trial or not event:
            return
        if trial.state.get('running_event_id') != event_id:
            return  # Explicitly stopped; a late response cannot append a message.
        state = copy.deepcopy(trial.state)
        state['running_event_id'] = None
        if context['status'] == 'ready':
            state['dialogue'].append({'role': 'assistant', 'content': reply, 'call_id': context['call_id']})
            state['previous_text'] = context['source_text']
        trial.state = state
        event.state = copy.deepcopy(state)
        event.call = {**copy.deepcopy(context), 'reply': reply, 'feedback': feedback, 'completed_at': int(time.time())}
        db.commit()


def _validate_trial_document(content_json: dict, user_id: str, db) -> tuple[dict, list[str]]:
    try:
        doc = validate_document(content_json)
    except DocumentValidationError as error:
        raise HTTPException(400, str(error)) from error
    refs = document_refs(doc)
    ref_ids = list(dict.fromkeys(node['attrs']['materialId'] for node in refs))
    if len(ref_ids) > 20:
        raise HTTPException(400, 'Too many attached documents')
    if ref_ids:
        rows = db.query(TeachingTrialMaterial).filter(TeachingTrialMaterial.id.in_(ref_ids)).all()
        by_id = {row.id: row for row in rows}
        for node in refs:
            attrs = node['attrs']
            row = by_id.get(attrs['materialId'])
            if row is None or row.owner_id != user_id:
                raise HTTPException(404, 'Trial material not found')
            block = next((b for b in row.data['blocks'] if b['id'] == attrs['blockId']), None)
            if block is None or (node['type'] == 'writingImage' and not block['image']):
                raise HTTPException(400, 'Invalid material reference')
            if node['type'] == 'writingNote' and (
                block['kind'] not in {'footnote', 'endnote', 'annotation'} or attrs['kind'] != block['kind']
            ):
                raise HTTPException(400, 'Invalid note reference')
            if node['type'] == 'writingPlaceholder' and block['kind'] not in {'unsupported', 'chart'}:
                raise HTTPException(400, 'Invalid document placeholder')
    return doc, ref_ids


def _trial_materials_and_loader(
    material_ids: list[str], source_text: str, source_json: dict | None, enabled: bool, user_id: str, db
) -> tuple[list[dict], dict | None, bool, dict[str, str]]:
    ref_ids = [node['attrs']['materialId'] for node in document_refs(source_json)] if source_json else []
    ids = list(dict.fromkeys([*material_ids, *ref_ids]))
    if not ids:
        return [], None, False, {}
    rows = (
        db.query(TeachingTrialMaterial)
        .filter(TeachingTrialMaterial.id.in_(ids), TeachingTrialMaterial.owner_id == user_id)
        .all()
    )
    snapshots = [material_view(row) for row in rows]
    bundle_paths = {row.id: row.bundle_path for row in rows}
    mats = assemble_model_materials(source_json, {m['id']: m for m in snapshots}, enabled)
    single_pdf, is_unmodified_source = detect_unmodified_pdf_source(source_text, source_json, snapshots)
    return mats, single_pdf, is_unmodified_source, bundle_paths


async def trial_action(request, user, trial_id, form, db):  # noqa: C901 -- explicit serialized trial state machine
    trial = await run_in_threadpool(owned, TeachingTrialSession, trial_id, user, db, lock=True)
    preparation = owned(TeachingPreparation, trial.preparation_id, user, db)
    authorize_preparation(user, preparation.assignment_id, db)
    request_hash = fingerprint(form.model_dump())
    old = db.query(TeachingTrialEvent).filter_by(trial_id=trial.id, idempotency_key=form.idempotency_key).first()
    if old:
        if old.request_hash != request_hash:
            raise HTTPException(409, 'Idempotency key was already used with different input')
        return serialize_trial(trial, db)
    if trial.sequence != form.expected_sequence:
        raise HTTPException(409, 'Trial changed; reload before continuing')
    state = copy.deepcopy(trial.state)
    if state['running_event_id'] and form.action != 'stop':
        raise HTTPException(409, 'An AI request is already running')
    if state['status'] == 'finished':
        raise HTTPException(409, 'Trial has ended; create a new trial to continue')
    stage = None
    if form.action == 'retry':
        failed = db.query(TeachingTrialEvent).filter_by(trial_id=trial.id, sequence=trial.sequence).first()
        if not failed or not failed.call or failed.call.get('status') != 'failed':
            raise HTTPException(409, 'Only the latest failed response can be retried')
        state = copy.deepcopy(failed.state)
        stage = failed.call['purpose']
    if form.action == 'confirm':
        if state['baseline'] is not None:
            raise HTTPException(409, 'First draft has already been confirmed')
        if form.content_json is not None:
            doc, ref_ids = _validate_trial_document(form.content_json, user.id, db)
            paragraphs = normalize_draft_paragraphs(document_text(doc))
            state['material_ids'] = list(dict.fromkeys([*(state.get('material_ids') or []), *ref_ids]))
        else:
            paragraphs = normalize_draft_paragraphs(form.text)
            existing_doc = state.get('draft_json')
            if existing_doc is not None and normalize_draft_paragraphs(document_text(existing_doc)) == paragraphs:
                doc = copy.deepcopy(existing_doc)
            else:
                doc = text_document('\n'.join(paragraphs))
        has_images = any(node.get('type') == 'writingImage' for node in walk_document(doc))
        char_count = sum(len(''.join(p.split())) for p in paragraphs)
        min_chars = state.get('draft_min_chars', 0)
        if char_count < min_chars or (char_count < 1 and not has_images):
            raise HTTPException(400, 'First draft is too short')
        joined = '\n'.join(paragraphs)
        state.update(
            baseline=joined,
            baseline_json=copy.deepcopy(doc),
            draft=joined,
            draft_json=doc,
            status='active',
        )
        stage = 'first_read'
    elif form.action == 'first_read':
        if state['baseline'] is None:
            raise HTTPException(409, 'Confirm the first draft before reading')
        stage = 'first_read'
    elif form.action == 'save':
        if state['baseline'] is None:
            raise HTTPException(409, 'Confirm the first draft before editing')
        if form.content_json is not None:
            doc, ref_ids = _validate_trial_document(form.content_json, user.id, db)
            state['draft'] = document_text(doc)
            state['draft_json'] = doc
            state['material_ids'] = list(dict.fromkeys([*(state.get('material_ids') or []), *ref_ids]))
        else:
            state['draft'] = form.text
            state['draft_json'] = text_document(form.text)
    elif form.action == 'coaching_chat':
        if state['baseline'] is None or not form.text.strip():
            raise HTTPException(400, 'Confirm the first draft and enter a message')
        stage = form.action
        state['dialogue'].append({'role': 'user', 'content': form.text})
    elif form.action == 'stop':
        running = db.get(TeachingTrialEvent, state['running_event_id']) if state['running_event_id'] else None
        if running:
            running.call = {**running.call, 'status': 'stopped', 'completed_at': int(time.time())}
        state['running_event_id'] = None
    event_id = str(uuid.uuid4())
    context = None
    bundle_paths: dict[str, str] = {}
    if stage:
        await validate_step_binding(request, user, trial.config, stage)
        state['running_event_id'] = event_id
        image_enabled = bool(state.get('image_reading_enabled', True))
        source_text = state['baseline'] if stage == 'first_read' else state['draft']
        source_json = state.get('baseline_json') if stage == 'first_read' else state.get('draft_json')
        mats, single_pdf, is_unmodified_source, bundle_paths = _trial_materials_and_loader(
            list(state.get('material_ids') or []), source_text, source_json, image_enabled, user.id, db
        )
        context = {
            'call_id': event_id,
            'config': copy.deepcopy(trial.config),
            'purpose': stage,
            'image_reading_enabled': image_enabled,
            'materials': mats,
            'single_pdf': single_pdf,
            'is_unmodified_source': is_unmodified_source,
            'source_text': source_text,
            'source_json': source_json,
            'previous_text': state['previous_text'] or state['baseline'],
            'dialogue': [{'role': m['role'], 'content': m['content']} for m in state['dialogue']],
            'fingerprint': trial.fingerprint,
            'sample_fingerprint': fingerprint(
                [state['draft'], state.get('draft_json'), mats, image_enabled, state['previous_text'], state['dialogue'], stage]
            ),
            'status': 'running',
            'called_at': int(time.time()),
            'attempts': [],
        }
        context.update(requested_thinking=trial.config['ai']['thinking'], actual_thinking=actual_thinking(trial.config))
    trial.sequence += 1
    trial.state = state
    event = TeachingTrialEvent(
        id=event_id,
        trial_id=trial.id,
        sequence=trial.sequence,
        idempotency_key=form.idempotency_key,
        request_hash=request_hash,
        action=form.action,
        state=copy.deepcopy(state),
        call=context,
        created_at=int(time.time()),
    )
    db.add(event)
    config = copy.deepcopy(trial.config)
    db.commit()
    if not stage:
        return serialize_trial(trial, db)
    load_asset = make_bundle_loader(bundle_paths) if context['image_reading_enabled'] and bundle_paths else None
    wants_stream = 'text/event-stream' in (request.headers.get('accept') or '').lower()
    if stage == 'first_read' and not wants_stream:
        reply, feedback = '', None
        try:
            if load_asset is not None:
                context['_load_asset'] = load_asset
            feedback = await execute_first_read(request, user, config, context, [])
            reply = reading_reply(feedback)
            context['status'] = 'ready'
        except Exception as error:
            context.update(status='failed', error_type=type(error).__name__)
        finally:
            context.pop('_load_asset', None)
        await run_in_threadpool(finish_trial, trial_id, event_id, context, reply, feedback)
        db.expire_all()
        return serialize_trial(db.get(TeachingTrialSession, trial_id), db)

    async def stream():  # noqa: C901 -- SSE parsing, cancellation and persistence share one lifetime
        reply = ''
        feedback = None
        finish_reason = None
        pending = ''
        try:
            delivery_mode_out: list[str] = []
            if stage == 'first_read':
                context['output_contract'] = 'markdown-v1'
                messages = first_read_messages(
                    config,
                    context['source_text'],
                    stage,
                    [],
                    context.get('materials'),
                    source_json=context.get('source_json'),
                    load_asset=load_asset,
                    is_unmodified_source=bool(context.get('is_unmodified_source', False)),
                    single_pdf=context.get('single_pdf'),
                    image_reading_enabled=bool(context.get('image_reading_enabled')),
                    delivery_mode_out=delivery_mode_out,
                )
            else:
                messages = build_messages(
                    config,
                    stage,
                    context['source_text'],
                    state['dialogue'],
                    context.get('materials'),
                    bool(context.get('image_reading_enabled')),
                    source_json=context.get('source_json'),
                    load_asset=load_asset,
                    is_unmodified_source=bool(context.get('is_unmodified_source', False)),
                    single_pdf=context.get('single_pdf'),
                    delivery_mode_out=delivery_mode_out,
                )
            context['delivery_mode'] = delivery_mode_out[0] if delivery_mode_out else 'text_only'
            response = await execute(request, user, config, context, messages, stream=True)
            if isinstance(response, StreamingResponse):
                try:
                    async for chunk in response.body_iterator:
                        pending += chunk.decode() if isinstance(chunk, bytes) else chunk
                        while '\n' in pending:
                            line, pending = pending.split('\n', 1)
                            if not line.startswith('data:') or line[5:].strip() == '[DONE]':
                                continue
                            data = json.loads(line[5:])
                            if data.get('error'):
                                raise ValueError('Model generation failed')
                            choice = (data.get('choices') or [{}])[0]
                            delta = (choice.get('delta') or {}).get('content') or ''
                            if choice.get('finish_reason'):
                                finish_reason = choice.get('finish_reason')
                            reply += delta
                            if delta:
                                yield 'data: ' + json.dumps({'delta': delta}, ensure_ascii=False) + '\n\n'
                            if data.get('usage'):
                                context['usage'] = data['usage']
                            if data.get('id'):
                                context['provider_id'] = data['id']
                finally:
                    if response.background:
                        await response.background()
            elif isinstance(response, dict):
                choice = (response.get('choices') or [{}])[0]
                reply = (choice.get('message') or {}).get('content') or ''
                finish_reason = choice.get('finish_reason')
                if response.get('usage'):
                    context['usage'] = response['usage']
                if response.get('id'):
                    context['provider_id'] = response['id']
                if reply:
                    yield 'data: ' + json.dumps({'delta': reply}, ensure_ascii=False) + '\n\n'
            else:
                raise ValueError('Model did not return a supported response')

            if stage == 'first_read':
                feedback = finalize_first_read_output(
                    context,
                    reply,
                    finish_reason=finish_reason,
                    usage=context.get('usage'),
                    provider_id=context.get('provider_id'),
                )
                reply = reading_reply(feedback)
            context['status'] = 'ready'
        except Exception as error:
            context.update(status='failed', error_type=type(error).__name__)
        except BaseException as error:
            context.update(status='failed', error_type=type(error).__name__)
            raise
        finally:
            await run_in_threadpool(finish_trial, trial_id, event_id, context, reply, feedback)
        yield 'data: ' + json.dumps({'done': True}) + '\n\n'

    return StreamingResponse(stream(), media_type='text/event-stream')
