import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Target } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { getResults2025 } from "../lib/api/stockout-api";
import type { MissedStockoutDetail, ResultBreakdownItem, Results2025Summary, ThresholdTuningSummary } from "../lib/api/types";
import { Card, CardContent, CardHeader, CardTitle } from "../components/ui/Card";
import { currency, percent } from "../lib/utils";

const colors = ["#2563eb", "#f97316", "#dc2626", "#16a34a", "#9333ea", "#0891b2"];
const causeColors: Record<string, string> = {
  "Demand spike": "#2563eb",
  "Supplier delay": "#f97316",
  "Forecast miss": "#dc2626",
  Shrinkage: "#16a34a",
  "Manual error": "#9333ea",
  Unknown: "#0891b2",
};
const durationColors: Record<string, string> = {
  "1 day": "#2563eb",
  "2 days": "#f97316",
  "3 days": "#dc2626",
  "4-5 days": "#16a34a",
  "6-7 days": "#9333ea",
  "8+ days": "#0891b2",
};

function chartColor(label: string, keyName: "cause" | "bucket", index: number) {
  return (keyName === "cause" ? causeColors[label] : durationColors[label]) ?? colors[index % colors.length];
}

function compactNumber(value: number) {
  return Math.round(value).toLocaleString();
}

function hasPriorScore(row: MissedStockoutDetail) {
  return row.predictionOutcome !== "No prior scored row";
}

function MissedStockoutTable({ rows }: { rows: MissedStockoutDetail[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Missed stockout data</CardTitle>
      </CardHeader>
      <CardContent>
        {rows.length === 0 ? (
          <div className="flex h-[180px] items-center justify-center rounded-lg border border-dashed border-border bg-background text-sm font-semibold text-muted-foreground">
            No missed stockout events in this result set.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[1280px] border-separate border-spacing-0 text-left text-sm">
              <thead>
                <tr className="text-xs font-black uppercase tracking-wide text-muted-foreground">
                  <th className="border-b border-border px-3 py-3">Product</th>
                  <th className="border-b border-border px-3 py-3">Available Qty</th>
                  <th className="border-b border-border px-3 py-3">Shelf Qty</th>
                  <th className="border-b border-border px-3 py-3">Backroom</th>
                  <th className="border-b border-border px-3 py-3">Selling Rate</th>
                  <th className="border-b border-border px-3 py-3">Forecast</th>
                  <th className="border-b border-border px-3 py-3">Possible Stockout</th>
                  <th className="border-b border-border px-3 py-3">Probability</th>
                  <th className="border-b border-border px-3 py-3">Prediction result</th>
                  <th className="border-b border-border px-3 py-3">Replenishment</th>
                  <th className="border-b border-border px-3 py-3">Action</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const scored = hasPriorScore(row);
                  return (
                  <tr key={`${row.storeId}-${row.sku}-${row.actualStockoutDate ?? row.predictionDate ?? "no-score"}`} className="align-top">
                    <td className="border-b border-border px-3 py-4">
                      <p className="font-black text-foreground">{row.productName}</p>
                      <p className="text-xs font-semibold text-muted-foreground">{row.sku} · {row.category}</p>
                      <p className="mt-1 text-xs text-muted-foreground">{row.storeName} · {row.storeId}</p>
                    </td>
                    <td className="border-b border-border px-3 py-4 font-black text-foreground">{scored ? compactNumber(row.quantityAvailable) : "N/A"}</td>
                    <td className="border-b border-border px-3 py-4 font-black text-foreground">{scored ? compactNumber(row.shelfQuantity) : "N/A"}</td>
                    <td className="border-b border-border px-3 py-4 text-muted-foreground">{scored ? compactNumber(row.backroomQuantity) : "N/A"}</td>
                    <td className="border-b border-border px-3 py-4">
                      <p className="font-black text-foreground">{scored ? row.sellingRate.toFixed(1) : "N/A"}</p>
                      {scored && <p className="text-xs text-muted-foreground">units/day</p>}
                    </td>
                    <td className="border-b border-border px-3 py-4">
                      <p className="font-black text-foreground">{scored ? `${compactNumber(row.forecast7dDemand)} units` : "N/A"}</p>
                      {scored ? (
                        <>
                          <p className="text-xs text-muted-foreground">7d demand · gap {compactNumber(row.forecastInventoryGap)}</p>
                          <p className="text-xs text-muted-foreground">{row.forecastDaysOfSupply.toFixed(1)} forecast days</p>
                        </>
                      ) : (
                        <p className="text-xs text-muted-foreground">No prior score in warning window</p>
                      )}
                    </td>
                    <td className="border-b border-border px-3 py-4">
                      <p className="font-black text-foreground">{scored ? row.possibleStockoutTime : "N/A"}</p>
                      {scored && <p className="text-xs text-muted-foreground">{row.daysOfSupply.toFixed(1)} days supply</p>}
                    </td>
                    <td className="border-b border-border px-3 py-4">
                      <p className="font-black text-foreground">{scored ? percent(row.timeSeriesAdjustedProbability) : "N/A"}</p>
                      {scored ? (
                        <>
                          <span className="mt-1 inline-flex rounded-full border border-amber-200 bg-amber-50 px-3 py-1 text-xs font-black capitalize text-amber-800">
                            {row.riskLevel}
                          </span>
                          <p className="mt-1 text-xs text-muted-foreground">XGB {percent(row.stockoutProbability)} · threshold {percent(row.alertThreshold)}</p>
                        </>
                      ) : (
                        <p className="text-xs text-muted-foreground">No model score available</p>
                      )}
                    </td>
                    <td className="border-b border-border px-3 py-4">
                      <p className="font-black text-amber-800">{row.predictionOutcome}</p>
                      <p className="text-xs text-muted-foreground">No prior alert · Actual stockout</p>
                      <p className="mt-1 text-xs text-muted-foreground">Actual {row.actualStockoutDate ?? "unknown"} · {row.root_cause}</p>
                      {row.warningDays != null && <p className="text-xs text-muted-foreground">Warning: {row.warningDays} days</p>}
                      <p className="text-xs font-semibold text-rose-700">{currency(row.estimated_lost_revenue)} missed</p>
                    </td>
                    <td className="border-b border-border px-3 py-4">
                      <p className="font-black text-foreground">{scored ? `${compactNumber(row.recentReplenishmentQty)} received` : "N/A"}</p>
                      {scored && <p className="text-xs text-muted-foreground">{row.daysSinceLastReplenishment.toFixed(0)} days ago · lead {row.avgSupplierLeadTime.toFixed(1)}d</p>}
                    </td>
                    <td className="border-b border-border px-3 py-4 text-muted-foreground">{row.recommendedAction}</td>
                  </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function MetricCard({ label, value, detail, tone = "brand" }: { label: string; value: string; detail: string; tone?: "brand" | "green" | "rose" }) {
  const toneClass = tone === "green" ? "text-emerald-700" : tone === "rose" ? "text-rose-700" : "text-brand";
  return (
    <div className="rounded-xl border border-border bg-card p-4 shadow-elegant">
      <p className="text-xs font-bold uppercase tracking-wide text-muted-foreground">{label}</p>
      <p className={`mt-2 text-3xl font-black ${toneClass}`}>{value}</p>
      <p className="mt-1 text-xs font-semibold text-muted-foreground">{detail}</p>
    </div>
  );
}

function BreakdownChart({ title, data, keyName }: { title: string; data: ResultBreakdownItem[]; keyName: "cause" | "bucket" }) {
  const chartData = data.map((item) => ({ ...item, label: item[keyName] ?? "Unknown" }));
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
      </CardHeader>
      <CardContent>
        {chartData.length === 0 ? (
          <div className="flex h-[320px] items-center justify-center rounded-lg border border-dashed border-border bg-background text-sm font-semibold text-muted-foreground">
            No missed stockout events in this result set.
          </div>
        ) : (
        <div className="h-[320px]">
          <ResponsiveContainer>
            <BarChart data={chartData} layout="vertical" margin={{ left: 16, right: 28, top: 8, bottom: 8 }}>
              <CartesianGrid stroke="hsl(var(--border))" strokeDasharray="4 4" horizontal={false} />
              <XAxis type="number" tickLine={false} axisLine={false} allowDecimals={false} />
              <YAxis type="category" dataKey="label" width={130} tickLine={false} axisLine={false} tick={{ fontSize: 12 }} />
              <Tooltip
                formatter={(value, name, item) => {
                  const payload = item.payload as ResultBreakdownItem & { label: string };
                  if (name === "events") return [Number(value).toLocaleString(), `${payload.label} events`];
                  return [currency(Number(value ?? 0)), "Lost revenue"];
                }}
                contentStyle={{
                  background: "hsl(var(--card))",
                  border: "1px solid hsl(var(--border))",
                  borderRadius: "12px",
                }}
              />
              <Bar dataKey="events" radius={[0, 8, 8, 0]}>
                {chartData.map((item, index) => (
                  <Cell key={item.label} fill={chartColor(item.label, keyName, index)} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
        )}
      </CardContent>
    </Card>
  );
}

function PieBreakdownChart({ title, data, keyName }: { title: string; data: ResultBreakdownItem[]; keyName: "cause" | "bucket" }) {
  const chartData = data.map((item) => ({ ...item, label: item[keyName] ?? "Unknown" }));
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
      </CardHeader>
      <CardContent>
        {chartData.length === 0 ? (
          <div className="flex h-[320px] items-center justify-center rounded-lg border border-dashed border-border bg-background text-sm font-semibold text-muted-foreground">
            No covered stockout events in this result set.
          </div>
        ) : (
        <>
        <div className="h-[320px]">
          <ResponsiveContainer>
            <PieChart>
              <Pie data={chartData} dataKey="events" nameKey="label" innerRadius={58} outerRadius={108} paddingAngle={2}>
                {chartData.map((item, index) => (
                  <Cell key={item.label} fill={chartColor(item.label, keyName, index)} />
                ))}
              </Pie>
              <Tooltip
                formatter={(value, _name, item) => {
                  const payload = item.payload as ResultBreakdownItem & { label: string };
                  return [Number(value).toLocaleString(), `${payload.label} · ${currency(payload.lostRevenue)} covered`];
                }}
                contentStyle={{
                  background: "hsl(var(--card))",
                  border: "1px solid hsl(var(--border))",
                  borderRadius: "12px",
                }}
              />
            </PieChart>
          </ResponsiveContainer>
        </div>
        <div className="mt-3 grid gap-2 sm:grid-cols-2">
          {chartData.map((item, index) => (
            <div key={item.label} className="flex items-center justify-between gap-3 rounded-lg border border-border bg-background p-3 text-sm">
              <div className="flex items-center gap-2">
                <span className="h-3 w-3 rounded-full" style={{ backgroundColor: chartColor(item.label, keyName, index) }} />
                <span className="font-bold text-foreground">{item.label}</span>
              </div>
              <span className="font-black text-brand">{item.events}</span>
            </div>
          ))}
        </div>
        </>
        )}
      </CardContent>
    </Card>
  );
}

function ThresholdTuningCard({ tuning }: { tuning: ThresholdTuningSummary }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Overall threshold tuning</CardTitle>
      </CardHeader>
      <CardContent>
        <div className="mb-4 grid gap-3 md:grid-cols-3">
          <div className="rounded-lg border border-border bg-background p-3">
            <p className="text-xs font-bold uppercase text-muted-foreground">Recommended</p>
            <p className="mt-1 text-xl font-black text-brand">{tuning.recommendedTechnique}</p>
          </div>
          <div className="rounded-lg border border-border bg-background p-3">
            <p className="text-xs font-bold uppercase text-muted-foreground">Base threshold</p>
            <p className="mt-1 text-xl font-black text-foreground">{percent(tuning.recommendedThreshold)}</p>
          </div>
          <div className="rounded-lg border border-border bg-background p-3">
            <p className="text-xs font-bold uppercase text-muted-foreground">PR-AUC</p>
            <p className="mt-1 text-xl font-black text-foreground">{tuning.prAuc.toFixed(3)}</p>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[1120px] border-separate border-spacing-0 text-left text-sm">
            <thead>
              <tr className="text-xs font-black uppercase tracking-wide text-muted-foreground">
                <th className="border-b border-border px-3 py-3">Technique</th>
                <th className="border-b border-border px-3 py-3">Threshold</th>
                <th className="border-b border-border px-3 py-3">Precision</th>
                <th className="border-b border-border px-3 py-3">Recall</th>
                <th className="border-b border-border px-3 py-3">F1</th>
                <th className="border-b border-border px-3 py-3">Successful</th>
                <th className="border-b border-border px-3 py-3">False alerts</th>
                <th className="border-b border-border px-3 py-3">Missed</th>
                <th className="border-b border-border px-3 py-3">Revenue covered</th>
              </tr>
            </thead>
            <tbody>
              {tuning.techniques.map((item) => {
                const isRecommended = item.technique === tuning.recommendedTechnique;
                return (
                  <tr key={item.technique} className={isRecommended ? "bg-emerald-50 align-top" : "align-top"}>
                    <td className="border-b border-border px-3 py-4">
                      <p className={isRecommended ? "font-black text-emerald-900" : "font-black text-foreground"}>{item.technique}</p>
                      <p className="mt-1 max-w-sm text-xs text-muted-foreground">{item.description}</p>
                    </td>
                    <td className="border-b border-border px-3 py-4 font-black text-foreground">{item.threshold == null ? "No fixed threshold" : percent(item.threshold)}</td>
                    <td className="border-b border-border px-3 py-4">{percent(item.metrics.precision)}</td>
                    <td className="border-b border-border px-3 py-4">{percent(item.metrics.recall)}</td>
                    <td className="border-b border-border px-3 py-4">{percent(item.metrics.f1)}</td>
                    <td className="border-b border-border px-3 py-4 font-semibold text-emerald-700">{item.metrics.successfulPredictions}</td>
                    <td className="border-b border-border px-3 py-4 font-semibold text-rose-700">{item.metrics.falseAlerts}</td>
                    <td className="border-b border-border px-3 py-4 font-semibold text-amber-700">{item.metrics.missedStockouts}</td>
                    <td className="border-b border-border px-3 py-4 font-black text-foreground">{currency(item.metrics.revenueSaved)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-xs font-semibold text-muted-foreground">
          Tested {tuning.rowsChecked.toLocaleString()} prediction rows and {tuning.actualStockouts.toLocaleString()} stockout-positive prediction labels.
        </p>
      </CardContent>
    </Card>
  );
}

export function ResultsPage() {
  const [results, setResults] = useState<Results2025Summary | null>(null);

  useEffect(() => {
    void getResults2025(10).then(setResults);
  }, []);

  if (!results) {
    return <div className="rounded-xl border border-border bg-card p-8 text-sm font-semibold text-muted-foreground">Loading 2025 results...</div>;
  }

  const { matrix } = results;

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-border bg-card p-6 shadow-elegant">
        <p className="text-sm font-bold uppercase tracking-wide text-accent-warm">Results</p>
        <h1 className="mt-2 text-3xl font-black tracking-tight text-foreground">2025 retrospective test results</h1>
        <p className="mt-3 max-w-4xl text-muted-foreground">
          An XGBoost model trained on purged 2024 H1 data uses a threshold selected only on purged 2024 H2 data.
          The untouched 2025 period is evaluated on 10 anonymized demo stores. This is a backtest, not a live intervention study.
        </p>
      </section>

      <section className="grid gap-4 md:grid-cols-4">
        <MetricCard label="Total 2025 stockout loss" value={currency(results.estimatedRevenueAtRisk)} detail={`${results.stockoutEvents.toLocaleString()} actual stockout events`} />
        <MetricCard
          label="Loss associated with a prior alert"
          value={currency(results.estimatedRevenueProtected)}
          detail={`${percent(results.revenueCoverageRate)} had a warning; this is not realized savings`}
          tone="green"
        />
        <MetricCard label="Loss without a prior alert" value={currency(results.estimatedRevenueMissed)} detail={`${results.missedEvents.toLocaleString()} events had no warning`} tone="rose" />
        <MetricCard label="Average warning time" value={`${results.averageWarningDays.toFixed(1)} days`} detail={`${results.coveredEvents.toLocaleString()} events had prior alerts`} />
      </section>

      <section className="grid gap-4 md:grid-cols-3">
        <MetricCard
          label="Events with any prior alert"
          value={results.coveredEvents.toLocaleString()}
          detail={`${percent(results.coverageRate)} primary event coverage`}
          tone="green"
        />
        <MetricCard
          label="Lead-time actionable events"
          value={(results.actionableCoveredEvents ?? results.coveredEvents).toLocaleString()}
          detail={`${percent(results.actionableCoverageRate ?? results.coverageRate)} alerted at least supplier lead-time days ahead`}
          tone="green"
        />
        <MetricCard
          label="Loss associated with actionable alerts"
          value={currency(results.leadTimeProtectableRevenue ?? results.estimatedRevenueProtected)}
          detail={`${(results.tooLateEvents ?? 0).toLocaleString()} events were too late or had no alert`}
        />
      </section>

      <Card>
        <CardHeader>
          <CardTitle>Full-year 2025 prediction matrix</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="mb-4 grid gap-3 text-center text-sm md:grid-cols-3">
            <div>
              <p className="text-xs font-semibold text-muted-foreground">Precision</p>
              <p className="font-black text-foreground">{percent(matrix.precision)}</p>
            </div>
            <div>
              <p className="text-xs font-semibold text-muted-foreground">Recall</p>
              <p className="font-black text-foreground">{percent(matrix.recall)}</p>
            </div>
            <div>
              <p className="text-xs font-semibold text-muted-foreground">Accuracy</p>
              <p className="font-black text-foreground">{percent(matrix.accuracy)}</p>
            </div>
          </div>
          <div className="grid gap-3 md:grid-cols-4">
            <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-4">
              <p className="text-xs font-bold uppercase tracking-wide text-emerald-700">Successful prediction</p>
              <p className="mt-2 text-3xl font-black text-emerald-900">{matrix.successfulPredictions.toLocaleString()}</p>
              <p className="mt-1 text-xs text-emerald-700">Predicted yes · Actual yes</p>
            </div>
            <div className="rounded-lg border border-rose-200 bg-rose-50 p-4">
              <p className="text-xs font-bold uppercase tracking-wide text-rose-700">False alert</p>
              <p className="mt-2 text-3xl font-black text-rose-900">{matrix.falseAlerts.toLocaleString()}</p>
              <p className="mt-1 text-xs text-rose-700">Predicted yes · Actual no</p>
            </div>
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-4">
              <p className="text-xs font-bold uppercase tracking-wide text-amber-700">Missed stockout</p>
              <p className="mt-2 text-3xl font-black text-amber-900">{matrix.missedStockouts.toLocaleString()}</p>
              <p className="mt-1 text-xs text-amber-700">Predicted no · Actual yes</p>
            </div>
            <div className="rounded-lg border border-sky-200 bg-sky-50 p-4">
              <p className="text-xs font-bold uppercase tracking-wide text-sky-700">Correct no alert</p>
              <p className="mt-2 text-3xl font-black text-sky-900">{matrix.correctNoAlerts.toLocaleString()}</p>
              <p className="mt-1 text-xs text-sky-700">Predicted no · Actual no</p>
            </div>
          </div>
          <p className="mt-3 text-xs font-semibold text-muted-foreground">
            Row-level model matrix: {matrix.rowsChecked.toLocaleString()} daily prediction rows · {matrix.predictedStockouts.toLocaleString()} predicted alerts · {matrix.actualStockouts.toLocaleString()} stockout-positive labels
          </p>
        </CardContent>
      </Card>

      <section className="grid gap-4 md:grid-cols-3">
        <MetricCard label="Events with prior alert" value={results.coveredEvents.toLocaleString()} detail={`${percent(results.coverageRate)} event-level coverage`} tone="green" />
        <MetricCard label="Events without an alert" value={results.missedEvents.toLocaleString()} detail="No frozen-policy alert in the event lookback window" tone="rose" />
        <MetricCard label="Total event revenue at risk" value={currency(results.estimatedRevenueAtRisk)} detail="Actual 2025 stockout events for 10 stores" />
      </section>

      <section className="grid gap-4 rounded-xl border border-border bg-card p-5 shadow-elegant md:grid-cols-3">
        <div className="flex items-start gap-3">
          <CheckCircle2 className="mt-1 h-5 w-5 text-emerald-600" />
          <div>
            <p className="font-black text-foreground">No savings claim</p>
            <p className="text-sm text-muted-foreground">
              Dollar values are historical losses grouped by alert status. No action was observed and no avoided revenue was measured.
            </p>
          </div>
        </div>
        <div className="flex items-start gap-3">
          <Target className="mt-1 h-5 w-5 text-brand" />
          <div>
            <p className="font-black text-foreground">Frozen policy</p>
            <p className="text-sm text-muted-foreground">The alert threshold was selected on 2024 H2 and frozen before the 2025 test.</p>
          </div>
        </div>
        <div className="flex items-start gap-3">
          <AlertTriangle className="mt-1 h-5 w-5 text-amber-600" />
          <div>
            <p className="font-black text-foreground">Scope limitation</p>
            <p className="text-sm text-muted-foreground">Results cover 10 anonymized demo stores and do not establish performance at other retailers or stores.</p>
          </div>
        </div>
      </section>
    </div>
  );
}
