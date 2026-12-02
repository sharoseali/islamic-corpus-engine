"""ask log: questions, decisions, timings and reader feedback

Revision ID: a9d3e5f7c1b2
Revises: f4c9d2e7a1b3
Create Date: 2026-12-02 14:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'a9d3e5f7c1b2'
down_revision: Union[str, Sequence[str], None] = 'f4c9d2e7a1b3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'ask_log',
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.Column('asked_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('ui_language', sa.String(length=8), nullable=False),
        sa.Column('question_language', sa.String(length=8), nullable=False),
        sa.Column('question', sa.Text(), nullable=False),
        sa.Column('decision', sa.String(length=32), nullable=False),
        sa.Column('evidence', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('answer', sa.Text(), nullable=True),
        sa.Column('dropped_sentences', sa.SmallInteger(), nullable=True),
        sa.Column('timings', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('model', sa.String(length=128), nullable=True),
        sa.Column('feedback', sa.SmallInteger(), nullable=True),
        sa.Column('feedback_note', sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_ask_log')),
        schema='metadata',
    )
    op.create_index(op.f('ix_metadata_ask_log_asked_at'), 'ask_log', ['asked_at'], unique=False, schema='metadata')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_metadata_ask_log_asked_at'), table_name='ask_log', schema='metadata')
    op.drop_table('ask_log', schema='metadata')
