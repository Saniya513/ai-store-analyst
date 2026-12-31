"""Reading the policy documents, cutting them into pieces, and searching them.

Search is "hybrid": it combines meaning (vector search with pgvector) and words
(PostgreSQL full-text search, matching any of the question's words and ranking
pieces with more matches higher), then merges the two rankings.
"""
import re
from dataclasses import dataclass
from pathlib import Path

from pgvector.sqlalchemy import Vector
from sqlalchemy import Computed, Index, Text, delete, select, text
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.rag.embeddings import DIMENSIONS, Embedder
from app.store import Base, session

DOCS_DIR = Path(__file__).resolve().parents[2] / "docs" / "policies"
MAX_WORDS = 300


class DocChunk(Base):
    __tablename__ = "doc_chunks"

    id: Mapped[int] = mapped_column(primary_key=True)
    document: Mapped[str] = mapped_column(Text)
    section: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    embedder: Mapped[str] = mapped_column(Text, default="")  # which method made the vector
    embedding = mapped_column(Vector(DIMENSIONS))
    tsv = mapped_column(TSVECTOR, Computed("to_tsvector('english', section || ' ' || content)", persisted=True))

    __table_args__ = (Index("doc_chunks_tsv_idx", "tsv", postgresql_using="gin"),)


@dataclass
class Chunk:
    document: str
    section: str
    content: str


def split_markdown(name: str, markdown: str) -> list[Chunk]:
    """One chunk per '## ' section, split further if a section is long."""
    title = name
    chunks: list[Chunk] = []
    for block in re.split(r"(?m)^## ", markdown):
        lines = block.strip().splitlines()
        if not lines:
            continue
        if lines[0].startswith("# "):
            title = lines[0][2:].strip()
            continue
        section, body = lines[0].strip(), " ".join(l.strip() for l in lines[1:] if l.strip())
        words = body.split()
        for start in range(0, len(words), MAX_WORDS):
            chunks.append(Chunk(title, section, " ".join(words[start:start + MAX_WORDS])))
    return chunks


def load_chunks(directory: Path = DOCS_DIR) -> list[Chunk]:
    chunks = []
    for path in sorted(directory.glob("*.md")):
        chunks += split_markdown(path.stem, path.read_text())
    return chunks


def reindex(embedder: Embedder, directory: Path = DOCS_DIR) -> int:
    """Re-read every document into the doc_chunks table. Returns how many pieces were stored."""
    chunks = load_chunks(directory)
    vectors = embedder.embed([f"{c.section}. {c.content}" for c in chunks])
    with session() as db:
        db.execute(delete(DocChunk))
        db.add_all(DocChunk(document=c.document, section=c.section, content=c.content, embedding=v,
                            embedder=embedder.name)
                   for c, v in zip(chunks, vectors))
        db.commit()
    return len(chunks)


HYBRID_SQL = text("""
WITH by_meaning AS (
    SELECT id, row_number() OVER (ORDER BY embedding <=> CAST(:vec AS vector)) AS r
    FROM doc_chunks ORDER BY embedding <=> CAST(:vec AS vector) LIMIT 10
), by_words AS (
    SELECT id, row_number() OVER (ORDER BY ts_rank(tsv, q) DESC) AS r
    FROM doc_chunks, to_tsquery('english', NULLIF(replace(plainto_tsquery('english', :query)::text, ' & ', ' | '), '')) AS q
    WHERE tsv @@ q ORDER BY ts_rank(tsv, q) DESC LIMIT 10
)
SELECT c.document, c.section, c.content,
       COALESCE(1.0 / (60 + m.r), 0) + COALESCE(1.0 / (60 + w.r), 0) AS score
FROM doc_chunks c
LEFT JOIN by_meaning m ON m.id = c.id
LEFT JOIN by_words w ON w.id = c.id
WHERE m.id IS NOT NULL OR w.id IS NOT NULL
ORDER BY score DESC
LIMIT :k
""")


def search(query: str, embedder: Embedder, k: int = 3) -> list[dict]:
    """Find the k pieces that best match the query, by meaning and by words (reciprocal rank fusion)."""
    with session() as db:
        built_with = db.scalar(select(DocChunk.embedder).limit(1))
    if built_with != embedder.name:  # vectors from different methods can't be compared
        reindex(embedder)
    vec = embedder.embed([query])[0]
    with session() as db:
        rows = db.execute(HYBRID_SQL, {"vec": str(vec), "query": query, "k": k}).all()
    return [{"document": r.document, "section": r.section, "text": r.content} for r in rows]
