# ShelfSignal
## Retail stockout early-warning system

Project explanation and technical guide  
Evaluation scope: 10 anonymized demo stores  
Authoritative evaluation: frozen-policy 2025 retrospective test

---

## 1. Executive summary

ShelfSignal is a retail analytics and machine-learning prototype that estimates whether a store and product combination is likely to begin a stockout during the next seven days. Its purpose is to give inventory teams enough warning to investigate shelf availability, reorder stock, expedite a delivery, or transfer inventory from another location.

The project combines sales, inventory, replenishment, product, store, supplier, promotion, and historical stockout information. It converts those sources into one daily modeling row for every active store-SKU pair, trains an XGBoost classifier, and exposes the results through a React dashboard and FastAPI backend.

This project is a retrospective backtest on anonymized demo data. It did not send alerts to store operators or observe actions taken after an alert. Therefore, dollar values in the dashboard are historical estimated stockout losses associated with alert status. They are not realized revenue savings and do not prove that an alert prevented a stockout.

## 2. Business problem

A stockout occurs when customer demand cannot be fulfilled because a product is unavailable on the shelf or in usable inventory. Stockouts can cause lost sales, customer dissatisfaction, substitution to a competitor, and emergency replenishment costs.

ShelfSignal frames the prediction problem as:

    For store S, product K, and date D:
    Will a stockout begin during D+1 through D+7?

The target is named `stockout_next_7d`. A positive prediction creates a candidate alert. The intended operational actions include:

- Move available backroom inventory to the shelf.
- Confirm an expected replenishment.
- Expedite or increase a purchase order.
- Transfer inventory from another store.
- Monitor a high-risk item more frequently.

## 3. Data scope

The publishable dataset covers 10 anonymized demo stores. Identifiers, names, barcodes, suppliers, and store geography were replaced or generalized. Operational patterns such as dates, quantities, prices, product categories, inventory levels, lead times, stockout durations, causes, and estimated losses were retained.

Primary sources include:

- Sales transactions
- Inventory snapshots
- Replenishment logs
- Stockout events
- Products and categories
- Store attributes
- Suppliers
- Promotions
- Store layout
- Demand forecasts

The repository does not provide independent provenance or a live intervention log. Results must therefore be described as demo-data backtest performance, not externally validated retailer performance.

## 4. Modeling-table construction

The feature pipeline builds a complete daily calendar for every selected store-SKU pair. Transaction data is aggregated by day, and operational tables are joined using store ID, SKU ID, and date.

Important time-safety rules include:

- Seven-day and fourteen-day sales totals use sales shifted by one day.
- Historical stockout frequency excludes the current event.
- The prediction label starts on the following day rather than the current day.
- Inventory values can be forward-filled only from previously observed snapshots.
- Replenishment features use previously observed receipts.

Example numeric features:

- Units sold today
- Sales during the previous 7 and 14 days
- Average daily demand
- Units on hand
- Units in the backroom
- Computed days of supply
- Recent replenishment quantity
- Days since replenishment
- Supplier lead time
- Historical stockout frequency
- Unit price and unit cost
- Reorder point and safety stock

Example categorical features:

- Brand
- Category and subcategory
- Perishable indicator
- Region
- Store format
- Foot-traffic tier

## 5. Model and alert policy

The main model is an XGBoost binary classifier. It uses median imputation for numeric features and one-hot encoding for categorical features. Class weighting helps account for the imbalance between ordinary days and days preceding stockouts.

The production-style evaluation uses three chronological periods:

    Training:              2024-01-01 through 2024-06-23
    Threshold validation:  2024-07-01 through 2024-12-24
    Final test:            2025-01-01 through 2025-12-31

Seven days are purged at training and validation boundaries so a seven-day future label cannot cross into the following split. For row-level test metrics, dates after 2025-12-24 are excluded because the dataset does not contain their complete seven-day future outcome window. Those dates can still be scored when matching alerts to recorded events.

The selected policy is `model_frozen_f1`. Its probability threshold is chosen only on the 2024 H2 validation period and then frozen before the 2025 test. The corrected threshold is approximately 0.6964.

No product-specific corrections based on known 2025 misses are permitted. This prevents test-set knowledge from being incorporated into the alert policy.

## 6. Evaluation metrics

### Row-level evaluation

Each row represents one store, SKU, and scoring date.

    Precision = true positives / all alert rows
    Recall    = true positives / all positive-label rows
    F1        = harmonic mean of precision and recall
    Alert rate = alert rows / all scored rows

Because multiple dates before the same event can have positive seven-day labels, row-level positive counts are not unique stockout-event counts.

### Event-level evaluation

Each recorded stockout start is counted once. For an event with supplier lead time L:

    Required lead days = ceiling(max(L, 1))
    Lookback days = min(max(7, required lead days + 3), 14)

An event has an any-prior alert if at least one alert for the same store and SKU occurs inside the lookback window and before the event date.

An event has a lead-time-actionable alert if its first alert in that window occurs at least the required supplier lead time before the event.

Any-prior coverage is useful diagnostically, but it is easy to overinterpret. Lead-time-actionable coverage is stricter because it asks whether the warning arrived early enough to attempt replenishment. Even actionable coverage does not guarantee that inventory was available or that an intervention would succeed.

## 7. Corrected 2025 results

The following numbers come from the regenerated `model_frozen_f1` policy after boundary purging and right-censoring corrections.

Row-level results:

    Complete-label test rows: 286,395
    Alert rows:                 35,626
    True positives:             21,243
    False alerts:               14,383
    Missed positive labels:      2,879
    Correct no-alert rows:      247,890
    Precision:                    59.63%
    Recall:                       88.06%
    F1 score:                     71.11%
    Accuracy:                     93.97%

Event-level results:

    Recorded 2025 stockout events:           3,888
    Events with any prior alert:              3,743
    Any-prior event coverage:                 96.27%
    Events with actionable prior alerts:      2,490
    Lead-time-actionable coverage:            64.04%
    Events too late or without an alert:      1,398
    Average actionable warning:                8.89 days

Historical loss attribution:

    Total estimated stockout loss:            $6,264,446.53
    Loss associated with any prior alert:     $6,091,833.66
    Loss associated with actionable alerts:  $3,586,575.83
    Loss not actionably covered:              $2,677,870.70

These dollar values segment historical estimated losses. They are not counterfactual estimates of avoided loss and must not be described as revenue saved.

## 8. Baseline comparison and practical value

The model is compared with simple inventory rules, including alerts when days of supply are less than or equal to supplier lead time plus three days.

The simple rule can achieve high event coverage, but it produces substantially more false alerts. The credible value proposition of the ML model is therefore alert prioritization and reduced alert fatigue while retaining useful coverage—not a claim that machine learning prevents every stockout.

For example, the corrected frozen model produces approximately 14,383 false-positive rows at 59.63% precision. The broad `days of supply <= lead time + 3` rule produces approximately 49,506 false-positive rows at 28.8% precision. The rule has slightly higher actionable event coverage, but its operational workload is much larger.

## 9. Application architecture

    PostgreSQL raw tables
            |
            v
    Daily store-SKU modeling table
            |
            v
    Feature engineering and labels
            |
            v
    XGBoost model and frozen alert policy
            |
            v
    2025 scored rows and evaluation artifact
            |
            +-------------------+
            |                   |
            v                   v
       FastAPI backend      Static demo fallback
            |                   |
            +---------+---------+
                      v
                React dashboard

The backend reads PostgreSQL for interactive data and reads the authoritative production-evaluation artifact for the 10-store Results page. When no API URL is configured, the frontend uses a static fallback containing the same corrected core metrics.

## 10. Dashboard pages

Overview presents the project scope, chronological evaluation design, stockout-event count, and lead-time-actionable coverage.

Risk Dashboard provides descriptive views of historical stockout patterns, revenue loss, causes, durations, products, and categories.

Predictions allows store and SKU exploration, including estimated probability, days of supply, inventory, recent demand, risk drivers, and recommended actions.

Results presents the frozen-policy 2025 backtest, row-level confusion matrix, event coverage, historical loss attribution, and explicit limitations.

Assistant provides explanations of metrics, thresholds, drivers, and recommended actions. It is guarded against describing historical loss attribution as realized savings.

## 11. Responsible interpretation

What the project demonstrates:

- A complete retail data-to-dashboard ML workflow.
- Time-aware feature engineering.
- Chronological train, validation, and test separation.
- Frozen threshold selection.
- Row-level and event-level evaluation.
- Comparison with simple operational rules.
- Attention to alert workload and lead time.

What the project does not demonstrate:

- Causal prevention of stockouts.
- Realized revenue savings.
- Performance at unseen retailers.
- Performance at unseen stores through a store-holdout study.
- Availability of replenishment inventory after every alert.
- Human adoption or response to recommendations.

A production pilot should run in shadow mode, record every alert and operator decision, measure inventory availability and action completion, and compare outcomes with a suitable control group.

## 12. Running the project

Install Python dependencies:

    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    pip install -e .

Run the corrected evaluation:

    python3.13 scripts/production_eval.py

Start the backend when PostgreSQL is available:

    DATABASE_URL=postgresql:///retail_stockout \
      .venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

Start the frontend:

    cd frontend
    npm install
    npm run dev -- --host 127.0.0.1 --port 5173

The authoritative evaluation files are:

- `reports/tables/production_eval_results.json`
- `reports/tables/production_eval_policies.csv`

## 13. Recommended next steps

1. Add store-holdout and rolling-origin evaluation.
2. Add probability calibration and calibration plots.
3. Bootstrap confidence intervals for event coverage and loss attribution.
4. Record prediction timestamps and confirm feature availability at scoring time.
5. Replace historical loss attribution with an intervention-based pilot.
6. Track operator actions, inventory availability, service levels, and actual avoided loss.
7. Monitor drift, alert volume, precision, and coverage after deployment.

---

ShelfSignal should be presented as a credible retrospective decision-support prototype. Its strongest demonstrated value is prioritizing stockout risk with a manageable alert workload. Business impact remains a hypothesis to validate through live operational testing.
