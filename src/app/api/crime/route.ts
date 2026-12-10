import { NextRequest, NextResponse } from "next/server";
import type { CountPoint, CrimeData, Dimensions } from "@/lib/types";

export const revalidate = 900;
const datasetId = "icn6-v9z3";
const baseUrl = `https://data.montgomerycountymd.gov/resource/${datasetId}.json`;
const metadataUrl = `https://data.montgomerycountymd.gov/api/views/${datasetId}.json`;

function escapeSoql(value: string) {
  return `'${value.replaceAll("'", "''")}'`;
}

function parseDate(input: string | null, fallback: string) {
  if (!input || !/^\d{4}-\d{2}-\d{2}$/.test(input)) return fallback;
  const date = new Date(`${input}T00:00:00Z`);
  return Number.isNaN(date.valueOf()) || date.toISOString().slice(0, 10) !== input ? fallback : input;
}

async function query<T>(params: Record<string, string>) {
  const url = new URL(baseUrl);
  for (const [key, value] of Object.entries(params)) url.searchParams.set(key, value);
  const headers: HeadersInit = { Accept: "application/json", "User-Agent": "MontgomeryCrimeInsights/2.0" };
  const token = process.env.SOCRATA_APP_TOKEN;
  if (token) headers["X-App-Token"] = token;
  const response = await fetch(url, { headers, next: { revalidate } });
  if (!response.ok) throw new Error(`Open data request failed (${response.status}).`);
  return (await response.json()) as T;
}

function aggregate(select: string, where: string, group?: string, order?: string, limit = 1000) {
  return {
    $select: select,
    $where: where,
    ...(group ? { $group: group } : {}),
    ...(order ? { $order: order } : {}),
    $limit: String(limit),
  };
}

function count(rows: Array<Record<string, string>>): number {
  return Number(rows[0]?.total_records ?? 0);
}

function points(rows: Array<Record<string, string>>, key: string): CountPoint[] {
  return rows
    .map((row) => ({ label: String(row[key] ?? "Unknown"), total: Number(row.total_records ?? 0) }))
    .filter((point) => point.label !== "Unknown" && point.total > 0);
}

export async function GET(request: NextRequest) {
  const today = new Date().toISOString().slice(0, 10);
  const start = parseDate(request.nextUrl.searchParams.get("start"), "2016-07-01");
  const end = parseDate(request.nextUrl.searchParams.get("end"), today);
  if (start > end) return NextResponse.json({ error: "Start date must be before end date." }, { status: 400 });
  const endExclusive = new Date(`${end}T00:00:00Z`);
  endExclusive.setUTCDate(endExclusive.getUTCDate() + 1);

  const district = request.nextUrl.searchParams.get("district") ?? "All districts";
  const crime = request.nextUrl.searchParams.get("crime") ?? "All crime categories";
  const clauses = [`start_date >= '${start}T00:00:00'`, `start_date < '${endExclusive.toISOString().slice(0, 10)}T00:00:00'`];
  if (district !== "All districts") clauses.push(`district = ${escapeSoql(district)}`);
  if (crime !== "All crime categories") clauses.push(`crimename2 = ${escapeSoql(crime)}`);
  const where = clauses.join(" AND ");

  try {
    const [kpi, dailyRows, monthlyRows, districtRows, crimeRows, groupRows, dimensionDistricts, dimensionCrimes, metadata] = await Promise.all([
      query<Array<{ total_records: string }>>(aggregate("count(*) AS total_records", where, undefined, undefined, 1)),
      query<Array<Record<string, string>>>(aggregate("date_trunc_ymd(start_date) AS day, count(*) AS total_records", where, "day", "day ASC", 10000)),
      query<Array<Record<string, string>>>(aggregate("date_trunc_ym(start_date) AS month, count(*) AS total_records", where, "month", "month ASC", 1000)),
      query<Array<Record<string, string>>>(aggregate("district, count(*) AS total_records", where, "district", "total_records DESC", 100)),
      query<Array<Record<string, string>>>(aggregate("crimename2, count(*) AS total_records", where, "crimename2", "total_records DESC", 100)),
      query<Array<Record<string, string>>>(aggregate("crimename1, count(*) AS total_records", where, "crimename1", "total_records DESC", 20)),
      query<Array<Record<string, string>>>({ $select: "distinct district", $where: "district IS NOT NULL", $order: "district ASC", $limit: "100" }),
      query<Array<Record<string, string>>>({ $select: "distinct crimename2", $where: "crimename2 IS NOT NULL", $order: "crimename2 ASC", $limit: "100" }),
      fetch(metadataUrl, { next: { revalidate } }).then(async (response) => response.ok ? response.json() : null),
    ]);

    const daily = points(dailyRows, "day");
    const data: CrimeData = {
      total: count(kpi),
      districts: districtRows.filter((row) => row.district).length,
      categories: crimeRows.filter((row) => row.crimename2).length,
      latestDate: daily.at(-1)?.label ?? null,
      daily: daily.slice(-30),
      monthly: points(monthlyRows, "month"),
      byDistrict: points(districtRows, "district").reverse(),
      byCrime: points(crimeRows, "crimename2"),
      byGroup: points(groupRows, "crimename1"),
      portalUpdated: metadata?.dataUpdatedAt ? new Date(Number(metadata.dataUpdatedAt)).toISOString() : null,
      checkedAt: new Date().toISOString(),
    };
    const dimensions: Dimensions = {
      districts: dimensionDistricts.map((row) => row.district).filter(Boolean),
      crimes: dimensionCrimes.map((row) => row.crimename2).filter(Boolean),
    };
    return NextResponse.json({ data, dimensions }, { headers: { "Cache-Control": "public, s-maxage=900, stale-while-revalidate=3600" } });
  } catch (error) {
    const message = error instanceof Error ? error.message : "Unable to load the open data right now.";
    return NextResponse.json({ error: message }, { status: 502 });
  }
}
