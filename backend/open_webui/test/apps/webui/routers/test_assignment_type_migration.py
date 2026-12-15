import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))

from sqlalchemy import MetaData, Table, create_engine, text
from open_webui.test.util.database import migration_database_at, _run_migrations


def test_populated_upgrade_preserves_facts_authorizes_existing_types_and_keeps_return_off():
    """Runs on SQLite and the dedicated PostgreSQL service via TEST_DATABASE_URL."""
    with migration_database_at('c6e8a0b2d4f7') as url:
        engine = create_engine(url)
        metadata = MetaData()
        assignment = Table('assignment', metadata, autoload_with=engine)
        submission = Table('submission', metadata, autoload_with=engine)
        config = Table('config', metadata, autoload_with=engine)
        historic = '{"coaching":{"task_prompt":"actual old prompt"},"revision_items":{"status":"ready","items":[]}}'
        with engine.begin() as connection:
            connection.execute(
                assignment.insert(),
                dict(
                    id='existing',
                    title='Old review',
                    teacher_id='teacher-old',
                    classroom_id='class-old',
                    due_at=2000000000,
                    score_max=100,
                    coaching_style='socratic',
                    task_mode='revise_draft',
                    challenge_enabled=False,
                    challenge_rounds=3,
                    challenge_focus_keys='[]',
                    reflection_questions='[]',
                    rubric_schema='{"criteria":[{"key":"one","label":"old rubric","max_score":100}]}',
                    model_params='{}',
                    created_at=1,
                    updated_at=1,
                ),
            )
            connection.execute(
                submission.insert(),
                dict(
                    id='submitted',
                    assignment_id='existing',
                    student_id='student-old',
                    writing_session_id='session-old',
                    final_version_id='version-old',
                    stats_json=historic,
                    micro_reflection_id='reflection-old',
                    submitted_at=2,
                    round_no=1,
                    is_current=1,
                ),
            )
            connection.execute(
                config.insert(),
                [
                    dict(key='education.enable_return', value=False, updated_at=1),
                    dict(
                        key='education.task_prompts',
                        value={'revise_draft': 'Existing literature standards【第一次通读】old checklist instructions'},
                        updated_at=1,
                    ),
                ],
            )
        _run_migrations(url, 'd7e9f1a3b5c8')
        with engine.begin() as connection:
            original = json.loads(
                connection.execute(
                    text("SELECT payload FROM teaching_configuration WHERE task_mode='revise_draft' AND version=1")
                ).scalar_one()
            )
            customized = {**original, 'standards': 'Teacher custom standards', 'prompt': 'Teacher custom coaching'}
            connection.execute(
                text(
                    'INSERT INTO teaching_configuration (task_mode, version, payload, created_at) '
                    'VALUES (:mode, 2, :payload, 3)'
                ),
                {'mode': 'revise_draft', 'payload': json.dumps(customized)},
            )
        _run_migrations(url, 'e7bc13af8921')
        with engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT version, payload FROM teaching_configuration "
                    "WHERE task_mode='revise_draft' ORDER BY version"
                )
            ).all()
            assert len(rows) == 2
            for row, before in zip(rows, (original, customized)):
                merged = json.loads(row.payload)
                assert 'standards' not in merged
                assert merged['prompt'].startswith('教学目标与判断标准\n' + before['standards'] + '\n\n' + before['prompt'])
                assert '辅导方式（可编辑）' in merged['prompt']
                assert '不同阶段的辅导方式（可编辑）' in merged['prompt']
                assert {k: v for k, v in merged.items() if k != 'prompt'} == {
                    k: v for k, v in before.items() if k not in ('standards', 'prompt')
                }
        with engine.connect() as connection:
            assert (
                connection.execute(text("SELECT stats_json FROM submission WHERE id='submitted'")).scalar() == historic
            )
            row = connection.execute(
                text("SELECT task_mode,scoring_mode,teaching_config FROM assignment WHERE id='existing'")
            ).one()
            assert row.task_mode == 'revise_draft' and row.scoring_mode == 'dimensions'
            snapshot = json.loads(row.teaching_config)
            assert 'standards' not in snapshot
            assert snapshot['prompt'].startswith('教学目标与判断标准\nExisting literature standards\n\n')
            assert snapshot['version'] == 1
            access = connection.execute(
                text(
                    "SELECT from_scratch,revise_draft,revise_argument,default_task_mode FROM teacher_task_access WHERE user_id='teacher-old'"
                )
            ).one()
            assert bool(access.from_scratch) and bool(access.revise_draft) and not access.revise_argument
            assert access.default_task_mode == 'revise_draft'
            value = connection.execute(config.select().where(config.c.key == 'education.enable_return')).one().value
            assert value is False
        _run_migrations(url)
        with engine.connect() as connection:
            assert connection.execute(text("SELECT count(*) FROM assignment WHERE task_mode = 'revise_draft'")).scalar() == 0
            assert connection.execute(text("SELECT count(*) FROM submission WHERE id = 'submitted'")).scalar() == 0
            assert connection.execute(text("SELECT count(*) FROM teaching_configuration WHERE task_mode = 'revise_draft'")).scalar() == 0
            access = connection.execute(
                text(
                    "SELECT from_scratch, revise_argument, default_task_mode FROM teacher_task_access WHERE user_id = 'teacher-old'"
                )
            ).one()
            assert bool(access.from_scratch) and not bool(access.revise_argument)
            assert access.default_task_mode == 'from_scratch'
        engine.dispose()


def test_remove_literature_type_preserves_other_preparations_and_permissions():
    with migration_database_at('e7bc13af8921') as url:
        engine = create_engine(url)
        try:
            with engine.begin() as connection:
                connection.execute(
                    text(
                        'INSERT INTO teacher_task_access '
                        '(user_id, from_scratch, revise_draft, revise_argument, default_task_mode) '
                        "VALUES ('only', FALSE, TRUE, FALSE, 'revise_draft'), "
                        "('both', FALSE, TRUE, TRUE, 'revise_draft'), "
                        "('keep', TRUE, TRUE, TRUE, 'revise_argument')"
                    )
                )
                drafts = {
                    'remove': {'assignment': {'task_mode': 'revise_draft'}},
                    'revision': {'assignment': {'task_mode': 'revise_argument', 'title': 'revise draft'}},
                    'scratch': {'assignment': {'task_mode': 'from_scratch'}, 'ai': {'prompt': 'revise_draft'}},
                }
                connection.execute(
                    text(
                        'INSERT INTO teaching_preparation (id, owner_id, revision, payload, created_at, updated_at) '
                        "VALUES (:id, 'both', 1, :payload, 1, 1)"
                    ),
                    [{'id': key, 'payload': json.dumps(value)} for key, value in drafts.items()],
                )
            _run_migrations(url)
            with engine.connect() as connection:
                access = connection.execute(
                    text('SELECT user_id, from_scratch, revise_argument, default_task_mode FROM teacher_task_access')
                ).all()
                assert {user: (bool(scratch), bool(revision), mode) for user, scratch, revision, mode in access} == {
                    'only': (False, False, None),
                    'both': (False, True, 'revise_argument'),
                    'keep': (True, True, 'revise_argument'),
                }
                rows = connection.execute(text('SELECT id, payload FROM teaching_preparation'))
                assert {key: json.loads(value) for key, value in rows} == {
                    'revision': drafts['revision'],
                    'scratch': drafts['scratch'],
                }
                configs = connection.execute(
                    text('SELECT task_mode, payload FROM teaching_configuration')
                ).all()
                assert configs
                for task_mode, payload in configs:
                    assert json.loads(payload)['default_description'] == ''
        finally:
            engine.dispose()


def test_builtin_default_descriptions_are_empty():
    from open_webui.services.education.teaching_defaults import DEFAULT_TEACHING_CONFIGS

    for config in DEFAULT_TEACHING_CONFIGS.values():
        assert config['default_description'] == ''
