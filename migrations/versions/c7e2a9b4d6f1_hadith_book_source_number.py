"""hadith books: verbatim source identifier ("35b", "introduction")

Revision ID: c7e2a9b4d6f1
Revises: a9d3e5f7c1b2
Create Date: 2026-12-02 16:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'c7e2a9b4d6f1'
down_revision: Union[str, Sequence[str], None] = 'a9d3e5f7c1b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('books', sa.Column('source_number', sa.String(length=16), nullable=True), schema='hadith')
    op.execute("UPDATE hadith.books SET source_number = number::text WHERE source_number IS NULL")
    op.alter_column('books', 'source_number', nullable=False, schema='hadith')
    op.drop_constraint('collection_book_number', 'books', schema='hadith', type_='unique')
    op.create_unique_constraint('collection_book_source', 'books', ['collection_id', 'source_number'], schema='hadith')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('collection_book_source', 'books', schema='hadith', type_='unique')
    op.create_unique_constraint('collection_book_number', 'books', ['collection_id', 'number'], schema='hadith')
    op.drop_column('books', 'source_number', schema='hadith')
