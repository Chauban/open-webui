"""Comparison orchestration; generation stays in the shared trial runtime."""

import copy
import time
import uuid

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

from open_webui.models.teaching_comparisons import (
    SavedTeachingPlan,
    TeachingComparison,
    TeachingPlanAdoption,
    TeachingTrialMaterial,
    TeachingWorkbench,
    WorkInput,
)
from open_webui.models.teaching_trials import TeachingPreparation, TeachingTrialEvent, TeachingTrialSession
from open_webui.services.education.teaching_preparations import (
    authorize_preparation,
    check_revision,
    owned,
    serialize_preparation,
)
from open_webui.services.education.teaching_runtime import (
    config_fingerprint,
    execution_version,
    fingerprint,
    resolve_binding,
    resolve_follow_up_binding,
    validate_binding,
)
from open_webui.services.education.teaching_trials import serialize_trial
from open_webui.services.education.writing_context import normalize_draft_paragraphs
from open_webui.services.education.writing_document import (
    DocumentValidationError,
    document_refs,
    validate_document,
)


def record(row):
    return {c.name: copy.deepcopy(getattr(row, c.name)) for c in row.__table__.columns if c.name != 'owner_id'}


def authorized_work(user, work_id, db, lock=False):
    row = owned(TeachingWorkbench, work_id, user, db, lock=lock)
    prep = owned(TeachingPreparation, row.preparation_id, user, db)
    authorize_preparation(user, prep.assignment_id, db)
    return row


def _validate_workbench_sample(user_id: str, work_id: str, payload: WorkInput, db) -> tuple[dict | None, list[str]]:
    validated_json = None
    ref_ids: list[str] = []
    if payload.sample_json is not None:
        try:
            validated_json = validate_document(payload.sample_json)
        except DocumentValidationError as error:
            raise HTTPException(400, str(error)) from error
        refs = document_refs(validated_json)
        ref_ids = [node['attrs']['materialId'] for node in refs]
    all_ids = list(dict.fromkeys([*payload.sample_material_ids, *ref_ids]))
    if len(all_ids) > 20:
        raise HTTPException(400, 'Too many attached documents')
    if all_ids:
        rows = db.query(TeachingTrialMaterial).filter(TeachingTrialMaterial.id.in_(all_ids)).all()
        by_id = {row.id: row for row in rows}
        for mid in all_ids:
            row = by_id.get(mid)
            if row is None or row.owner_id != user_id or row.workbench_id != work_id:
                raise HTTPException(404, 'Trial material not found')
        if validated_json is not None:
            for node in document_refs(validated_json):
                attrs = node['attrs']
                row = by_id[attrs['materialId']]
                block = next((b for b in row.data['blocks'] if b['id'] == attrs['blockId']), None)
                if block is None or (node['type'] == 'writingImage' and not block['image']):
                    raise HTTPException(400, 'Invalid material reference')
                if node['type'] == 'writingNote' and (
                    block['kind'] not in {'footnote', 'endnote', 'annotation'} or attrs['kind'] != block['kind']
                ):
                    raise HTTPException(400, 'Invalid note reference')
                if node['type'] == 'writingPlaceholder' and block['kind'] not in {'unsupported', 'chart'}:
                    raise HTTPException(400, 'Invalid document placeholder')
    return validated_json, all_ids


def open_work(user, form, db):
    from open_webui.models.teaching_trials import AiCandidate

    prep = owned(TeachingPreparation, form.preparation_id, user, db, lock=True)
    assignment = authorize_preparation(user, prep.assignment_id, db)
    seed_key = ''
    seed = None
    if form.trial_id:
        seed = owned(TeachingTrialSession, form.trial_id, user, db)
        seed_key = seed.id
    row = db.query(TeachingWorkbench).filter_by(owner_id=user.id, preparation_id=prep.id, seed_trial_id=seed_key).first()
    if not row:
        if seed is not None:
            initial = WorkInput(
                title=seed.config['title'],
                description=seed.config['description'],
                candidates=[seed.config['ai']],
                sample=seed.state['draft'],
                sample_json=seed.state.get('draft_json'),
                sample_material_ids=list(seed.state.get('material_ids') or []),
                image_reading_enabled=bool(seed.state.get('image_reading_enabled', True)),
            )
        else:
            title = (assignment.title if assignment else prep.payload['assignment'].get('title')) or ''
            description = (
                (assignment.description if assignment else prep.payload['assignment'].get('description')) or ''
            )
            if not title.strip() or not description.strip():
                raise HTTPException(400, 'Title and assignment requirements are required for a trial')
            try:
                candidate = AiCandidate.model_validate(prep.payload['ai'])
            except Exception as error:
                raise HTTPException(400, 'Teaching prompt and model are required for a trial') from error
            initial_image_reading = (
                bool(assignment.image_reading_enabled)
                if assignment is not None
                else bool(prep.payload['assignment'].get('image_reading_enabled', True))
            )
            initial = WorkInput(
                title=title,
                description=description,
                candidates=[candidate],
                sample='',
                sample_json=None,
                sample_material_ids=[],
                image_reading_enabled=initial_image_reading,
            )
        row = TeachingWorkbench(
            id=str(uuid.uuid4()),
            owner_id=user.id,
            preparation_id=prep.id,
            seed_trial_id=seed_key,
            revision=1,
            payload=initial.model_dump(),
        )
        db.add(row)
    db.commit()
    return record(row)


def save_work(user, work_id, form, db):
    row = authorized_work(user, work_id, db, lock=True)
    if row.revision != form.expected_revision:
        raise HTTPException(409, 'Trial draft changed; reload before saving')
    validated_json, all_ids = _validate_workbench_sample(user.id, work_id, form.payload, db)
    data = form.payload.model_dump()
    if validated_json is not None:
        data['sample_json'] = validated_json
    data['sample_material_ids'] = all_ids
    row.payload = data
    row.revision += 1
    db.commit()
    return record(row)


def comparison_view(row, user, db):
    return {
        **record(row),
        'trials': [serialize_trial(owned(TeachingTrialSession, tid, user, db), db) for tid in row.trial_ids],
    }


def _ready_first_read_event(trial, normalized_sample, sample_json, image_reading_enabled, db):
    from open_webui.services.education.writing_document import text_document

    if trial.state.get('baseline') is None:
        return None
    if trial.state.get('baseline') != normalized_sample:
        return None
    if bool(trial.state.get('image_reading_enabled', False)) != bool(image_reading_enabled):
        return None
    expected_json = sample_json if sample_json is not None else text_document(normalized_sample)
    if (trial.state.get('baseline_json') or None) != (expected_json or None):
        return None
    events = (
        db.query(TeachingTrialEvent)
        .filter_by(trial_id=trial.id)
        .order_by(TeachingTrialEvent.sequence.desc())
        .all()
    )
    for event in events:
        call = event.call or {}
        if (
            call.get('purpose') == 'first_read'
            and call.get('status') == 'ready'
            and not event.state.get('running_event_id')
            and event.state.get('baseline') == normalized_sample
        ):
            return event
    return None


async def run_comparison(request, user, work_id, form, db):
    work = await run_in_threadpool(authorized_work, user, work_id, db, lock=True)
    digest = fingerprint(form.model_dump())
    previous = db.query(TeachingComparison).filter_by(workbench_id=work.id, request_key=form.idempotency_key).first()
    if previous:
        if previous.request_hash != digest:
            raise HTTPException(409, 'Request key already used')
        return comparison_view(previous, user, db)
    if work.revision != form.expected_revision:
        raise HTTPException(409, 'Trial draft changed; reload before running')
    payload = WorkInput.model_validate(work.payload)
    validated_json, all_material_ids = _validate_workbench_sample(user.id, work.id, payload, db)
    preparation = owned(TeachingPreparation, work.preparation_id, user, db)
    assignment = authorize_preparation(user, preparation.assignment_id, db)
    state = dict(
        baseline=None,
        baseline_json=None,
        draft=payload.sample,
        draft_json=validated_json,
        material_ids=all_material_ids,
        image_reading_enabled=bool(payload.image_reading_enabled),
        dialogue=[],
        previous_text='',
        status='draft',
        running_event_id=None,
    )
    if form.source_trial_id:
        source = owned(TeachingTrialSession, form.source_trial_id, user, db)
        event = db.query(TeachingTrialEvent).filter_by(trial_id=source.id, sequence=form.source_sequence).first()
        if not event or event.state.get('running_event_id'):
            raise HTTPException(409, 'Choose a completed node')
        state = copy.deepcopy(event.state)
        state.update(status='active' if state['baseline'] is not None else 'draft', running_event_id=None)
        state.pop('submission_preview', None)
    state['draft_min_chars'] = preparation.payload['assignment'].get('draft_min_chars', 0)

    reusable_donors = []
    if form.reuse_trial_ids and form.source_trial_id is None:
        normalized_sample = '\n'.join(normalize_draft_paragraphs(payload.sample))
        for reuse_id in list(dict.fromkeys(form.reuse_trial_ids)):
            donor = owned(TeachingTrialSession, reuse_id, user, db)
            if donor.preparation_id != work.preparation_id:
                raise HTTPException(409, 'Reused trial does not belong to this preparation')
            donor_event = _ready_first_read_event(
                donor, normalized_sample, validated_json, payload.image_reading_enabled, db
            )
            if donor_event is not None:
                reusable_donors.append((donor, donor_event))

    configs = []
    for candidate in payload.candidates:
        if candidate.web_search:
            from open_webui.services.education.teaching_search import ensure_available

            await ensure_available()
        binding = await resolve_binding(request, user, candidate)
        if candidate.follow_up_model_id:
            await resolve_follow_up_binding(request, user, candidate.follow_up_model_id)
        config = dict(
            ai=candidate.model_dump(),
            binding=binding,
            title=payload.title,
            description=payload.description,
            description_version=assignment.description_version if assignment else 1,
            execution_version=execution_version(),
            validation_environment=fingerprint(binding),
        )
        await validate_binding(request, user, config)
        configs.append(config)

    ids = []
    consumed_donors = set()
    now = int(time.time())
    for index, config in enumerate(configs):
        tid = str(uuid.uuid4())
        ids.append(tid)
        fp = config_fingerprint(config)
        matched = None
        if form.source_trial_id is None:
            matched = next(
                (
                    (donor, donor_event)
                    for donor, donor_event in reusable_donors
                    if donor.id not in consumed_donors and donor.fingerprint == fp
                ),
                None,
            )
        if matched is not None:
            donor, donor_event = matched
            consumed_donors.add(donor.id)
            reused_state = copy.deepcopy(donor_event.state)
            reused_state.update(status='active', running_event_id=None, draft_min_chars=state['draft_min_chars'])
            reused_state.pop('submission_preview', None)
            db.add(
                TeachingTrialSession(
                    id=tid,
                    owner_id=user.id,
                    preparation_id=work.preparation_id,
                    config=config,
                    fingerprint=fp,
                    sequence=1,
                    state=reused_state,
                    source_trial_id=donor.id,
                    source_sequence=donor_event.sequence,
                    created_at=now,
                )
            )
            db.add(
                TeachingTrialEvent(
                    id=str(uuid.uuid4()),
                    trial_id=tid,
                    sequence=1,
                    idempotency_key=f'reuse:{form.idempotency_key}:{index}',
                    request_hash=donor_event.request_hash,
                    action='confirm',
                    state=copy.deepcopy(reused_state),
                    call={
                        **copy.deepcopy(donor_event.call),
                        'reused_from_trial_id': donor.id,
                        'reused_from_event_id': donor_event.id,
                    },
                    created_at=now,
                )
            )
        else:
            db.add(
                TeachingTrialSession(
                    id=tid,
                    owner_id=user.id,
                    preparation_id=work.preparation_id,
                    config=config,
                    fingerprint=fp,
                    sequence=0,
                    state=copy.deepcopy(state),
                    source_trial_id=form.source_trial_id,
                    source_sequence=form.source_sequence,
                    created_at=now,
                )
            )
    row = TeachingComparison(
        id=str(uuid.uuid4()),
        owner_id=user.id,
        workbench_id=work.id,
        request_key=form.idempotency_key,
        request_hash=digest,
        payload=payload.model_dump(),
        trial_ids=ids,
        created_at=now,
    )
    db.add(row)
    db.commit()
    return comparison_view(row, user, db)


def save_plan(user, form, db):
    trial = owned(TeachingTrialSession, form.trial_id, user, db, lock=True)
    prep = owned(TeachingPreparation, trial.preparation_id, user, db)
    authorize_preparation(user, prep.assignment_id, db)
    events = db.query(TeachingTrialEvent).filter_by(trial_id=trial.id).all()
    if not any(e.call and e.call.get('status') == 'ready' for e in events):
        raise HTTPException(409, 'Complete a response before retaining this plan')
    row = db.query(SavedTeachingPlan).filter_by(owner_id=user.id, trial_id=trial.id).first()
    if not row:
        row = SavedTeachingPlan(
            id=str(uuid.uuid4()),
            owner_id=user.id,
            trial_id=trial.id,
            name=form.name,
            config=copy.deepcopy(trial.config),
            created_at=int(time.time()),
        )
        db.add(row)
    db.commit()
    return record(row)


def rename_plan(user, plan_id, form, db):
    row = owned(SavedTeachingPlan, plan_id, user, db, lock=True)
    row.name = form.name
    db.commit()
    return record(row)


def delete_plan(user, plan_id, db):
    row = owned(SavedTeachingPlan, plan_id, user, db, lock=True)
    db.delete(row)
    db.commit()
    return {'deleted': True, 'id': plan_id}


async def adopt_plan(request, user, plan_id, preparation_id, form, db):
    plan = owned(SavedTeachingPlan, plan_id, user, db)
    row = await run_in_threadpool(owned, TeachingPreparation, preparation_id, user, db, lock=True)
    assignment = authorize_preparation(user, row.assignment_id, db)
    digest = fingerprint({'plan_id': plan_id, **form.model_dump()})
    old = db.query(TeachingPlanAdoption).filter_by(preparation_id=row.id, request_key=form.idempotency_key).first()
    if old:
        if old.request_hash != digest:
            raise HTTPException(409, 'Request key already used')
        return copy.deepcopy(old.result)
    check_revision(row, form.expected_revision)
    if assignment and assignment.config_revision != row.base_config_revision:
        raise HTTPException(409, 'Assignment changed; refresh the preparation')
    if assignment and form.include_task:
        raise HTTPException(400, 'Update assignment requirements in assignment settings')
    await validate_binding(request, user, plan.config, check_execution=False)
    payload = copy.deepcopy(row.payload)
    payload['ai'] = copy.deepcopy(plan.config['ai'])
    if form.include_task:
        payload['assignment'].update(title=plan.config['title'], description=plan.config['description'])
    row.payload = payload
    row.adopted_binding = copy.deepcopy(plan.config['binding'])
    row.revision += 1
    row.updated_at = int(time.time())
    result = serialize_preparation(row)
    db.add(
        TeachingPlanAdoption(
            id=str(uuid.uuid4()),
            preparation_id=row.id,
            request_key=form.idempotency_key,
            request_hash=digest,
            result=result,
        )
    )
    db.commit()
    return result
