"""widen hadith_number for grouped entries ("958, 959, 960, 961")

Revision ID: f4c9d2e7a1b3
Revises: e2a7c1d4f8b9
Create Date: 2026-12-02 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'f4c9d2e7a1b3'
down_revision: Union[str, Sequence[str], None] = 'e2a7c1d4f8b9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column('hadiths', 'hadith_number', type_=sa.String(length=64),
                    existing_type=sa.String(length=16), schema='hadith')
    op.alter_column('hadiths', 'arabic_number', type_=sa.String(length=32),
                    existing_type=sa.String(length=16), schema='hadith')


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_column('hadiths', 'arabic_number', type_=sa.String(length=16),
                    existing_type=sa.String(length=32), schema='hadith')
    op.alter_column('hadiths', 'hadith_number', type_=sa.String(length=16),
                    existing_type=sa.String(length=64), schema='hadith')
