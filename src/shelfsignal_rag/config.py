from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class RAGConfig:
    root: Path = PROJECT_ROOT
    index_dir: Path | None = None
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    chunk_chars: int = 1800
    overlap_chars: int = 250
    index_version: str = "1.0"
    sources: tuple[str, ...] = field(default_factory=lambda: (
        "reports/tables/production_eval_results.json",
        "docs/rag_calculation_guide.md",
        "docs/ShelfSignal_Project_Explanation.md",
        "reports/tables/data_profile.json",
        "reports/tables/evaluation_metrics.csv",
        "reports/tables/confusion_matrix.csv",
        "reports/tables/shap_feature_importance.csv",
        "reports/tables/stockout_action_recommendations.csv",
        "README.md",
    ))

    @property
    def resolved_index_dir(self) -> Path:
        return self.index_dir or self.root / "rag_index"
