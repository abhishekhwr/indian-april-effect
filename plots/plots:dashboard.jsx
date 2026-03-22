import { useState } from "react";
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, LineChart, Line, Legend, Cell, ReferenceLine, ScatterChart, Scatter, ZAxis } from "recharts";

const COLORS = {
  bg: "#0a0f1a",
  card: "#111827",
  cardBorder: "#1e293b",
  text: "#e2e8f0",
  textMuted: "#94a3b8",
  textDim: "#64748b",
  green: "#22c55e",
  greenLight: "#4ade80",
  red: "#ef4444",
  redLight: "#f87171",
  amber: "#f59e0b",
  blue: "#3b82f6",
  purple: "#a855f7",
  cyan: "#06b6d4",
  accent: "#f97316",
  gridLine: "#1e293b",
};

const pooledDecileData = [
  { decile: "D1\nLosers", mar1_15: 0.51, mar16_31: -1.39, apr1_15: 4.58, apr16_30: 0.71, april_full: 5.36, label: "Biggest Losers" },
  { decile: "D2", mar1_15: -0.02, mar16_31: -1.01, apr1_15: 2.74, apr16_30: 0.15, april_full: 2.95, label: "D2" },
  { decile: "D3", mar1_15: -0.21, mar16_31: -0.25, apr1_15: 2.63, apr16_30: 0.54, april_full: 3.37, label: "D3" },
  { decile: "D4", mar1_15: -0.62, mar16_31: -0.25, apr1_15: 2.02, apr16_30: 0.62, april_full: 2.62, label: "D4" },
  { decile: "D5", mar1_15: -0.28, mar16_31: 0.20, apr1_15: 1.46, apr16_30: 0.07, april_full: 1.56, label: "D5" },
  { decile: "D6", mar1_15: 0.07, mar16_31: 0.34, apr1_15: 2.97, apr16_30: 1.95, april_full: 5.07, label: "D6" },
  { decile: "D7", mar1_15: -0.14, mar16_31: 0.45, apr1_15: 2.12, apr16_30: 0.90, april_full: 3.10, label: "D7" },
  { decile: "D8", mar1_15: 0.49, mar16_31: 0.61, apr1_15: 2.32, apr16_30: 0.94, april_full: 3.38, label: "D8" },
  { decile: "D9", mar1_15: 0.82, mar16_31: 0.64, apr1_15: 1.64, apr16_30: 2.24, april_full: 3.93, label: "D9" },
  { decile: "D10\nWinners", mar1_15: 1.23, mar16_31: 2.12, apr1_15: 3.75, apr16_30: 2.49, april_full: 6.42, label: "Biggest Winners" },
];

const trajectoryData = [
  { period: "Mar 1-15", D1: 0.51, D2: -0.02, D3: -0.21, D5: -0.28, D8: 0.49, D10: 1.23 },
  { period: "Mar 16-31", D1: 0.51 + (-1.39), D2: -0.02 + (-1.01), D3: -0.21 + (-0.25), D5: -0.28 + 0.20, D8: 0.49 + 0.61, D10: 1.23 + 2.12 },
  { period: "Apr 1-15", D1: 0.51 + (-1.39) + 4.58, D2: -0.02 + (-1.01) + 2.74, D3: -0.21 + (-0.25) + 2.63, D5: -0.28 + 0.20 + 1.46, D8: 0.49 + 0.61 + 2.32, D10: 1.23 + 2.12 + 3.75 },
  { period: "Apr 16-30", D1: 0.51 + (-1.39) + 4.58 + 0.71, D2: -0.02 + (-1.01) + 2.74 + 0.15, D3: -0.21 + (-0.25) + 2.63 + 0.54, D5: -0.28 + 0.20 + 1.46 + 0.07, D8: 0.49 + 0.61 + 2.32 + 0.94, D10: 1.23 + 2.12 + 3.75 + 2.49 },
];

const fyComparisonData = [
  { fy: "FY21", d1: -0.51, d10: 7.69, diff: -8.20, sig: "***", worked: false },
  { fy: "FY22", d1: 10.26, d10: 4.78, diff: 5.48, sig: "*", worked: true },
  { fy: "FY23", d1: 6.01, d10: 7.45, diff: -1.45, sig: "", worked: false },
  { fy: "FY24", d1: 8.23, d10: 14.05, diff: -5.82, sig: "**", worked: false },
  { fy: "FY25", d1: 2.74, d10: -1.51, diff: 4.25, sig: "*", worked: true },
];

const earlyAprilByFY = [
  { fy: "FY21", d1: -0.96, d10: 2.21, diff: -3.17, worked: false },
  { fy: "FY22", d1: 9.51, d10: 6.89, diff: 2.61, worked: true },
  { fy: "FY23", d1: 4.93, d10: 3.93, diff: 1.00, worked: true },
  { fy: "FY24", d1: 5.78, d10: 4.85, diff: 0.93, worked: true },
  { fy: "FY25", d1: 3.53, d10: 1.08, diff: 2.45, worked: true },
];

const marchSellingData = [
  { decile: "D1", value: -1.39, fill: COLORS.red },
  { decile: "D2", value: -1.01, fill: COLORS.red },
  { decile: "D3", value: -0.25, fill: COLORS.redLight },
  { decile: "D4", value: -0.25, fill: COLORS.redLight },
  { decile: "D5", value: 0.20, fill: COLORS.greenLight },
  { decile: "D6", value: 0.34, fill: COLORS.greenLight },
  { decile: "D7", value: 0.45, fill: COLORS.greenLight },
  { decile: "D8", value: 0.61, fill: COLORS.green },
  { decile: "D9", value: 0.64, fill: COLORS.green },
  { decile: "D10", value: 2.12, fill: COLORS.green },
];

const regressionByFY = [
  { fy: "FY21", beta: 0.0145, pval: "p<0.05", direction: "Momentum", color: COLORS.red },
  { fy: "FY22", beta: -0.0214, pval: "p<0.05", direction: "Reversion", color: COLORS.green },
  { fy: "FY23", beta: 0.0255, pval: "p<0.10", direction: "Momentum", color: COLORS.red },
  { fy: "FY24", beta: 0.0258, pval: "p<0.01", direction: "Momentum", color: COLORS.red },
  { fy: "FY25", beta: -0.0302, pval: "p<0.05", direction: "Reversion", color: COLORS.green },
];

const CustomTooltip = ({ active, payload, label }) => {
  if (!active || !payload) return null;
  return (
    <div style={{ background: "#1e293b", border: "1px solid #334155", borderRadius: 8, padding: "10px 14px", fontSize: 13, color: COLORS.text }}>
      <div style={{ fontWeight: 600, marginBottom: 4, color: COLORS.textMuted }}>{label}</div>
      {payload.map((p, i) => (
        <div key={i} style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 2 }}>
          <span style={{ width: 8, height: 8, borderRadius: "50%", background: p.color || p.fill, display: "inline-block" }} />
          <span style={{ color: COLORS.textMuted }}>{p.name}:</span>
          <span style={{ fontWeight: 600, color: p.value >= 0 ? COLORS.green : COLORS.red }}>
            {p.value >= 0 ? "+" : ""}{typeof p.value === "number" ? p.value.toFixed(2) : p.value}%
          </span>
        </div>
      ))}
    </div>
  );
};

const SectionTitle = ({ children, subtitle }) => (
  <div style={{ marginBottom: 16 }}>
    <h2 style={{ fontFamily: "'DM Sans', sans-serif", fontSize: 20, fontWeight: 700, color: COLORS.text, margin: 0, letterSpacing: "-0.02em" }}>{children}</h2>
    {subtitle && <p style={{ fontFamily: "'DM Sans', sans-serif", fontSize: 13, color: COLORS.textDim, margin: "4px 0 0", lineHeight: 1.5 }}>{subtitle}</p>}
  </div>
);

const Card = ({ children, style }) => (
  <div style={{ background: COLORS.card, border: `1px solid ${COLORS.cardBorder}`, borderRadius: 12, padding: 24, ...style }}>
    {children}
  </div>
);

const Stat = ({ label, value, color, sub }) => (
  <div style={{ textAlign: "center" }}>
    <div style={{ fontSize: 11, textTransform: "uppercase", letterSpacing: "0.08em", color: COLORS.textDim, marginBottom: 4, fontFamily: "'DM Sans', sans-serif" }}>{label}</div>
    <div style={{ fontSize: 28, fontWeight: 800, color: color || COLORS.text, fontFamily: "'DM Sans', sans-serif", letterSpacing: "-0.03em" }}>{value}</div>
    {sub && <div style={{ fontSize: 11, color: COLORS.textDim, marginTop: 2 }}>{sub}</div>}
  </div>
);

const tabs = [
  { id: "overview", label: "The Big Picture" },
  { id: "march", label: "March Selling" },
  { id: "april", label: "April Bounce" },
  { id: "regime", label: "Which Years?" },
  { id: "verdict", label: "Verdict" },
];

export default function Dashboard() {
  const [activeTab, setActiveTab] = useState("overview");

  return (
    <div style={{ background: COLORS.bg, minHeight: "100vh", color: COLORS.text, fontFamily: "'DM Sans', sans-serif", padding: "20px 16px" }}>
      <link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet" />

      <div style={{ maxWidth: 900, margin: "0 auto" }}>
        <div style={{ marginBottom: 28 }}>
          <div style={{ fontSize: 11, textTransform: "uppercase", letterSpacing: "0.12em", color: COLORS.accent, fontWeight: 600, marginBottom: 6 }}>Indian Equity Research</div>
          <h1 style={{ fontSize: 26, fontWeight: 800, color: COLORS.text, margin: 0, letterSpacing: "-0.03em", lineHeight: 1.2 }}>
            Tax-Loss Harvesting & The April Effect
          </h1>
          <p style={{ fontSize: 13, color: COLORS.textDim, margin: "6px 0 0" }}>
            Nifty 500 · FY21–FY25 · Excess returns vs Nifty 50
          </p>
        </div>

        {/* Tab navigation */}
        <div style={{ display: "flex", gap: 4, marginBottom: 24, flexWrap: "wrap" }}>
          {tabs.map(t => (
            <button
              key={t.id}
              onClick={() => setActiveTab(t.id)}
              style={{
                padding: "8px 16px",
                borderRadius: 8,
                border: activeTab === t.id ? `1px solid ${COLORS.accent}` : `1px solid ${COLORS.cardBorder}`,
                background: activeTab === t.id ? "rgba(249,115,22,0.12)" : "transparent",
                color: activeTab === t.id ? COLORS.accent : COLORS.textDim,
                fontSize: 13,
                fontWeight: 600,
                cursor: "pointer",
                fontFamily: "'DM Sans', sans-serif",
                transition: "all 0.15s",
              }}
            >
              {t.label}
            </button>
          ))}
        </div>

        {/* ===== OVERVIEW TAB ===== */}
        {activeTab === "overview" && (
          <div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 12, marginBottom: 24 }}>
              <Card><Stat label="Losers (D1) April Return" value="+5.36%" color={COLORS.green} sub="Excess vs Nifty 50" /></Card>
              <Card><Stat label="Winners (D10) April Return" value="+6.42%" color={COLORS.greenLight} sub="Excess vs Nifty 50" /></Card>
              <Card><Stat label="D1 minus D10" value="-1.06%" color={COLORS.red} sub="Winners beat losers" /></Card>
            </div>

            <Card style={{ marginBottom: 24 }}>
              <SectionTitle subtitle="How each bucket of stocks (sorted by prior year performance) performed across March and April. Excess returns vs Nifty 50.">
                Cumulative Excess Return: March → April
              </SectionTitle>
              <ResponsiveContainer width="100%" height={340}>
                <LineChart data={trajectoryData} margin={{ top: 10, right: 20, bottom: 10, left: 10 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke={COLORS.gridLine} />
                  <XAxis dataKey="period" tick={{ fontSize: 12, fill: COLORS.textMuted }} />
                  <YAxis tick={{ fontSize: 11, fill: COLORS.textDim }} tickFormatter={v => `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`} />
                  <Tooltip content={<CustomTooltip />} />
                  <ReferenceLine y={0} stroke={COLORS.textDim} strokeDasharray="3 3" />
                  <Line type="monotone" dataKey="D1" stroke={COLORS.red} strokeWidth={3} name="D1 (Losers)" dot={{ r: 5, fill: COLORS.red }} />
                  <Line type="monotone" dataKey="D5" stroke={COLORS.textDim} strokeWidth={1.5} strokeDasharray="5 5" name="D5 (Middle)" dot={{ r: 3, fill: COLORS.textDim }} />
                  <Line type="monotone" dataKey="D10" stroke={COLORS.green} strokeWidth={3} name="D10 (Winners)" dot={{ r: 5, fill: COLORS.green }} />
                  <Legend wrapperStyle={{ fontSize: 12, color: COLORS.textMuted }} />
                </LineChart>
              </ResponsiveContainer>
              <p style={{ fontSize: 12, color: COLORS.textDim, margin: "12px 0 0", lineHeight: 1.6 }}>
                <strong style={{ color: COLORS.amber }}>Key insight:</strong> Losers (red) dip in late March — that's the tax-loss selling. They bounce sharply in early April, narrowing the gap. But by end of April, winners (green) pull ahead again.
              </p>
            </Card>

            <Card>
              <SectionTitle subtitle="Each bar shows the average excess return vs Nifty 50 for that performance bucket during full April.">
                Full April Excess Return by Decile
              </SectionTitle>
              <ResponsiveContainer width="100%" height={280}>
                <BarChart data={pooledDecileData} margin={{ top: 10, right: 20, bottom: 10, left: 10 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke={COLORS.gridLine} vertical={false} />
                  <XAxis dataKey="decile" tick={{ fontSize: 11, fill: COLORS.textMuted }} interval={0} />
                  <YAxis tick={{ fontSize: 11, fill: COLORS.textDim }} tickFormatter={v => `${v}%`} />
                  <Tooltip content={<CustomTooltip />} />
                  <ReferenceLine y={0} stroke={COLORS.textDim} />
                  <Bar dataKey="april_full" name="April Excess Return" radius={[4, 4, 0, 0]}>
                    {pooledDecileData.map((d, i) => (
                      <Cell key={i} fill={i === 0 ? COLORS.red : i === 9 ? COLORS.green : COLORS.blue} fillOpacity={i === 0 || i === 9 ? 1 : 0.4} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
              <p style={{ fontSize: 12, color: COLORS.textDim, margin: "12px 0 0", lineHeight: 1.6 }}>
                <strong style={{ color: COLORS.amber }}>What you see:</strong> No clean staircase pattern. D1 (losers) is at +5.36%, but D10 (winners) is higher at +6.42%. The middle deciles are all over the place. This is NOT what a clean mean-reversion signal looks like.
              </p>
            </Card>
          </div>
        )}

        {/* ===== MARCH SELLING TAB ===== */}
        {activeTab === "march" && (
          <div>
            <Card style={{ marginBottom: 24 }}>
              <SectionTitle subtitle="Excess returns vs Nifty 50 in the last two weeks of March. This is the tax-loss selling window. Negative = underperforming the market.">
                Late March Selling Pressure (Mar 16-31)
              </SectionTitle>
              <ResponsiveContainer width="100%" height={300}>
                <BarChart data={marchSellingData} margin={{ top: 10, right: 20, bottom: 10, left: 10 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke={COLORS.gridLine} vertical={false} />
                  <XAxis dataKey="decile" tick={{ fontSize: 12, fill: COLORS.textMuted }} />
                  <YAxis tick={{ fontSize: 11, fill: COLORS.textDim }} tickFormatter={v => `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`} />
                  <Tooltip content={<CustomTooltip />} />
                  <ReferenceLine y={0} stroke={COLORS.textMuted} strokeWidth={1.5} />
                  <Bar dataKey="value" name="Excess Return" radius={[4, 4, 0, 0]}>
                    {marchSellingData.map((d, i) => (
                      <Cell key={i} fill={d.value < 0 ? COLORS.red : COLORS.green} fillOpacity={i === 0 || i === 9 ? 1 : 0.5} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </Card>

            <Card style={{ background: "rgba(239,68,68,0.06)", border: `1px solid rgba(239,68,68,0.2)` }}>
              <div style={{ display: "flex", gap: 16, alignItems: "flex-start" }}>
                <div style={{ fontSize: 28, lineHeight: 1 }}>📉</div>
                <div>
                  <div style={{ fontWeight: 700, fontSize: 15, color: COLORS.text, marginBottom: 6 }}>This is the strongest finding</div>
                  <p style={{ fontSize: 13, color: COLORS.textMuted, lineHeight: 1.7, margin: 0 }}>
                    Losers (D1) underperform winners (D10) by <strong style={{ color: COLORS.red }}>3.51%</strong> in the last two weeks of March. 
                    The statistical confidence is very high (p&lt;0.01). This confirms that tax-motivated selling IS happening — 
                    beaten-down stocks face extra selling pressure right before the fiscal year closes on March 31.
                  </p>
                  <p style={{ fontSize: 13, color: COLORS.textMuted, lineHeight: 1.7, margin: "8px 0 0" }}>
                    The pattern is a clear staircase: the worse a stock performed during the year, the more it gets hammered in late March. 
                    This is consistent with investors (and mutual fund managers) dumping losers to lock in tax losses.
                  </p>
                </div>
              </div>
            </Card>
          </div>
        )}

        {/* ===== APRIL BOUNCE TAB ===== */}
        {activeTab === "april" && (
          <div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12, marginBottom: 24 }}>
              <Card>
                <Stat label="Early April (1-15)" value="+4.58%" color={COLORS.green} sub="D1 losers excess return" />
                <div style={{ textAlign: "center", marginTop: 8 }}>
                  <span style={{ fontSize: 11, color: COLORS.textDim }}>vs D10 winners: +3.75%</span>
                  <div style={{ fontSize: 14, fontWeight: 700, color: COLORS.green, marginTop: 2 }}>Losers win ✓</div>
                </div>
              </Card>
              <Card>
                <Stat label="Late April (16-30)" value="+0.71%" color={COLORS.amber} sub="D1 losers excess return" />
                <div style={{ textAlign: "center", marginTop: 8 }}>
                  <span style={{ fontSize: 11, color: COLORS.textDim }}>vs D10 winners: +2.49%</span>
                  <div style={{ fontSize: 14, fontWeight: 700, color: COLORS.red, marginTop: 2 }}>Winners win ✗</div>
                </div>
              </Card>
            </div>

            <Card style={{ marginBottom: 24 }}>
              <SectionTitle subtitle="Early April (Apr 1-15): D1 vs D10 excess returns in each fiscal year. Green bars = losers outperformed winners.">
                Early April: Losers vs Winners by Year
              </SectionTitle>
              <ResponsiveContainer width="100%" height={280}>
                <BarChart data={earlyAprilByFY} margin={{ top: 10, right: 30, bottom: 10, left: 10 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke={COLORS.gridLine} vertical={false} />
                  <XAxis dataKey="fy" tick={{ fontSize: 13, fill: COLORS.textMuted, fontWeight: 600 }} />
                  <YAxis tick={{ fontSize: 11, fill: COLORS.textDim }} tickFormatter={v => `${v >= 0 ? "+" : ""}${v}%`} />
                  <Tooltip content={<CustomTooltip />} />
                  <ReferenceLine y={0} stroke={COLORS.textMuted} strokeWidth={1.5} />
                  <Bar dataKey="diff" name="D1 minus D10" radius={[4, 4, 0, 0]}>
                    {earlyAprilByFY.map((d, i) => (
                      <Cell key={i} fill={d.diff >= 0 ? COLORS.green : COLORS.red} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
              <p style={{ fontSize: 12, color: COLORS.textDim, margin: "12px 0 0", lineHeight: 1.6 }}>
                <strong style={{ color: COLORS.green }}>4 out of 5 years</strong>, losers outperformed winners in the first half of April. 
                The effect is clearest right after the tax-selling pressure lifts. This is the actionable window.
              </p>
            </Card>

            <Card style={{ background: "rgba(34,197,94,0.06)", border: `1px solid rgba(34,197,94,0.2)` }}>
              <div style={{ display: "flex", gap: 16, alignItems: "flex-start" }}>
                <div style={{ fontSize: 28, lineHeight: 1 }}>🎯</div>
                <div>
                  <div style={{ fontWeight: 700, fontSize: 15, color: COLORS.text, marginBottom: 6 }}>The bounce is real — but short-lived</div>
                  <p style={{ fontSize: 13, color: COLORS.textMuted, lineHeight: 1.7, margin: 0 }}>
                    The first two weeks of April show a consistent loser bounce. By the second half of April, momentum takes over 
                    and winners start outperforming again. If you're going to play this, <strong style={{ color: COLORS.green }}>early April is the window</strong>. 
                    Holding through full April dilutes the edge.
                  </p>
                </div>
              </div>
            </Card>
          </div>
        )}

        {/* ===== REGIME TAB ===== */}
        {activeTab === "regime" && (
          <div>
            <Card style={{ marginBottom: 24 }}>
              <SectionTitle subtitle="Full April excess returns: D1 (losers) vs D10 (winners) across each fiscal year. Green years = hypothesis worked.">
                Full April: When Did Losers Beat Winners?
              </SectionTitle>
              <div style={{ marginTop: 16 }}>
                {fyComparisonData.map((d) => (
                  <div key={d.fy} style={{
                    display: "grid",
                    gridTemplateColumns: "60px 1fr 1fr 100px 50px",
                    alignItems: "center",
                    padding: "12px 16px",
                    marginBottom: 4,
                    borderRadius: 8,
                    background: d.worked ? "rgba(34,197,94,0.08)" : "rgba(239,68,68,0.05)",
                    border: `1px solid ${d.worked ? "rgba(34,197,94,0.2)" : "rgba(239,68,68,0.1)"}`,
                  }}>
                    <div style={{ fontWeight: 700, fontSize: 14, color: COLORS.text }}>{d.fy}</div>
                    <div style={{ fontSize: 13 }}>
                      <span style={{ color: COLORS.textDim }}>Losers: </span>
                      <span style={{ fontWeight: 600, color: d.d1 >= 0 ? COLORS.green : COLORS.red }}>
                        {d.d1 >= 0 ? "+" : ""}{d.d1.toFixed(2)}%
                      </span>
                    </div>
                    <div style={{ fontSize: 13 }}>
                      <span style={{ color: COLORS.textDim }}>Winners: </span>
                      <span style={{ fontWeight: 600, color: d.d10 >= 0 ? COLORS.green : COLORS.red }}>
                        {d.d10 >= 0 ? "+" : ""}{d.d10.toFixed(2)}%
                      </span>
                    </div>
                    <div style={{ fontSize: 14, fontWeight: 700, color: d.diff >= 0 ? COLORS.green : COLORS.red, textAlign: "right" }}>
                      {d.diff >= 0 ? "+" : ""}{d.diff.toFixed(2)}%
                    </div>
                    <div style={{ textAlign: "right", fontSize: 12, color: d.worked ? COLORS.green : COLORS.red, fontWeight: 600 }}>
                      {d.worked ? "YES" : "NO"}
                    </div>
                  </div>
                ))}
              </div>
              <div style={{ display: "flex", justifyContent: "space-between", marginTop: 16, padding: "0 16px" }}>
                <span style={{ fontSize: 12, color: COLORS.textDim }}>Score: 2 out of 5 years</span>
                <span style={{ fontSize: 12, color: COLORS.textDim }}>Hit rate: 40%</span>
              </div>
            </Card>

            <Card style={{ marginBottom: 24 }}>
              <SectionTitle subtitle="The regression beta tells you the dominant force each year. Negative beta = losers bounce (reversion). Positive beta = winners keep winning (momentum).">
                Momentum vs Mean-Reversion by Year
              </SectionTitle>
              <ResponsiveContainer width="100%" height={240}>
                <BarChart data={regressionByFY} margin={{ top: 10, right: 30, bottom: 10, left: 10 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke={COLORS.gridLine} vertical={false} />
                  <XAxis dataKey="fy" tick={{ fontSize: 13, fill: COLORS.textMuted, fontWeight: 600 }} />
                  <YAxis tick={{ fontSize: 11, fill: COLORS.textDim }} tickFormatter={v => v.toFixed(3)} domain={[-0.04, 0.04]} />
                  <Tooltip content={({ active, payload, label }) => {
                    if (!active || !payload?.[0]) return null;
                    const d = payload[0].payload;
                    return (
                      <div style={{ background: "#1e293b", border: "1px solid #334155", borderRadius: 8, padding: "10px 14px", fontSize: 13, color: COLORS.text }}>
                        <div style={{ fontWeight: 700, marginBottom: 4 }}>{d.fy}</div>
                        <div>Beta: <strong style={{ color: d.color }}>{d.beta > 0 ? "+" : ""}{d.beta.toFixed(4)}</strong></div>
                        <div>Significance: {d.pval}</div>
                        <div style={{ color: d.color, fontWeight: 600, marginTop: 4 }}>{d.direction}</div>
                      </div>
                    );
                  }} />
                  <ReferenceLine y={0} stroke={COLORS.textMuted} strokeWidth={2} label={{ value: "← Reversion | Momentum →", position: "right", fontSize: 10, fill: COLORS.textDim }} />
                  <Bar dataKey="beta" radius={[4, 4, 0, 0]}>
                    {regressionByFY.map((d, i) => (
                      <Cell key={i} fill={d.color} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
              <p style={{ fontSize: 12, color: COLORS.textDim, margin: "12px 0 0", lineHeight: 1.6 }}>
                <strong style={{ color: COLORS.amber }}>Pattern:</strong> Mean-reversion worked in FY22 (post-COVID bull run peak) and FY25 (after a correction-heavy year). 
                Momentum dominated in FY21, FY23, FY24 — all years where markets were trending upward. 
                The current environment (FY26, Iran war selloff) resembles FY22 and FY25 more than the others.
              </p>
            </Card>
          </div>
        )}

        {/* ===== VERDICT TAB ===== */}
        {activeTab === "verdict" && (
          <div>
            <Card style={{ marginBottom: 16, background: "rgba(249,115,22,0.06)", border: `1px solid rgba(249,115,22,0.2)` }}>
              <div style={{ fontSize: 18, fontWeight: 800, color: COLORS.accent, marginBottom: 12 }}>Three things the data tells us</div>
              
              <div style={{ display: "flex", gap: 12, marginBottom: 16 }}>
                <div style={{ width: 32, height: 32, borderRadius: "50%", background: "rgba(34,197,94,0.15)", display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0, fontSize: 16, fontWeight: 800, color: COLORS.green }}>1</div>
                <div>
                  <div style={{ fontWeight: 700, fontSize: 14, color: COLORS.text }}>March selling pressure is real</div>
                  <p style={{ fontSize: 13, color: COLORS.textMuted, margin: "4px 0 0", lineHeight: 1.6 }}>
                    Beaten-down stocks underperform by 3.5% in late March. Very high statistical confidence. 
                    Tax-loss harvesting IS happening in the Indian market.
                  </p>
                </div>
              </div>

              <div style={{ display: "flex", gap: 12, marginBottom: 16 }}>
                <div style={{ width: 32, height: 32, borderRadius: "50%", background: "rgba(245,158,11,0.15)", display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0, fontSize: 16, fontWeight: 800, color: COLORS.amber }}>2</div>
                <div>
                  <div style={{ fontWeight: 700, fontSize: 14, color: COLORS.text }}>Early April bounce exists but is inconsistent</div>
                  <p style={{ fontSize: 13, color: COLORS.textMuted, margin: "4px 0 0", lineHeight: 1.6 }}>
                    Losers beat winners in early April (Apr 1-15) in 4 of 5 years. 
                    But the effect fades by late April, and full-month results only favour losers 40% of the time.
                  </p>
                </div>
              </div>

              <div style={{ display: "flex", gap: 12 }}>
                <div style={{ width: 32, height: 32, borderRadius: "50%", background: "rgba(239,68,68,0.15)", display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0, fontSize: 16, fontWeight: 800, color: COLORS.red }}>3</div>
                <div>
                  <div style={{ fontWeight: 700, fontSize: 14, color: COLORS.text }}>It's regime-dependent, not a calendar trade</div>
                  <p style={{ fontSize: 13, color: COLORS.textMuted, margin: "4px 0 0", lineHeight: 1.6 }}>
                    The bounce worked after high-dispersion or correction years (FY22, FY25). 
                    In trending bull markets (FY21, FY23, FY24), momentum dominated and winners kept winning.
                  </p>
                </div>
              </div>
            </Card>

            <Card style={{ background: "rgba(6,182,212,0.06)", border: `1px solid rgba(6,182,212,0.2)` }}>
              <div style={{ display: "flex", gap: 16, alignItems: "flex-start" }}>
                <div style={{ fontSize: 28, lineHeight: 1 }}>🔮</div>
                <div>
                  <div style={{ fontWeight: 700, fontSize: 15, color: COLORS.cyan, marginBottom: 8 }}>What this means for FY26 (April 2026)</div>
                  <p style={{ fontSize: 13, color: COLORS.textMuted, lineHeight: 1.7, margin: 0 }}>
                    The Iran war selloff has created exactly the kind of indiscriminate selling pressure that preceded 
                    the two years where mean-reversion worked (FY22 and FY25). High dispersion, panic-driven selling, 
                    stocks dropping regardless of fundamentals.
                  </p>
                  <p style={{ fontSize: 13, color: COLORS.textMuted, lineHeight: 1.7, margin: "8px 0 0" }}>
                    <strong style={{ color: COLORS.cyan }}>If you act on this:</strong> Focus on early April (first 2 weeks). 
                    Screen for stocks that are down >20% YTD with no genuine fundamental damage. 
                    Look for low crude-oil beta stocks caught in the crossfire. 
                    Don't hold through full April — the edge, such as it is, fades after the 15th.
                  </p>
                  <p style={{ fontSize: 13, color: COLORS.textDim, lineHeight: 1.7, margin: "8px 0 0", fontStyle: "italic" }}>
                    This is an informed bet, not a sure thing. Historical hit rate in favourable conditions: ~2 out of 3 similar setups.
                  </p>
                </div>
              </div>
            </Card>
          </div>
        )}

        <div style={{ marginTop: 24, padding: "12px 0", borderTop: `1px solid ${COLORS.cardBorder}`, fontSize: 11, color: COLORS.textDim, textAlign: "center" }}>
          Data: Nifty 500 constituents · FY2020-21 to FY2024-25 · Benchmark: Nifty 50 · Source: yfinance (NSE)
        </div>
      </div>
    </div>
  );
}
