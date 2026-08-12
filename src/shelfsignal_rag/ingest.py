from __future__ import annotations

import csv
import hashlib
import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from .config import RAGConfig


@dataclass(frozen=True)
class Chunk:
    id: str
    source: str
    source_type: str
    authority: int
    heading: str
    section_path: list[str]
    text: str
    part: int
    modified_at: str

    def to_dict(self) -> dict:
        return asdict(self)


def _stable_id(source: str, heading: str, part: int, text: str) -> str:
    digest = hashlib.sha256(f"{source}\0{heading}\0{part}\0{text}".encode()).hexdigest()[:12]
    slug = re.sub(r"[^a-z0-9]+", "_", heading.lower()).strip("_")[:48] or "root"
    return f"{Path(source).name}:{slug}.{part}.{digest}"


def authority_for(source: str) -> int:
    if source in {"reports/tables/production_eval_results.json", "docs/rag_calculation_guide.md"}:
        return 3
    if source.startswith("reports/tables/") or "ShelfSignal_Project_Explanation" in source:
        return 2
    return 1


def split_complete(text: str, max_chars: int, overlap: int) -> list[str]:
    """Split without dropping content, preferring paragraph/sentence boundaries."""
    if len(text) <= max_chars:
        return [text] if text.strip() else []
    parts: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            candidates = [text.rfind("\n\n", start + max_chars // 2, end), text.rfind(". ", start + max_chars // 2, end)]
            boundary = max(candidates)
            if boundary > start:
                end = boundary + (2 if text[boundary:boundary + 2] in {"\n\n", ". "} else 1)
        part = text[start:end]
        if part:
            parts.append(part)
        if end >= len(text):
            break
        start = max(start + 1, end - overlap)
    return parts


def _make_chunks(path: Path, source: str, source_type: str, sections: Iterable[tuple[list[str], str]], cfg: RAGConfig) -> list[Chunk]:
    modified = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
    chunks: list[Chunk] = []
    for hierarchy, body in sections:
        heading = " > ".join(hierarchy) if hierarchy else path.name
        for part, text in enumerate(split_complete(body, cfg.chunk_chars, cfg.overlap_chars)):
            chunks.append(Chunk(_stable_id(source, heading, part, text), source, source_type, authority_for(source), heading, hierarchy, text, part, modified))
    return chunks


def chunk_markdown(path: Path, source: str, cfg: RAGConfig) -> list[Chunk]:
    hierarchy: list[str] = []
    body: list[str] = []
    sections: list[tuple[list[str], str]] = []
    for line in path.read_text(encoding="utf-8").splitlines(keepends=True):
        match = re.match(r"^(#{1,6})\s+(.+?)\s*$", line)
        if match:
            if body:
                sections.append((hierarchy.copy(), "".join(body)))
                body = []
            level, title = len(match.group(1)), match.group(2)
            hierarchy = hierarchy[:level - 1] + [title]
        else:
            body.append(line)
    if body:
        sections.append((hierarchy.copy(), "".join(body)))
    return _make_chunks(path, source, "markdown", sections, cfg)


def chunk_json(path: Path, source: str, cfg: RAGConfig) -> list[Chunk]:
    data = json.loads(path.read_text(encoding="utf-8"))
    sections: list[tuple[list[str], str]] = []
    if isinstance(data, dict):
        for key, value in data.items():
            sections.append(([key], json.dumps({key: value}, indent=2, sort_keys=True)))
    else:
        sections.append(([path.stem], json.dumps(data, indent=2, sort_keys=True)))
    return _make_chunks(path, source, "json", sections, cfg)


def chunk_csv(path: Path, source: str, cfg: RAGConfig) -> list[Chunk]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    sections = [([f"row {i}"], json.dumps(row, sort_keys=True)) for i, row in enumerate(rows, 1)]
    return _make_chunks(path, source, "csv", sections, cfg)


def ingest_sources(cfg: RAGConfig) -> list[Chunk]:
    chunks: list[Chunk] = []
    for source in cfg.sources:
        path = cfg.root / source
        if not path.exists():
            continue
        if path.suffix.lower() == ".md":
            chunks.extend(chunk_markdown(path, source, cfg))
        elif path.suffix.lower() == ".json":
            chunks.extend(chunk_json(path, source, cfg))
        elif path.suffix.lower() == ".csv":
            chunks.extend(chunk_csv(path, source, cfg))
    return chunks


def source_hashes(cfg: RAGConfig) -> dict[str, str]:
    return {source: hashlib.sha256((cfg.root / source).read_bytes()).hexdigest() for source in cfg.sources if (cfg.root / source).exists()}
