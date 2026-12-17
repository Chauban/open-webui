"""Add teaching_trial_material table and default assignment image_reading_enabled to true."""

import sqlalchemy as sa
from alembic import op
from open_webui.internal.db import JSONField

revision = 'c2e4a6b8d0f1'
down_revision = 'b1d3f5a7c9e2'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'teaching_trial_material',
        sa.Column('id', sa.Text(), primary_key=True),
        sa.Column('owner_id', sa.Text(), nullable=False),
        sa.Column(
            'workbench_id',
            sa.Text(),
            sa.ForeignKey('teaching_workbench.id', ondelete='CASCADE'),
            nullable=False,
        ),
        sa.Column('filename', sa.Text(), nullable=False),
        sa.Column('bundle_path', sa.Text(), nullable=False),
        sa.Column('data', JSONField(), nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=False),
    )
    op.create_index('ix_teaching_trial_material_owner_id', 'teaching_trial_material', ['owner_id'])
    op.create_index('ix_teaching_trial_material_workbench_id', 'teaching_trial_material', ['workbench_id'])
    with op.batch_alter_table('assignment') as batch:
        batch.alter_column(
            'image_reading_enabled',
            existing_type=sa.Boolean(),
            existing_nullable=False,
            server_default=sa.true(),
        )


def downgrade():
    with op.batch_alter_table('assignment') as batch:
        batch.alter_column(
            'image_reading_enabled',
            existing_type=sa.Boolean(),
            existing_nullable=False,
            server_default=sa.false(),
        )
    op.drop_index('ix_teaching_trial_material_workbench_id', table_name='teaching_trial_material')
    op.drop_index('ix_teaching_trial_material_owner_id', table_name='teaching_trial_material')
    op.drop_table('teaching_trial_material')
