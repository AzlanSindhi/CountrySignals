"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity, ArrowDownRight, BarChart3, BookOpen, CalendarDays,
  Check, ChevronDown, CircleHelp, Clock3, Database, ExternalLink, Filter,
  LayoutDashboard, MapPinned, Menu, RefreshCw, Shield, SlidersHorizontal,
  X,
} from "lucide-react";
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Pie, PieChart,
  Line, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import type { CrimeData, Dimensions } from "@/lib/types";

const PORTAL = "https://data.montgomerycountymd.gov/d/icn6-v9z3";
const COLORS = ["#6da899", "#d8a66a", "#8d9fcc", "#bf7b79", "#a897c2", "#85a7bc"];
const INITIAL: CrimeData = { total: 0, districts: 0, categories: 0, latestDate: null, monthly: [], daily: [], byDistrict: [], byCrime: [], byGroup: [], portalUpdated: null, checkedAt: "" };
const YEAR_AGO = new Date();
YEAR_AGO.setFullYear(YEAR_AGO.getFullYear() - 1);

function number(value: number) { return new Intl.NumberFormat("en-US").format(value); }
function shortDate(value: string | null) {
  if (!value) return "—";
  const date = new Date(`${value.slice(0, 10)}T12:00:00`);
  return new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", year: "numeric" }).format(date);
}
function fullDate(value: string | null) {
  if (!value) return "Waiting for data";
  return new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }).format(new Date(value)) + " UTC";
}

type DashboardResponse = { data: CrimeData; dimensions: Dimensions; error?: string };
type ForecastPoint = { month: string; forecast: number; lower: number; upper: number };
type ForecastArtifact = {
  generatedAt: string;
  trainingStart: string;
  trainingEnd: string;
  trainingMonths: number;
  validation: { folds: number; monthsPerFold: number; selectedModel: string; selectedLabel: string; metrics: Record<string, { wape: number; mae: number; rmse: number; bias: number }> };
  history: Array<{ month: string; actual: number }>;
  forecast: ForecastPoint[];
  interpretation: string;
};

function ForecastTooltip({ active, payload, label }: { active?: boolean; payload?: Array<{ value?: number; dataKey?: string; payload?: { month?: string; actual?: number | null; forecast?: number | null; lower?: number | null; upper?: number | null } }>; label?: string }) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload as { month?: string; actual?: number | null; forecast?: number | null; lower?: number | null; upper?: number | null };
  return <div className="chart-tip"><span>{label}</span>{row.actual != null && <strong>{number(Math.round(row.actual))} observed records</strong>}{row.forecast != null && <strong>{number(Math.round(row.forecast))} forecast records</strong>}{row.forecast != null && <span>Illustrative range: {number(Math.round(row.lower ?? row.forecast))}–{number(Math.round(row.upper ?? row.forecast))}</span>}</div>;
}

function ChartTip({ active, payload, label }: { active?: boolean; payload?: Array<{ value: number; name?: string; color?: string }>; label?: string }) {
  if (!active || !payload?.length) return null;
  return <div className="chart-tip"><span>{label}</span><strong>{number(payload[0].value)} records</strong></div>;
}

function PanelHeading({ eyebrow, title, note }: { eyebrow: string; title: string; note?: string }) {
  return <div className="panel-heading"><div><span className="eyebrow">{eyebrow}</span><h3>{title}</h3></div>{note && <span className="panel-note">{note}</span>}</div>;
}

function Header() {
  const [menuOpen, setMenuOpen] = useState(false);
  return <header className="topbar">
    <a className="brand" href="#top" aria-label="Montgomery Crime Insights home"><span className="brand-mark"><Activity size={20} strokeWidth={2.3} /></span><span>county<span className="brand-light">/</span>signals</span></a>
    <nav className={menuOpen ? "main-nav open" : "main-nav"} aria-label="Main navigation">
      <a className="nav-active" href="#overview" onClick={() => setMenuOpen(false)}>Dashboard</a><a href="#patterns" onClick={() => setMenuOpen(false)}>Patterns</a><a href="#methodology" onClick={() => setMenuOpen(false)}>Methodology</a>
    </nav>
    <div className="topbar-right"><span className="live-pill"><span /> Public data</span><a className="source-link" href={PORTAL} target="_blank" rel="noreferrer">Data source <ExternalLink size={13} /></a></div>
    <button className="mobile-menu" aria-label={menuOpen ? "Close navigation" : "Open navigation"} onClick={() => setMenuOpen(!menuOpen)}>{menuOpen ? <X /> : <Menu />}</button>
  </header>;
}

function Sidebar({ start, end, district, crime, dimensions, setStart, setEnd, setDistrict, setCrime, refresh, busy }: {
  start: string; end: string; district: string; crime: string; dimensions: Dimensions;
  setStart: (value: string) => void; setEnd: (value: string) => void;
  setDistrict: (value: string) => void; setCrime: (value: string) => void;
  refresh: () => void; busy: boolean;
}) {
  const [expanded, setExpanded] = useState(true);
  return <aside className="sidebar">
    <button className="filter-toggle" onClick={() => setExpanded(!expanded)}><span><SlidersHorizontal size={16} /> Explore the data</span><ChevronDown size={16} className={expanded ? "chevron" : "chevron collapsed"} /></button>
    {expanded && <div className="filter-body">
      <div className="filter-label"><CalendarDays size={14} /> DATE RANGE</div>
      <label className="field-label" htmlFor="start">From</label><input id="start" type="date" value={start} min="2016-07-01" max={end} onChange={(event) => setStart(event.target.value)} />
      <label className="field-label" htmlFor="end">To</label><input id="end" type="date" value={end} min={start} onChange={(event) => setEnd(event.target.value)} />
      <div className="quick-ranges"><button onClick={() => { setStart(YEAR_AGO.toISOString().slice(0, 10)); setEnd(new Date().toISOString().slice(0, 10)); }}>Past year</button><button onClick={() => { setStart("2016-07-01"); setEnd(new Date().toISOString().slice(0, 10)); }}>All time</button></div>
      <div className="filter-divider" />
      <div className="filter-label"><MapPinned size={14} /> POLICE DISTRICT</div>
      <select aria-label="Police district" value={district} onChange={(event) => setDistrict(event.target.value)}><option>All districts</option>{dimensions.districts.map((item) => <option key={item}>{item}</option>)}</select>
      <div className="filter-label crime-label"><Filter size={14} /> OFFENCE CATEGORY</div>
      <select aria-label="Offence category" value={crime} onChange={(event) => setCrime(event.target.value)}><option>All crime categories</option>{dimensions.crimes.map((item) => <option key={item}>{item}</option>)}</select>
      <button className="refresh-button" onClick={refresh} disabled={busy}><RefreshCw size={14} className={busy ? "spinning" : ""} /> Refresh published data</button>
      <div className="filter-footnote"><Shield size={15} /><p>Only grouped totals are requested. Case numbers, exact addresses, and individual coordinates are not shown.</p></div>
    </div>}
    <div className="sidebar-nav"><span className="filter-label">YOUR VIEW</span><a className="sidebar-active" href="#overview"><LayoutDashboard size={15} /> Overview</a><a href="#patterns"><BarChart3 size={15} /> Time patterns</a><a href="#geography"><MapPinned size={15} /> Districts</a><a href="#methodology"><BookOpen size={15} /> Methodology</a></div>
    <a className="portal-card" href={PORTAL} target="_blank" rel="noreferrer"><span className="portal-icon"><Database size={17} /></span><span><strong>Montgomery County</strong><small>Open data portal</small></span><ExternalLink size={14} /></a>
  </aside>;
}

function Metric({ label, value, sub, icon: Icon, tone, change }: { label: string; value: string; sub: string; icon: typeof Activity; tone: string; change?: string }) {
  return <article className="metric-card"><div className="metric-top"><span>{label}</span><span className={`metric-icon ${tone}`}><Icon size={17} /></span></div><strong className="metric-value">{value}</strong><div className="metric-bottom"><span>{sub}</span>{change && <span className="metric-change"><ArrowDownRight size={13} /> {change}</span>}</div></article>;
}

function Charts({ data }: { data: CrimeData }) {
  const grouped = useMemo(() => data.monthly.map((point) => ({ ...point, month: shortDate(point.label) })), [data.monthly]);
  return <>
    <section className="chart-grid" id="patterns">
      <article className="panel trend-panel"><PanelHeading eyebrow="OVER TIME" title="Recorded offence trend" note="Monthly totals" />
        <div className="chart-area trend-chart"><ResponsiveContainer width="100%" height="100%"><AreaChart data={grouped} margin={{ top: 16, right: 7, left: -17, bottom: 0 }}>
          <defs><linearGradient id="trendFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#548d7f" stopOpacity={0.23} /><stop offset="95%" stopColor="#548d7f" stopOpacity={0.015} /></linearGradient></defs>
          <CartesianGrid vertical={false} stroke="#eceee9" strokeDasharray="3 5" /><XAxis dataKey="month" tickLine={false} axisLine={false} tick={{ fill: "#737c74", fontSize: 12 }} minTickGap={48} /><YAxis tickLine={false} axisLine={false} tick={{ fill: "#737c74", fontSize: 12 }} tickFormatter={(value) => `${Math.round(value / 1000)}k`} /><Tooltip content={<ChartTip />} /><Area type="monotone" dataKey="total" stroke="#548d7f" strokeWidth={2.3} fill="url(#trendFill)" activeDot={{ r: 4, fill: "#548d7f", stroke: "#fff", strokeWidth: 2 }} /></AreaChart></ResponsiveContainer></div>
        <div className="chart-caption"><span className="legend-dot" /> Offence records per month <span className="caption-right">Source aggregated</span></div>
      </article>
      <article className="panel mix-panel"><PanelHeading eyebrow="COMPOSITION" title="By crime group" note="Broad categories" />
        {data.byGroup.length ? <div className="mix-content"><div className="donut-wrap"><ResponsiveContainer width="100%" height="100%"><PieChart><Pie data={data.byGroup} dataKey="total" nameKey="label" innerRadius="68%" outerRadius="92%" paddingAngle={3} stroke="none">{data.byGroup.map((entry, index) => <Cell key={entry.label} fill={COLORS[index % COLORS.length]} />)}</Pie><Tooltip content={<ChartTip />} /></PieChart></ResponsiveContainer><div className="donut-center"><strong>{number(data.total)}</strong><span>records</span></div></div><div className="legend-list">{data.byGroup.map((item, index) => <div className="legend-row" key={item.label}><span className="legend-square" style={{ background: COLORS[index % COLORS.length] }} /><span className="legend-name">{item.label}</span><strong>{data.total ? Math.round(item.total / data.total * 100) : 0}%</strong></div>)}</div></div> : <div className="empty-chart">No crime group data in this selection.</div>}
        <div className="chart-caption"><span className="caption-right">Share of selected records</span></div>
      </article>
    </section>
    <section className="chart-grid lower-grid" id="geography">
      <article className="panel"><PanelHeading eyebrow="GEOGRAPHY" title="Records by police district" note="Raw counts · not rates" />
        {data.byDistrict.length ? <div className="chart-area bar-chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={data.byDistrict} layout="vertical" margin={{ top: 4, right: 12, left: 12, bottom: 0 }}><CartesianGrid horizontal={false} stroke="#eceee9" /><XAxis type="number" tickLine={false} axisLine={false} tick={{ fill: "#737c74", fontSize: 12 }} tickFormatter={(value) => `${Math.round(value / 1000)}k`} /><YAxis type="category" dataKey="label" width={78} tickLine={false} axisLine={false} tick={{ fill: "#58655c", fontSize: 12 }} /><Tooltip content={<ChartTip />} /><Bar dataKey="total" fill="#739e92" radius={[0, 5, 5, 0]} barSize={21} /></BarChart></ResponsiveContainer></div> : <div className="empty-chart">No district data in this selection.</div>}
        <p className="panel-footnote">District totals are not adjusted for population, visitor numbers, or land area.</p>
      </article>
      <article className="panel"><PanelHeading eyebrow="MOST RECORDED" title="Top offence categories" note="Top 10 in selection" />
        {data.byCrime.length ? <div className="chart-area bar-chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={data.byCrime.slice(0, 10)} layout="vertical" margin={{ top: 4, right: 12, left: 14, bottom: 0 }}><CartesianGrid horizontal={false} stroke="#eceee9" /><XAxis type="number" tickLine={false} axisLine={false} tick={{ fill: "#737c74", fontSize: 12 }} tickFormatter={(value) => `${Math.round(value / 1000)}k`} /><YAxis type="category" dataKey="label" width={160} tickLine={false} axisLine={false} tick={{ fill: "#58655c", fontSize: 11 }} /><Tooltip content={<ChartTip />} /><Bar dataKey="total" fill="#d1a06e" radius={[0, 5, 5, 0]} barSize={19} /></BarChart></ResponsiveContainer></div> : <div className="empty-chart">No offence categories in this selection.</div>}
        <p className="panel-footnote">The dataset records offences; one incident may have multiple offence records.</p>
      </article>
    </section>
  </>;
}

function ForecastPanel() {
  const [artifact, setArtifact] = useState<ForecastArtifact | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    fetch("/model/forecast.json", { signal: controller.signal })
      .then((response) => { if (!response.ok) throw new Error("Forecast file is not available."); return response.json() as Promise<ForecastArtifact>; })
      .then(setArtifact)
      .catch((error: unknown) => { if (!(error instanceof DOMException && error.name === "AbortError")) setArtifact(null); });
    return () => controller.abort();
  }, []);
  if (!artifact) return null;

  const baseline = artifact.validation.metrics.seasonal_naive;
  const selected = artifact.validation.metrics[artifact.validation.selectedModel];
  const improvement = baseline && selected ? Math.max(0, (baseline.wape - selected.wape) / baseline.wape * 100) : 0;
  const biasDirection = selected.bias >= 0 ? "overpredicted" : "underpredicted";
  const history = artifact.history.map((row) => ({
    ...row,
    forecast: null as number | null,
    lower: null as number | null,
    spread: null as number | null,
    label: shortDate(row.month),
  }));
  const future = artifact.forecast.map((row) => ({
    month: row.month,
    actual: null as number | null,
    forecast: row.forecast,
    lower: row.lower,
    spread: Math.max(0, row.upper - row.lower),
    label: shortDate(row.month),
  }));
  const chartData = [...history, ...future];
  const firstForecast = shortDate(artifact.forecast[0]?.month ?? null);
  const lastForecast = shortDate(artifact.forecast.at(-1)?.month ?? null);

  return <section className="forecast-panel" aria-labelledby="forecast-title">
    <div className="forecast-head">
      <div><span className="eyebrow">MODEL OUTLOOK · COUNTY-WIDE</span><h2 id="forecast-title">A measured look ahead.</h2><p>Forecasting monthly published offence records, with a simple benchmark alongside it. This forecast uses the full county series and is independent of the sidebar filters.</p></div>
      <span className="forecast-badge"><Activity size={14} /> {artifact.validation.selectedLabel} selected</span>
    </div>
    <div className="forecast-stats">
      <div><span>BACKTEST WAPE</span><strong>{(selected.wape * 100).toFixed(1)}%</strong><small>{artifact.validation.folds} rolling folds · {artifact.validation.monthsPerFold}-month holdouts</small></div>
      <div><span>SEASONAL BASELINE</span><strong>{(baseline.wape * 100).toFixed(1)}%</strong><small>Repeats each month from the prior year</small></div>
      <div><span>VS. BASELINE</span><strong className="forecast-improvement">{improvement.toFixed(0)}% lower error</strong><small>Weighted absolute percentage error</small></div>
      <div><span>TRAINING WINDOW</span><strong>{artifact.trainingMonths} months</strong><small>{shortDate(artifact.trainingStart)} – {shortDate(artifact.trainingEnd)}</small></div>
    </div>
    <div className="forecast-chart-head"><strong>Observed history and 12-month outlook</strong><span>{firstForecast} — {lastForecast}</span></div>
    <div className="forecast-chart"><ResponsiveContainer width="100%" height="100%"><AreaChart data={chartData} margin={{ top: 8, right: 7, left: -17, bottom: 0 }}>
      <CartesianGrid vertical={false} stroke="#eceee9" strokeDasharray="3 5" />
      <XAxis dataKey="label" tickLine={false} axisLine={false} tick={{ fill: "#737c74", fontSize: 12 }} minTickGap={44} />
      <YAxis tickLine={false} axisLine={false} tick={{ fill: "#737c74", fontSize: 12 }} tickFormatter={(value) => `${Math.round(value / 1000)}k`} />
      <Tooltip content={<ForecastTooltip />} />
      <Area dataKey="lower" stackId="range" stroke="none" fill="transparent" isAnimationActive={false} />
      <Area dataKey="spread" stackId="range" stroke="none" fill="#e7e4d7" fillOpacity={0.85} isAnimationActive={false} />
      <Line dataKey="actual" name="Observed" type="monotone" stroke="#548d7f" strokeWidth={2} dot={false} connectNulls={false} isAnimationActive={false} />
      <Line dataKey="forecast" name="Forecast" type="monotone" stroke="#c4894e" strokeWidth={2.1} strokeDasharray="5 4" dot={{ r: 2, fill: "#c4894e", strokeWidth: 0 }} connectNulls={false} isAnimationActive={false} />
    </AreaChart></ResponsiveContainer></div>
    <div className="forecast-legend"><span><i className="observed-dot" /> Observed records</span><span><i className="forecast-line" /> Forecast</span><span><i className="range-swatch" /> Historical error range</span><span className="forecast-generated">Trained {shortDate(artifact.generatedAt.slice(0, 10))}</span></div>
    <div className="forecast-caveat"><CircleHelp size={15} /><p>{artifact.interpretation} In these holdouts, the selected model {biasDirection} by an average of {number(Math.round(Math.abs(selected.bias)))} records per month. The shaded range is based on backtest residuals and is not a formal confidence interval.</p></div>
  </section>;
}

export default function Dashboard() {
  const [start, setStart] = useState("2016-07-01");
  const [end, setEnd] = useState(new Date().toISOString().slice(0, 10));
  const [district, setDistrict] = useState("All districts");
  const [crime, setCrime] = useState("All crime categories");
  const [data, setData] = useState(INITIAL);
  const [dimensions, setDimensions] = useState<Dimensions>({ districts: [], crimes: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [requestNumber, setRequestNumber] = useState(0);

  const refresh = useCallback(() => setRequestNumber((current) => current + 1), []);
  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setLoading(true); setError("");
      const params = new URLSearchParams({ start, end, district, crime });
      try {
        const response = await fetch(`/api/crime?${params}`, { signal: controller.signal });
        const result = await response.json() as DashboardResponse;
        if (!response.ok) throw new Error(result.error || "The public data service is temporarily unavailable.");
        setData(result.data); setDimensions(result.dimensions);
      } catch (cause) {
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setError(cause instanceof Error ? cause.message : "Unable to load the dashboard.");
      } finally { if (!controller.signal.aborted) setLoading(false); }
    }, 250);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [start, end, district, crime, requestNumber]);

  const selectedSummary = `${shortDate(start)} — ${shortDate(end)}`;
  const portalTime = fullDate(data.portalUpdated);
  return <div id="top" className="site-shell">
    <Header />
    <div className="dashboard-layout">
      <Sidebar {...{ start, end, district, crime, dimensions, setStart, setEnd, setDistrict, setCrime, refresh, busy: loading }} />
      <main className="main-content" id="overview">
        <div className="breadcrumb"><span>Explore</span><span>/</span><strong>County overview</strong><span className="updated-status"><span className="status-dot" /> {loading ? "Updating data" : "Data connected"}</span></div>
        <section className="hero"><div className="hero-copy"><span className="hero-kicker"><span className="hero-kicker-dot" /> MONTGOMERY COUNTY, MARYLAND</span><h1>Crime data,<br /><em>in context.</em></h1><p>A clearer view of published offence records. Explore how recorded crime patterns vary across time and police districts.</p><div className="hero-meta"><span><CalendarDays size={14} /> {selectedSummary}</span><span><Database size={14} /> Public records · aggregated</span></div></div><div className="hero-graphic" aria-hidden="true"><div className="graphic-ring ring-one"/><div className="graphic-ring ring-two"/><div className="graphic-ring ring-three"/><div className="graphic-crosshair"/><div className="graphic-label label-top">MD <span>39° 08′ N</span></div><div className="graphic-label label-bottom">MONTGOMERY<br /><span>COUNTY</span></div><div className="graphic-point point-one"/><div className="graphic-point point-two"/><div className="graphic-point point-three"/><div className="graphic-point point-four"/></div><div className="hero-index">01 <span>/ 03</span></div></section>
        <div className="section-intro"><div><span className="eyebrow">THE PUBLISHED RECORD</span><h2>A snapshot, not the whole story.</h2></div><p>Use the filters to explore aggregated records from the county’s open data portal. Counts reflect how offences are recorded; they are not measures of individual risk.</p></div>
        {error && <div className="error-banner"><CircleHelp size={18} /><span><strong>We couldn’t load the latest records.</strong> {error}</span><button onClick={refresh}>Try again <RefreshCw size={13} /></button></div>}
        <section className={`metrics-grid ${loading ? "is-loading" : ""}`} aria-label="Summary statistics">
          <Metric label="Offence records" value={number(data.total)} sub="In the selected period" icon={Activity} tone="sage" />
          <Metric label="Police districts" value={number(data.districts)} sub="Represented in this view" icon={MapPinned} tone="blue" />
          <Metric label="Offence categories" value={number(data.categories)} sub="Top categories shown below" icon={Filter} tone="amber" />
          <Metric label="Latest incident date" value={shortDate(data.latestDate)} sub="Within the selected records" icon={Clock3} tone="rose" />
        </section>
        <div className="record-note"><span className="note-icon"><CircleHelp size={17} /></span><p><strong>Reading the numbers.</strong> One police incident may contain multiple offences. The total above counts offence records, not unique incidents.</p><span className="note-tag">DATA NOTE 01</span></div>
        <ForecastPanel />
        {loading && !data.checkedAt ? <div className="loading-panel"><span className="loading-spinner"/><strong>Connecting to the county data portal</strong><span>Requesting grouped summaries…</span></div> : <Charts data={data} />}
        <section className="insights-section" id="methodology"><div className="insights-heading"><div><span className="eyebrow">READ WITH CARE</span><h2>Good data needs good context.</h2></div><span className="insights-stamp"><Check size={14} /> SOURCE-LED ANALYSIS</span></div><div className="insight-cards"><article><span className="insight-number">01</span><div><h3>Records, not incidents</h3><p>A single police incident can include several offence records. Totals here count records as published by the county.</p></div></article><article><span className="insight-number">02</span><div><h3>Counts, not crime rates</h3><p>District comparisons show raw totals. They are not adjusted for population, visitors, land area, or exposure.</p></div></article><article><span className="insight-number">03</span><div><h3>A changing dataset</h3><p>Records may be preliminary and revised as investigations progress. Historical snapshots and today&apos;s feed can differ.</p></div></article></div><div className="method-bottom"><span><Database size={15} /> Dataset: Montgomery County Crime <span className="separator">·</span> ID icn6-v9z3</span><a href={PORTAL} target="_blank" rel="noreferrer">Read the source notes <ExternalLink size={13} /></a></div></section>
        <footer className="footer"><a className="footer-brand" href="#top"><span className="brand-mark"><Activity size={17} /></span> county<span>/</span>signals</a><span>Open data, clearly presented.</span><span className="footer-updated">Portal updated {portalTime}</span><a href="#top" className="back-top">Back to top ↑</a></footer>
      </main>
    </div>
  </div>;
}
