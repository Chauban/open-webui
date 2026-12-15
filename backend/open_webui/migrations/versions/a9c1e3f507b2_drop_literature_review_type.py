"""Remove the literature-review assignment type.

初稿修订 keeps the revise_argument key. Existing literature-review assignments,
their teaching configuration, and the teacher-access column are removed.
"""

import sqlalchemy as sa
from alembic import op

revision = 'a9c1e3f507b2'
down_revision = 'e7bc13af8921'
branch_labels = None
depends_on = None

_ASSIGNMENTS = "SELECT id FROM assignment WHERE task_mode = 'revise_draft'"
_SESSIONS = f'SELECT id FROM writing_session WHERE assignment_id IN ({_ASSIGNMENTS})'


def _delete(sql: str) -> None:
    op.get_bind().execute(sa.text(sql))


def upgrade():
    for table in (
        'profile_metric_projection',
        'submission_review_event',
        'profile_evidence_snapshot',
        'submission_review',
        'teaching_call',
        'assignment_ai_revision',
    ):
        _delete(f'DELETE FROM {table} WHERE assignment_id IN ({_ASSIGNMENTS})')
    _delete(
        'DELETE FROM analysis_result WHERE writing_session_id IN '
        f'({_SESSIONS}) OR submission_id IN (SELECT id FROM submission WHERE assignment_id IN ({_ASSIGNMENTS}))'
    )
    _delete(
        'DELETE FROM micro_reflection WHERE id IN '
        f'(SELECT micro_reflection_id FROM submission WHERE assignment_id IN ({_ASSIGNMENTS}))'
    )
    _delete(f'DELETE FROM submission WHERE assignment_id IN ({_ASSIGNMENTS})')
    for table in (
        'revision_reading',
        'revision_item',
        'provenance_segment',
        'editor_operation',
        'writing_version',
    ):
        _delete(f'DELETE FROM {table} WHERE writing_session_id IN ({_SESSIONS})')
    _delete(f'DELETE FROM writing_session WHERE assignment_id IN ({_ASSIGNMENTS})')
    # The payload is JSON stored as text. Titles and prompts may mention the old key.
    preparation_mode = (
        "CAST(payload AS JSON) -> 'assignment' ->> 'task_mode'"
        if op.get_bind().dialect.name == 'postgresql'
        else "json_extract(payload, '$.assignment.task_mode')"
    )
    _delete(f"DELETE FROM teaching_preparation WHERE {preparation_mode} = 'revise_draft'")
    _delete("DELETE FROM assignment WHERE task_mode = 'revise_draft'")
    _delete("DELETE FROM teaching_configuration WHERE task_mode = 'revise_draft'")
    _delete(
        """
        UPDATE teacher_task_access
        SET revise_draft = FALSE,
            default_task_mode = CASE
                WHEN from_scratch THEN 'from_scratch'
                WHEN revise_argument THEN 'revise_argument'
                ELSE NULL
            END
        WHERE default_task_mode = 'revise_draft'
        """
    )
    with op.batch_alter_table('teacher_task_access') as batch:
        batch.drop_constraint('teacher_task_default_check', type_='check')
        batch.drop_column('revise_draft')
        batch.create_check_constraint(
            'teacher_task_default_check',
            '(default_task_mode IS NULL AND NOT from_scratch AND NOT revise_argument) OR '
            "(default_task_mode IS NOT NULL AND default_task_mode = 'from_scratch' AND from_scratch) OR "
            "(default_task_mode IS NOT NULL AND default_task_mode = 'revise_argument' AND revise_argument)",
        )
    with op.batch_alter_table('teaching_configuration') as batch:
        batch.drop_constraint('teaching_type_check', type_='check')
        batch.create_check_constraint(
            'teaching_type_check',
            "task_mode IN ('from_scratch', 'revise_argument')",
        )
    with op.batch_alter_table('assignment') as batch:
        batch.drop_constraint('assignment_task_mode_check', type_='check')
        batch.create_check_constraint(
            'assignment_task_mode_check',
            "task_mode IN ('from_scratch', 'revise_argument')",
        )


def downgrade():
    raise RuntimeError('Literature-review assignments are removed. Restore a backup to undo this migration.')
