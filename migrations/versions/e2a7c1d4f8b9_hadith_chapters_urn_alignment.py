"""hadith chapters, text urn and alignment (sunnah.com import)

Revision ID: e2a7c1d4f8b9
Revises: d1f2a3b4c5e6
Create Date: 2026-12-02 10:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'e2a7c1d4f8b9'
down_revision: Union[str, Sequence[str], None] = 'd1f2a3b4c5e6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'chapters',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('collection_id', sa.SmallInteger(), nullable=False),
        sa.Column('book_id', sa.Integer(), nullable=False),
        sa.Column('source_id', sa.String(length=16), nullable=False),
        sa.Column('number', sa.Integer(), nullable=True),
        sa.Column('title', sa.Text(), nullable=True),
        sa.Column('title_arabic', sa.Text(), nullable=True),
        sa.Column('raw_artifact_id', sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(['book_id'], ['hadith.books.id'], name=op.f('fk_chapters_book_id_books')),
        sa.ForeignKeyConstraint(['collection_id'], ['hadith.collections.id'], name=op.f('fk_chapters_collection_id_collections')),
        sa.ForeignKeyConstraint(['raw_artifact_id'], ['metadata.raw_artifacts.id'], name=op.f('fk_chapters_raw_artifact_id_raw_artifacts')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_chapters')),
        sa.UniqueConstraint('book_id', 'source_id', name='book_chapter_source'),
        schema='hadith',
    )
    op.create_index(op.f('ix_hadith_chapters_book_id'), 'chapters', ['book_id'], unique=False, schema='hadith')

    op.add_column('hadiths', sa.Column('chapter_id', sa.Integer(), nullable=True), schema='hadith')
    op.create_foreign_key(
        op.f('fk_hadiths_chapter_id_chapters'), 'hadiths', 'chapters',
        ['chapter_id'], ['id'], source_schema='hadith', referent_schema='hadith',
    )
    op.create_index(op.f('ix_hadith_hadiths_chapter_id'), 'hadiths', ['chapter_id'], unique=False, schema='hadith')

    op.add_column('hadith_texts', sa.Column('urn', sa.BigInteger(), nullable=True), schema='hadith')
    op.add_column('hadith_texts', sa.Column('alignment', sa.String(length=16), nullable=True), schema='hadith')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('hadith_texts', 'alignment', schema='hadith')
    op.drop_column('hadith_texts', 'urn', schema='hadith')
    op.drop_index(op.f('ix_hadith_hadiths_chapter_id'), table_name='hadiths', schema='hadith')
    op.drop_constraint(op.f('fk_hadiths_chapter_id_chapters'), 'hadiths', schema='hadith', type_='foreignkey')
    op.drop_column('hadiths', 'chapter_id', schema='hadith')
    op.drop_index(op.f('ix_hadith_chapters_book_id'), table_name='chapters', schema='hadith')
    op.drop_table('chapters', schema='hadith')
