"""Clear built-in default assignment description in teaching_configuration.

Frozen assignment snapshots (`assignment.teaching_config`) remain untouched.
"""

import json

import sqlalchemy as sa
from alembic import op

revision = 'b1d3f5a7c9e2'
down_revision = 'a9c1e3f507b2'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    rows = bind.execute(
        sa.text('SELECT task_mode, version, payload FROM teaching_configuration')
    ).all()
    for row in rows:
        config = json.loads(row.payload)
        if config.get('default_description'):
            config['default_description'] = ''
            bind.execute(
                sa.text(
                    'UPDATE teaching_configuration SET payload=:payload '
                    'WHERE task_mode=:mode AND version=:version'
                ),
                {
                    'payload': json.dumps(config, ensure_ascii=False),
                    'mode': row.task_mode,
                    'version': row.version,
                },
            )


def downgrade():
    raise RuntimeError(
        'Cleared default assignment descriptions cannot be restored automatically. Restore a backup.'
    )
