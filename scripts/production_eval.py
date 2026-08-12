#!/usr/bin/env python3
"""Production-style stockout EWS evaluation.

Fixes the credibility gaps in the portfolio metrics:
- Freeze alert thresholds on 2024 H2 validation (no 2025 leakage)
- Compare XGBoost vs simple inventory / days-of-supply rules
- Report actionable (lead-time-aware) coverage, not only any-prior-alert coverage
- Report alert volume, precision, and protectable revenue honestly
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.metrics import average_precision_score, f1_score, precision_score, recall_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from xgboost import XGBClassifier

ROOT = Path(__file__).resolve().parents[1]
TARGET = "stockout_next_7d"
TARGET_HORIZON_DAYS = 7
NUMERIC = [
    "units_sold",
    "revenue",
    "promoted_sales_days",
    "sales_last_7d",
    "sales_last_14d",
    "avg_daily_demand_7d",
    "avg_daily_demand_14d",
    "units_on_hand",
    "units_in_backroom",
    "days_of_supply",
    "computed_days_of_supply",
    "recent_replenishment_qty",
    "days_since_last_replenishment",
    "avg_supplier_lead_time",
    "historical_stockout_frequency",
    "unit_price",
    "unit_cost",
    "reorder_point",
    "safety_stock",
]
CATEGORICAL = [
    "brand",
    "category",
    "subcategory",
    "is_perishable",
    "region",
    "store_format",
    "foot_traffic_tier",
]


def _features(df: pd.DataFrame) -> tuple[list[str], list[str]]:
    numeric = [c for c in NUMERIC if c in df.columns]
    categorical = [c for c in CATEGORICAL if c in df.columns]
    return numeric, categorical


def _preprocessor(numeric: list[str], categorical: list[str]) -> ColumnTransformer:
    return ColumnTransformer(
        transformers=[
            ("num", SimpleImputer(strategy="median"), numeric),
            (
                "cat",
                Pipeline(
                    [
                        ("imputer", SimpleImputer(strategy="most_frequent")),
                        ("onehot", OneHotEncoder(handle_unknown="ignore")),
                    ]
                ),
                categorical,
            ),
        ],
        sparse_threshold=0,
    )


def train_model(train: pd.DataFrame) -> tuple[Pipeline, list[str]]:
    numeric, categorical = _features(train)
    features = numeric + categorical
    y = train[TARGET].astype(int)
    scale_pos_weight = max((y == 0).sum() / max((y == 1).sum(), 1), 1)
    model = Pipeline(
        [
            ("prep", _preprocessor(numeric, categorical)),
            (
                "model",
                XGBClassifier(
                    n_estimators=250,
                    max_depth=5,
                    learning_rate=0.06,
                    subsample=0.85,
                    colsample_bytree=0.85,
                    eval_metric="logloss",
                    objective="binary:logistic",
                    tree_method="hist",
                    random_state=42,
                    scale_pos_weight=scale_pos_weight,
                    n_jobs=4,
                ),
            ),
        ]
    )
    model.fit(train[features], y)
    return model, features


def score_frame(df: pd.DataFrame, model: Pipeline, features: list[str]) -> pd.DataFrame:
    out = df.copy()
    out["model_probability"] = model.predict_proba(out[features])[:, 1]
    return out


def rule_scores(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    dos = out["computed_days_of_supply"].fillna(999)
    lead = out["avg_supplier_lead_time"].fillna(0).clip(lower=1)
    # Higher score = more urgent. Invert DoS into a 0-1-ish risk proxy.
    out["rule_dos_le_7"] = (dos <= 7).astype(float)
    out["rule_dos_le_lead"] = (dos <= lead).astype(float)
    out["rule_dos_le_lead_plus_3"] = (dos <= (lead + 3)).astype(float)
    # Continuous inventory urgency score for ranking under alert budgets.
    out["rule_urgency"] = 1.0 / (1.0 + dos.clip(lower=0))
    return out


def row_metrics(y_true: np.ndarray, alert: np.ndarray) -> dict:
    y_true = y_true.astype(int)
    alert = alert.astype(int)
    tp = int(((alert == 1) & (y_true == 1)).sum())
    fp = int(((alert == 1) & (y_true == 0)).sum())
    fn = int(((alert == 0) & (y_true == 1)).sum())
    tn = int(((alert == 0) & (y_true == 0)).sum())
    return {
        "rows": int(len(y_true)),
        "alerts": int(alert.sum()),
        "alert_rate": float(alert.mean()) if len(alert) else 0.0,
        "true_positives": tp,
        "false_alerts": fp,
        "missed_labels": fn,
        "precision": float(precision_score(y_true, alert, zero_division=0)),
        "recall": float(recall_score(y_true, alert, zero_division=0)),
        "f1": float(f1_score(y_true, alert, zero_division=0)),
        "specificity": tn / (tn + fp) if (tn + fp) else 0.0,
    }


def tune_threshold(
    val: pd.DataFrame,
    score_col: str,
    *,
    mode: str = "f1",
    max_alert_rate: float | None = None,
    min_precision: float | None = None,
) -> float:
    scores = val[score_col].to_numpy()
    y = val[TARGET].astype(int).to_numpy()
    candidates = np.unique(np.quantile(scores, np.linspace(0.05, 0.95, 37)))
    best_threshold = 0.5
    best_value = -1.0
    for threshold in candidates:
        alert = scores >= threshold
        if max_alert_rate is not None and alert.mean() > max_alert_rate:
            continue
        metrics = row_metrics(y, alert)
        if min_precision is not None and metrics["precision"] < min_precision:
            continue
        if mode == "f1":
            value = metrics["f1"]
        elif mode == "precision_at_recall":
            # Prefer high precision while keeping recall reasonably high.
            value = metrics["precision"] if metrics["recall"] >= 0.70 else -1.0
        else:
            value = metrics["f1"]
        if value > best_value:
            best_value = value
            best_threshold = float(threshold)
    return best_threshold


def event_table(df: pd.DataFrame) -> pd.DataFrame:
    events = df.loc[
        df["stockout_start_today"] == 1,
        [
            "store_id",
            "sku_id",
            "date",
            "estimated_lost_revenue",
            "estimated_lost_units",
            "avg_supplier_lead_time",
            "computed_days_of_supply",
            "category",
        ],
    ].copy()
    events = events.rename(columns={"date": "stockout_date"})
    events["required_lead_days"] = np.ceil(events["avg_supplier_lead_time"].fillna(1).clip(lower=1)).astype(int)
    events["lookback_days"] = np.maximum(7, events["required_lead_days"] + 3).clip(upper=14)
    return events.reset_index(drop=True)


def evaluate_events(scored: pd.DataFrame, events: pd.DataFrame, alert_col: str) -> dict:
    """Event-level evaluation with any-prior vs lead-time-actionable coverage."""
    keyed = scored[["store_id", "sku_id", "date", alert_col]].copy()
    keyed["date"] = pd.to_datetime(keyed["date"])
    events = events.copy()
    events["stockout_date"] = pd.to_datetime(events["stockout_date"])

    covered = 0
    actionable = 0
    missed = 0
    warning_days: list[int] = []
    actionable_warning_days: list[int] = []
    protectable_revenue = 0.0
    any_prior_revenue = 0.0
    missed_revenue = 0.0
    total_revenue = float(events["estimated_lost_revenue"].fillna(0).sum())

    # Index alerts for fast lookup.
    alert_days = keyed.loc[keyed[alert_col] == 1].copy()
    alert_map: dict[tuple[str, str], np.ndarray] = {}
    for (store_id, sku_id), group in alert_days.groupby(["store_id", "sku_id"], sort=False):
        alert_map[(store_id, sku_id)] = group["date"].to_numpy()

    for event in events.itertuples(index=False):
        dates = alert_map.get((event.store_id, event.sku_id))
        revenue = float(event.estimated_lost_revenue or 0)
        if dates is None or len(dates) == 0:
            missed += 1
            missed_revenue += revenue
            continue

        stockout_date = np.datetime64(event.stockout_date, "D")
        lookback = int(event.lookback_days)
        required = int(event.required_lead_days)
        window_start = stockout_date - np.timedelta64(lookback, "D")
        window_end = stockout_date - np.timedelta64(1, "D")
        in_window = dates[(dates >= window_start) & (dates <= window_end)]
        if len(in_window) == 0:
            missed += 1
            missed_revenue += revenue
            continue

        first_alert = in_window.min()
        days_before = int((stockout_date - first_alert) / np.timedelta64(1, "D"))
        covered += 1
        any_prior_revenue += revenue
        warning_days.append(days_before)
        if days_before >= required:
            actionable += 1
            actionable_warning_days.append(days_before)
            protectable_revenue += revenue
        else:
            # Prior alert existed, but too late relative to supplier lead time.
            missed_revenue += 0.0  # still counted in any-prior; not in protectable

    n = len(events)
    return {
        "stockout_events": n,
        "any_prior_covered_events": covered,
        "any_prior_coverage_rate": covered / n if n else 0.0,
        "actionable_covered_events": actionable,
        "actionable_coverage_rate": actionable / n if n else 0.0,
        "too_late_or_missed_events": n - actionable,
        "missed_no_prior_alert_events": missed,
        "avg_warning_days_any_prior": float(np.mean(warning_days)) if warning_days else 0.0,
        "avg_warning_days_actionable": float(np.mean(actionable_warning_days)) if actionable_warning_days else 0.0,
        "total_stockout_revenue": total_revenue,
        "any_prior_protectable_revenue": any_prior_revenue,
        "lead_time_protectable_revenue": protectable_revenue,
        "not_actionably_protectable_revenue": total_revenue - protectable_revenue,
    }


def evaluate_under_daily_budget(
    scored: pd.DataFrame,
    events: pd.DataFrame,
    score_col: str,
    *,
    top_k_per_store_day: int,
) -> dict:
    """Keep only top-K alerts per store-day by score, then measure event coverage."""
    ranked = scored.sort_values(["store_id", "date", score_col], ascending=[True, True, False]).copy()
    ranked["rank"] = ranked.groupby(["store_id", "date"]).cumcount() + 1
    ranked["budget_alert"] = (ranked["rank"] <= top_k_per_store_day) & (ranked[score_col] > 0)
    # For continuous rule urgency / model probs, also require a floor so zeros don't fill budget.
    if score_col.startswith("rule_"):
        ranked["budget_alert"] = ranked["budget_alert"] & (ranked[score_col] >= ranked[score_col].quantile(0.70))
    else:
        ranked["budget_alert"] = ranked["budget_alert"] & (ranked[score_col] >= 0.35)
    row = row_metrics(ranked[TARGET].to_numpy(), ranked["budget_alert"].to_numpy())
    event = evaluate_events(ranked, events, "budget_alert")
    return {"top_k_per_store_day": top_k_per_store_day, "row": row, "event": event}


def policy_summary(
    name: str,
    scored: pd.DataFrame,
    events: pd.DataFrame,
    alert_col: str,
    extra: dict | None = None,
    row_scored: pd.DataFrame | None = None,
) -> dict:
    # Keep right-censored rows available for alert-to-event matching, but do
    # not include them in classification metrics.
    metric_rows = row_scored if row_scored is not None else scored
    row = row_metrics(metric_rows[TARGET].to_numpy(), metric_rows[alert_col].to_numpy())
    event = evaluate_events(scored, events, alert_col)
    out = {"policy": name, "row": row, "event": event}
    if extra:
        out["config"] = extra
    return out


def main() -> None:
    print("Loading modeling table...")
    df = pd.read_parquet(ROOT / "data" / "processed" / "modeling_table.parquet")
    df["date"] = pd.to_datetime(df["date"])
    for col in CATEGORICAL:
        if col in df.columns:
            df[col] = df[col].astype(str)

    # Purge the target horizon at each boundary so labels never reach into the
    # following split.
    train = df[(df["date"] >= "2024-01-01") & (df["date"] < "2024-06-24")].copy()
    val = df[(df["date"] >= "2024-07-01") & (df["date"] < "2024-12-25")].copy()
    test = df[(df["date"] >= "2025-01-01") & (df["date"] < "2026-01-01")].copy()
    print(f"Split sizes train={len(train):,} val={len(val):,} test={len(test):,}")

    print("Training XGBoost on 2024 H1 (frozen before validation/test)...")
    model, features = train_model(train)
    val = score_frame(val, model, features)
    test = score_frame(test, model, features)
    val = rule_scores(val)
    test = rule_scores(test)

    pr_auc_val = float(average_precision_score(val[TARGET], val["model_probability"]))
    pr_auc_test = float(average_precision_score(test[TARGET], test["model_probability"]))
    print(f"PR-AUC val={pr_auc_val:.4f} test={pr_auc_test:.4f}")

    # Freeze thresholds on validation only.
    thr_f1 = tune_threshold(val, "model_probability", mode="f1")
    thr_budget = tune_threshold(val, "model_probability", mode="f1", max_alert_rate=0.12)
    thr_precision = tune_threshold(val, "model_probability", mode="precision_at_recall", min_precision=0.55)
    print(f"Frozen thresholds: f1={thr_f1:.4f} alert_rate<=12%={thr_budget:.4f} precision-focused={thr_precision:.4f}")

    val_events = event_table(val)
    test_events = event_table(test)

    # Build alert columns on test with frozen thresholds / rules.
    test["alert_model_old_0_35"] = test["model_probability"] >= 0.35
    test["alert_model_f1"] = test["model_probability"] >= thr_f1
    test["alert_model_budget"] = test["model_probability"] >= thr_budget
    test["alert_model_precision"] = test["model_probability"] >= thr_precision
    # Actionable model alert: model risk AND inventory already inside lead-time + buffer.
    lead = test["avg_supplier_lead_time"].fillna(1).clip(lower=1)
    test["alert_model_actionable"] = (test["model_probability"] >= thr_f1) & (
        test["computed_days_of_supply"].fillna(999) <= (lead + 3)
    )
    test["alert_rule_dos_7"] = test["rule_dos_le_7"] >= 1
    test["alert_rule_dos_lead"] = test["rule_dos_le_lead"] >= 1
    test["alert_rule_dos_lead_plus_3"] = test["rule_dos_le_lead_plus_3"] >= 1

    # The last seven dates have incomplete future-outcome windows. They are
    # still scored because their alerts can precede real events, but they are
    # excluded from row-level precision/recall calculations.
    test_row_metrics = test[test["date"] < "2025-12-25"].copy()

    policies = [
        policy_summary("rule_dos_le_7", test, test_events, "alert_rule_dos_7", row_scored=test_row_metrics),
        policy_summary("rule_dos_le_lead_time", test, test_events, "alert_rule_dos_lead", row_scored=test_row_metrics),
        policy_summary("rule_dos_le_lead_plus_3", test, test_events, "alert_rule_dos_lead_plus_3", row_scored=test_row_metrics),
        policy_summary("model_threshold_0.35_portfolio", test, test_events, "alert_model_old_0_35", {"threshold": 0.35}, test_row_metrics),
        policy_summary("model_frozen_f1", test, test_events, "alert_model_f1", {"threshold": thr_f1, "tuned_on": "2024H2"}, test_row_metrics),
        policy_summary(
            "model_frozen_alert_rate_cap_12pct",
            test,
            test_events,
            "alert_model_budget",
            {"threshold": thr_budget, "tuned_on": "2024H2", "max_alert_rate": 0.12},
            test_row_metrics,
        ),
        policy_summary(
            "model_frozen_precision_focused",
            test,
            test_events,
            "alert_model_precision",
            {"threshold": thr_precision, "tuned_on": "2024H2"},
            test_row_metrics,
        ),
        policy_summary(
            "model_frozen_f1_and_dos_within_lead_plus_3",
            test,
            test_events,
            "alert_model_actionable",
            {"threshold": thr_f1, "extra_filter": "DoS <= lead_time + 3"},
            test_row_metrics,
        ),
    ]

    budgets = [
        evaluate_under_daily_budget(test, test_events, "model_probability", top_k_per_store_day=k)
        for k in (5, 10, 20)
    ]
    budgets_rule = [
        evaluate_under_daily_budget(test, test_events, "rule_urgency", top_k_per_store_day=k)
        for k in (5, 10, 20)
    ]

    # Validation sanity check for the chosen frozen F1 threshold.
    val["alert_model_f1"] = val["model_probability"] >= thr_f1
    val_policy = policy_summary("model_frozen_f1_on_validation", val, val_events, "alert_model_f1", {"threshold": thr_f1})

    # What does ML add over the best simple rule?
    rule = next(p for p in policies if p["policy"] == "rule_dos_le_lead_plus_3")
    model_f1 = next(p for p in policies if p["policy"] == "model_frozen_f1")
    model_act = next(p for p in policies if p["policy"] == "model_frozen_f1_and_dos_within_lead_plus_3")
    portfolio = next(p for p in policies if p["policy"] == "model_threshold_0.35_portfolio")

    comparison = {
        "portfolio_claim_vs_honest": {
            "portfolio_style_any_prior_coverage": portfolio["event"]["any_prior_coverage_rate"],
            "portfolio_style_any_prior_revenue": portfolio["event"]["any_prior_protectable_revenue"],
            "honest_actionable_coverage_same_policy": portfolio["event"]["actionable_coverage_rate"],
            "honest_lead_time_protectable_revenue_same_policy": portfolio["event"]["lead_time_protectable_revenue"],
            "false_alerts": portfolio["row"]["false_alerts"],
            "precision": portfolio["row"]["precision"],
        },
        "ml_lift_over_rule": {
            "rule_actionable_coverage": rule["event"]["actionable_coverage_rate"],
            "model_f1_actionable_coverage": model_f1["event"]["actionable_coverage_rate"],
            "model_actionable_filter_coverage": model_act["event"]["actionable_coverage_rate"],
            "rule_false_alerts": rule["row"]["false_alerts"],
            "model_f1_false_alerts": model_f1["row"]["false_alerts"],
            "model_actionable_filter_false_alerts": model_act["row"]["false_alerts"],
            "rule_precision": rule["row"]["precision"],
            "model_f1_precision": model_f1["row"]["precision"],
            "model_actionable_filter_precision": model_act["row"]["precision"],
        },
    }

    results = {
        "definition": {
            "train": "2024-01-01 to 2024-06-23 (7-day boundary purge)",
            "validation_threshold_tuning": "2024-07-01 to 2024-12-24 (7-day boundary purge)",
            "test": "2025-01-01 to 2025-12-31",
            "test_row_metrics": "2025-01-01 to 2025-12-24; later rows scored only for event matching",
            "any_prior_alert": "Alert in [stockout - lookback, stockout - 1], lookback=max(7, lead+3) capped at 14",
            "actionable_alert": "Any-prior alert AND first alert is at least supplier lead_time days before stockout",
            "protectable_revenue": "Sum of estimated_lost_revenue for events with an actionable prior alert (not claimed as saved)",
            "no_test_leakage": "Thresholds frozen on purged 2024 H2 only; no SKU miss watchlist",
            "business_impact_limit": "Retrospective association only; no intervention or realized-savings claim",
        },
        "data": {
            "train_rows": len(train),
            "val_rows": len(val),
            "test_rows_scored": len(test),
            "test_rows_with_complete_labels": len(test_row_metrics),
            "test_events": len(test_events),
            "test_stockout_revenue": float(test_events["estimated_lost_revenue"].fillna(0).sum()),
            "pr_auc_validation": pr_auc_val,
            "pr_auc_test": pr_auc_test,
            "frozen_thresholds": {
                "f1": thr_f1,
                "alert_rate_cap_12pct": thr_budget,
                "precision_focused": thr_precision,
            },
        },
        "validation_check": val_policy,
        "policies_on_2025_test": policies,
        "daily_alert_budget_model": budgets,
        "daily_alert_budget_rule": budgets_rule,
        "comparison": comparison,
    }

    out_dir = ROOT / "reports" / "tables"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_json = out_dir / "production_eval_results.json"
    out_json.write_text(json.dumps(results, indent=2))

    # Compact CSV for quick scanning.
    rows = []
    for p in policies:
        rows.append(
            {
                "policy": p["policy"],
                "alerts": p["row"]["alerts"],
                "false_alerts": p["row"]["false_alerts"],
                "precision": p["row"]["precision"],
                "recall": p["row"]["recall"],
                "f1": p["row"]["f1"],
                "any_prior_coverage": p["event"]["any_prior_coverage_rate"],
                "actionable_coverage": p["event"]["actionable_coverage_rate"],
                "lead_time_protectable_revenue": p["event"]["lead_time_protectable_revenue"],
                "avg_warning_days_actionable": p["event"]["avg_warning_days_actionable"],
            }
        )
    pd.DataFrame(rows).to_csv(out_dir / "production_eval_policies.csv", index=False)

    print("\n=== 2025 TEST POLICY COMPARISON ===")
    print(pd.DataFrame(rows).to_string(index=False, float_format=lambda x: f"{x:.3f}"))
    print(f"\nWrote {out_json}")
    print(f"Wrote {out_dir / 'production_eval_policies.csv'}")


if __name__ == "__main__":
    main()
