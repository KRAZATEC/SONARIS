import type { components } from "../../contracts/api";
export type S = components["schemas"] & {
  Cell: components["schemas"]["sonaris__geospatial__Cell"];
};
export type Point = [number, number];
export type District = {
  features: {
    properties: { kind: string; category?: string };
    geometry: { type: string; coordinates: unknown };
  }[];
};
export const classes: Record<string, string> = {
  engines_traffic: "Engines & traffic",
  horns_alerts: "Horns & alerts",
  construction_machinery: "Construction",
  speech_like: "Speech-like",
  music: "Music",
  nature_animals: "Nature & animals",
  other_unknown: "Other / unknown",
};
export const pad = (n: number) => String(n).padStart(2, "0");
export const fmt = (n: number | null | undefined, places = 3) =>
  n == null ? "—" : n.toFixed(places);
export const short = (s: string) => s.slice(0, 8);
export const stationName = (i: number) => "S-" + pad(i + 1);
export async function api<T>(
  path: string,
  body?: unknown,
  method = body === undefined ? "GET" : "POST",
): Promise<T> {
  const form = body instanceof FormData;
  const headers: Record<string, string> = { "X-Sonaris-Request": "1" };
  if (method !== "GET") headers["Idempotency-Key"] = crypto.randomUUID();
  if (!form && body !== undefined) headers["Content-Type"] = "application/json";
  const r = await fetch("/api/v1/" + path, {
    method,
    headers,
    body: form ? body : JSON.stringify(body),
  });
  if (!r.ok) {
    const e = (await r.json().catch(() => null)) as S["Error"] | null;
    throw Error(
      e?.message
        ? e.message + " · " + e.code
        : "Local API unavailable (" +
            r.status +
            "). Check the service and workspace.",
    );
  }
  return r.status === 204 ? (undefined as T) : r.json();
}
export async function grid(env: S["Environment"]) {
  const result: S["Cell"][] = [];
  for (let i = 0; i < env.cell_count; i += 500)
    result.push(
      ...(await api<S["Cell"][]>(
        "environments/" + env.id + "/cells?offset=" + i + "&limit=500",
      )),
    );
  return result;
}
export async function field(id: string) {
  const first = await api<S["Page"]>("reconstructions/" + id + "?limit=500");
  for (let i = 500; i < first.manifest.cell_count; i += 500)
    first.cells.push(
      ...(
        await api<S["Page"]>("reconstructions/" + id + "?limit=500&offset=" + i)
      ).cells,
    );
  return first;
}
export interface Session {
  id: string;
  env?: string;
  demo?: S["Demo"];
  selected: number;
  cell?: string;
  hour: number;
  category: string;
  recording?: string;
  run?: string;
  ranking?: S["Ranking"];
  scenario?: string;
  experiment?: string;
  job?: string;
  library?: { id: string; date: string }[];
  pendingDate?: string;
}
export const fresh = (): Session => ({
  id: crypto.randomUUID(),
  selected: 5,
  hour: 8,
  category: "engines_traffic",
});
export const routes = [
  "Atlas",
  "Spectral Lab",
  "Reconstruction",
  "Sampling",
  "Scenarios",
  "Acoustic World",
  "Research",
  "Settings",
] as const;
export type Route = (typeof routes)[number];
export const url = (route: Route) =>
  "#/" + route.toLowerCase().replace(" ", "-");
export function go(route: Route) {
  location.hash = url(route);
}
export function download(data: unknown, name: string, indent = 2) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([JSON.stringify(data, null, indent)], {
      type: "application/json",
    }),
  );
  a.download = name + ".json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
export function center(c: S["Cell"]): Point {
  const ring = c.geometry.coordinates[0].slice(0, -1);
  return [
    ring.reduce((a, b) => a + b[0], 0) / ring.length,
    ring.reduce((a, b) => a + b[1], 0) / ring.length,
  ];
}
