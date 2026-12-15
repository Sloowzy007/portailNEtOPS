"""alertes et index des controles

Revision ID: a1c4e7d29b30
Revises: 648f5743f984
Create Date: 2026-11-18 13:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = 'a1c4e7d29b30'
down_revision = '648f5743f984'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('alerts',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('opened_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('alerts', schema=None) as batch_op:
        batch_op.create_index('uq_alerts_one_open', ['device_id'], unique=True, postgresql_where=sa.text('resolved_at IS NULL'), sqlite_where=sa.text('resolved_at IS NULL'))

    with op.batch_alter_table('checks', schema=None) as batch_op:
        batch_op.create_index('ix_checks_device_type_port_id', ['device_id', 'check_type', 'port', 'id'], unique=False)
        batch_op.create_index('ix_checks_device_type_result_id', ['device_id', 'check_type', 'result', 'id'], unique=False)
        batch_op.create_index('ix_checks_checked_at', ['checked_at'], unique=False)


def downgrade():
    with op.batch_alter_table('checks', schema=None) as batch_op:
        batch_op.drop_index('ix_checks_checked_at')
        batch_op.drop_index('ix_checks_device_type_result_id')
        batch_op.drop_index('ix_checks_device_type_port_id')

    with op.batch_alter_table('alerts', schema=None) as batch_op:
        batch_op.drop_index('uq_alerts_one_open', postgresql_where=sa.text('resolved_at IS NULL'), sqlite_where=sa.text('resolved_at IS NULL'))

    op.drop_table('alerts')
