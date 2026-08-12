from pathlib import Path

from shelfsignal_rag.config import RAGConfig
from shelfsignal_rag.ingest import chunk_markdown, split_complete


def test_split_complete_has_no_silent_loss():
    text = "\n\n".join(f"paragraph {i} " + "x" * 80 for i in range(30))
    chunks = split_complete(text, 300, 40)
    cursor = 0
    for chunk in chunks:
        found = text.find(chunk, cursor)
        assert found >= 0
        cursor = found + len(chunk) - 40
    assert chunks[-1].endswith(text[-80:])


def test_markdown_preserves_headings_and_tail(tmp_path: Path):
    path = tmp_path / "doc.md"
    path.write_text("# Top\nintro\n## Child\n" + "tail " * 1000)
    cfg = RAGConfig(root=tmp_path, chunk_chars=250, overlap_chars=30, sources=("doc.md",))
    chunks = chunk_markdown(path, "doc.md", cfg)
    assert any(chunk.section_path == ["Top", "Child"] for chunk in chunks)
    assert chunks[-1].text.endswith("tail ")
    assert len({chunk.id for chunk in chunks}) == len(chunks)
