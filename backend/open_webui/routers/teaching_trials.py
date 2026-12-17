"""Teacher-only preparation and trial API; imported after education dependencies."""

import io
import time
import uuid
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from open_webui.internal.db import get_session
from open_webui.models.config import Config
from open_webui.models.teaching_comparisons import (
    AdoptPlan,
    OpenWorkbench,
    RenamePlan,
    RunComparison,
    SavedTeachingPlan,
    SavePlan,
    SaveWorkbench,
    TeachingComparison,
    TeachingTrialMaterial,
)
from open_webui.models.teaching_trials import (
    AdoptRevision,
    AdoptTrial,
    AssignmentAiRevision,
    PreparationCreate,
    PreparationUpdate,
    PublishPreparation,
    TeachingModelPolicyUpdate,
    TeachingPreparation,
    TeachingTrialSession,
    TrialAction,
    TrialCreate,
)
from open_webui.routers.education import (
    _ensure_teacher_identity,
    require_owned_writing_session,
    require_teacher_assignment,
)
from open_webui.services.education import teaching_comparisons as comparisons
from open_webui.services.education import teaching_preparations as preparations
from open_webui.services.education import teaching_search
from open_webui.services.education import teaching_model_settings
from open_webui.services.education import teaching_trials as trials
from open_webui.services.education.ai_steps import get_ai_step_policy
from open_webui.services.education.teaching_runtime import public_teaching_models, model_policy, validate_binding
from open_webui.utils.auth import get_admin_user, get_verified_user
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

router = APIRouter()


@router.get('/writing-sessions/{session_id}/teaching-summary')
def teaching_summary(
    request: Request, session=Depends(require_owned_writing_session), db: Session = Depends(get_session)
):
    from open_webui.models.education import Education
    from open_webui.services.education.workspace import student_teaching_summary

    assignment = Education.get_assignment_by_id(session.assignment_id, db=db)
    return student_teaching_summary(assignment, db, getattr(request.app.state, 'MODELS', {}))


async def teacher(user=Depends(get_verified_user)):
    await _ensure_teacher_identity(user)
    return user


@router.get('/teacher/teaching-models')
async def teaching_models(request: Request, user=Depends(teacher)):
    policy = await model_policy()
    models = await public_teaching_models(request, user)
    selectable = [mid for mid in policy.model_ids if mid in models]
    return {
        'search_available': await teaching_search.available(),
        'policy': {
            'model_ids': selectable,
            'recommended_model_id': policy.recommended_model_id if policy.recommended_model_id in selectable else None,
        },
        'recommended_thinking': (await get_ai_step_policy()).coaching_chat.default,
        'models': [
            {
                'id': model_id,
                'name': models[model_id].get('name', model_id),
                'thinking_support': models[model_id].get('thinking_support') or {},
                'capabilities': ((models[model_id].get('info') or {}).get('meta') or {}).get('capabilities') or {},
            }
            for model_id in selectable
        ],
    }


@router.get('/admin/teaching-search')
async def get_teaching_search(user=Depends(get_admin_user)):
    return {
        'policy': (await teaching_search.policy()).model_dump(),
        'connections': await teaching_search.connection_options(),
    }


@router.put('/admin/teaching-search')
async def set_teaching_search(form: teaching_search.SearchPolicy, user=Depends(get_admin_user)):
    if form.enabled and not await teaching_search.api_key(form):
        raise HTTPException(400, '请选择已配置密钥的 DeepSeek 官方连接。')
    await Config.upsert({'education.teaching_search': form.model_dump()})
    return form


async def public_teaching_options(request, user):
    models = await public_teaching_models(request, user)
    return [
        {'id': mid, 'name': model.get('name') or mid}
        for mid, model in models.items()
    ]


@router.get('/admin/teaching-models')
async def get_teaching_model_settings(request: Request, user=Depends(get_admin_user), db: Session = Depends(get_session)):
    options = await public_teaching_options(request, user)
    settings = await run_in_threadpool(teaching_model_settings.settings_snapshot, db)
    return {**settings, 'options': options}


@router.put('/admin/teaching-models')
async def set_teaching_models(
    request: Request, form: TeachingModelPolicyUpdate, user=Depends(get_admin_user), db: Session = Depends(get_session)
):
    options = await public_teaching_options(request, user)
    if set(form.model_ids) - {model['id'] for model in options}:
        raise HTTPException(400, 'Choose available public teaching models')
    settings = await teaching_model_settings.save_settings(request, user, form, db)
    return {**settings, 'options': options}


@router.get('/teacher/teaching-preparations')
def list_preparations(user=Depends(teacher), db: Session = Depends(get_session)):
    return [
        preparations.serialize_preparation(row)
        for row in db.query(TeachingPreparation)
        .filter_by(owner_id=user.id)
        .order_by(TeachingPreparation.updated_at.desc())
        .all()
    ]


@router.post('/teacher/teaching-preparations')
def create_preparation(form: PreparationCreate, user=Depends(teacher), db: Session = Depends(get_session)):
    return preparations.create_preparation(user, form, db)


@router.get('/teacher/teaching-preparations/{preparation_id}')
async def get_preparation(
    preparation_id: str, request: Request, user=Depends(teacher), db: Session = Depends(get_session)
):
    row = preparations.owned(TeachingPreparation, preparation_id, user, db)
    result = preparations.serialize_preparation(row)
    try:
        config = await preparations.resolve_preparation(request, user, row, db)
        await validate_binding(request, user, config)
        result['coverage'] = preparations.coverage(row, config, db)
    except HTTPException as error:
        result['coverage'] = {'stages': [], 'unavailable': error.detail}
    result['trials'] = [
        {'id': trial.id, 'created_at': trial.created_at, 'sequence': trial.sequence}
        for trial in db.query(TeachingTrialSession).filter_by(preparation_id=row.id, owner_id=user.id).all()
    ]
    return result


@router.put('/teacher/teaching-preparations/{preparation_id}')
def save_preparation(
    preparation_id: str, form: PreparationUpdate, user=Depends(teacher), db: Session = Depends(get_session)
):
    return preparations.save_preparation(user, preparation_id, form, db)


@router.delete('/teacher/teaching-preparations/{preparation_id}')
def delete_preparation(
    preparation_id: str, expected_revision: int, user=Depends(teacher), db: Session = Depends(get_session)
):
    row = preparations.owned(TeachingPreparation, preparation_id, user, db, lock=True)
    preparations.check_revision(row, expected_revision)
    # Trial snapshots and saved plans outlive the editable draft: other drafts
    # and published revisions may already reference their evidence.
    db.delete(row)
    db.commit()
    return {'deleted': True}


@router.post('/teacher/teaching-preparations/{preparation_id}/publish')
async def publish_preparation(
    preparation_id: str,
    form: PublishPreparation,
    request: Request,
    user=Depends(teacher),
    db: Session = Depends(get_session),
):
    return await preparations.publish(request, user, preparation_id, form, db)


@router.post('/teacher/teaching-preparations/{preparation_id}/adopt')
async def adopt_trial(
    preparation_id: str,
    form: AdoptTrial,
    request: Request,
    user=Depends(teacher),
    db: Session = Depends(get_session),
):
    return await preparations.adopt(request, user, preparation_id, form, db)


@router.get('/assignments/{assignment_id}/ai-revisions')
def ai_revisions(assignment=Depends(require_teacher_assignment), db: Session = Depends(get_session)):
    return [
        {k: getattr(row, k) for k in ('id', 'revision', 'config', 'change_summary', 'created_at', 'evidence')}
        for row in db.query(AssignmentAiRevision)
        .filter_by(assignment_id=assignment.id)
        .order_by(AssignmentAiRevision.revision.desc())
        .all()
    ]


@router.get('/assignments/{assignment_id}/teaching-trials')
def assignment_trials(
    assignment=Depends(require_teacher_assignment), user=Depends(teacher), db: Session = Depends(get_session)
):
    return trials.assignment_trial_summaries(assignment.id, user, db)


@router.post('/teacher/teaching-preparations/{preparation_id}/adopt-revision')
def adopt_revision(preparation_id: str, form: AdoptRevision, user=Depends(teacher), db: Session = Depends(get_session)):
    return preparations.adopt_revision(user, preparation_id, form, db)


SAMPLE_EXTRACT_EXTENSIONS = frozenset(('.txt', '.md', '.docx', '.doc', '.pdf'))
SAMPLE_EXTRACT_MAX_BYTES = 10 * 1024 * 1024


@router.post('/teacher/teaching-trials/extract-sample')
async def extract_trial_sample(file: UploadFile = File(...), user=Depends(teacher)):
    from open_webui.services.education.materials import parse_document
    from open_webui.services.education.writing_context import DraftFileError

    filename = Path(file.filename or 'sample.txt').name
    suffix = Path(filename).suffix.lower()
    if suffix not in SAMPLE_EXTRACT_EXTENSIONS:
        raise HTTPException(400, '试教样稿导入仅支持 .txt、.md、.docx、.doc 或 .pdf 文件。')
    data = await file.read(SAMPLE_EXTRACT_MAX_BYTES + 1)
    if len(data) > SAMPLE_EXTRACT_MAX_BYTES:
        raise HTTPException(400, '文件超过 10 MB 限制，请精简后再导入。')
    try:
        parsed = await run_in_threadpool(parse_document, filename, data)
    except DraftFileError as error:
        raise HTTPException(400, str(error)) from error
    text = (parsed.text or '').strip()
    if not text:
        raise HTTPException(400, '未能从文档中提取到正文文字（扫描版 PDF 或纯图片暂不支持直接提取，请粘贴正文）。')
    return {
        'filename': filename,
        'text': text,
        'chars': len(''.join(text.split())),
    }


@router.post('/teacher/teaching-trials')
async def create_trial(form: TrialCreate, request: Request, user=Depends(teacher), db: Session = Depends(get_session)):
    return await trials.create_trial(request, user, form, db)


@router.get('/teacher/teaching-trials/{trial_id}')
def get_trial(trial_id: str, user=Depends(teacher), db: Session = Depends(get_session)):
    return trials.serialize_trial(preparations.owned(TeachingTrialSession, trial_id, user, db), db)


@router.post('/teacher/teaching-trials/{trial_id}/actions')
async def act_trial(
    trial_id: str, form: TrialAction, request: Request, user=Depends(teacher), db: Session = Depends(get_session)
):
    return await trials.trial_action(request, user, trial_id, form, db)


@router.post('/teacher/teaching-workbenches')
def open_workbench(form: OpenWorkbench, user=Depends(teacher), db: Session = Depends(get_session)):
    return comparisons.open_work(user, form, db)


@router.put('/teacher/teaching-workbenches/{work_id}')
def save_workbench(work_id: str, form: SaveWorkbench, user=Depends(teacher), db: Session = Depends(get_session)):
    return comparisons.save_work(user, work_id, form, db)


TRIAL_SAMPLE_EXTENSIONS = frozenset(('.txt', '.md', '.docx', '.doc', '.pdf', '.png', '.jpg', '.jpeg', '.webp'))
TRIAL_IMAGE_EXTENSIONS = frozenset(('.png', '.jpg', '.jpeg', '.webp'))


@router.post('/teacher/teaching-workbenches/{work_id}/import-sample')
async def import_workbench_sample(
    work_id: str, file: UploadFile = File(...), user=Depends(teacher), db: Session = Depends(get_session)
):
    from open_webui.services.education import materials
    from open_webui.services.education.draft_import import DraftImageError
    from open_webui.services.education.materials import (
        MAX_BYTES,
        VISUAL_KINDS,
        bind_material_document_nodes,
        build_material_bundle_bytes,
        material_view,
        parse_document,
        try_convert_docx_to_pdf,
    )
    from open_webui.services.education.writing_context import DraftFileError

    work = comparisons.authorized_work(user, work_id, db)
    db.commit()

    filename = Path(file.filename or 'sample.txt').name
    suffix = Path(filename).suffix.lower()
    if suffix not in TRIAL_SAMPLE_EXTENSIONS:
        raise HTTPException(400, '试教样稿导入支持 .txt、.md、.docx、.doc、.pdf 及常见图片格式。')
    limit = 10 * 1024 * 1024 if suffix in ('.txt', '.md', '.doc') or suffix in TRIAL_IMAGE_EXTENSIONS else MAX_BYTES
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(400, '文件超过大小限制，请精简后再导入。')
    try:
        parsed = await run_in_threadpool(parse_document, filename, data)
    except (DraftFileError, DraftImageError) as error:
        raise HTTPException(400, str(error)) from error
    text = (parsed.text or '').strip()
    if not text and not parsed.images:
        raise HTTPException(400, '未能从文档中提取到正文文字或图片内容。')

    derived_pdf = (
        await run_in_threadpool(try_convert_docx_to_pdf, data)
        if suffix == '.docx' and parsed.needs_derived_pdf
        else None
    )
    for block in parsed.blocks:
        if block.kind in VISUAL_KINDS:
            block.status = 'unread'
            block.detail = '原图已保存；支持视觉的模型将直接阅读原图。'
    identifier = str(uuid.uuid4())
    bundle_bytes = await run_in_threadpool(build_material_bundle_bytes, data, parsed, derived_pdf=derived_pdf)
    _, path = await run_in_threadpool(materials.Storage.upload_file, io.BytesIO(bundle_bytes), f'trial-material-{identifier}.zip', {})
    try:
        comparisons.authorized_work(user, work_id, db)
        bind_material_document_nodes(parsed, identifier)
        row = TeachingTrialMaterial(
            id=identifier,
            owner_id=user.id,
            workbench_id=work.id,
            filename=filename,
            bundle_path=path,
            data={
                'blocks': [b.model_dump() for b in parsed.blocks],
                'document': parsed.document,
                'has_derived_pdf': bool(derived_pdf),
            },
            created_at=int(time.time()),
        )
        db.add(row)
        db.commit()
    except BaseException:
        db.rollback()
        await run_in_threadpool(materials.Storage.delete_file, path)
        raise

    return {
        'filename': filename,
        'text': parsed.text,
        'chars': len(''.join((parsed.text or '').split())),
        'content_json': parsed.document,
        'material': material_view(row),
        'image_count': sum(1 for b in parsed.blocks if b.image),
        'has_native_pdf': suffix == '.pdf' or bool(derived_pdf),
        'has_charts': any(b.kind == 'chart' for b in parsed.blocks),
    }


@router.get('/teacher/teaching-trial-materials/{material_id}/assets/{asset}')
async def get_trial_material_asset(
    material_id: str, asset: str, user=Depends(teacher), db: Session = Depends(get_session)
):
    from open_webui.services.education.materials import read_asset

    if asset == 'derived.pdf':
        raise HTTPException(404, 'Material asset not found')
    row = db.get(TeachingTrialMaterial, material_id)
    if row is None or row.owner_id != user.id:
        raise HTTPException(404, 'Material not found')
    data = await run_in_threadpool(read_asset, row, asset)
    return Response(
        data,
        media_type='application/octet-stream' if asset == 'original' else 'image/jpeg',
        headers={
            'Content-Disposition': f"attachment; filename*=UTF-8''{quote(row.filename if asset == 'original' else asset)}",
            'Cache-Control': 'private, no-store',
            'X-Content-Type-Options': 'nosniff',
        },
    )


@router.get('/teacher/teaching-workbenches/{work_id}/comparisons')
def list_comparisons(work_id: str, user=Depends(teacher), db: Session = Depends(get_session)):
    comparisons.authorized_work(user, work_id, db)
    return [
        comparisons.comparison_view(row, user, db)
        for row in db.query(TeachingComparison)
        .filter_by(workbench_id=work_id, owner_id=user.id)
        .order_by(TeachingComparison.created_at.desc())
        .all()
    ]


@router.post('/teacher/teaching-workbenches/{work_id}/comparisons')
async def run_comparison(
    work_id: str, form: RunComparison, request: Request, user=Depends(teacher), db: Session = Depends(get_session)
):
    return await comparisons.run_comparison(request, user, work_id, form, db)


@router.get('/teacher/saved-teaching-plans')
def list_saved_plans(user=Depends(teacher), db: Session = Depends(get_session)):
    return [
        comparisons.record(row)
        for row in db.query(SavedTeachingPlan)
        .filter_by(owner_id=user.id)
        .order_by(SavedTeachingPlan.created_at.desc())
        .all()
    ]


@router.post('/teacher/saved-teaching-plans')
def save_teaching_plan(form: SavePlan, user=Depends(teacher), db: Session = Depends(get_session)):
    return comparisons.save_plan(user, form, db)


@router.patch('/teacher/saved-teaching-plans/{plan_id}')
def rename_teaching_plan(
    plan_id: str, form: RenamePlan, user=Depends(teacher), db: Session = Depends(get_session)
):
    return comparisons.rename_plan(user, plan_id, form, db)


@router.delete('/teacher/saved-teaching-plans/{plan_id}')
def delete_teaching_plan(plan_id: str, user=Depends(teacher), db: Session = Depends(get_session)):
    return comparisons.delete_plan(user, plan_id, db)


@router.post('/teacher/saved-teaching-plans/{plan_id}/adopt/{preparation_id}')
async def adopt_saved_plan(
    plan_id: str,
    preparation_id: str,
    form: AdoptPlan,
    request: Request,
    user=Depends(teacher),
    db: Session = Depends(get_session),
):
    return await comparisons.adopt_plan(request, user, plan_id, preparation_id, form, db)
