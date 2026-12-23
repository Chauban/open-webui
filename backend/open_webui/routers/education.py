from starlette.concurrency import run_in_threadpool
from open_webui.services.education.task_types import is_revision, TASK_MODES
from open_webui.services.education.workspace import initial_workspace_state, current_challenge
from open_webui.services.education.teaching_config import (
    lock_assignment,
    teacher_access,
    latest_teaching_config,
    revision_system_context,
)
import csv
import difflib
import hashlib
import hmac
import io
import json
import re
import time
import uuid
import zipfile
from datetime import datetime
from typing import Literal, NamedTuple, Optional

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from open_webui.env import WEBUI_SECRET_KEY
from open_webui.internal.db import get_session
from open_webui.models.chats import ChatForm, Chats
from open_webui.models.config import Config
from open_webui.models.writing_materials import MaterialAttachForm, WritingMaterial
from open_webui.services.education.document_workflow import (
    PendingDraftForm, WordExportForm, activate_document, checked_content,
    pending_draft, save_pending_draft, save_writing_document, word_response,
)
from open_webui.services.education.materials import (
    MAX_BYTES as MATERIAL_MAX_BYTES,
    import_document as import_material_document,
    confirm_materials,
    snapshot_materials,
    read_asset,
    image_reading_enabled,
    IMAGE_READING_DISABLED,
)
from open_webui.models.chat_messages import ChatMessages
from open_webui.models.folders import FolderForm, Folders
from open_webui.models.education import (
    AssignmentModel,
    AssignmentModelParams,
    AssignmentCreateForm,
    AssignmentExtensionForm,
    AssignmentExtensionModel,
    AssignmentRemindForm,
    AssignmentRemindResult,
    AssignmentUpdateForm,
    AssignmentWorkspaceListItem,
    AssignmentWorkspaceResponse,
    AutosaveForm,
    ChallengeChecklistForm,
    ChallengeInsightForm,
    ChallengeInsightResponse,
    ChallengeRespondForm,
    ChallengeSkipBeforeStartForm,
    ChallengeSessionDetail,
    ChallengeStartForm,
    ClassroomCreateForm,
    ClassroomBulkImportForm,
    ClassroomBulkImportResult,
    ClassroomJoinForm,
    ClassroomMemberCreateForm,
    ClassroomMemberDetail,
    ClassroomRosterItem,
    ClassroomMembersActionForm,
    ClassroomMembersActionResult,
    ClassroomMemberTransferForm,
    ClassroomModel,
    ClassroomProgressAssignmentItem,
    ClassroomProgressResponse,
    ClassroomResponse,
    DashboardItem,
    DashboardResponse,
    DraftBaselineForm,
    EditorOperationCreateForm,
    Education,
    MyAssignmentSubmissionsResponse,
    MySubmissionRound,
    MySubmissionRoundContent,
    MySubmissionRoundReview,
    PersonalWritingCreateForm,
    CoachingStyle,
    TaskMode,
    PersonalWorkspaceListItem,
    ProfileEvidenceSnapshotModel,
    ProvenanceCreateForm,
    ProvenanceSegmentModel,
    ReflectionQuestionSetItem,
    SubmissionAlreadyReviewedError,
    SubmissionCreateForm,
    SubmissionDetailResponse,
    SubmissionListItem,
    SubmissionModel,
    SubmissionReviewForm,
    StudentAssignmentListItem,
    StudentGrowthGoalCreateForm,
    StudentGrowthGoalModel,
    StudentGrowthGoalUpdateForm,
    StudentProfileResponse,
    TeacherAssignmentListItem,
    TeacherClassroomListItem,
    TeacherOverviewResponse,
    TeacherReviewResponse,
    TeacherStudentNoteCreateForm,
    TeacherStudentNoteModel,
    TeacherStudentNoteUpdateForm,
    TeacherStudentProfileResponse,
    UnifiedWritingWorkspaceResponse,
    UnsubmittedStudentItem,
    VersionCreateForm,
    WritingHomeResponse,
    WritingRecentItem,
    WritingSessionModel,
    WritingProcessSummaryResponse,
    WritingVersionSummaryModel,
    build_reflection_record,
)
from open_webui.services.education.analysis import (
    NormalizedSegment,
    build_source_map_highlights,
    collect_clarification_exchanges,
    count_clarifications,
    compute_stats,
    compute_stats_from_highlights,
    filter_segments_for_final_text,
    get_materialized_submission_analysis,
    get_materialized_submission_analyses,
    get_prompt_timeline,
    is_student_prompt,
)
from open_webui.services.education.challenge_insight import (
    build_challenge_distribution,
    build_challenge_insight,
)
from open_webui.services.education.challenge import (
    skip_challenge_before_start,
    ChallengeError,
    get_challenge_prompt as _get_challenge_prompt,
    start_challenge,
    submit_challenge_response,
    summarize_post_challenge_revision,
)
from open_webui.services.education.profile_snapshots import (
    build_student_profile,
)
from open_webui.services.education.ai_steps import (
    CoachingChatPolicy,
    CoachingThinking,
    ImageParsingModelView,
    ModelParamsNotAllowed,
    StepView,
    staff_step_models,
    describe_steps,
    describe_image_parsing_model,
    ensure_model_params_allowed,
    get_ai_step_policy,
    resolve_coaching_thinking,
)
from open_webui.services.education.profile import PROFILE_METRIC_VERSION
from open_webui.services.education.scoring import (
    assignment_scoring,
    build_review_assignment,
    review_for_scoring,
    review_scoring_assignment,
)
from open_webui.services.education.revision_items import (
    build_first_read_distribution,
    is_same_as_draft,
    summarize_revision_snapshot,
)
from open_webui.services.education.identity import get_education_role
from open_webui.services.education.submission_timing import build_submission_timing, get_submission_timing
from open_webui.services.education.writing_access import (
    ensure_writing_session_writable,
    ensure_personal_writing_allowed,
    personal_writing_enabled,
    ensure_writing_session_access,
    get_effective_due_at as _get_effective_due_at,
    load_submission_rounds_with_reviews as _load_submission_rounds_with_reviews,
    resolve_effective_due_at as _resolve_effective_due_at,
)
from open_webui.services.education.draft_import import (
    DRAFT_IMAGE_MAX_BYTES,
    DRAFT_IMAGE_MAX_COUNT,
    DRAFT_IMAGE_TOTAL_MAX_BYTES,
    DraftImageError,
    DraftImageModelBusyError,
    DraftImageModelError,
    prepare_draft_images,
    resolve_draft_image_model,
    transcribe_draft_images,
)
from open_webui.services.education.writing_context import (
    DraftFileError,
    build_draft_note_content,
    is_draft_baseline_missing,
    normalize_draft_paragraphs,
)
from open_webui.services.education.profile_aggregates import (
    refresh_profile_aggregates_after_scope_change,
    refresh_student_profile_aggregates,
)
from open_webui.services.education.profile_evidence import (
    build_analysis_from_evidence,
    capture_profile_evidence,
    evidence_prompt_count,
    profile_algorithm_code_checksum,
    project_profile_evidence,
)
from open_webui.models.notes import Note, NoteForm, Notes, sanitize_note_data
from open_webui.models.users import Users
from open_webui.socket.main import emit_to_users
from open_webui.tasks import stop_item_tasks
from open_webui.utils.auth import get_admin_user, get_verified_user

from open_webui.services.education.save_diagnostics import WritingSaveRoute

router = APIRouter(route_class=WritingSaveRoute)

MAX_STUDENT_ASSIGNMENTS = 100
SUBMISSION_DETAIL_VERSION_LIMIT = 20
PROJECT_MODE_GENERAL = 'general'
PROJECT_MODE_PERSONAL_WRITING = 'personal_writing'
PROJECT_MODE_ASSIGNMENT_WRITING = 'assignment_writing'


class ChatMessageUpsertForm(BaseModel):
    message: dict


class ActiveChatUpdateForm(BaseModel):
    chat_id: Optional[str] = None


class DiscussionLedgerItemForm(BaseModel):
    model_config = ConfigDict(extra='forbid')
    summary: str
    note: Optional[str] = None
    source: Optional[str] = None


class DiscussionLedgerUpdateForm(BaseModel):
    model_config = ConfigDict(extra='forbid')
    status: Optional[str] = None
    note: Optional[str] = None


class NotificationMarkReadForm(BaseModel):
    types: Optional[list[str]] = None
    assignment_id: Optional[str] = None


async def _send_education_notifications(
    user_ids: list[str], notification_type: str, payload: dict, db: Session
) -> None:
    if not user_ids:
        return
    assignment_id = payload.get('assignment_id')
    assignment = Education.get_assignment_by_id(assignment_id, db=db) if assignment_id else None
    if assignment and assignment.hidden and notification_type != 'submission_created':
        return
    Education.insert_notifications(user_ids, notification_type, payload, db=db)
    await emit_to_users(
        'education:notification',
        {'type': notification_type, 'payload': payload},
        user_ids,
    )


async def _get_education_role(user):
    """教学身份来自权限组,走独立的异步会话(本模块的 db 是同步 Session)。"""
    return await get_education_role(user)


async def _ensure_teacher_identity(user):
    education_role = await _get_education_role(user)
    if education_role in {'admin', 'teacher'}:
        return education_role

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail='Teacher identity is required',
    )


def _is_valid_due_at(due_at: Optional[int]) -> bool:
    return due_at is not None and due_at > 0


def _format_export_timestamp(timestamp: Optional[int]) -> str:
    if not timestamp:
        return ''
    return datetime.fromtimestamp(timestamp).strftime('%Y-%m-%d %H:%M')


async def _build_classroom_member_detail(member, db: Session):
    linked_user = await Users.get_user_by_id(member.user_id, db=db)
    return ClassroomMemberDetail(
        member=member,
        user_name=linked_user.name if linked_user else member.user_id,
        user_email=linked_user.email if linked_user else None,
        education_role=(await get_education_role(linked_user)) if linked_user else None,
    )


def _make_teacher_assignment_list_item(assignment, classroom, student_count: int, submissions, db: Session):
    reviews = Education.get_submission_reviews_by_submission_ids([submission.id for submission in submissions], db=db)
    statuses = [
        reviews[submission.id].review_status if submission.id in reviews else 'pending' for submission in submissions
    ]
    return TeacherAssignmentListItem(
        assignment=assignment,
        classroom=classroom,
        student_count=student_count,
        submission_count=len(submissions),
        pending_review_count=statuses.count('pending'),
        reviewed_count=statuses.count('reviewed'),
        returned_count=statuses.count('returned'),
        latest_submission_at=max((submission.submitted_at for submission in submissions), default=None),
    )


async def _build_teacher_assignment_list_item(assignment, db: Session):
    classroom = None
    student_count = 0
    if assignment.classroom_id:
        classroom = Education.get_classroom_by_id(assignment.classroom_id, db=db)
        if classroom is not None:
            student_count = len(Education.get_classroom_members(classroom.id, member_role='student', db=db))

    return _make_teacher_assignment_list_item(
        assignment,
        classroom,
        student_count,
        Education.get_submissions_by_assignment(assignment.id, db=db),
        db,
    )


async def _build_submission_list_item(submission, assignment, db: Session):
    session = Education.get_writing_session_by_id(submission.writing_session_id, db=db)
    reflection = Education.get_micro_reflection_by_id(submission.micro_reflection_id, db=db)
    student = await Users.get_user_by_id(submission.student_id, db=db)
    review = Education.get_submission_review_by_submission_id(submission.id, db=db)
    assignment = review_scoring_assignment(assignment, review)
    review = review_for_scoring(review, assignment)
    classroom = Education.get_classroom_by_id(assignment.classroom_id, db=db) if assignment.classroom_id else None
    analysis = await get_materialized_submission_analysis(submission, session, db)
    revision_overview = None
    if is_revision(assignment.task_mode):
        revision_overview = summarize_revision_snapshot(
            submission.stats_json, _is_submission_same_as_draft(submission, session, db)
        )
    return SubmissionListItem(
        submission=submission,
        timing=get_submission_timing(submission.id, db),
        session=session,
        assignment=assignment,
        classroom=classroom,
        reflection=reflection,
        student_name=student.name if student else submission.student_id,
        review_status=review.review_status if review else 'pending',
        score=review.score if review else None,
        risk_summary=analysis.get('summary', {}),
        revision_overview=revision_overview,
        first_read_bypass=(submission.stats_json or {}).get('first_read_bypass'),
    )


def _is_submission_same_as_draft(submission, session, db: Session) -> bool:
    if session is None or session.draft_baseline_at is None:
        return False
    version = Education.get_version_by_id(submission.final_version_id, db=db)
    return is_same_as_draft(version.note_snapshot_text if version else '', session.draft_baseline_text)


def _ensure_classroom_access(user, classroom, db: Session, require_teacher: bool = False):
    if user.role == 'admin':
        return 'admin'

    member = Education.get_classroom_member(classroom.id, user.id, db=db)
    if member is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail='You do not have access to this classroom',
        )

    if require_teacher and member.member_role != 'teacher':
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail='Teacher access is required',
        )

    return member.member_role


def _make_assignment_project_meta(assignment_id: str, session_id: Optional[str] = None) -> dict:
    meta = {
        'mode': PROJECT_MODE_ASSIGNMENT_WRITING,
        'assignment_id': assignment_id,
        'hidden_from_sidebar': False,
    }
    if session_id:
        meta['writing_session_id'] = session_id
    return meta


async def _get_coaching_prompt(coaching_style: str) -> str:
    """取该辅导档位当前的提示词；管理员把某档清空就返回空串。"""
    coaching_prompts = await Config.get('education.coaching_prompts') or {}
    return (coaching_prompts.get(coaching_style) or '').strip()


async def _build_assignment_system_prompt(assignment) -> str:
    """只装配题目、要求与辅导规则；不自动注入评分、反思或截止时间。"""
    if is_revision(assignment.task_mode):
        return revision_system_context(assignment)
    lines = [f'【作业】{assignment.title}']

    description = (assignment.description or '').strip()
    if description:
        lines.append(f'【要求】{description}')

    task_prompt = assignment.teaching_config['prompt']
    if task_prompt:
        lines.append(task_prompt)

    # 管理员关了辅导风格时,怎么辅导全写在任务说明里,不再附档位提示词。
    if await Config.get('education.enable_coaching_styles'):
        coaching_prompt = await _get_coaching_prompt(assignment.coaching_style)
        if coaching_prompt:
            lines.append(coaching_prompt)

    return '\n'.join(lines)


def _make_personal_project_meta(session_id: str) -> dict:
    return {
        'mode': PROJECT_MODE_PERSONAL_WRITING,
        'writing_session_id': session_id,
        'hidden_from_sidebar': False,
    }


def _get_project_mode_from_session(session) -> str:
    return PROJECT_MODE_ASSIGNMENT_WRITING if session.scope == 'assignment' else PROJECT_MODE_PERSONAL_WRITING


def _refresh_profile_aggregates_after_scope_change(student_ids: list[str], db: Session) -> None:
    refresh_profile_aggregates_after_scope_change(student_ids, db)


def _get_other_student_classroom(student_id: str, classroom_id: str, db: Session):
    """学生当前所在的另一个班;一个学生至多在一个班,换班走教师移出或管理员调班。"""
    membership = Education.get_student_classroom_member(student_id, db=db)
    if membership is None or membership.classroom_id == classroom_id:
        return None
    return Education.get_classroom_by_id(membership.classroom_id, db=db)


def _get_classroom_student_ids(classroom_id: str, db: Session) -> list[str]:
    return [member.user_id for member in Education.get_classroom_members(classroom_id, member_role='student', db=db)]


def _make_default_note(title: str, assignment_id: str) -> NoteForm:
    return NoteForm(
        title=title,
        data={
            'content': {'json': None, 'html': '', 'md': ''},
            'versions': [],
            'files': [],
        },
        meta={'assignment_id': assignment_id},
        access_grants=[],
    )


def _make_personal_note(title: str) -> NoteForm:
    return NoteForm(
        title=title,
        data={
            'content': {'json': None, 'html': '', 'md': ''},
            'versions': [],
            'files': [],
        },
        meta={'scope': 'personal'},
        access_grants=[],
    )


def _get_assignment_or_404(assignment_id: str, db: Session) -> AssignmentModel:
    assignment = Education.get_assignment_by_id(assignment_id, db=db)
    if assignment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Assignment not found')
    return assignment


def _get_classroom_or_404(classroom_id: str, db: Session) -> ClassroomModel:
    classroom = Education.get_classroom_by_id(classroom_id, db=db)
    if classroom is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Classroom not found')
    return classroom


def _get_submission_or_404(submission_id: str, db: Session) -> SubmissionModel:
    submission = Education.get_submission_by_id(submission_id, db=db)
    if submission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Submission not found')
    return submission


def _get_submission_evidence_or_409(submission: SubmissionModel, db: Session) -> ProfileEvidenceSnapshotModel:
    snapshot = Education.get_latest_profile_evidence_snapshot(submission.id, db=db)
    if snapshot is None:
        raise HTTPException(409, 'Submission evidence snapshot is missing')
    facts = snapshot.evidence_json
    if (
        facts.submission_id != submission.id
        or facts.assignment_id != submission.assignment_id
        or facts.student_id != submission.student_id
        or facts.writing_session_id != submission.writing_session_id
        or facts.round_no != submission.round_no
        or facts.document.final_version_id != submission.final_version_id
    ):
        raise HTTPException(409, 'Submission evidence does not match the submitted version')
    return snapshot


def _build_student_review_view(assignment, student_id: str, db: Session) -> tuple[Optional[dict], Optional[int]]:
    rounds, reviews = _load_submission_rounds_with_reviews(assignment, student_id, db)
    extension = Education.get_assignment_extension(assignment.id, student_id, db=db)
    effective_due_at = _resolve_effective_due_at(assignment, rounds, reviews, extension.due_at if extension else None)
    submission = next(
        (item for item in rounds if item.is_current == 1),
        None,
    )
    if submission is None:
        return None, effective_due_at
    review = reviews.get(submission.id)
    scoring = review_scoring_assignment(assignment, review)
    view = {
        'round_no': submission.round_no,
        'submission_timing': get_submission_timing(submission.id, db).model_dump(),
        'submitted_at': submission.submitted_at,
        'review_status': review.review_status if review else 'pending',
        'score_max': scoring.score_max,
        'rubric_schema': scoring.rubric_schema.model_dump(),
    }
    if review and review.review_status == 'reviewed':
        view.update(
            {
                'score': review.score,
                'overall_comment': review.overall_comment,
                'rubric': review.rubric_scores,
                'reviewed_at': review.reviewed_at,
            }
        )
    elif review and review.review_status == 'returned':
        view.update(
            {
                'returned_comment': review.returned_comment,
                'resubmit_due_at': review.resubmit_due_at,
                'reviewed_at': review.reviewed_at,
            }
        )
    return view, effective_due_at


def _get_workspace_session_or_404(session_id: str, db: Session):
    session = Education.get_writing_session_by_id(session_id, db=db)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Writing session not found')
    return session


def _ensure_workspace_session_owner(user, session):
    if user.role != 'admin' and session.owner_user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='Forbidden')


def _get_assignment_classroom_or_404(assignment, db: Session):
    classroom_id = assignment.classroom_id
    if classroom_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Classroom not found',
        )
    classroom = Education.get_classroom_by_id(classroom_id, db=db)
    if classroom is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Classroom not found',
        )
    return classroom


async def _ensure_assignment_project(assignment, session, db: Session):
    project = (
        await Folders.get_folder_by_id_and_user_id(session.folder_id, session.owner_user_id, db=db)
        if session.folder_id
        else None
    )

    desired_data = {'system_prompt': await _build_assignment_system_prompt(assignment)}

    if project is None:
        project = await Folders.insert_new_folder(
            session.owner_user_id,
            FolderForm(
                name=assignment.title,
                meta={
                    **_make_assignment_project_meta(assignment.id, session.id),
                    'single_conversation': is_revision(assignment.task_mode),
                },
                data=desired_data,
            ),
            db=db,
        )
        session = Education.update_writing_session_context(
            session.id,
            folder_id=project.id,
            chat_id=session.chat_id,
            active_chat_id=session.active_chat_id,
            db=db,
        )
    else:
        desired_meta = {
            **_make_assignment_project_meta(assignment.id, session.id),
            'single_conversation': is_revision(assignment.task_mode),
        }
        desired_name = assignment.title
        # 系统提示每次都按最新作业信息覆盖：老师改了要求要能同步过来。
        if (
            desired_meta != (project.meta or {})
            or desired_name != project.name
            or (project.data or {}).get('system_prompt') != desired_data['system_prompt']
        ):
            project = await Folders.update_folder_by_id_and_user_id(
                project.id,
                session.owner_user_id,
                FolderForm(
                    name=desired_name,
                    meta=desired_meta,
                    data={**(project.data or {}), **desired_data},
                ),
                db=db,
            )

    legacy_chat = await Chats.get_chat_by_id(session.chat_id, db=db) if session.chat_id else None
    if legacy_chat is not None and legacy_chat.folder_id != project.id:
        await Chats.update_chat_folder_id_by_id_and_user_id(legacy_chat.id, session.owner_user_id, project.id, db=db)
        chat_meta = dict(legacy_chat.meta or {})
        if chat_meta.get('category') == 'assignment_workspace':
            chat_meta.pop('category', None)
            chat_meta.pop('assignment_id', None)
            chat_meta.pop('writing_session_id', None)
            Chats.update_chat_meta_by_id(legacy_chat.id, chat_meta, db=db)

    return project


async def _ensure_personal_project(session, note, db: Session):
    project = (
        await Folders.get_folder_by_id_and_user_id(session.folder_id, session.owner_user_id, db=db)
        if session.folder_id
        else None
    )
    desired_name = note.title or 'Untitled Writing'
    desired_meta = _make_personal_project_meta(session.id)

    if project is None:
        project = await Folders.insert_new_folder(
            session.owner_user_id,
            FolderForm(name=desired_name, meta=desired_meta, data={}),
            db=db,
        )
        session = Education.update_writing_session_context(
            session.id,
            folder_id=project.id if project else None,
            chat_id=session.chat_id,
            active_chat_id=session.active_chat_id,
            db=db,
        )
        return project, session

    if project.name != desired_name or (project.meta or {}) != desired_meta:
        project = await Folders.update_folder_by_id_and_user_id(
            project.id,
            session.owner_user_id,
            FolderForm(name=desired_name, meta=desired_meta, data=project.data or {}),
            db=db,
        )

    return project, session


async def _get_workspace_resources_or_409(assignment, session, db: Session):
    note = await Notes.get_note_by_id(session.note_id, db=db)
    project = await _ensure_assignment_project(assignment, session, db=db)

    active_chat_id = session.active_chat_id or session.chat_id
    active_chat = await Chats.get_chat_by_id(active_chat_id, db=db) if active_chat_id else None
    if active_chat_id and active_chat is None:
        session = Education.update_writing_session_context(
            session.id,
            chat_id=None,
            active_chat_id=None,
            db=db,
        )

    if note is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                'code': 'ASSIGNMENT_WORKSPACE_CORRUPTED',
                'detail': 'Assignment workspace is missing note resources.',
                'assignment_id': assignment.id,
                'writing_session_id': session.id,
                'missing_note': note is None,
                'missing_chat': False,
            },
        )

    if project is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                'code': 'ASSIGNMENT_WORKSPACE_CORRUPTED',
                'detail': 'Assignment workspace is missing project resources.',
                'assignment_id': assignment.id,
                'writing_session_id': session.id,
                'missing_note': False,
                'missing_chat': False,
                'missing_project': True,
            },
        )

    return note, project, session.active_chat_id or session.chat_id


def _ensure_assignment_access(user, assignment, db: Session, require_teacher: bool = False):
    if user.role == 'admin':
        return 'admin'

    if assignment.teacher_id == user.id:
        return 'teacher'

    if assignment.hidden:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='Assignment is hidden')

    classroom = _get_assignment_classroom_or_404(assignment, db)

    member = Education.get_classroom_member(classroom.id, user.id, db=db)
    if member is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail='You do not have access to this assignment',
        )

    if require_teacher and member.member_role != 'teacher':
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail='Teacher access is required',
        )

    return member.member_role


class TeacherSubmissionScope(NamedTuple):
    submission: SubmissionModel
    assignment: AssignmentModel


async def require_teacher_classroom(
    classroom_id: str,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
) -> ClassroomModel:
    """路径含 {classroom_id} 的教师端接口:校验教学身份 + 班级教师权限。"""
    await _ensure_teacher_identity(user)
    classroom = _get_classroom_or_404(classroom_id, db)
    _ensure_classroom_access(user, classroom, db, require_teacher=True)
    return classroom


async def require_teacher_assignment(
    assignment_id: str,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
) -> AssignmentModel:
    """路径含 {assignment_id} 的教师端接口:校验教学身份 + 作业教师权限。"""
    await _ensure_teacher_identity(user)
    assignment = _get_assignment_or_404(assignment_id, db)
    _ensure_assignment_access(user, assignment, db, require_teacher=True)
    return assignment


async def require_teacher_submission(
    submission_id: str,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
) -> TeacherSubmissionScope:
    """路径含 {submission_id} 的教师端接口:提交所属作业需具备教师权限。"""
    await _ensure_teacher_identity(user)
    submission = _get_submission_or_404(submission_id, db)
    assignment = _get_assignment_or_404(submission.assignment_id, db)
    _ensure_assignment_access(user, assignment, db, require_teacher=True)
    return TeacherSubmissionScope(submission=submission, assignment=assignment)


async def require_owned_writing_session(
    session_id: str,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
) -> WritingSessionModel:
    """路径含 {session_id} 的写作接口:会话必须属于当前用户。"""
    session = _get_workspace_session_or_404(session_id, db)
    _ensure_workspace_session_owner(user, session)
    await ensure_writing_session_access(user, session, db=db)
    return session


def require_writable_writing_session(
    session: WritingSessionModel = Depends(require_owned_writing_session),
    db: Session = Depends(get_session),
) -> WritingSessionModel:
    ensure_writing_session_writable(session, db)
    return session


def _ensure_draft_baseline_ready(session, db: Session) -> None:
    """修订初稿作业先交初稿:没有基线时不能改正文、不能对话、不能提交。"""
    if is_draft_baseline_missing(session, db=db):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='Submit your first draft first',
        )


async def _build_personal_workspace_item(session, db: Session) -> Optional[PersonalWorkspaceListItem]:
    note = await Notes.get_note_by_id(session.note_id, db=db)
    if note is None:
        return None
    preview_text = (((note.data or {}).get('content') or {}).get('md') or '').strip()[:160] or None
    return PersonalWorkspaceListItem(
        project_mode=PROJECT_MODE_PERSONAL_WRITING,
        writing_session=session,
        project_id=session.folder_id,
        title=note.title or 'Untitled Writing',
        updated_at=max(session.updated_at, note.updated_at // 1_000_000_000),
        preview_text=preview_text,
    )


async def _build_recent_item(session, db: Session) -> Optional[WritingRecentItem]:
    note = await Notes.get_note_by_id(session.note_id, db=db)
    if note is None:
        return None
    assignment = (
        Education.get_assignment_by_id(session.assignment_id, db=db)
        if session.assignment_id and session.scope == 'assignment'
        else None
    )
    title = assignment.title if assignment is not None else (note.title or 'Untitled Writing')
    # 上游 Notes 的时间戳是纳秒,写作会话是秒;直接取 max 会让前端显示「未知」
    updated_at = max(session.updated_at, note.updated_at // 1_000_000_000)
    return WritingRecentItem(
        project_mode=_get_project_mode_from_session(session),
        scope=session.scope,
        writing_session_id=session.id,
        title=title,
        updated_at=updated_at,
        status=session.status,
        assignment=assignment,
    )


@router.post('/assignments', response_model=list[AssignmentModel])
async def create_assignment(
    form_data: AssignmentCreateForm,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    await _ensure_teacher_identity(user)
    if user.role != 'admin' and form_data.task_mode not in teacher_access(user.id, db).allowed_task_modes:
        raise HTTPException(403, 'This assignment type is not authorized for your account')
    teaching_config = latest_teaching_config(form_data.task_mode, db)
    if form_data.task_mode == 'revise_argument':
        raise HTTPException(409, 'Publish argument assignments from a saved teaching preparation')
    classroom_ids = list(
        dict.fromkeys(
            classroom_id.strip() for classroom_id in form_data.classroom_ids if classroom_id and classroom_id.strip()
        )
    )
    if not classroom_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='At least one classroom is required',
        )
    if not form_data.title.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Assignment title is required',
        )
    if not _is_valid_due_at(form_data.due_at):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Assignment due time is required',
        )
    await _ensure_model_params_allowed(form_data.model_params)
    classrooms = []
    for classroom_id in classroom_ids:
        classroom = Education.get_classroom_by_id(classroom_id, db=db)
        if classroom is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail='Classroom not found',
            )
        _ensure_classroom_access(user, classroom, db, require_teacher=True)
        classrooms.append(classroom)

    assignments = []
    affected_student_ids = []
    for classroom in classrooms:
        assignment = Education.insert_assignment(
            user.id, classroom.id, form_data, db=db, teaching_config=teaching_config
        )
        student_ids = [
            member.user_id
            for member in Education.get_classroom_members(assignment.classroom_id, member_role='student', db=db)
        ]
        affected_student_ids.extend(student_ids)
        await _send_education_notifications(
            student_ids,
            'assignment_published',
            {
                'assignment_id': assignment.id,
                'assignment_title': assignment.title,
                'due_at': assignment.due_at,
            },
            db,
        )
        assignments.append(assignment)
    _refresh_profile_aggregates_after_scope_change(affected_student_ids, db)
    return assignments


@router.patch('/assignments/{assignment_id}', response_model=AssignmentModel)
async def update_assignment(
    assignment_id: str,
    form_data: AssignmentUpdateForm,
    assignment: AssignmentModel = Depends(require_teacher_assignment),
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    if 'model_params' in form_data.model_fields_set and form_data.model_params is not None:
        await _ensure_model_params_allowed(form_data.model_params)
    assignment = await run_in_threadpool(lock_assignment, assignment_id, db)
    if assignment.config_revision != form_data.expected_config_revision:
        raise HTTPException(409, 'Assignment settings changed; reload before saving')
    next_mode = form_data.task_mode or assignment.task_mode
    if next_mode == 'revise_argument' and (
        form_data.adopt_latest_teaching_config or
        ('model_params' in form_data.model_fields_set and form_data.model_params != assignment.model_params)
    ):
        raise HTTPException(409, 'Publish AI changes through a teaching preparation')
    if next_mode == 'revise_argument' and assignment.task_mode != 'revise_argument':
        raise HTTPException(409, 'Create an argument assignment from a teaching preparation')
    if next_mode != assignment.task_mode and is_revision(next_mode):
        from open_webui.services.education.single_conversation import reject_conversion_with_multiple_chats

        reject_conversion_with_multiple_chats(db, assignment.id)

    if (
        next_mode != assignment.task_mode
        and user.role != 'admin'
        and next_mode not in teacher_access(user.id, db).allowed_task_modes
    ):
        raise HTTPException(403, 'This assignment type is not authorized for your account')
    started = Education.assignment_has_draft_baseline(assignment.id, db=db) or bool(
        Education.get_submissions_by_assignment(assignment.id, db=db)
    )
    if form_data.adopt_latest_teaching_config and started:
        raise HTTPException(409, 'Teaching configuration is locked after students have started')
    teaching_config = (
        latest_teaching_config(next_mode, db)
        if next_mode != assignment.task_mode or form_data.adopt_latest_teaching_config
        else None
    )
    next_due_at = form_data.due_at if 'due_at' in form_data.model_fields_set else assignment.due_at
    if not _is_valid_due_at(next_due_at):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Assignment due time is required',
        )

    if (
        'task_mode' in form_data.model_fields_set
        and form_data.task_mode != assignment.task_mode
        and (
            Education.assignment_has_draft_baseline(assignment.id, db=db)
            or Education.get_submissions_by_assignment(assignment.id, db=db)
        )
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='Task mode cannot change after students have started',
        )

    next_score_max = form_data.score_max or assignment.score_max
    next_rubric = form_data.rubric_schema or assignment.rubric_schema
    next_scoring_mode = form_data.scoring_mode or assignment.scoring_mode
    if (next_scoring_mode == 'total' and next_rubric.criteria) or (
        next_scoring_mode == 'dimensions' and (not next_rubric.criteria or next_rubric.total_score != next_score_max)
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Rubric maximum scores must add up to assignment maximum score',
        )

    if form_data.classroom_id is not None:
        classroom = _get_classroom_or_404(form_data.classroom_id, db)
        _ensure_classroom_access(user, classroom, db, require_teacher=True)
        if form_data.classroom_id != assignment.classroom_id and Education.get_submissions_by_assignment(
            assignment.id, db=db
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail='Classroom cannot be changed after submissions exist',
            )

    previous_due_at = assignment.due_at
    previous_classroom_id = assignment.classroom_id
    try:
        updated_assignment = Education.update_assignment(
            assignment_id, form_data, db=db, teaching_config=teaching_config
        )
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(err),
        ) from err
    if updated_assignment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Assignment not found',
        )

    if updated_assignment.classroom_id and any(
        key in form_data.model_fields_set
        for key in (
            'title',
            'description',
            'due_at',
            'draft_min_chars',
            'reflection_questions',
            'rubric_schema',
            'score_max',
            'scoring_mode',
        )
    ):
        student_ids = [
            member.user_id
            for member in Education.get_classroom_members(updated_assignment.classroom_id, member_role='student', db=db)
        ]
        await _send_education_notifications(
            student_ids,
            'assignment_updated',
            {
                'assignment_id': updated_assignment.id,
                'assignment_title': updated_assignment.title,
                'due_at': updated_assignment.due_at,
            },
            db,
        )
    if updated_assignment.classroom_id != previous_classroom_id:
        affected_student_ids = []
        if previous_classroom_id:
            affected_student_ids.extend(_get_classroom_student_ids(previous_classroom_id, db))
        if updated_assignment.classroom_id:
            affected_student_ids.extend(_get_classroom_student_ids(updated_assignment.classroom_id, db))
        _refresh_profile_aggregates_after_scope_change(affected_student_ids, db)
    return updated_assignment


class AssignmentVisibilityForm(BaseModel):
    model_config = {'extra': 'forbid', 'strict': True}
    hidden: bool


@router.patch('/assignments/{assignment_id}/visibility', response_model=AssignmentModel)
async def set_assignment_visibility(
    form_data: AssignmentVisibilityForm,
    assignment: AssignmentModel = Depends(require_teacher_assignment),
    db: Session = Depends(get_session),
):
    assignment = await run_in_threadpool(lock_assignment, assignment.id, db)
    updated = Education.set_assignment_hidden(assignment.id, form_data.hidden, db=db)
    student_ids = _get_classroom_student_ids(assignment.classroom_id, db) if assignment.classroom_id else []
    await emit_to_users(
        'education:notification',
        {'type': 'assignment_visibility_changed', 'payload': {'assignment_id': assignment.id, 'hidden': updated.hidden}},
        student_ids,
    )
    return updated


@router.delete('/assignments/{assignment_id}')
async def delete_assignment(
    assignment: AssignmentModel = Depends(require_teacher_assignment),
    db: Session = Depends(get_session),
):
    if Education.get_submissions_by_assignment(assignment.id, db=db):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Assignments with submissions cannot be deleted',
        )
    if Education.get_writing_sessions_by_assignment(assignment.id, db=db):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Assignments with student writing activity cannot be deleted',
        )
    affected_student_ids = _get_classroom_student_ids(assignment.classroom_id, db) if assignment.classroom_id else []
    Education.delete_assignment_notifications(assignment.id, db=db)
    Education.delete_assignment(assignment.id, db=db)
    _refresh_profile_aggregates_after_scope_change(affected_student_ids, db)
    return {'ok': True}


def _get_unsubmitted_members(assignment, db: Session):
    if not assignment.classroom_id:
        return []
    members = Education.get_classroom_members(assignment.classroom_id, member_role='student', db=db)
    submitted_ids = {
        submission.student_id for submission in Education.get_submissions_by_assignment(assignment.id, db=db)
    }
    return [member for member in members if member.user_id not in submitted_ids]


@router.get(
    '/teacher/assignments/{assignment_id}/unsubmitted',
    response_model=list[UnsubmittedStudentItem],
)
async def get_assignment_unsubmitted_students(
    assignment: AssignmentModel = Depends(require_teacher_assignment),
    db: Session = Depends(get_session),
):
    extensions = Education.get_assignment_extensions(assignment.id, db=db)
    items = []
    for member in _get_unsubmitted_members(assignment, db):
        member_user = await Users.get_user_by_id(member.user_id, db=db)
        extension = extensions.get(member.user_id)
        items.append(
            UnsubmittedStudentItem(
                user_id=member.user_id,
                user_name=member_user.name if member_user else member.user_id,
                user_email=member_user.email if member_user else None,
                extension=extension,
                effective_due_at=(extension.due_at if extension else assignment.due_at),
            )
        )
    return items


def _require_assignment_student(assignment, student_user_id: str, db: Session):
    """个人延期只能给本作业所属班级里的学生,避免跨班误授。"""
    if not assignment.classroom_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Assignment is not bound to a classroom',
        )
    member = Education.get_classroom_member(assignment.classroom_id, student_user_id, db=db)
    if member is None or member.member_role != 'student':
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Student is not in this classroom',
        )
    return member


@router.put(
    '/teacher/assignments/{assignment_id}/extensions/{student_user_id}',
    response_model=AssignmentExtensionModel,
)
async def grant_assignment_extension(
    student_user_id: str,
    form_data: AssignmentExtensionForm,
    assignment: AssignmentModel = Depends(require_teacher_assignment),
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    _require_assignment_student(assignment, student_user_id, db)
    if form_data.due_at <= int(time.time()):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Extension due time must be in the future',
        )
    extension = Education.upsert_assignment_extension(assignment.id, student_user_id, user.id, form_data, db=db)
    await _send_education_notifications(
        [student_user_id],
        'assignment_extension_granted',
        {
            'assignment_id': assignment.id,
            'assignment_title': assignment.title,
            'due_at': extension.due_at,
        },
        db,
    )
    return extension


@router.delete(
    '/teacher/assignments/{assignment_id}/extensions/{student_user_id}',
    response_model=bool,
)
async def revoke_assignment_extension(
    student_user_id: str,
    assignment: AssignmentModel = Depends(require_teacher_assignment),
    db: Session = Depends(get_session),
):
    if not Education.delete_assignment_extension(assignment.id, student_user_id, db=db):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Extension not found')
    # 撤销把学生的截止时间改回全班口径,不通知等于让他按错的时间写。
    await _send_education_notifications(
        [student_user_id],
        'assignment_extension_revoked',
        {
            'assignment_id': assignment.id,
            'assignment_title': assignment.title,
            'due_at': assignment.due_at,
        },
        db,
    )
    return True


@router.post(
    '/teacher/assignments/{assignment_id}/remind',
    response_model=AssignmentRemindResult,
)
async def remind_unsubmitted_students(
    form_data: AssignmentRemindForm,
    assignment: AssignmentModel = Depends(require_teacher_assignment),
    db: Session = Depends(get_session),
):
    unsubmitted_ids = [member.user_id for member in _get_unsubmitted_members(assignment, db)]
    if form_data.user_ids is not None:
        requested_ids = set(form_data.user_ids)
        target_ids = [user_id for user_id in unsubmitted_ids if user_id in requested_ids]
    else:
        target_ids = unsubmitted_ids

    await _send_education_notifications(
        target_ids,
        'assignment_reminder',
        {
            'assignment_id': assignment.id,
            'assignment_title': assignment.title,
            'due_at': assignment.due_at,
        },
        db,
    )
    return AssignmentRemindResult(reminded_count=len(target_ids), user_ids=target_ids)


@router.get('/me/classroom', response_model=ClassroomResponse)
async def get_my_classroom(
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    education_role = await _get_education_role(user)
    if education_role == 'teacher' or user.role == 'admin':
        classrooms = Education.get_classrooms_by_teacher(user.id, db=db)
        if not classrooms:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail='Classroom not found',
            )
        classroom = classrooms[0]
        membership = Education.get_classroom_member(classroom.id, user.id, db=db)
        return ClassroomResponse(classroom=classroom, membership=membership)

    membership = Education.get_student_classroom_member(user.id, db=db)
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Classroom not found',
        )

    classroom = Education.get_classroom_by_id(membership.classroom_id, db=db)
    return ClassroomResponse(classroom=classroom, membership=membership)


@router.post('/classrooms', response_model=ClassroomResponse)
async def create_classroom(
    form_data: ClassroomCreateForm,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    await _ensure_teacher_identity(user)
    if not form_data.name.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Classroom name is required',
        )
    try:
        classroom = Education.insert_classroom(user.id, form_data, db=db)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    membership = Education.get_classroom_member(classroom.id, user.id, db=db)
    return ClassroomResponse(classroom=classroom, membership=membership)


@router.post('/classrooms/join', response_model=ClassroomResponse)
async def join_classroom(
    form_data: ClassroomJoinForm,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    if not form_data.invite_code.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Classroom invite code is required',
        )

    if await _get_education_role(user) != 'student':
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail='Only students can join classrooms',
        )

    classroom = Education.get_classroom_by_invite_code(form_data.invite_code, db=db)
    if classroom is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Invalid classroom invite code',
        )

    existing_membership = Education.get_classroom_member(classroom.id, user.id, db=db)
    if existing_membership is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Student has already joined this classroom',
        )
    if _get_other_student_classroom(user.id, classroom.id, db) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='You are already in a classroom. Ask your teacher or an administrator to change classes.',
        )

    membership = Education.ensure_classroom_member(classroom.id, user.id, 'student', db=db)
    _refresh_profile_aggregates_after_scope_change([user.id], db)
    return ClassroomResponse(classroom=classroom, membership=membership)


@router.post(
    '/classrooms/{classroom_id}/invite-code/regenerate',
    response_model=ClassroomResponse,
)
async def regenerate_classroom_invite_code(
    classroom: ClassroomModel = Depends(require_teacher_classroom),
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    classroom = Education.regenerate_classroom_invite_code(classroom.id, db=db)
    membership = Education.get_classroom_member(classroom.id, user.id, db=db)
    return ClassroomResponse(classroom=classroom, membership=membership)


@router.get('/teacher/classrooms', response_model=list[TeacherClassroomListItem])
async def get_teacher_classrooms(
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    await _ensure_teacher_identity(user)
    classrooms = Education.get_classrooms_by_teacher(user.id, db=db)

    items = []
    for classroom in classrooms:
        assignments = Education.get_assignments_by_classroom(classroom.id, db=db)
        student_count = len(Education.get_classroom_members(classroom.id, member_role='student', db=db))
        items.append(
            TeacherClassroomListItem(
                classroom=classroom,
                student_count=student_count,
                assignment_count=len(assignments),
            )
        )

    return items


@router.get('/teacher/assignments', response_model=list[TeacherAssignmentListItem])
async def get_teacher_assignments(
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    await _ensure_teacher_identity(user)
    assignments = Education.get_assignments_by_teacher(user.id, db=db)
    return [await _build_teacher_assignment_list_item(assignment, db) for assignment in assignments]


_REFLECTION_QUESTION_SET_LIMIT = 10


class DefaultRubricCriterionItem(BaseModel):
    label: str
    max_score: int


class AssignmentDefaultsResponse(BaseModel):
    coaching_style: CoachingStyle
    task_mode: Optional[TaskMode]
    allowed_task_modes: list[TaskMode]
    teaching_configs: dict[TaskMode, dict]
    rubrics: dict[TaskMode, list[DefaultRubricCriterionItem]]
    # 辅导对话的思考档位由谁定、管理员默认是哪档；作业表单据此决定显不显示思考设置。
    thinking: CoachingChatPolicy
    photo_transcription_model: ImageParsingModelView | None
    image_parsing_model: ImageParsingModelView | None


async def _ensure_model_params_allowed(params: AssignmentModelParams) -> None:
    try:
        ensure_model_params_allowed(params, await get_ai_step_policy())
    except ModelParamsNotAllowed as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error


@router.get('/teacher/assignment-defaults', response_model=AssignmentDefaultsResponse)
async def get_teacher_assignment_defaults(
    request: Request,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    """新建作业表单的初始值。辅导档位和作业形式由管理员按实例设定，教师仍可改选。"""
    await _ensure_teacher_identity(user)
    configs = {mode: latest_teaching_config(mode, db) for mode in TASK_MODES}
    policy = await get_ai_step_policy()
    return {
        'coaching_style': await Config.get('education.default_coaching_style'),
        'task_mode': 'from_scratch' if user.role == 'admin' else teacher_access(user.id, db).default_task_mode,
        'allowed_task_modes': list(TASK_MODES)
        if user.role == 'admin'
        else teacher_access(user.id, db).allowed_task_modes,
        'teaching_configs': configs,
        'rubrics': {mode: config['rubric_schema']['criteria'] for mode, config in configs.items()},
        'thinking': policy.coaching_chat,
        'photo_transcription_model': await describe_image_parsing_model(request, user, policy, 'photo_transcription'),
        'image_parsing_model': await describe_image_parsing_model(request, user, policy),
    }


class AssignmentAiSettingsResponse(BaseModel):
    """作业页「AI 设置」卡：各步骤此刻对本作业生效的模型、思考档位与来源。"""

    steps: list[StepView]
    coaching_thinking: CoachingThinking
    fixed_by_assignment: bool = False


@router.get(
    '/teacher/assignments/{assignment_id}/ai-settings',
    response_model=AssignmentAiSettingsResponse,
)
async def get_teacher_assignment_ai_settings(
    request: Request,
    assignment: AssignmentModel = Depends(require_teacher_assignment),
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    policy = await get_ai_step_policy()
    coaching = resolve_coaching_thinking(policy, assignment.model_params)
    models = await staff_step_models(request, user)
    steps = describe_steps(policy, models, coaching)
    if assignment.task_mode == 'revise_argument':
        from open_webui.services.education.teaching_runtime import assignment_config, model_policy
        config = assignment_config(assignment, db)
        follow_up_model_id = config['ai'].get('follow_up_model_id')
        follow_up_thinking = config['ai'].get('follow_up_thinking_level')
        coaching = CoachingThinking(
            control='teacher',
            level=follow_up_thinking or config['ai']['thinking'],
            source='teacher',
            students_choose=False,
        )
        allowed = (await model_policy()).model_ids
        for step in steps:
            if step.key in ('first_read', 'coaching_chat', 'revision_review', 'whole_review'):
                # 追问对话可以单独指定更快的模型；其余步骤始终是主模型。
                is_follow_up = step.key == 'coaching_chat'
                model_id = follow_up_model_id if is_follow_up and follow_up_model_id else config['ai']['model_id']
                step.model_source = 'teacher_chat_model'
                step.model_id = model_id
                step.model_name = (models.get(model_id) or {}).get('name', model_id)
                step.model_available = model_id in models and model_id in allowed
                step.control = 'teacher'
                step.thinking = (follow_up_thinking if is_follow_up and follow_up_thinking else None) or config['ai']['thinking']
                step.thinking_format = (
                    (models.get(model_id) or {}).get('thinking_format') or config['binding']['thinking_format']
                    if is_follow_up and follow_up_model_id
                    else config['binding']['thinking_format']
                )
                step.quirks = []
    return {
        'steps': steps,
        'coaching_thinking': coaching,
        'fixed_by_assignment': assignment.task_mode == 'revise_argument',
    }


@router.get(
    '/teacher/reflection-question-sets',
    response_model=list[ReflectionQuestionSetItem],
)
async def get_teacher_reflection_question_sets(
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    """教师以往作业里用过的反思题,新的在前,内容相同的只留最近一份。

    一次发布到多个班级会建出多份一模一样的作业,不去重的话列表里全是重复项。
    比较时忽略题目 id —— id 只是前端随手生成的,不代表内容不同。
    """

    await _ensure_teacher_identity(user)
    assignments = sorted(
        Education.get_assignments_by_teacher(user.id, db=db),
        key=lambda assignment: assignment.created_at,
        reverse=True,
    )
    seen: set[str] = set()
    items: list[ReflectionQuestionSetItem] = []
    for assignment in assignments:
        if not assignment.reflection_questions:
            continue
        fingerprint = json.dumps(
            [question.model_dump(exclude={'id'}) for question in assignment.reflection_questions],
            ensure_ascii=False,
            sort_keys=True,
        )
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        items.append(
            ReflectionQuestionSetItem(
                assignment_id=assignment.id,
                assignment_title=assignment.title,
                created_at=assignment.created_at,
                questions=assignment.reflection_questions,
            )
        )
        if len(items) >= _REFLECTION_QUESTION_SET_LIMIT:
            break
    return items


@router.get('/teacher/assignments/{assignment_id}', response_model=TeacherAssignmentListItem)
async def get_teacher_assignment(
    assignment: AssignmentModel = Depends(require_teacher_assignment),
    db: Session = Depends(get_session),
):
    item = await _build_teacher_assignment_list_item(assignment, db)
    item.writing_count = len(
        [
            session
            for session in Education.get_writing_sessions_by_assignment(assignment.id, db=db)
            if session.status == 'draft'
        ]
    )
    item.task_mode_locked = item.submission_count > 0 or (Education.assignment_has_draft_baseline(assignment.id, db=db))
    return item


OVERVIEW_DUE_SOON_SECONDS = 48 * 60 * 60
OVERVIEW_FOLLOWUP_LIMIT = 6
OVERVIEW_RECENT_SUBMISSION_LIMIT = 5


@router.get('/teacher/overview', response_model=TeacherOverviewResponse)
async def get_teacher_overview(
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    await _ensure_teacher_identity(user)
    classrooms = Education.get_classrooms_by_teacher(user.id, db=db)
    now_ts = int(time.time())
    followups = []
    submission_pairs = []
    pending_review_count = 0
    returned_count = 0
    due_soon_count = 0
    overdue_unsubmitted_count = 0

    for classroom in classrooms:
        student_count = len(Education.get_classroom_members(classroom.id, member_role='student', db=db))
        for assignment in Education.get_assignments_by_classroom(classroom.id, db=db):
            submissions = Education.get_submissions_by_assignment(assignment.id, db=db)
            submission_pairs.extend((submission, assignment) for submission in submissions)
            item = _make_teacher_assignment_list_item(assignment, classroom, student_count, submissions, db)
            pending_review_count += item.pending_review_count
            returned_count += item.returned_count

            unsubmitted = max(student_count - item.submission_count, 0)
            due_at = assignment.due_at or 0
            if due_at >= now_ts:
                if due_at - now_ts <= OVERVIEW_DUE_SOON_SECONDS:
                    due_soon_count += 1
                followups.append(((0, due_at), item))
            elif unsubmitted or item.pending_review_count:
                overdue_unsubmitted_count += unsubmitted
                followups.append(((1, -due_at), item))

    followups.sort(key=lambda pair: pair[0])
    submission_pairs.sort(key=lambda pair: pair[0].submitted_at, reverse=True)

    return TeacherOverviewResponse(
        classroom_count=len(classrooms),
        pending_review_count=pending_review_count,
        returned_count=returned_count,
        due_soon_count=due_soon_count,
        overdue_unsubmitted_count=overdue_unsubmitted_count,
        followup_assignments=[item for _, item in followups[:OVERVIEW_FOLLOWUP_LIMIT]],
        recent_submissions=[
            await _build_submission_list_item(submission, assignment, db)
            for submission, assignment in submission_pairs[:OVERVIEW_RECENT_SUBMISSION_LIMIT]
        ],
    )


REVIEW_QUEUE_MAX_LIMIT = 200


def _review_sort_key(item: SubmissionListItem, sort: str):
    summary = item.risk_summary or {}
    if sort == 'suspected':
        return summary.get('suspected_unmarked_import_count', 0) or 0
    if sort == 'burst':
        return summary.get('burst_count', 0) or 0
    return item.submission.submitted_at


@router.get('/teacher/review', response_model=TeacherReviewResponse)
async def get_teacher_review(
    review_status: Optional[str] = None,
    classroom_id: Optional[str] = None,
    assignment_id: Optional[str] = None,
    sort: str = 'latest',
    only_suspected: bool = False,
    only_bursts: bool = False,
    limit: int = 50,
    offset: int = 0,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    await _ensure_teacher_identity(user)
    assignments = Education.get_assignments_by_teacher(user.id, db=db)
    if assignment_id:
        assignments = [assignment for assignment in assignments if assignment.id == assignment_id]
    if classroom_id:
        assignments = [assignment for assignment in assignments if assignment.classroom_id == classroom_id]

    candidates = [
        (submission, assignment)
        for assignment in assignments
        for submission in Education.get_submissions_by_assignment(assignment.id, db=db)
    ]

    if review_status:
        reviews = Education.get_submission_reviews_by_submission_ids(
            [submission.id for submission, _ in candidates], db=db
        )
        candidates = [
            (submission, assignment)
            for submission, assignment in candidates
            if (reviews[submission.id].review_status if submission.id in reviews else 'pending') == review_status
        ]

    limit = max(1, min(limit, REVIEW_QUEUE_MAX_LIMIT))
    offset = max(offset, 0)

    if sort not in ('suspected', 'burst') and not (only_suspected or only_bursts):
        # 排序与筛选都不依赖分析结果:先分页再构建,整个队列只为当前这一页构建分析。
        candidates.sort(key=lambda pair: pair[0].submitted_at, reverse=True)
        return TeacherReviewResponse(
            items=[
                await _build_submission_list_item(submission, assignment, db)
                for submission, assignment in candidates[offset : offset + limit]
            ],
            total=len(candidates),
        )

    # 疑似导入/爆发/改写率的筛选与排序键都来自分析摘要,只能全量构建后再分页。
    items = [await _build_submission_list_item(submission, assignment, db) for submission, assignment in candidates]
    if only_suspected:
        items = [item for item in items if (item.risk_summary or {}).get('suspected_unmarked_import_count', 0) > 0]
    if only_bursts:
        items = [item for item in items if (item.risk_summary or {}).get('burst_count', 0) > 0]
    items.sort(key=lambda item: _review_sort_key(item, sort), reverse=True)
    return TeacherReviewResponse(items=items[offset : offset + limit], total=len(items))


@router.get('/teacher/classrooms/{classroom_id}', response_model=ClassroomResponse)
async def get_teacher_classroom(
    classroom: ClassroomModel = Depends(require_teacher_classroom),
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    membership = Education.get_classroom_member(classroom.id, user.id, db=db)
    return ClassroomResponse(classroom=classroom, membership=membership)


@router.get(
    '/teacher/classrooms/{classroom_id}/members',
    response_model=list[ClassroomRosterItem],
)
async def get_classroom_members(
    classroom: ClassroomModel = Depends(require_teacher_classroom),
    db: Session = Depends(get_session),
):
    members = Education.get_classroom_members(classroom.id, member_role='student', db=db)
    assignments = Education.get_assignments_by_classroom(classroom.id, db=db)
    submissions = [
        submission
        for assignment in assignments
        for submission in Education.get_submissions_by_assignment(assignment.id, db=db)
    ]
    reviews = Education.get_submission_reviews_by_submission_ids([submission.id for submission in submissions], db=db)
    submissions_by_student: dict[str, list] = {}
    for submission in submissions:
        submissions_by_student.setdefault(submission.student_id, []).append(submission)

    items = []
    for member in members:
        detail = await _build_classroom_member_detail(member, db)
        own = submissions_by_student.get(member.user_id, [])
        percents = []
        pending = 0
        for submission in own:
            review = reviews.get(submission.id)
            if review is None or review.review_status == 'pending':
                pending += 1
            elif review.review_status == 'reviewed' and review.score is not None:
                percents.append(review.score * 100 / review.scoring_config.score_max)
        items.append(
            ClassroomRosterItem(
                **detail.model_dump(),
                assignment_count=len(assignments),
                submitted_count=len(own),
                pending_review_count=pending,
                average_score_percent=(round(sum(percents) / len(percents), 1) if percents else None),
                latest_submitted_at=max((submission.submitted_at for submission in own), default=None),
            )
        )
    return items


@router.post(
    '/teacher/classrooms/{classroom_id}/members',
    response_model=ClassroomMemberDetail,
)
async def add_classroom_member(
    form_data: ClassroomMemberCreateForm,
    classroom: ClassroomModel = Depends(require_teacher_classroom),
    db: Session = Depends(get_session),
):
    member_user = await Users.get_user_by_id(form_data.user_id, db=db)
    if member_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='User not found',
        )

    education_role = await get_education_role(member_user)
    if education_role != 'student':
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Only users with student identity can be added',
        )
    if _get_other_student_classroom(member_user.id, classroom.id, db) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='This student is already in another classroom. Remove them there first, or ask an administrator to transfer them.',
        )

    member = Education.ensure_classroom_member(classroom.id, member_user.id, 'student', db=db)
    _refresh_profile_aggregates_after_scope_change([member_user.id], db)
    return await _build_classroom_member_detail(member, db)


@router.delete('/teacher/classrooms/{classroom_id}/members/{member_user_id}')
async def delete_classroom_member(
    member_user_id: str,
    classroom: ClassroomModel = Depends(require_teacher_classroom),
    db: Session = Depends(get_session),
):
    if classroom.teacher_id == member_user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Teacher membership cannot be removed',
        )

    deleted = Education.delete_classroom_member(classroom.id, member_user_id, db=db)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Classroom member not found',
        )

    _refresh_profile_aggregates_after_scope_change([member_user_id], db)

    return {'ok': True}


@router.post(
    '/teacher/classrooms/{classroom_id}/bulk-import',
    response_model=ClassroomBulkImportResult,
)
async def bulk_import_classroom_members(
    form_data: ClassroomBulkImportForm,
    classroom: ClassroomModel = Depends(require_teacher_classroom),
    db: Session = Depends(get_session),
):
    result = ClassroomBulkImportResult()
    candidate_ids = {item.strip() for item in form_data.user_ids if item and item.strip()}
    for email in form_data.emails:
        normalized_email = email.strip().lower()
        if not normalized_email:
            continue
        member_user = await Users.get_user_by_email(normalized_email, db=db)
        if member_user is None:
            result.failed_users.append({'value': normalized_email, 'reason': 'User not found'})
            continue
        candidate_ids.add(member_user.id)

    for user_id in candidate_ids:
        member_user = await Users.get_user_by_id(user_id, db=db)
        if member_user is None:
            result.failed_users.append({'value': user_id, 'reason': 'User not found'})
            continue

        education_role = await get_education_role(member_user)
        if education_role != 'student':
            result.failed_users.append({'value': user_id, 'reason': 'Only student users can be imported'})
            continue

        existing_membership = Education.get_classroom_member(classroom.id, member_user.id, db=db)
        if existing_membership is not None:
            result.skipped_users.append(user_id)
            continue
        if _get_other_student_classroom(member_user.id, classroom.id, db) is not None:
            result.failed_users.append({'value': user_id, 'reason': 'Already in another classroom'})
            continue

        Education.ensure_classroom_member(classroom.id, member_user.id, 'student', db=db)
        result.added_users.append(user_id)

    result.added_count = len(result.added_users)
    result.skipped_count = len(result.skipped_users)
    result.failed_count = len(result.failed_users)
    _refresh_profile_aggregates_after_scope_change(result.added_users, db)
    return result


@router.post(
    '/teacher/classrooms/{classroom_id}/members/bulk-remove',
    response_model=ClassroomMembersActionResult,
)
async def bulk_remove_classroom_members(
    form_data: ClassroomMembersActionForm,
    classroom: ClassroomModel = Depends(require_teacher_classroom),
    db: Session = Depends(get_session),
):
    result = ClassroomMembersActionResult()
    for user_id in dict.fromkeys(form_data.user_ids):
        if not user_id or classroom.teacher_id == user_id:
            result.skipped_users.append(user_id)
            continue
        if Education.delete_classroom_member(classroom.id, user_id, db=db):
            result.affected_count += 1
        else:
            result.skipped_users.append(user_id)
    _refresh_profile_aggregates_after_scope_change([user_id for user_id in form_data.user_ids if user_id], db)
    return result


@router.post(
    '/teacher/classrooms/{classroom_id}/members/transfer',
    response_model=ClassroomMembersActionResult,
)
async def transfer_classroom_members(
    form_data: ClassroomMemberTransferForm,
    classroom: ClassroomModel = Depends(require_teacher_classroom),
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    target_classroom = Education.get_classroom_by_id(form_data.target_classroom_id.strip(), db=db)
    if target_classroom is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Target classroom not found',
        )
    _ensure_classroom_access(user, target_classroom, db, require_teacher=True)
    if target_classroom.id == classroom.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Target classroom must be different',
        )

    result = ClassroomMembersActionResult()
    for user_id in dict.fromkeys(form_data.user_ids):
        member = Education.get_classroom_member(classroom.id, user_id, db=db) if user_id else None
        if member is None or member.member_role != 'student':
            result.skipped_users.append(user_id)
            continue
        Education.delete_classroom_member(classroom.id, user_id, db=db)
        Education.ensure_classroom_member(target_classroom.id, user_id, 'student', db=db)
        result.affected_count += 1
    _refresh_profile_aggregates_after_scope_change([user_id for user_id in form_data.user_ids if user_id], db)
    return result


@router.get(
    '/teacher/classrooms/{classroom_id}/progress',
    response_model=ClassroomProgressResponse,
)
async def get_classroom_progress(
    classroom: ClassroomModel = Depends(require_teacher_classroom),
    db: Session = Depends(get_session),
):
    students = Education.get_classroom_members(classroom.id, member_role='student', db=db)
    assignments = Education.get_assignments_by_classroom(classroom.id, db=db)
    progress_items = []
    submitted_total = 0
    unsubmitted_total = 0
    reviewed_total = 0
    pending_total = 0

    # 提交、批改都先一次性取回,避免「作业 × 提交」两层循环里逐条查库。
    submissions_by_assignment = {
        assignment.id: Education.get_submissions_by_assignment(assignment.id, db=db) for assignment in assignments
    }
    all_submissions = [submission for submissions in submissions_by_assignment.values() for submission in submissions]
    reviews = Education.get_submission_reviews_by_submission_ids(
        [submission.id for submission in all_submissions], db=db
    )

    for assignment in assignments:
        submissions = submissions_by_assignment[assignment.id]
        submitted_count = len(submissions)
        unsubmitted_count = max(len(students) - submitted_count, 0)
        reviewed_count = 0
        pending_count = 0
        for submission in submissions:
            review = reviews.get(submission.id)
            if review and review.review_status in {'reviewed', 'returned'}:
                reviewed_count += 1
            else:
                pending_count += 1

        progress_items.append(
            ClassroomProgressAssignmentItem(
                assignment=assignment,
                submitted_count=submitted_count,
                unsubmitted_count=unsubmitted_count,
                reviewed_count=reviewed_count,
                pending_review_count=pending_count,
            )
        )
        submitted_total += submitted_count
        unsubmitted_total += unsubmitted_count
        reviewed_total += reviewed_count
        pending_total += pending_count

    return ClassroomProgressResponse(
        classroom=classroom,
        student_count=len(students),
        assignment_count=len(assignments),
        submitted_count=submitted_total,
        unsubmitted_count=unsubmitted_total,
        reviewed_count=reviewed_total,
        pending_review_count=pending_total,
        assignments=progress_items,
    )


@router.get('/teacher/classrooms/{classroom_id}/export')
async def export_classroom_progress(
    classroom: ClassroomModel = Depends(require_teacher_classroom),
    db: Session = Depends(get_session),
):
    students = Education.get_classroom_members(classroom.id, member_role='student', db=db)
    assignments = Education.get_assignments_by_classroom(classroom.id, db=db)
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(
        [
            'student_name',
            'student_email',
            'assignment_title',
            'submitted_at',
            'review_status',
            'score',
            'overall_comment',
        ]
    )

    # 每份作业的提交只查一次并按学生建索引,避免学生 × 作业的嵌套全表扫描。
    submissions_by_assignment = {
        assignment.id: {
            submission.student_id: submission
            for submission in Education.get_submissions_by_assignment(assignment.id, db=db)
        }
        for assignment in assignments
    }
    reviews_by_submission = Education.get_submission_reviews_by_submission_ids(
        [submission.id for submissions in submissions_by_assignment.values() for submission in submissions.values()],
        db=db,
    )

    for student_member in students:
        student_detail = await _build_classroom_member_detail(student_member, db)
        for assignment in assignments:
            latest_submission = submissions_by_assignment[assignment.id].get(student_member.user_id)
            if latest_submission is not None:
                review = reviews_by_submission.get(latest_submission.id)
                writer.writerow(
                    [
                        student_detail.user_name,
                        student_detail.user_email,
                        assignment.title,
                        _format_export_timestamp(latest_submission.submitted_at),
                        review.review_status if review else 'pending',
                        review.score if review else '',
                        (review.overall_comment or '') if review else '',
                    ]
                )
            else:
                writer.writerow(
                    [
                        student_detail.user_name,
                        student_detail.user_email,
                        assignment.title,
                        '',
                        'unsubmitted',
                        '',
                        '',
                    ]
                )

    filename = f'classroom-{classroom.id}-progress.csv'
    # utf-8-sig BOM 前缀,避免 Excel 打开含中文的 CSV 乱码
    return Response(
        content='\ufeff' + stream.getvalue(),
        media_type='text/csv; charset=utf-8',
        headers={'Content-Disposition': f'attachment; filename="{filename}"'},
    )


@router.get(
    '/teacher/classrooms/{classroom_id}/students/{student_user_id}/profile',
    response_model=TeacherStudentProfileResponse,
)
async def get_student_profile(
    student_user_id: str,
    classroom: ClassroomModel = Depends(require_teacher_classroom),
    user=Depends(get_verified_user),
    start_at: Optional[int] = Query(default=None, ge=0),
    end_at: Optional[int] = Query(default=None, ge=0),
    assignment_id: Optional[str] = Query(default=None, min_length=1),
    round_no: Optional[int] = Query(default=None, ge=1),
    metric_version: Optional[str] = Query(default=None, min_length=1),
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_session),
):
    if start_at is not None and end_at is not None and start_at > end_at:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail='start_at must not be later than end_at',
        )
    member = Education.get_classroom_member(classroom.id, student_user_id, db=db)
    if member is None or member.member_role != 'student':
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Student not found in classroom',
        )

    student = await Users.get_user_by_id(student_user_id, db=db)
    # 画像跟着学生走:换班前在原班交过的作业同样计入。
    assignments = Education.get_profile_assignments_by_student(student_user_id, db=db)
    try:
        return await build_student_profile(
            student,
            student_user_id,
            [classroom],
            assignments,
            db,
            start_at=start_at,
            end_at=end_at,
            assignment_id=assignment_id,
            round_no=round_no,
            metric_version=metric_version,
            limit=limit,
            offset=offset,
            teacher_notes=(
                Education.get_teacher_student_notes(user.id, classroom.id, student_user_id, db=db)
                if user.id == classroom.teacher_id
                else []
            ),
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.get(
    '/teacher/classrooms/{classroom_id}/assignments',
    response_model=list[TeacherAssignmentListItem],
)
async def get_teacher_classroom_assignments(
    classroom: ClassroomModel = Depends(require_teacher_classroom),
    db: Session = Depends(get_session),
):
    assignments = Education.get_assignments_by_classroom(classroom.id, db=db)
    return [await _build_teacher_assignment_list_item(assignment, db) for assignment in assignments]


@router.get('/assignments/{assignment_id}/workspace', response_model=AssignmentWorkspaceResponse)
async def get_assignment_workspace(
    assignment_id: str,
    request: Request,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    assignment = Education.get_assignment_by_id(assignment_id, db=db)
    if assignment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Assignment not found')

    role = _ensure_assignment_access(user, assignment, db)
    if role != 'student':
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail='Only students can open the writing workspace',
        )

    session = Education.get_assignment_writing_session(assignment_id, user.id, db=db)
    if session is None:
        note = await Notes.insert_new_note(user.id, _make_default_note(assignment.title, assignment_id), db=db)
        if note is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    'code': 'ASSIGNMENT_WORKSPACE_CORRUPTED',
                    'detail': 'Assignment workspace note could not be created.',
                    'assignment_id': assignment.id,
                    'missing_note': True,
                    'missing_chat': False,
                    'missing_project': False,
                },
            )
        writing_session_id = str(uuid.uuid4())
        project = await Folders.insert_new_folder(
            user.id,
            FolderForm(
                name=assignment.title,
                meta=_make_assignment_project_meta(assignment.id, writing_session_id),
                data={'system_prompt': await _build_assignment_system_prompt(assignment)},
            ),
            db=db,
        )
        if project is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    'code': 'ASSIGNMENT_WORKSPACE_CORRUPTED',
                    'detail': 'Assignment workspace project could not be created.',
                    'assignment_id': assignment.id,
                    'missing_note': False,
                    'missing_chat': False,
                    'missing_project': True,
                },
            )
        session = Education.insert_writing_session(
            assignment_id,
            user.id,
            'assignment',
            note.id,
            project.id,
            None,
            None,
            session_id=writing_session_id,
            db=db,
        )
    else:
        note, project, active_chat_id = await _get_workspace_resources_or_409(assignment, session, db=db)
        session = Education.get_writing_session_by_id(session.id, db=db)
        review_view, effective_due_at = _build_student_review_view(assignment, user.id, db)
        return AssignmentWorkspaceResponse(
            assignment=assignment,
            membership_role='student',
            writing_session=session,
            note=note.model_dump(),
            project=project.model_dump(),
            active_chat_id=active_chat_id,
            source_map=Education.get_provenance_segments(session.id, db=db),
            review=review_view,
            effective_due_at=effective_due_at,
            can_switch_thinking=await _can_switch_thinking(assignment),
            **_first_read_bypass_status(assignment, session, db),
            conversation_sections=_conversation_sections(session, db),
            discussion_ledger=_discussion_ledger(session, db),
            initial_state=initial_workspace_state(assignment, session, db, getattr(request.app.state, 'MODELS', {})),
        )

    review_view, effective_due_at = _build_student_review_view(assignment, user.id, db)
    return AssignmentWorkspaceResponse(
        assignment=assignment,
        membership_role='student',
        writing_session=session,
        note=note.model_dump(),
        project=project.model_dump(),
        active_chat_id=None,
        source_map=[],
        review=review_view,
        effective_due_at=effective_due_at,
        can_switch_thinking=await _can_switch_thinking(assignment),
        **_first_read_bypass_status(assignment, session, db),
        conversation_sections=_conversation_sections(session, db),
        discussion_ledger=_discussion_ledger(session, db),
        initial_state=initial_workspace_state(assignment, session, db, getattr(request.app.state, 'MODELS', {})),
    )


def _first_read_bypass_status(assignment, session, db: Session) -> dict:
    """Whether this session may be submitted without a first read because of a platform failure."""
    from open_webui.services.education.revision_reading import first_read_platform_failure

    if assignment is None or not is_revision(assignment.task_mode):
        return {'can_submit_without_first_read': False, 'first_read_bypass_reason': None}
    bypass = first_read_platform_failure(session.id, db)
    return {
        'can_submit_without_first_read': bypass is not None,
        'first_read_bypass_reason': bypass['reason'] if bypass else None,
    }


def _discussion_ledger(session, db: Session) -> list[dict]:
    from open_webui.services.education.discussion_ledger import normalized_ledger

    return normalized_ledger(_discussion_ledger_chat(session, db))


def _discussion_ledger_chat(session, db: Session):
    from open_webui.models.chats import Chat

    chat_id = session.active_chat_id or session.chat_id
    chat = db.get(Chat, chat_id) if chat_id else None
    if chat is None or chat.user_id != session.owner_user_id:
        return None
    # 读写同一口径：台账只属于这条作业会话自己的对话，读路径同样校验 folder。
    if chat.folder_id != session.folder_id:
        return None
    return chat


def _conversation_sections(session, db: Session) -> list[dict]:
    from open_webui.models.chats import Chat
    from open_webui.services.education.conversation_sections import normalized_sections

    chat_id = session.active_chat_id or session.chat_id
    chat = db.get(Chat, chat_id) if chat_id else None
    if chat is None or chat.user_id != session.owner_user_id:
        return []
    return normalized_sections(chat)


async def _can_switch_thinking(assignment) -> bool:
    if assignment.task_mode == 'revise_argument':
        return False
    policy = await get_ai_step_policy()
    return resolve_coaching_thinking(policy, assignment.model_params).students_choose


@router.get('/me/writing/home', response_model=WritingHomeResponse)
async def get_writing_home(
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    education_role = await _get_education_role(user)
    memberships = Education.get_classroom_members_by_user_id(user.id, db=db) if education_role == 'student' else []
    classrooms = [
        classroom
        for classroom in (
            Education.get_classroom_by_id(membership.classroom_id, db=db)
            for membership in memberships
            if membership.member_role == 'student'
        )
        if classroom is not None
    ]

    allow_personal = await personal_writing_enabled(user)
    sessions = Education.get_writing_sessions_by_owner(user.id, db=db)
    personal_items = []
    recent_items = []
    for session in sessions:
        if session.scope == 'personal' and not allow_personal:
            continue
        if session.scope == 'assignment' and education_role == 'student':
            assignment = Education.get_assignment_by_id(session.assignment_id, db=db)
            if assignment is None or assignment.hidden:
                continue
        if session.scope == 'personal':
            item = await _build_personal_workspace_item(session, db)
            if item is not None:
                personal_items.append(item)
        recent_item = await _build_recent_item(session, db)
        if recent_item is not None:
            recent_items.append(recent_item)

    assignment_items = []
    if education_role == 'student':
        assignments = Education.get_assignments_by_student(user.id, db=db)[:MAX_STUDENT_ASSIGNMENTS]
        for assignment in assignments:
            session = Education.get_assignment_writing_session(assignment.id, user.id, db=db)
            if session is None:
                assignment_items.append(
                    AssignmentWorkspaceListItem(
                        project_mode=PROJECT_MODE_ASSIGNMENT_WRITING,
                        assignment=assignment,
                        project_id=None,
                        writing_session_id=None,
                        status='not_started',
                        updated_at=assignment.updated_at,
                        # 还没开写也可能已经拿到个人延期,这里不能直接回落到全班 due_at
                        effective_due_at=_get_effective_due_at(assignment, user.id, db),
                    )
                )
                continue

            submitted_at = None
            if session.submitted_submission_id:
                submission = Education.get_submission_by_id(session.submitted_submission_id, db=db)
                submitted_at = submission.submitted_at if submission else None

            review_view, effective_due_at = _build_student_review_view(assignment, user.id, db)

            assignment_items.append(
                AssignmentWorkspaceListItem(
                    project_mode=PROJECT_MODE_ASSIGNMENT_WRITING,
                    assignment=assignment,
                    project_id=session.folder_id,
                    writing_session_id=session.id,
                    status=session.status,
                    updated_at=max(assignment.updated_at, session.updated_at),
                    submitted_at=submitted_at,
                    review_status=review_view['review_status'] if review_view else None,
                    score=(review_view or {}).get('score'),
                    round_no=(review_view or {}).get('round_no'),
                    submission_timing=(review_view or {}).get('submission_timing'),
                    effective_due_at=effective_due_at,
                )
            )

    recent_items = sorted(recent_items, key=lambda item: item.updated_at, reverse=True)[:12]
    personal_items = sorted(personal_items, key=lambda item: item.updated_at, reverse=True)
    assignment_items = sorted(assignment_items, key=lambda item: item.updated_at, reverse=True)

    return WritingHomeResponse(
        personal_writing_enabled=allow_personal,
        role=education_role or user.role,
        classrooms=classrooms,
        recent_items=recent_items,
        assignment_items=assignment_items,
        personal_items=personal_items,
    )


@router.post('/me/writing/personal', response_model=UnifiedWritingWorkspaceResponse)
async def create_personal_writing(
    form_data: PersonalWritingCreateForm,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    await ensure_personal_writing_allowed(user)
    title = (form_data.title or '').strip() or 'Untitled Writing'
    note = await Notes.insert_new_note(user.id, _make_personal_note(title), db=db)
    if note is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail='Unable to create note')

    session = Education.insert_writing_session(
        None,
        user.id,
        'personal',
        note.id,
        None,
        None,
        None,
        status='active',
        db=db,
    )
    project = await Folders.insert_new_folder(
        user.id,
        FolderForm(name=title, meta=_make_personal_project_meta(session.id), data={}),
        db=db,
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail='Unable to create project')

    session = Education.update_writing_session_context(
        session.id,
        folder_id=project.id,
        chat_id=None,
        active_chat_id=None,
        db=db,
    )
    return UnifiedWritingWorkspaceResponse(
        scope='personal',
        owner_role=await _get_education_role(user) or user.role,
        assignment=None,
        writing_session=session,
        note=note.model_dump(),
        project=project.model_dump(),
        active_chat_id=None,
        source_map=[],
        initial_state=initial_workspace_state(None, session, db, {}),
    )


@router.get('/writing/{session_id}/workspace', response_model=UnifiedWritingWorkspaceResponse)
async def get_writing_workspace(
    request: Request,
    session: WritingSessionModel = Depends(require_owned_writing_session),
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    note = await Notes.get_note_by_id(session.note_id, db=db)
    if note is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail='Writing note is missing')

    assignment = None
    if session.scope == 'assignment':
        assignment = _get_assignment_or_404(session.assignment_id, db)
        role = _ensure_assignment_access(user, assignment, db)
        if role != 'student':
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail='Only students can open the writing workspace',
            )
        project = await _ensure_assignment_project(assignment, session, db=db)
    else:
        project, session = await _ensure_personal_project(session, note, db=db)

    if project is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail='Writing project is missing')

    active_chat_id = session.active_chat_id or session.chat_id
    active_chat = await Chats.get_chat_by_id(active_chat_id, db=db) if active_chat_id else None
    if active_chat_id and active_chat is None:
        session = Education.update_writing_session_context(
            session.id,
            chat_id=None,
            active_chat_id=None,
            db=db,
        )
        active_chat_id = None

    review_view, effective_due_at = _build_student_review_view(assignment, user.id, db) if assignment else (None, None)
    return UnifiedWritingWorkspaceResponse(
        scope=session.scope,
        owner_role=await _get_education_role(user) or user.role,
        assignment=assignment,
        writing_session=session,
        note=note.model_dump(),
        project=project.model_dump(),
        active_chat_id=active_chat_id,
        source_map=Education.get_provenance_segments(session.id, db=db),
        review=review_view,
        effective_due_at=effective_due_at,
        can_switch_thinking=await _can_switch_thinking(assignment) if assignment else False,
        **_first_read_bypass_status(assignment, session, db),
        conversation_sections=_conversation_sections(session, db),
        discussion_ledger=_discussion_ledger(session, db),
        initial_state=initial_workspace_state(assignment, session, db, getattr(request.app.state, 'MODELS', {})),
    )


@router.get('/writing/{session_id}/process-summary', response_model=WritingProcessSummaryResponse)
async def get_writing_process_summary(
    session: WritingSessionModel = Depends(require_owned_writing_session),
    db: Session = Depends(get_session),
):
    exchanges = collect_clarification_exchanges(await get_prompt_timeline(session, db))
    counts = count_clarifications(exchanges)
    return WritingProcessSummaryResponse(clarification_answered_count=counts['clarification_answered_count'])


@router.delete('/me/writing/personal/{session_id}', response_model=dict)
async def delete_personal_writing(
    session: WritingSessionModel = Depends(require_owned_writing_session),
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    if session.scope != 'personal':
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Invalid writing scope')

    deleted = await Education.delete_personal_writing_session(session.id, user.id, db=db)
    if deleted is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Writing session not found')
    return {'ok': True, **deleted}


@router.get('/me/writing/workspaces', response_model=list[AssignmentWorkspaceListItem])
async def get_student_assignment_workspaces(
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    education_role = await _get_education_role(user)
    if education_role != 'student':
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail='Only students can access writing workspaces',
        )

    assignments = Education.get_assignments_by_student(user.id, db=db)
    items = []

    for assignment in assignments[:MAX_STUDENT_ASSIGNMENTS]:
        session = Education.get_assignment_writing_session(assignment.id, user.id, db=db)
        if session is None:
            items.append(
                AssignmentWorkspaceListItem(
                    project_mode=PROJECT_MODE_ASSIGNMENT_WRITING,
                    assignment=assignment,
                    project_id=None,
                    status='not_started',
                    updated_at=assignment.updated_at,
                )
            )
            continue

        submitted_at = None
        if session.submitted_submission_id:
            submission = Education.get_submission_by_id(session.submitted_submission_id, db=db)
            submitted_at = submission.submitted_at if submission else None

        items.append(
            AssignmentWorkspaceListItem(
                project_mode=PROJECT_MODE_ASSIGNMENT_WRITING,
                assignment=assignment,
                project_id=session.folder_id,
                writing_session_id=session.id,
                status=session.status,
                updated_at=max(assignment.updated_at, session.updated_at),
                submitted_at=submitted_at,
            )
        )

    return sorted(items, key=lambda item: item.updated_at, reverse=True)


@router.post('/writing-sessions/{session_id}/autosave')
async def autosave_writing_session(
    form_data: AutosaveForm,
    session: WritingSessionModel = Depends(require_writable_writing_session),
    db: Session = Depends(get_session),
):
    if session.scope == 'assignment':
        await run_in_threadpool(lock_assignment, session.assignment_id, db)
    session = Education.get_writing_session_by_id(session.id, db=db)
    ensure_writing_session_writable(session, db)
    _ensure_draft_baseline_ready(session, db)
    content = checked_content(form_data.content_json, form_data.content_text, session.id, db)
    await run_in_threadpool(save_writing_document, session, content, db)
    return {'ok': True, 'saved_at': int(time.time())}


@router.post('/writing-sessions/{session_id}/versions')
async def create_writing_version(
    form_data: VersionCreateForm,
    session: WritingSessionModel = Depends(require_writable_writing_session),
    db: Session = Depends(get_session),
):
    _ensure_draft_baseline_ready(session, db)
    content = checked_content(form_data.content_json, form_data.content_text, session.id, db)
    version = Education.insert_version(
        session.id,
        form_data.trigger_type,
        content['json'],
        content['md'],
        db=db,
    )
    Education.touch_writing_session(session.id, db=db)
    return version


@router.post('/writing-sessions/{session_id}/provenance')
async def create_provenance_segments(
    form_data: ProvenanceCreateForm,
    session: WritingSessionModel = Depends(require_writable_writing_session),
    db: Session = Depends(get_session),
):
    _ensure_draft_baseline_ready(session, db)
    if session.draft_baseline_at is None and any(
        segment.source_type == 'declared_draft' for segment in form_data.segments
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Only a submitted first draft can be marked as declared',
        )
    return Education.insert_provenance_segments(
        session.id,
        form_data.segments,
        version_id=form_data.version_id,
        replace_existing=form_data.replace_existing,
        db=db,
    )


def _ensure_draft_baseline_open(session: WritingSessionModel, db: Session) -> None:
    """修订初稿作业尚未确认基线时，可以交初稿或解析初稿文件。"""
    if session.scope != 'assignment':
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Invalid writing scope')
    assignment = _get_assignment_or_404(session.assignment_id, db)
    if not is_revision(assignment.task_mode):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='This assignment does not take a first draft',
        )
    if session.draft_baseline_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='First draft has already been submitted',
            headers={'X-Writing-Error-Code': 'baseline_already_submitted'},
        )


def _ensure_text_import_open(user, session: WritingSessionModel, db: Session) -> None:
    """导入文件/图片:只给作业的学生本人,且只在能往正文里放东西的时候。

    修订初稿作业在交初稿之前(导入结果填进初稿框);从零写作作业在还能改稿时
    (导入结果插进编辑器)。管理员也不能代导入:图片导入要调模型,只算学生自己的。
    """
    if session.owner_user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='Forbidden')
    if session.scope != 'assignment':
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Invalid writing scope')
    assignment = _get_assignment_or_404(session.assignment_id, db)
    ensure_writing_session_writable(session, db)


@router.get('/writing-sessions/{session_id}/pending-draft')
async def get_pending_writing_draft(
    session: WritingSessionModel = Depends(require_owned_writing_session),
    db: Session = Depends(get_session),
):
    return pending_draft(session, db)


@router.put('/writing-sessions/{session_id}/pending-draft')
async def put_pending_writing_draft(
    form_data: PendingDraftForm,
    session: WritingSessionModel = Depends(require_writable_writing_session),
    db: Session = Depends(get_session),
):
    await run_in_threadpool(lock_assignment, session.assignment_id, db)
    session = Education.get_writing_session_by_id(session.id, db=db)
    _ensure_draft_baseline_open(session, db)
    return save_pending_draft(session, form_data, db)


@router.post('/writing-sessions/{session_id}/export/word')
async def export_current_writing_word(
    form_data: WordExportForm,
    session: WritingSessionModel = Depends(require_owned_writing_session),
    db: Session = Depends(get_session),
):
    from open_webui.models.notes import Note
    note = db.get(Note, session.note_id)
    source = (note.data or {}).get('pending_draft') if form_data.pending else (note.data or {}).get('content')
    document = (source or {}).get('content_json' if form_data.pending else 'json')
    if document is None or document != form_data.content_json:
        raise HTTPException(409, 'Save the current draft before downloading.')
    return await run_in_threadpool(word_response, document, session.id, db, f'{note.title}_当前稿')


@router.get('/submissions/{submission_id}/export/word')
async def export_submitted_writing_word(
    submission_id: str,
    expected_version_id: Optional[str] = Query(default=None, min_length=1, max_length=100),
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    submission = _get_submission_or_404(submission_id, db)
    session = _get_workspace_session_or_404(submission.writing_session_id, db)
    if submission.student_id == user.id:
        await ensure_writing_session_access(user, session, db=db)
    else:
        await require_teacher_submission(submission_id, user, db)
    if expected_version_id is not None and expected_version_id != submission.final_version_id:
        raise HTTPException(409, 'The submitted draft has changed. Reload before downloading.')
    version = Education.get_version_by_id(submission.final_version_id, db=db)
    if version is None or version.note_snapshot_json is None:
        raise HTTPException(409, 'This submission has no saved document structure to export.')
    assignment = Education.get_assignment_by_id(submission.assignment_id, db=db)
    student = await Users.get_user_by_id(submission.student_id, db=db)
    if student is None:
        raise HTTPException(404, 'User not found')
    return await run_in_threadpool(word_response, version.note_snapshot_json, session.id, db,
                                  f'{assignment.title}_{student.name}_第{submission.round_no}次提交')


@router.post('/writing-sessions/{session_id}/materials/{material_id}/read')
async def read_writing_images(
    request: Request,
    material_id: str,
    block_id: str,
    user=Depends(get_verified_user),
    session: WritingSessionModel = Depends(require_writable_writing_session),
    db: Session = Depends(get_session),
):
    from open_webui.models.writing_materials import MaterialBlock
    from open_webui.services.education.materials import ParsedDocument, read_visuals
    if not image_reading_enabled(session, db):
        raise HTTPException(403, IMAGE_READING_DISABLED)
    row = db.get(WritingMaterial, material_id)
    if row is None or row.writing_session_id != session.id:
        raise HTTPException(404, 'Material not found')
    parsed = ParsedDocument(blocks=[MaterialBlock.model_validate(b) for b in row.data['blocks'] if b['image'] and b['id'] == block_id])
    if not parsed.blocks:
        raise HTTPException(404, 'Material image not found')
    for block in parsed.blocks:
        parsed.images[block.id] = await run_in_threadpool(read_asset, row, block.id + '.jpg')
    db.commit()
    model_id = await read_visuals(parsed, request, user, enabled=True)
    await run_in_threadpool(lock_assignment, session.assignment_id, db)
    ensure_writing_session_writable(session, db)
    if not image_reading_enabled(session, db):
        raise HTTPException(403, IMAGE_READING_DISABLED)
    # A new recognition is a new immutable evidence record; existing versions keep their resource.
    import copy
    from open_webui.services.education.writing_document import walk_document
    identifier = str(uuid.uuid4())
    data = copy.deepcopy(row.data)
    data['model_id'] = model_id
    recognized = {b.id: b.model_dump() for b in parsed.blocks}
    data['blocks'] = [recognized.get(b['id'], b) for b in data['blocks']]
    data['origin_id'] = data.get('origin_id', row.id)
    for node in walk_document(data['document']):
        if node['type'].startswith('writing'):
            node['attrs']['materialId'] = identifier
            if node['type'] == 'writingImage' and node['attrs']['blockId'] in recognized:
                node['attrs']['transcription'] = recognized[node['attrs']['blockId']]['text']
    db.add(WritingMaterial(id=identifier, writing_session_id=session.id, filename=row.filename,
                          bundle_path=row.bundle_path, data=data, active=False, created_at=int(time.time())))
    db.commit()
    return {'material_id': identifier, 'blocks': list(recognized.values())}


@router.post('/writing-sessions/{session_id}/import/document')
async def extract_import_document(
    request: Request,
    file: UploadFile = File(...),
    user=Depends(get_verified_user),
    session: WritingSessionModel = Depends(require_owned_writing_session),
    db: Session = Depends(get_session),
):
    """保存 Word/PDF 原件与独立附件，返回正文和读取报告；确认前不进入 AI 上下文。"""
    _ensure_text_import_open(user, session, db)
    # 多读 1 字节,超限时不必把整个大文件读进内存。
    data = await file.read(MATERIAL_MAX_BYTES + 1)
    db.commit()
    try:
        return await import_material_document(file.filename or '', data, session, request, user, db)
    except DraftFileError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err


@router.get('/writing-sessions/{session_id}/materials')
async def get_writing_materials(
    session: WritingSessionModel = Depends(require_owned_writing_session),
    db: Session = Depends(get_session),
):
    return snapshot_materials(session.id, db)


@router.post('/writing-sessions/{session_id}/materials')
async def attach_writing_materials(
    form_data: MaterialAttachForm,
    user=Depends(get_verified_user),
    session: WritingSessionModel = Depends(require_writable_writing_session),
    db: Session = Depends(get_session),
):
    await run_in_threadpool(lock_assignment, session.assignment_id, db)
    session = Education.get_writing_session_by_id(session.id, db=db)
    _ensure_text_import_open(user, session, db)
    if is_revision(_get_assignment_or_404(session.assignment_id, db).task_mode) and session.draft_baseline_at is None:
        raise HTTPException(400, 'Confirm materials with your first draft')
    confirm_materials(session.id, form_data.materials, db, replace=form_data.replace)
    db.commit()
    return snapshot_materials(session.id, db)


@router.get('/writing-materials/{material_id}/assets/{asset}')
async def get_writing_material_asset(
    material_id: str,
    asset: str,
    submission_id: Optional[str] = None,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    row = db.get(WritingMaterial, material_id)
    if row is None:
        raise HTTPException(404, 'Material not found')
    session = _get_workspace_session_or_404(row.writing_session_id, db)
    if submission_id:
        submission = _get_submission_or_404(submission_id, db)
        if submission.student_id == user.id:
            await ensure_writing_session_access(user, session, db=db)
        else:
            await require_teacher_submission(submission_id, user, db)
        if submission.writing_session_id != session.id or material_id not in {
            m['id'] for m in submission.stats_json.get('materials', [])
        }:
            raise HTTPException(404, 'Material not found in this submission')
    else:
        _ensure_workspace_session_owner(user, session)
        await ensure_writing_session_access(user, session, db=db)
    if asset == 'derived.pdf':
        raise HTTPException(404, 'Material asset not found')
    data = await run_in_threadpool(read_asset, row, asset)
    from urllib.parse import quote
    return Response(data, media_type='application/octet-stream' if asset == 'original' else 'image/jpeg',
                    headers={'Content-Disposition': f'attachment; filename*=UTF-8\'\'{quote(row.filename if asset == "original" else asset)}',
                             'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})


@router.post('/writing-sessions/{session_id}/import/images')
async def extract_import_images(
    request: Request,
    files: list[UploadFile] = File(...),
    purpose: Literal['photo_to_text', 'reference'] = Form(...),
    user=Depends(get_verified_user),
    session: WritingSessionModel = Depends(require_owned_writing_session),
    db: Session = Depends(get_session),
):
    """Explicit upload intent determines whether photos become prose or remain images."""
    from open_webui.services.education.materials import (
        ensure_photo_transcription_enabled,
        prepare_photo_transcriptions,
        prepare_import_document,
    )

    _ensure_text_import_open(user, session, db)
    if purpose == 'photo_to_text':
        ensure_photo_transcription_enabled(session, db)
    db.commit()
    if not files or len(files) > DRAFT_IMAGE_MAX_COUNT:
        raise HTTPException(400, 'Upload at most 8 images at a time')
    uploads = []
    total = 0
    try:
        for file in files:
            data = await file.read(DRAFT_IMAGE_MAX_BYTES + 1)
            if len(data) > DRAFT_IMAGE_MAX_BYTES:
                raise DraftImageError('Each image must be 10 MB or smaller')
            total += len(data)
            if total > DRAFT_IMAGE_TOTAL_MAX_BYTES:
                raise DraftImageError('The images add up to more than 30 MB')
            uploads.append((file.filename or 'image.jpg', data))
        await prepare_draft_images([data for _, data in uploads])
        import asyncio
        semaphore = asyncio.Semaphore(4)
        async def prepare(upload):
            async with semaphore:
                name, data = upload
                return await prepare_import_document(name, data, request, user, enabled=False)

        prepared = (
            await prepare_photo_transcriptions(uploads, request, user)
            if purpose == 'photo_to_text'
            else await asyncio.gather(*(prepare(upload) for upload in uploads))
        )
        results = []
        for (name, data), document in zip(uploads, prepared):
            results.append(
                await import_material_document(
                    name, data, session, request, user, db, prepared=document, purpose=purpose
                )
            )
    except (DraftImageError, DraftFileError) as error:
        raise HTTPException(400, str(error)) from error
    return {
        'text': '\n\n'.join(item['text'] for item in results).strip(),
        'content_json': {'type': 'doc', 'content': [n for item in results for n in item['content_json']['content']]},
        'materials': [item['material'] for item in results],
    }


@router.post('/writing-sessions/{session_id}/draft-baseline', response_model=WritingSessionModel)
async def submit_draft_baseline(
    form_data: DraftBaselineForm,
    session: WritingSessionModel = Depends(require_writable_writing_session),
    db: Session = Depends(get_session),
):
    """修订初稿作业:冻结课外写好的初稿为修改起点,同时成为编辑器的初始正文。"""
    assignment = await run_in_threadpool(lock_assignment, session.assignment_id, db)
    _ensure_draft_baseline_open(session, db)

    content = checked_content(form_data.content_json, form_data.text, session.id, db)
    from open_webui.models.notes import Note
    pending = (db.get(Note, session.note_id).data or {}).get('pending_draft')
    if pending is not None and (pending['revision'] != form_data.expected_draft_revision or pending['content_json'] != content['json']):
        raise HTTPException(
            409,
            'This draft changed in another window. Reload before saving.',
            headers={'X-Writing-Error-Code': 'draft_revision_conflict'},
        )
    if len(''.join(content['md'].split())) < max(1, assignment.draft_min_chars):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='First draft is too short',
        )
    try:
        confirm_materials(session.id, form_data.materials, db, replace=True)
        activate_document(content['json'], session.id, db)
        updated = Education.set_draft_baseline(session.id, content['md'], content, db=db)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(err)) from err
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='First draft has already been submitted',
            headers={'X-Writing-Error-Code': 'baseline_already_submitted'},
        )
    return updated


@router.delete('/writing-sessions/{session_id}/draft-baseline', response_model=WritingSessionModel)
async def reset_draft_baseline(
    request: Request,
    session: WritingSessionModel = Depends(require_writable_writing_session),
    db: Session = Depends(get_session),
):
    """撤回初稿重新开始:基线、正文、写作过程和本作业的对话全部删掉,不留痕。

    只在从没提交过时可以；交过一次（含退回重交）基线就锁定。
    """
    if session.scope != 'assignment':
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Invalid writing scope')
    updated = Education.reset_draft_baseline(session.id, db=db)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='First draft can no longer be withdrawn',
        )

    # 基线已提交清空,对话走异步表接口另开连接删;生成中的回复先停掉。
    for chat in await Chats.get_chats_by_folder_id_and_user_id(
        session.folder_id, session.owner_user_id, skip=0, limit=None
    ):
        await stop_item_tasks(request.app.state.redis, chat.id)
    await Chats.delete_chats_by_user_id_and_folder_id(session.owner_user_id, session.folder_id)
    return updated


def _get_revise_draft_session(session: WritingSessionModel, db: Session):
    """第一次通读和修改清单只属于已交初稿的修订初稿作业。"""
    if session.scope != 'assignment':
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Invalid writing scope')
    assignment = _get_assignment_or_404(session.assignment_id, db)
    if not is_revision(assignment.task_mode):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='This assignment has no revision list',
        )
    _ensure_draft_baseline_ready(session, db)
    return assignment


@router.post('/writing-sessions/{session_id}/operations')
async def create_editor_operations(
    form_data: EditorOperationCreateForm,
    session: WritingSessionModel = Depends(require_writable_writing_session),
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    _ensure_draft_baseline_ready(session, db)
    return Education.insert_editor_operations(
        session.id,
        user.id,
        form_data.operations,
        db=db,
    )


@router.post('/writing-sessions/{session_id}/chat/messages/{message_id}')
async def upsert_writing_chat_message(
    message_id: str,
    form_data: ChatMessageUpsertForm,
    session: WritingSessionModel = Depends(require_writable_writing_session),
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    _ensure_draft_baseline_ready(session, db)
    active_chat_id = session.active_chat_id or session.chat_id
    if active_chat_id is None:
        prompt_preview = (form_data.message or {}).get('content', '')[:50].strip() or 'New Chat'
        chat = await Chats.insert_new_chat(
            str(uuid.uuid4()),
            user.id,
            ChatForm(
                chat={
                    'title': prompt_preview,
                    'models': [],
                    'params': {},
                    'history': {'messages': {}, 'currentId': None},
                    'messages': [],
                },
                folder_id=session.folder_id,
            ),
            db=db,
        )
        session = Education.update_writing_session_context(
            session.id,
            chat_id=chat.id,
            active_chat_id=chat.id,
            db=db,
        )
        active_chat_id = chat.id

    # Current signature is (id, message_id, message) — no db kwarg.
    chat = await Chats.upsert_message_to_chat_by_id_and_message_id(
        active_chat_id,
        message_id,
        form_data.message,
    )
    if chat is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Failed to upsert chat message',
        )
    return {'ok': True}


def _writable_discussion_ledger_chat(session, user, db: Session):
    """台账只属于作业会话：先做归属、作业锁与可写校验，再取出唯一的 Chat。"""
    if session.scope != 'assignment':
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail='Discussion ledger needs an assignment'
        )
    assignment = _get_assignment_or_404(session.assignment_id, db)
    _ensure_assignment_access(user, assignment, db)
    lock_assignment(assignment.id, db)
    session = _get_workspace_session_or_404(session.id, db)
    ensure_writing_session_writable(session, db)
    chat = _discussion_ledger_chat(session, db)
    if chat is None or chat.folder_id != session.folder_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='Start the assignment conversation before recording discussion items',
        )
    return chat


def _ledger_response(chat, items) -> dict:
    from open_webui.services.education.discussion_ledger import normalized_ledger, with_ledger

    chat.meta = with_ledger(chat, items)
    return {'discussion_ledger': normalized_ledger(chat)}


@router.get('/writing-sessions/{session_id}/discussion-ledger')
async def get_discussion_ledger(
    session: WritingSessionModel = Depends(require_owned_writing_session),
    db: Session = Depends(get_session),
):
    return {'discussion_ledger': _discussion_ledger(session, db)}


@router.post('/writing-sessions/{session_id}/discussion-ledger')
async def create_discussion_ledger_item(
    form_data: DiscussionLedgerItemForm,
    session: WritingSessionModel = Depends(require_owned_writing_session),
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    from open_webui.services.education.discussion_ledger import add_item

    chat = _writable_discussion_ledger_chat(session, user, db)
    _, items = add_item(chat, form_data.summary, form_data.note, form_data.source)
    response = _ledger_response(chat, items)
    db.commit()
    return response


@router.patch('/writing-sessions/{session_id}/discussion-ledger/{item_id}')
async def update_discussion_ledger_item(
    item_id: str,
    form_data: DiscussionLedgerUpdateForm,
    session: WritingSessionModel = Depends(require_owned_writing_session),
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    from open_webui.services.education.discussion_ledger import update_item

    chat = _writable_discussion_ledger_chat(session, user, db)
    _, items = update_item(chat, item_id, form_data.status, form_data.note)
    response = _ledger_response(chat, items)
    db.commit()
    return response


@router.delete('/writing-sessions/{session_id}/discussion-ledger/{item_id}')
async def delete_discussion_ledger_item(
    item_id: str,
    session: WritingSessionModel = Depends(require_owned_writing_session),
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    from open_webui.services.education.discussion_ledger import delete_item

    chat = _writable_discussion_ledger_chat(session, user, db)
    items = delete_item(chat, item_id)
    response = _ledger_response(chat, items)
    db.commit()
    return response


@router.post('/writing-sessions/{session_id}/conversation-sections')
async def create_conversation_section(
    session: WritingSessionModel = Depends(require_owned_writing_session),
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    """Open a new section in the single assignment conversation.

    Nothing is deleted or rewritten: the marker only records where the model-facing
    context starts, and every historical message stays readable.
    """
    from open_webui.models.chats import Chat
    from open_webui.services.education.conversation_sections import (
        append_section,
        normalized_sections,
        with_section,
    )

    if session.scope != 'assignment':
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Conversation sections need an assignment')
    assignment = _get_assignment_or_404(session.assignment_id, db)
    _ensure_assignment_access(user, assignment, db)
    # 只有修订作业的聊天链路按界标裁剪上下文；其他作业写入界标不会改变任何模型上下文。
    if not is_revision(assignment.task_mode):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='Conversation sections are only available on revision assignments',
        )
    lock_assignment(assignment.id, db)
    session = _get_workspace_session_or_404(session.id, db)
    ensure_writing_session_writable(session, db)
    chat_id = session.active_chat_id or session.chat_id
    chat = db.get(Chat, chat_id) if chat_id else None
    if chat is None or chat.user_id != session.owner_user_id or chat.folder_id != session.folder_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='Start the assignment conversation before opening a new section',
        )
    section = append_section(chat, db)
    chat.meta = with_section(chat, section)
    db.commit()
    db.refresh(chat)
    return {'section': section, 'sections': normalized_sections(chat)}


def _challenge_unresolved(challenge_session) -> list:
    closing = challenge_session.closing_summary_json
    return list(closing.unresolved or []) if closing else []


def _challenge_detail(challenge_session, db: Session) -> ChallengeSessionDetail:
    return ChallengeSessionDetail(
        session=challenge_session,
        turns=Education.get_challenge_turns(challenge_session.id, db=db),
    )


def _get_challenge_session_or_404(session_id: str, db: Session):
    challenge_session = Education.get_challenge_session_by_id(session_id, db=db)
    if challenge_session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Challenge not found')
    return challenge_session


def _ensure_challenge_owner(user, challenge_session):
    if user.role != 'admin' and challenge_session.student_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='Forbidden')


def _ensure_student_challenge_access(user, assignment, db: Session):
    role = _ensure_assignment_access(user, assignment, db)
    if role not in ('student', 'admin'):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail='Only students take the pre-submission challenge',
        )


@router.post(
    '/assignments/{assignment_id}/challenge/start',
    response_model=ChallengeSessionDetail,
)
async def start_assignment_challenge(
    request: Request,
    assignment_id: str,
    form_data: ChallengeStartForm,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    assignment = _get_assignment_or_404(assignment_id, db)
    _ensure_student_challenge_access(user, assignment, db)

    session = _get_workspace_session_or_404(form_data.writing_session_id, db)
    if session.scope != 'assignment' or session.assignment_id != assignment.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Mismatched session')
    _ensure_workspace_session_owner(user, session)
    ensure_writing_session_writable(session, db)

    try:
        challenge_session, _ = await start_challenge(request, user, assignment, session, form_data.model, db)
    except ChallengeError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error

    return _challenge_detail(challenge_session, db)


@router.get('/assignments/{assignment_id}/challenge/current')
async def get_current_assignment_challenge(
    assignment_id: str,
    writing_session_id: str = Query(...),
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    """恢复本轮未完成的质疑。刷新页面不该把学生已经答过的回合弄丢。"""

    assignment = _get_assignment_or_404(assignment_id, db)
    _ensure_student_challenge_access(user, assignment, db)

    session = _get_workspace_session_or_404(writing_session_id, db)
    if session.scope != 'assignment' or session.assignment_id != assignment.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Mismatched session')
    _ensure_workspace_session_owner(user, session)

    return current_challenge(assignment, session, db)


@router.post(
    '/assignments/{assignment_id}/challenge/skip',
    response_model=ChallengeSessionDetail,
)
async def skip_assignment_challenge_before_start(
    assignment_id: str,
    form_data: ChallengeSkipBeforeStartForm,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    """学生在契约页没点「开始」就跳过。

    没有 session 可标记，所以这里直接落一条 skipped。不落的话，连开都不开的那批
    学生在质疑维度上完全空白，而那恰恰是最该被教师看到的信号。
    """

    assignment = _get_assignment_or_404(assignment_id, db)
    _ensure_student_challenge_access(user, assignment, db)

    session = _get_workspace_session_or_404(form_data.writing_session_id, db)
    if session.scope != 'assignment' or session.assignment_id != assignment.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Mismatched session')
    _ensure_workspace_session_owner(user, session)
    ensure_writing_session_writable(session, db)

    try:
        challenge_session = skip_challenge_before_start(assignment, session, db)
    except ChallengeError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error

    return _challenge_detail(challenge_session, db)


@router.post('/challenge/{session_id}/respond', response_model=ChallengeSessionDetail)
async def respond_to_challenge(
    request: Request,
    session_id: str,
    form_data: ChallengeRespondForm,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    challenge_session = _get_challenge_session_or_404(session_id, db)
    _ensure_challenge_owner(user, challenge_session)
    assignment = _get_assignment_or_404(challenge_session.assignment_id, db)
    ensure_writing_session_writable(_get_workspace_session_or_404(challenge_session.writing_session_id, db), db)

    try:
        result = await submit_challenge_response(
            request,
            user,
            assignment,
            challenge_session,
            form_data.turn_no,
            form_data.response_text,
            form_data.model,
            db,
        )
    except ChallengeError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error

    return _challenge_detail(result['session'], db)


@router.post('/challenge/{session_id}/skip', response_model=ChallengeSessionDetail)
async def skip_assignment_challenge(
    session_id: str,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    """允许跳过,但跳过留痕。

    强制不可跳过只会逼出敷衍答案,还会制造对立情绪;教师看得到谁跳了,
    社会压力比系统锁管用。
    """

    challenge_session = _get_challenge_session_or_404(session_id, db)
    _ensure_challenge_owner(user, challenge_session)
    ensure_writing_session_writable(_get_workspace_session_or_404(challenge_session.writing_session_id, db), db)
    if challenge_session.status != 'in_progress':
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Challenge is already finished',
        )

    updated = Education.skip_challenge_session(challenge_session.id, db=db)
    return _challenge_detail(updated, db)


@router.patch('/challenge/{session_id}/checklist', response_model=ChallengeSessionDetail)
async def update_challenge_checklist(
    session_id: str,
    form_data: ChallengeChecklistForm,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    challenge_session = _get_challenge_session_or_404(session_id, db)
    _ensure_challenge_owner(user, challenge_session)
    ensure_writing_session_writable(_get_workspace_session_or_404(challenge_session.writing_session_id, db), db)
    if challenge_session.status != 'completed':
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Checklist is available after the challenge closes',
        )

    updated = Education.update_challenge_checklist(challenge_session.id, form_data.checked_indexes, db=db)
    return _challenge_detail(updated, db)


@router.get('/submissions/{submission_id}/challenge')
async def get_submission_challenge(
    submission_id: str,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    """教师读这一轮的质疑往来。本轮没做过质疑就返回 null。"""

    submission = _get_submission_or_404(submission_id, db)
    assignment = _get_assignment_or_404(submission.assignment_id, db)
    _ensure_assignment_access(user, assignment, db, require_teacher=True)

    frozen = (submission.stats_json or {}).get('challenge') or {}
    challenge_id = frozen.get('session_id')
    if not challenge_id:
        return None
    challenge_session = Education.get_challenge_session_by_id(challenge_id, db=db)
    if challenge_session is None:
        return None
    detail = _challenge_detail(challenge_session, db)
    detail.revision = frozen.get('revision')
    return detail


@router.post('/assignments/{assignment_id}/submit')
async def submit_assignment(
    assignment_id: str,
    form_data: SubmissionCreateForm,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    # Finish asynchronous reads before taking a write lock. SQLite writers may
    # need this event loop to commit while another connection waits for the lock.
    assignment = _get_assignment_or_404(assignment_id, db)
    _ensure_assignment_access(user, assignment, db)
    session = _get_workspace_session_or_404(form_data.writing_session_id, db)
    _ensure_workspace_session_owner(user, session)
    if session.assignment_id != assignment.id:
        raise HTTPException(400, 'Mismatched session')
    prompt_timeline = await get_prompt_timeline(session, db)
    coaching_styles_enabled = await Config.get('education.enable_coaching_styles')
    coaching_prompt = await _get_coaching_prompt(assignment.coaching_style)
    ai_policy = await get_ai_step_policy()
    challenge_turn_prompt = await _get_challenge_prompt('turn')
    challenge_closing_prompt = await _get_challenge_prompt('closing')

    def persist_submission():
        nonlocal prompt_timeline
        first_read_bypass = None
        assignment = lock_assignment(assignment_id, db)
        if assignment and assignment.task_mode == 'revise_argument':
            from open_webui.models.teaching_trials import TeachingCall
            completed_ids = {row.id for row in db.query(TeachingCall).filter_by(session_id=form_data.writing_session_id, status='ready').all()}
            prompt_timeline = [message for message in prompt_timeline if message.get('role') != 'assistant'
                or not (message.get('education_context') or {}).get('call_id')
                or message['education_context']['call_id'] in completed_ids]
        if assignment is None:
            raise HTTPException(404, 'Assignment not found')
        if assignment.config_revision != form_data.expected_config_revision:
            raise HTTPException(409, 'Assignment settings changed; review the questions before submitting')
        role = _ensure_assignment_access(user, assignment, db)
        if role not in ('student', 'admin'):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail='Only students can submit assignments',
            )
        session = _get_workspace_session_or_404(form_data.writing_session_id, db)
        if session.scope != 'assignment':
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Invalid writing scope')
        if session.assignment_id != assignment.id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Mismatched session')
        _ensure_workspace_session_owner(user, session)
        ensure_writing_session_writable(session, db)
        _ensure_draft_baseline_ready(session, db)

        if is_revision(assignment.task_mode):
            from open_webui.models.education_types import RevisionReading
            from open_webui.services.education.revision_reading import first_read_platform_failure

            completed = db.query(RevisionReading.id).filter_by(
                writing_session_id=session.id, purpose='first_read', status='ready'
            ).first()
            if completed is None:
                # 正常作业必须先完成初读。只有存在可证的平台侧初读失败、且学生显式确认时才放行；
                # 客户端单方面传 allow_without_first_read=True 而没有平台故障证据，一律仍然拒绝。
                if form_data.allow_without_first_read:
                    first_read_bypass = first_read_platform_failure(session.id, db)
                if first_read_bypass is None:
                    raise HTTPException(
                        409,
                        '当前没有可证明的平台初读故障，不能跳过初读直接提交。'
                        if form_data.allow_without_first_read
                        else '请先完成 AI 初读，再提交作业。',
                    )

        # 修订初稿作业不问「用了 AI 吗」:首轮通读是平台替学生发起的,一定用了。
        # 让学生自报只会多一个和对话记录矛盾的口子,所以这里一律记为用了,不看客户端。
        ai_used = True if is_revision(assignment.task_mode) else form_data.ai_used

        # 反思答案对着作业「此刻」的题目校验;教师中途改题,已交的反思存的是当时的快照。
        try:
            reflection_record = build_reflection_record(
                assignment.reflection_questions,
                ai_used,
                form_data.reflection_answers,
            )
        except ValueError as err:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err
        current_submission = Education.get_current_submission(assignment.id, session.owner_user_id, db=db)
        current_review = (
            Education.get_submission_review_by_submission_id(current_submission.id, db=db)
            if current_submission is not None
            else None
        )

        # 截止时间按会话归属人算:管理员代提交时不应套用管理员自己的轮次。
        effective_due_at = _get_effective_due_at(assignment, session.owner_user_id, db)

        previous_round_submission = None
        if current_submission is not None:
            if current_review is not None and current_review.review_status == 'returned':
                previous_round_submission = current_submission
            elif current_submission.round_no > 1:
                previous_round_submission = next(
                    (
                        item
                        for item in Education.get_submission_rounds(assignment.id, session.owner_user_id, db=db)
                        if item.round_no == current_submission.round_no - 1
                    ),
                    None,
                )

        stored_note = db.get(Note, session.note_id)
        if stored_note is None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail='Writing note is missing')
        content = checked_content(form_data.final_content_json, form_data.final_content_text, session.id, db)
        activate_document(content['json'], session.id, db)
        form_data.final_content_json = content['json']
        form_data.final_content_text = content['md']
        stored_note.data = {
            **(sanitize_note_data(stored_note.data) or {}),
            'content': {
                'json': form_data.final_content_json,
                'html': form_data.final_content_html,
                'md': form_data.final_content_text,
            },
        }
        stored_note.updated_at = int(time.time_ns())

        final_version = Education.insert_version(
            session.id,
            'submit',
            form_data.final_content_json,
            form_data.final_content_text,
            commit=False,
            db=db,
        )
        versions = Education.get_submission_window_versions(
            session.id,
            final_version.id,
            previous_final_version_id=(
                previous_round_submission.final_version_id if previous_round_submission is not None else None
            ),
            db=db,
        )
        version_count = Education.count_versions(session.id, db=db)
        provenance_segments = Education.get_provenance_segments(session.id, db=db)
        normalized_segments = [NormalizedSegment(segment) for segment in provenance_segments]
        source_map_highlights = build_source_map_highlights(
            form_data.final_content_text,
            normalized_segments,
        )
        segments = (
            source_map_highlights
            if source_map_highlights is not None
            else filter_segments_for_final_text(form_data.final_content_text, normalized_segments)
        )
        prompt_count = len([message for message in prompt_timeline if is_student_prompt(message)])
        if source_map_highlights is not None:
            stats = compute_stats_from_highlights(
                form_data.final_content_text,
                source_map_highlights,
                prompt_count=prompt_count,
                version_count=version_count,
            )
        else:
            stats = compute_stats(
                form_data.final_content_text,
                segments,
                prompt_count=prompt_count,
                version_count=version_count,
            )
        stats['data_completeness'] = form_data.data_completeness.model_dump()
        # 档位的措辞管理员随时可改，所以把这一轮实际生效的原文一起冻进本轮记录。
        # 管理员关了辅导风格时这一轮没有档位生效，记为空。
        coaching_enabled = not is_revision(assignment.task_mode) and bool(coaching_styles_enabled)
        stats['coaching'] = {
            'style': assignment.coaching_style if coaching_enabled else None,
            'prompt': (coaching_prompt if coaching_enabled else ''),
            'task_mode': assignment.task_mode,
            'task_prompt': assignment.teaching_config['prompt'],
            # 辅导对话的思考档位：管理员的下放方式与默认随时可改，这一轮按提交时生效的冻存。
            # 学生可开关时每条回复实际用的档位另记在回复上（对话时间线的 thinking_level）。
            'thinking': resolve_coaching_thinking(ai_policy, assignment.model_params).model_dump(),
        }
        if assignment.task_mode == 'revise_argument':
            # A submitted round may span versions. Its actual prompts/thinking
            # live in teaching_evidence, never in one misleading "last" snapshot.
            stats['coaching']['task_prompt'] = ''
            stats['coaching']['thinking'] = None
        # 质疑措辞同理，管理员随时可改，已交的这一轮不能跟着变。
        challenge_round_no = Education.resolve_next_submission_round_no(assignment.id, session.owner_user_id, db=db)
        challenge_session = Education.get_challenge_session_for_round(session.id, challenge_round_no, db=db)
        if challenge_session is None:
            stats['challenge'] = {'enabled': assignment.challenge_enabled, 'status': None}
        else:
            answered = [
                turn
                for turn in Education.get_challenge_turns(challenge_session.id, db=db)
                if turn.response_text is not None
            ]

            # 被质疑的那几处 vs 这次交上来的正文：教师最想知道的是「被问住之后动没动那句话」。
            challenge_turns = Education.get_challenge_turns(challenge_session.id, db=db)
            stats['challenge'] = {
                'enabled': assignment.challenge_enabled,
                'session_id': challenge_session.id,
                'status': challenge_session.status,
                'planned_rounds': challenge_session.planned_rounds,
                'answered_rounds': len(answered),
                'focus_keys': list(challenge_session.focus_keys or []),
                # 画像层与班级聚合都只读 stats_json，不回读原始表，所以未解决条数和
                # 它们的维度归属都在这里算好。归属不上的条目照样给学生看，只是不进
                # 班级那张按维度统计的表——不硬塞给某个维度。
                'unresolved_count': len(_challenge_unresolved(challenge_session)),
                'unresolved_items': [
                    {'text': item.text, 'focus_key': item.focus_key}
                    for item in _challenge_unresolved(challenge_session)
                ],
                'revision': summarize_post_challenge_revision(
                    challenge_turns,
                    form_data.final_content_text,
                ),
                'turn_prompt': challenge_turn_prompt,
                'closing_prompt': challenge_closing_prompt,
                # 这一轮试读实际用过的模型（各轮质疑与收尾，按出现先后去重）。
                'models': list(
                    dict.fromkeys(
                        model_id
                        for model_id in [
                            *(turn.model_id for turn in challenge_turns),
                            challenge_session.closing_model_id,
                        ]
                        if model_id
                    )
                ),
            }
        stats['assignment_config'] = assignment.model_dump(mode='json')
        stats['materials'] = snapshot_materials(session.id, db)
        stats['draft_baseline_json'] = ((stored_note.data or {}).get('baseline') or {}).get('json')
        stats['prompt_timeline'] = [
            message
            for message in prompt_timeline
            if message.get('role') != 'assistant' or message.get('content') or message.get('output')
        ]
        stats['chat_contexts'] = [
            {'message_id': message['id'], **message['education_context']}
            for message in prompt_timeline
            if message.get('education_context')
        ]
        if is_revision(assignment.task_mode):
            from open_webui.services.education.revision_reading import reading_records, published_return_feedback

            stats['revision_readings'] = reading_records(session.id, db, completed_only=True)
            if first_read_bypass:
                # 如实冻结：这一轮没有初读，责任在平台，不在学生。
                stats['first_read_bypass'] = {
                    'reason': first_read_bypass['reason'],
                    'not_student_fault': True,
                    'reading_id': first_read_bypass['reading_id'],
                }
            if assignment.task_mode == 'revise_argument':
                from open_webui.services.education.teaching_runtime import frozen_evidence
                stats['teaching_evidence'] = frozen_evidence(session.id, db)
            stats['returned_feedback'] = published_return_feedback(session, db)
        reflection = Education.insert_micro_reflection(
            assignment.id,
            session.owner_user_id,
            session.id,
            ai_used,
            reflection_record,
            commit=False,
            db=db,
        )
        try:
            submission = Education.insert_submission(
                assignment.id,
                session.owner_user_id,
                session.id,
                final_version.id,
                stats,
                reflection.id,
                commit=False,
                db=db,
            )
            evidence = capture_profile_evidence(
                submission=submission,
                assignment=assignment,
                writing_session=session,
                final_version=final_version,
                reflection=reflection,
                versions=versions,
                provenance_segments=provenance_segments,
                operations=Education.get_editor_operations(session.id, db=db),
                prompt_timeline=prompt_timeline,
                effective_due_at=effective_due_at,
                previous_submission=previous_round_submission,
                db=db,
            )
            _, analysis_payload = project_profile_evidence(
                evidence,
                None,
                db,
                commit=False,
            )
            Education.upsert_analysis_result(
                session.id,
                'submission_analysis',
                analysis_payload,
                submission_id=submission.id,
                commit=False,
                db=db,
            )
            refresh_student_profile_aggregates(
                submission.student_id,
                PROFILE_METRIC_VERSION,
                db,
                commit=False,
            )
            db.commit()
        except SubmissionAlreadyReviewedError:
            db.rollback()
            # 上面已提前拦过一次,这里兜住「批改与提交并发」的窄窗口。
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail='Submission has already been reviewed',
            )
        except IntegrityError:
            db.rollback()
            # 唯一约束 (assignment_id, student_id, round_no):同一轮已被并发请求写入。
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail='A submission for this round is already being processed',
            )
        except Exception:
            db.rollback()
            raise
        return assignment, submission, final_version

    assignment, submission, final_version = await run_in_threadpool(persist_submission)
    await _send_education_notifications(
        [assignment.teacher_id],
        'submission_created',
        {
            'assignment_id': assignment.id,
            'assignment_title': assignment.title,
            'submission_id': submission.id,
            'student_id': user.id,
            'student_name': user.name,
            'round_no': submission.round_no,
        },
        db,
    )
    return {'submission_id': submission.id, 'final_version_id': final_version.id}


@router.get(
    '/assignments/{assignment_id}/me/submissions',
    response_model=MyAssignmentSubmissionsResponse,
)
async def get_my_assignment_submissions(
    assignment_id: str,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    assignment = _get_assignment_or_404(assignment_id, db)
    role = _ensure_assignment_access(user, assignment, db)
    if role != 'student':
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail='Only students can view their own submission history',
        )

    submissions = sorted(
        Education.get_submission_rounds(assignment.id, user.id, db=db),
        key=lambda submission: submission.round_no,
    )

    rounds = []
    for submission in submissions:
        version = Education.get_version_by_id(submission.final_version_id, db=db)
        review = Education.get_submission_review_by_submission_id(submission.id, db=db)
        scoring = review_scoring_assignment(assignment, review)
        rounds.append(
            MySubmissionRound(
                submission_id=submission.id,
                final_version_id=submission.final_version_id,
                round_no=submission.round_no,
                is_current=submission.is_current,
                submitted_at=submission.submitted_at,
                timing=get_submission_timing(submission.id, db),
                score_max=scoring.score_max,
                rubric_schema=scoring.rubric_schema,
                content=MySubmissionRoundContent(
                    content_json=version.note_snapshot_json if version else None,
                    content_text=(version.note_snapshot_text if version else '') or '',
                ),
                review=(
                    MySubmissionRoundReview(
                        review_status=review.review_status,
                        score=review.score if review.review_status == 'reviewed' else None,
                        rubric=review.rubric_scores if review.review_status == 'reviewed' else None,
                        overall_comment=review.overall_comment if review.review_status == 'reviewed' else None,
                        returned_comment=review.returned_comment if review.review_status == 'returned' else None,
                        resubmit_due_at=review.resubmit_due_at,
                        reviewed_at=review.reviewed_at,
                    )
                    if review is not None
                    else None
                ),
            )
        )

    return MyAssignmentSubmissionsResponse(assignment_id=assignment.id, rounds=rounds)


@router.get('/teacher/submissions/{submission_id}', response_model=SubmissionDetailResponse)
async def get_submission_detail(
    scope: TeacherSubmissionScope = Depends(require_teacher_submission),
    db: Session = Depends(get_session),
):
    submission, assignment = scope
    session = _get_workspace_session_or_404(submission.writing_session_id, db)
    versions = Education.get_versions(session.id, db=db)
    analysis = await get_materialized_submission_analysis(submission, session, db)
    reflection = Education.get_micro_reflection_by_id(submission.micro_reflection_id, db=db)
    review = Education.get_submission_review_by_submission_id(submission.id, db=db)
    evidence = _get_submission_evidence_or_409(submission, db)
    prompt_timeline = submission.stats_json.get('prompt_timeline')
    if prompt_timeline is None:
        prompt_timeline = [message.model_dump() for message in evidence.evidence_json.conversation]
    provenance_segments = [
        ProvenanceSegmentModel.model_validate({**segment.model_dump(), 'writing_session_id': session.id})
        for segment in evidence.evidence_json.provenance
    ]
    grading = review_scoring_assignment(assignment, review)
    review = review_for_scoring(review, grading)
    assignment = build_review_assignment(grading, evidence.evidence_json)
    student = await Users.get_user_by_id(submission.student_id, db=db)
    note = await Notes.get_note_by_id(session.note_id, db=db)
    if note is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail='Writing note is missing')
    final_version = next(
        (version for version in versions if version.id == submission.final_version_id),
        None,
    )
    if final_version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Submission final version not found',
        )

    versions = [version for version in versions if version.version_no <= final_version.version_no]
    rounds = []
    for item in Education.get_submission_rounds(submission.assignment_id, submission.student_id, db=db):
        item_review = Education.get_submission_review_by_submission_id(item.id, db=db)
        rounds.append(
            {
                'submission_id': item.id,
                'round_no': item.round_no,
                'submitted_at': item.submitted_at,
                'timing': get_submission_timing(item.id, db).model_dump(),
                'is_current': item.is_current,
                'review_status': (item_review.review_status if item_review else 'pending'),
                'score': item_review.score if item_review else None,
            }
        )

    return SubmissionDetailResponse(
        submission=submission,
        timing=build_submission_timing(evidence.evidence_json),
        assignment=assignment,
        writing_session=session,
        final_version=final_version,
        versions=[
            WritingVersionSummaryModel.model_validate(version)
            for version in versions[-SUBMISSION_DETAIL_VERSION_LIMIT:]
        ],
        version_count=len(versions),
        provenance_segments=provenance_segments,
        prompt_timeline=prompt_timeline,
        review_history=[event.model_dump() for event in Education.get_submission_review_history(submission.id, db=db)],
        round_prompt_count=evidence_prompt_count(evidence.evidence_json),
        review_revision=(
            event.review_revision
            if (event := Education.get_latest_submission_review_event(submission.id, db=db))
            else 0
        ),
        micro_reflection=reflection,
        review=review,
        note=note.model_dump(),
        student_name=student.name if student else submission.student_id,
        analysis=analysis,
        rounds=rounds,
    )


@router.get(
    '/teacher/submissions/{submission_id}/versions',
    response_model=list[WritingVersionSummaryModel],
)
async def get_submission_versions(
    scope: TeacherSubmissionScope = Depends(require_teacher_submission),
    db: Session = Depends(get_session),
):
    session = _get_workspace_session_or_404(scope.submission.writing_session_id, db)
    final = Education.get_version_by_id(scope.submission.final_version_id, db=db)
    return [
        WritingVersionSummaryModel.model_validate(version)
        for version in Education.get_versions(session.id, db=db)
        if final and version.version_no <= final.version_no
    ]


def _submission_process_catalog(scope, expected_final_version_id, db):
    from open_webui.services.education.process_review import build_process_catalog

    if scope.submission.final_version_id != expected_final_version_id:
        raise HTTPException(409, 'The submission changed. Reload it before viewing the writing process.')
    evidence = _get_submission_evidence_or_409(scope.submission, db)
    return build_process_catalog(evidence.evidence_json.model_dump(mode='json'), scope.submission.stats_json)


@router.get('/teacher/submissions/{submission_id}/process')
async def get_submission_process(
    expected_final_version_id: str,
    scope: TeacherSubmissionScope = Depends(require_teacher_submission),
    db: Session = Depends(get_session),
):
    from open_webui.services.education.process_review import catalog_metadata

    return catalog_metadata(_submission_process_catalog(scope, expected_final_version_id, db))


@router.get('/teacher/submissions/{submission_id}/process/compare')
async def compare_submission_process(
    before: str,
    after: str,
    expected_final_version_id: str,
    scope: TeacherSubmissionScope = Depends(require_teacher_submission),
    db: Session = Depends(get_session),
):
    from open_webui.services.education.process_review import compare_snapshots

    return compare_snapshots(_submission_process_catalog(scope, expected_final_version_id, db), before, after)


@router.get('/teacher/submissions/{submission_id}/diff')
async def get_submission_round_diff(
    scope: TeacherSubmissionScope = Depends(require_teacher_submission),
    db: Session = Depends(get_session),
):
    submission = scope.submission
    previous = next(
        (
            item
            for item in Education.get_submission_rounds(submission.assignment_id, submission.student_id, db=db)
            if item.round_no == submission.round_no - 1
        ),
        None,
    )
    if previous is None:
        return {'has_previous': False, 'previous_round_no': None, 'blocks': []}

    current_version = Education.get_version_by_id(submission.final_version_id, db=db)
    previous_version = Education.get_version_by_id(previous.final_version_id, db=db)
    old_text = (previous_version.note_snapshot_text or '') if previous_version else ''
    new_text = (current_version.note_snapshot_text or '') if current_version else ''
    matcher = difflib.SequenceMatcher(None, old_text, new_text)
    blocks = [
        {
            'op': op,
            'old_text': old_text[i1:i2],
            'new_text': new_text[j1:j2],
        }
        for op, i1, i2, j1, j2 in matcher.get_opcodes()
    ]
    return {
        'has_previous': True,
        'previous_round_no': previous.round_no,
        'blocks': blocks,
    }


@router.get('/teacher/submissions/{submission_id}/draft-diff')
async def get_submission_draft_diff(
    scope: TeacherSubmissionScope = Depends(require_teacher_submission),
    db: Session = Depends(get_session),
):
    """修订初稿作业:从学生声明的初稿到本轮终稿的完整修改。退回重交后起点仍是最初那份初稿。"""
    submission = scope.submission
    session = _get_workspace_session_or_404(submission.writing_session_id, db)
    if session.draft_baseline_at is None:
        return {'has_baseline': False, 'blocks': []}

    current_version = Education.get_version_by_id(submission.final_version_id, db=db)
    old_text = session.draft_baseline_text or ''
    new_text = (current_version.note_snapshot_text or '') if current_version else ''
    blocks = _sentence_diff_blocks(old_text, new_text)

    # 批改页顶部一句话:「初稿 N 句,改动或删去 M 句,终稿里新写 K 句」。只说改了多少,不评价改得好不好。
    def count(text: str) -> int:
        return len([sentence for sentence in _SENTENCE_RE.findall(text) if sentence.strip()])

    return {
        'has_baseline': True,
        'blocks': blocks,
        'draft_sentence_count': count(old_text),
        'changed_sentence_count': sum(
            count(block['old_text']) for block in blocks if block['op'] in ('replace', 'delete')
        ),
        # 终稿里初稿没有的句子(改写后的新句 + 新加的句子)。
        'added_sentence_count': sum(
            count(block['new_text']) for block in blocks if block['op'] in ('replace', 'insert')
        ),
        'same_as_draft': is_same_as_draft(new_text, old_text),
    }


# 句末标点或换行之后断句;标点留在句子里,各句拼回去就是原文。
_SENTENCE_RE = re.compile(r'[^。！？；!?;\n]*(?:[。！？；!?;]+|\n)|[^。！？；!?;\n]+')


def _sentence_diff_blocks(old_text: str, new_text: str) -> list[dict]:
    """按句子对比。初稿到终稿常常整段重写,逐字对比会把新旧两版绞成碎片,
    老师读不出改了什么;按句对比时,删掉的旧句和写进的新句各自完整。"""
    old_sentences = _SENTENCE_RE.findall(old_text)
    new_sentences = _SENTENCE_RE.findall(new_text)
    matcher = difflib.SequenceMatcher(None, old_sentences, new_sentences, autojunk=False)
    return [
        {
            'op': op,
            'old_text': ''.join(old_sentences[i1:i2]),
            'new_text': ''.join(new_sentences[j1:j2]),
        }
        for op, i1, i2, j1, j2 in matcher.get_opcodes()
    ]


@router.post('/teacher/submissions/{submission_id}/analysis')
async def recompute_submission_analysis(
    scope: TeacherSubmissionScope = Depends(require_teacher_submission),
    db: Session = Depends(get_session),
):
    submission = scope.submission
    evidence = Education.get_latest_profile_evidence_snapshot(submission.id, db=db)
    if evidence is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='Submission evidence is not materialized',
        )
    payload = build_analysis_from_evidence(evidence)
    Education.upsert_analysis_result(
        submission.writing_session_id,
        'submission_analysis',
        payload,
        submission_id=submission.id,
        db=db,
    )
    return payload


async def _load_submission_analysis(scope: TeacherSubmissionScope, db: Session) -> dict:
    session = _get_workspace_session_or_404(scope.submission.writing_session_id, db)
    try:
        return await get_materialized_submission_analysis(scope.submission, session, db)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get('/teacher/submissions/{submission_id}/analysis')
async def get_submission_analysis(
    scope: TeacherSubmissionScope = Depends(require_teacher_submission),
    db: Session = Depends(get_session),
):
    return await _load_submission_analysis(scope, db)


@router.get('/teacher/submissions/{submission_id}/analysis/summary')
async def get_submission_analysis_summary(
    scope: TeacherSubmissionScope = Depends(require_teacher_submission),
    db: Session = Depends(get_session),
):
    analysis = await _load_submission_analysis(scope, db)
    return analysis.get('summary', {})


@router.get('/teacher/submissions/{submission_id}/analysis/timeline')
async def get_submission_analysis_timeline(
    scope: TeacherSubmissionScope = Depends(require_teacher_submission),
    db: Session = Depends(get_session),
):
    analysis = await _load_submission_analysis(scope, db)
    return analysis.get('timeline', [])


@router.get('/teacher/submissions/{submission_id}/analysis/highlights')
async def get_submission_analysis_highlights(
    scope: TeacherSubmissionScope = Depends(require_teacher_submission),
    db: Session = Depends(get_session),
):
    analysis = await _load_submission_analysis(scope, db)
    return analysis.get('highlights', [])


@router.get('/teacher/submissions/{submission_id}/analysis/segments')
async def get_submission_analysis_segments(
    scope: TeacherSubmissionScope = Depends(require_teacher_submission),
    db: Session = Depends(get_session),
):
    analysis = await _load_submission_analysis(scope, db)
    return analysis.get('segments', [])


@router.get('/teacher/submissions/{submission_id}/analysis/segments/{segment_id}')
async def get_submission_analysis_segment_detail(
    segment_id: str,
    scope: TeacherSubmissionScope = Depends(require_teacher_submission),
    db: Session = Depends(get_session),
):
    analysis = await _load_submission_analysis(scope, db)
    segment = next(
        (item for item in analysis.get('segments', []) if item.get('segment_id') == segment_id),
        None,
    )
    if segment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Segment not found')
    return segment


@router.get('/teacher/submissions/{submission_id}/review')
async def get_submission_review(
    scope: TeacherSubmissionScope = Depends(require_teacher_submission),
    db: Session = Depends(get_session),
):
    submission = scope.submission
    review = Education.get_submission_review_by_submission_id(submission.id, db=db)
    review = review_for_scoring(review, scope.assignment)
    return review.model_dump() if review else {'submission_id': submission.id, 'review_status': 'pending'}


@router.post('/teacher/submissions/{submission_id}/review')
async def save_submission_review(
    form_data: SubmissionReviewForm,
    scope: TeacherSubmissionScope = Depends(require_teacher_submission),
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    return_enabled = await Config.get('education.enable_return')
    submission, assignment = scope
    assignment = await run_in_threadpool(lock_assignment, assignment.id, db)
    submission = Education.get_submission_by_id(submission.id, db=db)
    event = Education.get_latest_submission_review_event(submission.id, db=db)
    revision = event.review_revision if event else 0
    if (
        submission.final_version_id != form_data.expected_final_version_id
        or revision != form_data.expected_review_revision
    ):
        raise HTTPException(409, 'The submission or review changed; reload before saving your review')
    previous_review = Education.get_submission_review_by_submission_id(submission.id, db=db)
    if (
        previous_review
        and previous_review.review_status in ('reviewed', 'returned')
        and form_data.review_status == 'pending'
    ):
        raise HTTPException(409, 'Published reviews cannot become drafts; save a correction instead')
    grading = review_scoring_assignment(assignment, previous_review)
    scoring = assignment_scoring(grading)
    if form_data.expected_scoring_config != scoring:
        raise HTTPException(409, 'Scoring settings changed; reload before saving your review')
    evidence = _get_submission_evidence_or_409(submission, db)
    assignment = build_review_assignment(grading, evidence.evidence_json)
    if form_data.review_status not in {'pending', 'reviewed', 'returned'}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Invalid review status',
        )
    if form_data.review_status == 'returned' and not return_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail='Returning submissions for revision is turned off',
        )
    if form_data.score is not None and form_data.score > assignment.score_max:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f'Score must be between 0 and {assignment.score_max}',
        )
    rubric_criteria = {criterion.key: criterion for criterion in assignment.rubric_schema.criteria}
    if assignment.scoring_mode == 'total' and form_data.rubric_scores:
        raise HTTPException(400, 'Total-only scoring has no rubric scores')
    if assignment.scoring_mode == 'total':
        form_data.rubric_scores = None
    if form_data.rubric_scores is not None:
        if set(form_data.rubric_scores) != set(rubric_criteria):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail='Rubric scores must include every configured criterion exactly once',
            )
        for key, value in form_data.rubric_scores.items():
            if value < 0 or value > rubric_criteria[key].max_score:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f'Rubric score for {key} must be between 0 and {rubric_criteria[key].max_score}',
                )
        rubric_total = sum(form_data.rubric_scores.values())
        if form_data.score is not None and rubric_total != form_data.score:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail='Total score must equal the sum of rubric scores',
            )
    if form_data.review_status == 'reviewed' and (
        form_data.score is None or assignment.scoring_mode == 'dimensions' and form_data.rubric_scores is None
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Reviewed submissions require a total score and complete rubric scores',
        )
    reflection = Education.get_micro_reflection_by_id(submission.micro_reflection_id, db=db)
    has_reflection = any(item.text or item.selected or item.other_text for item in reflection.reflection_json.items)
    if not has_reflection and form_data.reflection_score is not None:
        raise HTTPException(400, 'This submission has no reflection answers to score')
    if form_data.review_status == 'reviewed' and has_reflection and form_data.reflection_score is None:
        raise HTTPException(400, 'Reviewed submissions with reflection answers require a reflection score')
    # 提问质量同样必填,但只在这一轮真有 AI 对话时才有东西可评;没对话的
    # 提交给了分也不会用,直接拒掉,免得分数存进去却对不上任何提问。
    has_prompts = evidence_prompt_count(evidence.evidence_json) > 0
    if not has_prompts and form_data.prompt_score is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='This submission has no AI conversation to score',
        )
    if form_data.review_status == 'reviewed' and has_prompts and form_data.prompt_score is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Reviewed submissions with an AI conversation require a prompt score',
        )
    if not submission.is_current:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Historical submission rounds are read-only',
        )
    if form_data.review_status == 'returned':
        if not (form_data.returned_comment or '').strip():
            raise HTTPException(400, 'A return comment is required')
        if form_data.resubmit_due_at is None or form_data.resubmit_due_at <= int(time.time()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail='A future resubmit due time is required when returning',
            )
    if form_data.challenge_followup:
        # 不在这里替教师悄悄打开质疑：他勾这一下的意思是「就这条追问」，
        # 不是「给这个作业启用质疑环节」。
        if not assignment.challenge_enabled:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail='Challenge follow-up needs the pre-submission challenge enabled',
            )
        if form_data.review_status != 'returned' or not (form_data.returned_comment or '').strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail='Challenge follow-up needs a returned submission with a comment',
            )

    try:
        review = Education.upsert_submission_review(
            submission.id,
            assignment.id,
            user.id,
            form_data,
            scoring_config=scoring,
            commit=False,
            db=db,
        )
        review_event = Education.append_submission_review_event(review, evidence.id, commit=False, db=db)
        if form_data.review_status == 'returned':
            Education.set_writing_session_status(
                submission.writing_session_id,
                'draft',
                commit=False,
                db=db,
            )
        stored_analysis = Education.get_analysis_result(
            submission.writing_session_id,
            'submission_analysis',
            submission_id=submission.id,
            db=db,
        )
        project_profile_evidence(
            evidence,
            review_event,
            db,
            analysis_payload=(stored_analysis.payload_json if stored_analysis is not None else None),
            commit=False,
        )
        refresh_student_profile_aggregates(
            submission.student_id,
            PROFILE_METRIC_VERSION,
            db,
            commit=False,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    if form_data.review_status == 'reviewed':
        await _send_education_notifications(
            [submission.student_id],
            'review_completed',
            {
                'assignment_id': assignment.id,
                'assignment_title': assignment.title,
                'score': form_data.score,
            },
            db,
        )
    elif form_data.review_status == 'returned':
        await _send_education_notifications(
            [submission.student_id],
            'submission_returned',
            {
                'assignment_id': assignment.id,
                'assignment_title': assignment.title,
                'returned_comment': form_data.returned_comment,
                'resubmit_due_at': form_data.resubmit_due_at,
            },
            db,
        )
    return {**review.model_dump(), 'review_revision': review_event.review_revision}


@router.post(
    '/teacher/assignments/{assignment_id}/challenge-insight',
    response_model=ChallengeInsightResponse,
)
async def generate_teacher_challenge_insight(
    request: Request,
    form_data: ChallengeInsightForm,
    user=Depends(get_verified_user),
    assignment: AssignmentModel = Depends(require_teacher_assignment),
    db: Session = Depends(get_session),
):
    """把全班没答住的点归纳成几类「普遍站不住的论证」。

    由教师主动触发，不随看板自动生成——这是唯一一处会调模型的班级分析，挂在看板
    加载上就等于每次打开都烧一次调用。缓存、样本门槛、脱敏、只报频次四条约束都在
    服务层，见 challenge_insight。
    """

    submissions = Education.get_submissions_by_assignment(assignment.id, db=db)
    try:
        return await build_challenge_insight(request, user, assignment, submissions, form_data.model, db)
    except ChallengeError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error


@router.get('/teacher/assignments/{assignment_id}/dashboard', response_model=DashboardResponse)
async def get_teacher_dashboard(
    assignment: AssignmentModel = Depends(require_teacher_assignment),
    db: Session = Depends(get_session),
):
    submissions = Education.get_submissions_by_assignment(assignment.id, db=db)

    items = []
    rewrite_distribution = {
        'unchanged': 0,
        'lightly_edited': 0,
        'moderately_rewritten': 0,
        'deeply_rewritten': 0,
    }
    # 学生、写作会话、微反思都按批取回,班级规模变大时看板不再是 N+1。
    students = {
        student.id: student
        for student in await Users.get_users_by_user_ids(
            list({submission.student_id for submission in submissions}), db=db
        )
    }
    sessions = Education.get_writing_sessions_by_ids(
        [submission.writing_session_id for submission in submissions], db=db
    )
    reflections = Education.get_micro_reflections_by_ids(
        [submission.micro_reflection_id for submission in submissions], db=db
    )
    analyses = await get_materialized_submission_analyses(submissions, sessions, db)
    is_revise_draft = is_revision(assignment.task_mode)
    same_as_draft = (
        {
            submission.id: _is_submission_same_as_draft(submission, sessions.get(submission.writing_session_id), db)
            for submission in submissions
        }
        if is_revise_draft
        else {}
    )
    for submission in submissions:
        student = students.get(submission.student_id)
        analysis = analyses.get(submission.id) or {}
        for segment in analysis.get('segments', []):
            rewrite_level = segment.get('rewrite_level')
            if rewrite_level in rewrite_distribution:
                rewrite_distribution[rewrite_level] += 1
        items.append(
            DashboardItem(
                submission_id=submission.id,
                student_id=submission.student_id,
                student_name=student.name if student else submission.student_id,
                source_stats=submission.stats_json,
                prompt_count=submission.stats_json.get('prompt_count', 0),
                has_reflection=submission.micro_reflection_id in reflections,
                submitted_at=submission.submitted_at,
                risk_summary=analysis.get('summary', {}),
                revision_overview=(
                    summarize_revision_snapshot(submission.stats_json, same_as_draft.get(submission.id, False))
                    if is_revise_draft
                    else None
                ),
            )
        )
    distributions = {
        'rewrite_levels': rewrite_distribution,
        'submission_count': len(items),
    }
    # 来源占比回答「他用了多少 AI」，这一项回答「这个班普遍在哪个维度上站不住」。
    # 纯内存聚合，不调模型、不落表、不进缓存。
    challenge_distribution = build_challenge_distribution(assignment, submissions)
    if challenge_distribution is not None:
        distributions['challenge'] = challenge_distribution
    # 修订初稿:全班第一次通读汇总——每个维度多少人要改、改了没有,哪些人终稿和初稿一样。
    if is_revise_draft:
        first_read = build_first_read_distribution(assignment, submissions, same_as_draft)
        if first_read is not None:
            distributions['first_read'] = first_read

    # 风险信号只落在逐份提交上(items[].risk_summary),不做全班加总:
    # 加总看不出是谁,还会把正常使用 AI 与风险标签并排。
    return DashboardResponse(items=items, distributions=distributions)


@router.get('/me/writing/goals', response_model=list[StudentGrowthGoalModel])
async def get_my_growth_goals(
    user=Depends(get_verified_user),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_session),
):
    return Education.get_student_growth_goals(user.id, limit=limit, offset=offset, db=db)


@router.post('/me/writing/goals', response_model=StudentGrowthGoalModel)
async def create_my_growth_goal(
    form_data: StudentGrowthGoalCreateForm,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    normalized_form = form_data
    memberships = {
        membership.classroom_id
        for membership in Education.get_classroom_members_by_user_id(user.id, db=db)
        if membership.member_role == 'student'
    }
    if form_data.classroom_id is not None and form_data.classroom_id not in memberships:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Growth goal classroom is outside the student's memberships",
        )
    if form_data.assignment_id is not None:
        assignment = _get_assignment_or_404(form_data.assignment_id, db)
        if assignment.classroom_id not in memberships:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Growth goal assignment is outside the student's memberships",
            )
        if form_data.classroom_id is not None and form_data.classroom_id != assignment.classroom_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail='Growth goal classroom and assignment do not match',
            )
        if form_data.classroom_id is None:
            normalized_form = form_data.model_copy(update={'classroom_id': assignment.classroom_id})
    return Education.insert_student_growth_goal(user.id, normalized_form, db=db)


@router.patch('/me/writing/goals/{goal_id}', response_model=StudentGrowthGoalModel)
async def update_my_growth_goal(
    goal_id: str,
    form_data: StudentGrowthGoalUpdateForm,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    goal = Education.update_student_growth_goal(goal_id, user.id, form_data, db=db)
    if goal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Growth goal not found')
    return goal


@router.get(
    '/teacher/classrooms/{classroom_id}/students/{student_user_id}/profile-notes',
    response_model=list[TeacherStudentNoteModel],
)
async def get_student_profile_notes(
    student_user_id: str,
    classroom: ClassroomModel = Depends(require_teacher_classroom),
    user=Depends(get_verified_user),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_session),
):
    member = Education.get_classroom_member(classroom.id, student_user_id, db=db)
    if member is None or member.member_role != 'student':
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Student not found in classroom',
        )
    if user.id != classroom.teacher_id:
        return []
    return Education.get_teacher_student_notes(
        user.id,
        classroom.id,
        student_user_id,
        limit=limit,
        offset=offset,
        db=db,
    )


@router.post(
    '/teacher/classrooms/{classroom_id}/students/{student_user_id}/profile-notes',
    response_model=TeacherStudentNoteModel,
)
async def create_student_profile_note(
    student_user_id: str,
    form_data: TeacherStudentNoteCreateForm,
    classroom: ClassroomModel = Depends(require_teacher_classroom),
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    member = Education.get_classroom_member(classroom.id, student_user_id, db=db)
    if member is None or member.member_role != 'student':
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Student not found in classroom',
        )
    if user.id != classroom.teacher_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail='Only the classroom teacher can add private notes',
        )
    return Education.insert_teacher_student_note(user.id, classroom.id, student_user_id, form_data, db=db)


@router.patch('/teacher/profile-notes/{note_id}', response_model=TeacherStudentNoteModel)
async def update_student_profile_note(
    note_id: str,
    form_data: TeacherStudentNoteUpdateForm,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    note = Education.update_teacher_student_note(note_id, user.id, form_data, db=db)
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Teacher note not found')
    return note


@router.delete('/teacher/profile-notes/{note_id}')
async def delete_student_profile_note(
    note_id: str,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    deleted = Education.delete_teacher_student_note(note_id, user.id, db=db)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Teacher note not found')
    return {'ok': True}


@router.get('/me/writing/profile', response_model=StudentProfileResponse)
async def get_my_writing_profile(
    user=Depends(get_verified_user),
    start_at: Optional[int] = Query(default=None, ge=0),
    end_at: Optional[int] = Query(default=None, ge=0),
    assignment_id: Optional[str] = Query(default=None, min_length=1),
    round_no: Optional[int] = Query(default=None, ge=1),
    metric_version: Optional[str] = Query(default=None, min_length=1),
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_session),
):
    if start_at is not None and end_at is not None and start_at > end_at:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail='start_at must not be later than end_at',
        )
    memberships = Education.get_classroom_members_by_user_id(user.id, db=db)
    classrooms = [
        classroom
        for classroom in (
            Education.get_classroom_by_id(membership.classroom_id, db=db)
            for membership in memberships
            if membership.member_role == 'student'
        )
        if classroom is not None
    ]
    profile_assignments = Education.get_profile_assignments_by_student(user.id, db=db)
    assignments = [
        assignment for assignment in profile_assignments
        if not assignment.hidden
    ][:MAX_STUDENT_ASSIGNMENTS]
    try:
        return await build_student_profile(
            user,
            user.id,
            classrooms,
            assignments,
            db,
            visibility_filtered=any(assignment.hidden for assignment in profile_assignments),
            start_at=start_at,
            end_at=end_at,
            assignment_id=assignment_id,
            round_no=round_no,
            metric_version=metric_version,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.get('/me/writing/assignments', response_model=list[StudentAssignmentListItem])
async def get_student_assignments(
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    assignments = Education.get_assignments_by_student(user.id, db=db)[:MAX_STUDENT_ASSIGNMENTS]
    memberships = {
        membership.classroom_id: membership
        for membership in Education.get_classroom_members_by_user_id(user.id, db=db)
        if membership.member_role == 'student'
    }
    items = []

    for assignment in assignments:
        session = Education.get_assignment_writing_session(assignment.id, user.id, db=db)
        submission = None
        if session and session.submitted_submission_id:
            submission = Education.get_submission_by_id(session.submitted_submission_id, db=db)

        items.append(
            StudentAssignmentListItem(
                assignment=assignment,
                membership=memberships[assignment.classroom_id],
                has_submission=submission is not None,
                submission_id=submission.id if submission else None,
                writing_session_id=session.id if session else None,
            )
        )

    return items


@router.post('/writing-sessions/{session_id}/active-chat', response_model=dict)
async def update_writing_session_active_chat(
    form_data: ActiveChatUpdateForm,
    session: WritingSessionModel = Depends(require_owned_writing_session),
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    chat_id = form_data.chat_id
    if chat_id is not None:
        chat = await Chats.get_chat_by_id_and_user_id(chat_id, user.id, db=db)
        if chat is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail='Chat not found',
            )
        if session.folder_id and chat.folder_id != session.folder_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail='Chat does not belong to this assignment project',
            )

    updated = Education.update_writing_session_context(
        session.id,
        chat_id=session.chat_id,
        active_chat_id=chat_id,
        db=db,
    )
    return {
        'writing_session': updated.model_dump(),
        'active_chat_id': updated.active_chat_id,
    }


@router.get('/me/notifications/summary')
async def get_my_notification_summary(
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    return Education.get_unread_notification_summary(
        user.id, hide_assignments=await _get_education_role(user) == 'student', db=db
    )


@router.post('/me/notifications/mark-read')
async def mark_my_notifications_read(
    form_data: NotificationMarkReadForm,
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    marked = Education.mark_notifications_read(
        user.id,
        types=form_data.types,
        assignment_id=form_data.assignment_id,
        db=db,
    )
    return {'marked': marked}


# ---------------------------------------------------------------------------
# 教研数据导出
#
# 教师端那个班级进度 CSV 是给教师看谁交了没交的：姓名邮箱明文、七列、零过程指标。
# 做前后测和统计分析要的是另一份东西，所以另开一个接口，而不是往那份上加列。
#
# 每一行都带 metric_version 与 algorithm_checksum：画像算法是会改版的，跨学期取的
# 两批数据只要算法不同版就不可比。带上版本号，做分析时至少能发现「这两批不能直接
# 比」；不带就是悄悄得出一个错误结论。
# ---------------------------------------------------------------------------

RESEARCH_EXPORT_SCHEMA_VERSION = '2026-09-23.1'

_RESEARCH_SUBMISSION_COLUMNS = (
    'pseudo_id',
    'assignment_id',
    'assignment_title',
    'round_no',
    'is_current',
    'submitted_at',
    'review_status',
    'score',
    'score_max',
    'normalized_score',
    'total_chars',
    'inserted_chars',
    'revised_chars',
    'revision_depth',
    'writing_span_seconds',
    'active_writing_seconds',
    'lead_time_seconds',
    'end_loaded_ratio',
    'deadline_window_ratio',
    'process_index',
    'typed_ratio',
    'ai_ratio',
    'unknown_ratio',
    'prompt_count',
    'reflection_quality',
    'prompt_quality',
    'collaboration_index',
    'challenge_status',
    'challenge_answer_ratio',
    'challenge_unresolved_count',
    'challenge_revised',
    'burst_count',
    'suspected_unmarked_import_count',
    'version_data_completeness',
    'editor_operations_completeness',
    'source_tracking_completeness',
    'scoring_completeness',
    'metric_version',
    'algorithm_checksum',
)

_RESEARCH_ROUND_COLUMNS = (
    'pseudo_id',
    'assignment_id',
    'from_round',
    'to_round',
    'char_delta',
    'revision_ratio',
    'score_delta',
    'turnaround_seconds',
    'metric_version',
    'algorithm_checksum',
)

_RESEARCH_REFLECTION_COLUMNS = (
    'pseudo_id',
    'assignment_id',
    'round_no',
    'submitted_at',
    'ai_used',
    'reflection_quality',
    'question_position',
    'question_id',
    'question_kind',
    'question_prompt',
    'question_required',
    'selected_options',
    'other_chosen',
    'answer_chars',
    'other_text',
    'answer_text',
)


def _research_pseudo_id(student_id: str) -> str:
    """稳定且不可逆的假名:同一个人在多次导出里是同一个 id,但反推不回账号。"""
    digest = hmac.new(
        WEBUI_SECRET_KEY.encode('utf-8'),
        student_id.encode('utf-8'),
        hashlib.sha256,
    )
    return digest.hexdigest()[:16]


def _research_readme(
    metric_version: str,
    checksum: str,
    row_count: int,
    include_text: bool,
    classroom_id: Optional[str],
) -> str:
    generated_at = datetime.fromtimestamp(int(time.time())).strftime('%Y-%m-%d %H:%M:%S')
    lines = [
        '写作教学平台 · 教研数据导出',
        '',
        f'导出时间：{generated_at}',
        f'导出格式版本：{RESEARCH_EXPORT_SCHEMA_VERSION}',
        f'指标算法版本：{metric_version}',
        f'算法代码校验和：{checksum}',
        f'班级范围：{classroom_id or "全部班级"}',
        f'提交行数：{row_count}',
        f'含原始文本：{"是" if include_text else "否"}',
        '',
        '口径说明',
        '--------',
        '* pseudo_id 由账号 id 经服务端密钥 HMAC 得到，稳定但不可逆；导出不含姓名与邮箱。',
        '* 每行都带 metric_version 与 algorithm_checksum。算法改版后同一份证据会算出不同',
        '  结果，跨学期比较前必须先确认这两列一致，否则两批数据不可比。',
        '* 来源占比（typed_ratio / ai_ratio / unknown_ratio）由学生浏览器',
        '  上报，可能不完整也可以被绕过，只用于讨论写作过程，不作为学术不端判据。',
        '* challenge_* 由服务端快照比对得出，不依赖客户端上报；作业未开启提交前试读时',
        '  全为空，那是「不适用」而不是「表现差」。',
        '* reflection_quality / prompt_quality 由教师批改时给的 1—5 分折算到 0—100，',
        '  未批改为空；这一轮没有 AI 对话的提交 prompt_quality 也为空（不适用）。',
        '* collaboration_index = (prompt_quality + reflection_quality) / 2；没有 AI 对话的',
        '  提交只看 reflection_quality。prompt_count 仅作参考，不计入。',
        '* 空值一律留空，不填 0 —— 0 和「没有数据」在统计上必须分得开。',
        '',
        '文件',
        '----',
        'submissions.csv    每份提交一行，当前算法下的最新投影（最新证据 × 最新批改）',
        'round_progress.csv 退回—重交之间的改动幅度与分数变化',
        'reflections.csv    提交时的反思，每道题一行；题目由教师按作业自定，存的是提交当时的',
        '                   题目快照。一道题都没设的提交也留一行（题目列为空），保住 ai_used。',
        '                   selected_options 以 | 分隔；answer_chars 为填空题回答或「其他」说明的字数。',
    ]
    return '\n'.join(lines) + '\n'


def _research_csv_bytes(columns: tuple[str, ...], rows: list[list]) -> bytes:
    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator='\n')
    writer.writerow(columns)
    writer.writerows(rows)
    # utf-8-sig BOM 前缀，避免 Excel 打开含中文的 CSV 乱码
    return ('﻿' + stream.getvalue()).encode('utf-8')


@router.get('/research/export')
async def export_research_dataset(
    user=Depends(get_admin_user),
    classroom_id: Optional[str] = Query(default=None, min_length=1),
    start_at: Optional[int] = Query(default=None, ge=0),
    end_at: Optional[int] = Query(default=None, ge=0),
    include_text: bool = Query(default=False),
    db: Session = Depends(get_session),
):
    if start_at is not None and end_at is not None and start_at > end_at:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail='start_at must not be later than end_at',
        )

    assignment_ids: Optional[list[str]] = None
    if classroom_id is not None:
        classroom = Education.get_classroom_by_id(classroom_id, db=db)
        if classroom is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Classroom not found')
        assignment_ids = [assignment.id for assignment in Education.get_assignments_by_classroom(classroom_id, db=db)]

    metric_version = Education.get_active_profile_metric_version(db=db) or PROFILE_METRIC_VERSION
    checksum = profile_algorithm_code_checksum()
    projections = Education.get_profile_metric_projections_for_export(
        metric_version,
        assignment_ids=assignment_ids,
        start_at=start_at,
        end_at=end_at,
        db=db,
    )
    evidence_by_id = Education.get_profile_evidence_snapshots_by_ids(
        [projection.evidence_snapshot_id for projection in projections], db=db
    )

    submission_rows: list[list] = []
    round_rows: list[list] = []
    reflection_rows: list[list] = []
    for projection in projections:
        pseudo_id = _research_pseudo_id(projection.student_id)
        point = projection.projection_json.point
        completeness = point.data_completeness
        submission_rows.append(
            [
                pseudo_id,
                point.assignment_id,
                point.assignment_title,
                point.round_no,
                point.is_current,
                point.submitted_at,
                point.review_status,
                point.score,
                point.score_max,
                point.normalized_score,
                point.total_chars,
                point.inserted_chars,
                point.revised_chars,
                point.revision_depth,
                point.writing_span_seconds,
                point.active_writing_seconds,
                point.lead_time_seconds,
                point.end_loaded_ratio,
                point.deadline_window_ratio,
                point.process_index,
                point.typed_ratio,
                point.ai_ratio,
                point.unknown_ratio,
                point.prompt_count,
                point.reflection_quality,
                point.prompt_quality,
                point.collaboration_index,
                point.challenge_status,
                point.challenge_answer_ratio,
                point.challenge_unresolved_count,
                point.challenge_revised,
                point.burst_count,
                point.suspected_unmarked_import_count,
                completeness.version_data,
                completeness.editor_operations,
                completeness.source_tracking,
                completeness.scoring,
                projection.metric_version,
                checksum,
            ]
        )

        round_progress = projection.projection_json.round_progress
        if round_progress is not None:
            round_rows.append(
                [
                    pseudo_id,
                    round_progress.assignment_id,
                    round_progress.from_round,
                    round_progress.to_round,
                    round_progress.char_delta,
                    round_progress.revision_ratio,
                    round_progress.score_delta,
                    round_progress.turnaround_seconds,
                    projection.metric_version,
                    checksum,
                ]
            )

        evidence = evidence_by_id.get(projection.evidence_snapshot_id)
        if evidence is not None:
            reflection_facts = evidence.evidence_json.reflection
            row_prefix = [
                pseudo_id,
                point.assignment_id,
                point.round_no,
                point.submitted_at,
                reflection_facts.ai_used,
                point.reflection_quality,
            ]
            items = reflection_facts.reflection.items
            if not items:
                reflection_rows.append(row_prefix + [''] * 10)
            for position, item in enumerate(items, start=1):
                reflection_rows.append(
                    row_prefix
                    + [
                        position,
                        item.id,
                        item.kind,
                        item.prompt,
                        item.required,
                        '|'.join(item.selected),
                        item.other_text is not None,
                        len(item.text or item.other_text or ''),
                        (item.other_text or '') if include_text else '',
                        (item.text or '') if include_text else '',
                    ]
                )

    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr(
            'README.txt',
            _research_readme(
                metric_version,
                checksum,
                len(submission_rows),
                include_text,
                classroom_id,
            ).encode('utf-8'),
        )
        bundle.writestr(
            'submissions.csv',
            _research_csv_bytes(_RESEARCH_SUBMISSION_COLUMNS, submission_rows),
        )
        bundle.writestr(
            'round_progress.csv',
            _research_csv_bytes(_RESEARCH_ROUND_COLUMNS, round_rows),
        )
        bundle.writestr(
            'reflections.csv',
            _research_csv_bytes(_RESEARCH_REFLECTION_COLUMNS, reflection_rows),
        )

    filename = f'research-export-{metric_version}-{int(time.time())}.zip'
    return Response(
        content=archive.getvalue(),
        media_type='application/zip',
        headers={'Content-Disposition': f'attachment; filename="{filename}"'},
    )


from open_webui.services.education.revision_reading import ReadingRequest, reading_records, read_revision


@router.get('/writing-sessions/{session_id}/readings')
async def get_revision_readings(
    session: WritingSessionModel = Depends(require_owned_writing_session), db: Session = Depends(get_session)
):
    _get_revise_draft_session(session, db)
    return reading_records(session.id, db)


@router.post('/writing-sessions/{session_id}/readings')
async def request_revision_reading(
    request: Request,
    form_data: ReadingRequest,
    session: WritingSessionModel = Depends(require_writable_writing_session),
    user=Depends(get_verified_user),
    db: Session = Depends(get_session),
):
    assignment = _get_revise_draft_session(session, db)
    dialogue = await get_prompt_timeline(session, db)
    try:
        return await read_revision(request, user, session, assignment, form_data, db, dialogue)
    except ValueError as error:
        db.rollback()
        raise HTTPException(400, str(error)) from error


from open_webui.routers.teaching_trials import router as teaching_trial_router
router.include_router(teaching_trial_router)
