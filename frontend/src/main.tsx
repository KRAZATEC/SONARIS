import { RecordingMenu } from "./RecordingMenu";
import { createRoot } from "react-dom/client";
import {
  lazy,
  Suspense,
  useState,
  useEffect,
  useMemo,
  useCallback,
} from "react";
import {
  Map as MapIcon,
  AudioLines,
  Layers3,
  Waypoints,
  Box,
  Split,
  ChartNoAxesCombined,
  Settings2,
  ChevronRight,
  ArrowRight,
  FolderOpen,
  FlaskConical,
  Plus,
  LoaderCircle,
  X,
  Clock3,
  Radio,
  LocateFixed,
  Menu,
  Upload,
  ChevronDown,
  Activity,
} from "lucide-react";
import {
  type Session,
  type S,
  type District,
  fmt,
  short,
  classes,
  api,
  go,
  fresh,
  routes,
  url,
  field,
  grid,
  center,
  stationName,
  pad,
} from "./api";
import AtlasMap, { type Site, type Layer } from "./Map";
import {
  Spectral,
  Research,
  Settings,
  Scenario,
  Reconstruction,
  Planner,
} from "./Panels";
import geoText from "../../sonaris/application/meridian.geojson?raw";
import "./studio.css";
const example = JSON.parse(geoText) as District;
const World = lazy(() => import("./World"));
const icons = [
  MapIcon,
  AudioLines,
  Layers3,
  Waypoints,
  Split,
  Box,
  ChartNoAxesCombined,
  Settings2,
];
const key = "sonaris.studio.1";
const routeNow = () => routes.find((r) => url(r) === location.hash) || "Atlas";
function start(): Session {
  try {
    return JSON.parse(localStorage.getItem(key) || "null") || fresh();
  } catch {
    return fresh();
  }
}
function useResource<T>(
  id: string | undefined,
  fetcher: (id: string) => Promise<T>,
  report: (error: string) => void,
) {
  const [data, set] = useState<{ id: string; value: T }>();
  useEffect(() => {
    let live = true;
    if (id)
      fetcher(id)
        .then((value) => {
          if (live) set({ id, value });
        })
        .catch((e: Error) => {
          if (live) report(e.message);
        });
    return () => {
      live = false;
    };
  }, [id, fetcher, report]);
  return data?.id === id ? data?.value : undefined;
}
const fetchEnv = async (id: string) => {
  const env = await api<S["Environment"]>("environments/" + id);
  const [geo, cells] = await Promise.all([
    api<District>("artifacts/" + env.geometry_artifact_id),
    grid(env),
  ]);
  return { env, geo, cells };
};
const getDemo = () => api<S["Demo"]>("studio/demo");
const recording = async (id: string) => {
  const result = await api<S["Result"]>("recordings/" + id + "/observations");
  const spectrum = await api<S["Spectrum"]>(
    "recordings/" + id + "/spectrogram",
  ).catch(() => null);
  return { result, spectrum };
};
const getScenario = (id: string) =>
  api<S["Comparison"]>("scenarios/" + id + "/compare");
const getExperiment = (id: string) =>
  api<S["ExperimentResult"]>("experiments/" + id + "/results");
const empty: S["Cell"][] = [];
export type Context = ReturnType<typeof useStudio>;
function useStudio() {
  const [route, setRoute] = useState(routeNow),
    [session, setSession] = useState(start),
    [ready, setReady] = useState<S["Ready"]>(),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(""),
    [job, setJob] = useState<S["Job"]>(),
    [notice, setNotice] = useState("");
  const patch = useCallback(
    (changes: Partial<Session>) => setSession((s) => ({ ...s, ...changes })),
    [],
  );
  useEffect(() => {
    localStorage.setItem(key, JSON.stringify(session));
  }, [session]);
  useEffect(() => {
    const sync = () => {
      setRoute(routeNow());
      setNotice("");
      setError("");
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);
  const refresh = useCallback(
    () =>
      api<S["Ready"]>("readyz")
        .then(setReady)
        .catch(() => setReady(undefined)),
    [],
  );
  useEffect(() => {
    refresh();
    const id = setInterval(refresh, 10000);
    return () => clearInterval(id);
  }, [refresh]);
  const district = useResource(
    ready ? session.env : undefined,
    fetchEnv,
    setError,
  );
  const preview = useResource(
    !session.env && ready ? "preview" : undefined,
    getDemo,
    setError,
  );
  const demo = session.demo || (!session.env ? preview : undefined);
  const cells = district?.cells || empty;
  const rid =
    session.recording ||
    session.demo?.stations.find(
      (s) => s.index === session.selected && s.hour === session.hour,
    )?.recording_id ||
    undefined;
  const audio = useResource(rid, recording, setError);
  const result = useResource(session.run, field, setError);
  const comparison = useResource(session.scenario, getScenario, setError);
  const experiment = useResource(session.experiment, getExperiment, setError);
  const sites = useMemo<Site[]>(() => {
    if (session.recording) {
      const r = audio?.result;
      if (!r || r.location?.longitude == null || r.location.latitude == null)
        return [];
      return [
        {
          index: 0,
          longitude: r.location.longitude,
          latitude: r.location.latitude,
          recording_id: r.recording_id,
          scores: Object.fromEntries(
            Object.keys(classes).map((k) => [
              k,
              r.frames.reduce((sum, f) => sum + f.scores[k], 0) /
                r.frames.length,
            ]),
          ),
        },
      ];
    }
    return demo?.stations.filter((s) => s.hour === session.hour) || [];
  }, [session.hour, session.recording, demo, audio]);
  const site = sites.find((s) => s.index === session.selected);
  const cell = useMemo(
    () =>
      session.cell
        ? cells.find((c) => c.id === session.cell)
        : site
          ? cells.reduce<{ cell?: S["Cell"]; distance: number }>(
              (a, c) => {
                const [x, y] = center(c);
                const distance =
                  (x - site.longitude) ** 2 + (y - site.latitude) ** 2;
                return distance < a.distance ? { cell: c, distance } : a;
              },
              { distance: Infinity },
            ).cell
          : undefined,
    [session.cell, site, cells],
  );
  const onSite = (i: number) => patch({ selected: i, cell: undefined });
  const onCell = (c: S["Cell"]) => {
    const [x, y] = center(c);
    const s = sites.find(
      (t) => Math.hypot(t.latitude - y, t.longitude - x) < 0.00002,
    );
    patch({ cell: c.id, selected: s ? s.index : -1 });
  };
  const run = async (label: string, task: () => Promise<void>) => {
    setBusy(label);
    setError("");
    setNotice("");
    try {
      await task();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("");
    }
  };
  const submit = async (path: string, body: unknown) => {
    const t = await api<S["Ticket"]>(path, body);
    setJob(undefined);
    patch({ job: t.job_id });
  };
  const jid = session.job;
  useEffect(() => {
    if (!jid) return;
    let live = true,
      timer: number,
      delay = 350,
      failures = 0;
    async function poll() {
      try {
        const response = await api<S["Job"]>("jobs/" + jid);
        if (!live) return;
        setJob(response);
        if (failures) setError("");
        failures = 0;
        if (["running", "queued"].includes(response.status)) {
          delay = Math.min(2000, delay * 1.45);
          timer = window.setTimeout(poll, delay);
          return;
        }
        const id = response.result_id;
        if (response.status === "succeeded" && id) {
          const updates: Record<string, Partial<Session>> = {
            analysis: {
              recording: id,
              selected: 0,
              cell: undefined,
              run: undefined,
              ranking: undefined,
              library: [
                { id, date: session.pendingDate || "UTC" },
                ...(session.library || []).filter((r) => r.id !== id),
              ],
              pendingDate: undefined,
            },
            reconstruction: { run: id, ranking: undefined },
            simulation: { scenario: id },
            experiment: { experiment: id },
          };
          patch({ job: undefined, ...updates[response.type] });
          setNotice(response.type + " complete · " + short(id));
        } else {
          patch({ job: undefined });
          if (response.status === "cancelled") setNotice("Job cancelled");
          else setError(response.error_code || "Job failed");
        }
        refresh();
      } catch (e) {
        if (!live) return;
        if ((e as Error).message.includes("JOB_NOT_FOUND")) {
          patch({ job: undefined });
          setError("This job is no longer in the local workspace.");
          return;
        }
        if (++failures >= 3)
          setError("Polling interrupted. Retrying · " + (e as Error).message);
        timer = window.setTimeout(poll, 3000);
      }
    }
    poll();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [jid, patch, refresh]);
  const create = () =>
    run("Creating demo", async () => {
      const d = await api<S["Demo"]>("studio/demo/" + session.id, {});
      setSession({
        ...fresh(),
        id: session.id,
        demo: d,
        env: d.environment_id!,
        selected: 5,
      });
      setNotice("Demo ready · " + d.stations.length + " simulated recordings");
    });
  const reset = () =>
    run("Resetting workspace", async () => {
      if (
        !window.confirm(
          "Remove generated demo recordings and their derived fields? This clears the current browser view. Uploaded audio and other saved API results will remain.",
        )
      )
        return;
      for (const s of session.demo?.stations || []) {
        if (s.recording_id)
          try {
            await api(
              "recordings/" + s.recording_id + "?confirm=true",
              undefined,
              "DELETE",
            );
          } catch (e) {
            if (!(e as Error).message.includes("NOT_FOUND")) throw e;
          }
      }
      setSession(fresh());
      go("Atlas");
    });
  const worker = ready?.services.worker_available === true;
  return {
    session,
    route,
    ready,
    refresh,
    error,
    setError,
    notice,
    setNotice,
    job,
    busy,
    blocked: !!busy || !!jid,
    patch,
    run,
    submit,
    create,
    reset,
    worker,
    env: district?.env,
    geo: district?.geo || example,
    cells,
    sites,
    site,
    cell,
    audio,
    result,
    comparison,
    experiment,
    onCell,
    onSite,
    demo,
    rid,
  };
}
function Filters({ ctx }: { ctx: Context }) {
  const { session: s, patch, blocked } = ctx;
  return (
    <div className="filters">
      <label>
        <AudioLines />
        <select
          aria-label="Sound class"
          disabled={blocked}
          value={s.category}
          onChange={(e) =>
            patch({
              category: e.target.value,
              run: undefined,
              ranking: undefined,
            })
          }
        >
          {Object.entries(classes).map(([k, v]) => (
            <option value={k} key={k}>
              {v}
            </option>
          ))}
        </select>
        <ChevronDown />
      </label>
      {s.recording ? (
        <RecordingMenu ctx={ctx} />
      ) : (
        <label>
          <Clock3 />
          <select
            aria-label="Time window"
            disabled={blocked}
            value={s.hour}
            onChange={(e) =>
              patch({
                hour: +e.target.value,
                run: undefined,
                ranking: undefined,
              })
            }
          >
            {[8, 20].map((h) => (
              <option value={h} key={h}>
                {pad(h)}:00 – {pad(h + 1)}:00 UTC
              </option>
            ))}
          </select>
          <ChevronDown />
        </label>
      )}
    </div>
  );
}
function Inspector({ ctx }: { ctx: Context }) {
  const { site, session: s, cell, result } = ctx;
  const p = result?.cells.find((v) => v.cell_id === cell?.id);
  return (
    <aside className="inspector">
      <header>
        <LocateFixed />
        Inspector
      </header>
      <div className="panelBody">
        {site ? (
          <>
            <div className="spread">
              <h2>Station {stationName(site.index)}</h2>
              <span className={"tag " + (s.recording ? "observed" : "")}>
                {s.recording ? "Classified" : "Simulated"}
              </span>
            </div>
            <div className="coords">
              {Math.abs(site.latitude).toFixed(5)}°{" "}
              {site.latitude < 0 ? "S" : "N"} ·{" "}
              {Math.abs(site.longitude).toFixed(5)}°{" "}
              {site.longitude < 0 ? "W" : "E"}
            </div>
            <div className="metric">
              <span>{classes[s.category]}</span>
              <strong>{fmt(site.scores[s.category])}</strong>
              <small>Raw score · uncalibrated</small>
            </div>
            <div className="spread">
              <h3>Class profile</h3>
              <small>0 – 1</small>
            </div>
            <div className="bars">
              {Object.entries(site.scores)
                .sort((a, b) => b[1] - a[1])
                .map(([k, v]) => (
                  <button
                    key={k}
                    disabled={ctx.blocked}
                    onClick={() =>
                      ctx.patch({
                        category: k,
                        run: undefined,
                        ranking: undefined,
                      })
                    }
                  >
                    <span>
                      {classes[k]}
                      <b>{fmt(v, 2)}</b>
                    </span>
                    <i>
                      <em
                        style={{
                          width: v * 100 + "%",
                          background:
                            k === s.category ? "var(--cyan)" : undefined,
                        }}
                      />
                    </i>
                  </button>
                ))}
            </div>
            {ctx.rid ? (
              <button className="wide" onClick={() => go("Spectral Lab")}>
                <Activity />
                Inspect recording
                <ArrowRight />
              </button>
            ) : (
              <p className="note">
                Create the demo to inspect synthetic recordings and reconstruct
                a field.
              </p>
            )}
          </>
        ) : (
          <>
            <h2>{cell ? "Cell " + cell.key : "Select a station"}</h2>
            <p>
              {cell
                ? "No station selected. Inspect evidence below or add a recording here."
                : "Select a point or grid cell on the map."}
            </p>
          </>
        )}
        {cell && (
          <>
            <h3>Cell evidence</h3>
            <dl>
              <dt>Cell</dt>
              <dd>{cell.key}</dd>
              <dt>Area</dt>
              <dd>{fmt(cell.area_m2, 0)} m²</dd>
              <dt>Road distance</dt>
              <dd>{fmt(cell.context.road_distance_m, 1)} m</dd>
              <dt>Land use</dt>
              <dd>{cell.context.land_use || "Unknown"}</dd>
              {p && (
                <>
                  <dt>Provenance</dt>
                  <dd>{p.supported ? "Inferred" : "Unsupported"}</dd>
                  <dt>Observed mean</dt>
                  <dd>{fmt(p.observed_score)}</dd>
                  <dt>Evidence</dt>
                  <dd>{p.evidence_count} recordings</dd>
                  <dt>Raw estimate</dt>
                  <dd>{fmt(p.estimate)}</dd>
                  <dt>Uncertainty</dt>
                  <dd>{fmt(p.uncertainty)}</dd>
                </>
              )}
            </dl>
            {p && (
              <small>
                {p.reason || p.uncertainty_kind} · {p.observed_provenance}
              </small>
            )}
          </>
        )}
      </div>
    </aside>
  );
}
function Workspace({ ctx }: { ctx: Context }) {
  const {
    session: s,
    route,
    env,
    geo,
    sites,
    cells,
    cell,
    result,
    onSite,
    onCell,
    comparison,
  } = ctx;
  const [mode, setMode] = useState<Layer>("Stations"),
    [compare, setCompare] = useState<"baseline" | "scenario" | "delta">(
      "delta",
    );
  const scenario = route === "Scenarios",
    recon = route === "Reconstruction",
    planner = route === "Sampling";
  const layer: Layer = scenario
    ? comparison
      ? "Scenario"
      : "Context"
    : planner
      ? result
        ? "Uncertainty"
        : "Context"
      : recon && result && mode === "Stations"
        ? "Estimate"
        : !result && ["Estimate", "Uncertainty"].includes(mode)
          ? "Stations"
          : mode;
  const values = useMemo(() => {
    if (layer === "Scenario" && comparison)
      return new Map(
        comparison.cells.map((c) => [
          c.cell_id,
          compare === "delta" ? c.delta_db : c[compare].level_db,
        ]),
      );
    if ((layer === "Estimate" || layer === "Uncertainty") && result)
      return new Map(
        result.cells.map((c) => [
          c.cell_id,
          layer === "Estimate" ? c.estimate : (c.uncertainty ?? null),
        ]),
      );
  }, [comparison, layer, result, compare]);
  const nums = Array.from(values?.values() || []).filter(
    (n): n is number => n != null,
  );
  const selected = cell?.id;
  return (
    <div className="workspace">
      <div className="mapSide">
        <div className="toolbar">
          {scenario ? (
            <div className="tabs">
              {(["baseline", "scenario", "delta"] as const).map((k) => (
                <button
                  key={k}
                  aria-pressed={compare === k}
                  onClick={() => setCompare(k)}
                >
                  {k}
                </button>
              ))}
            </div>
          ) : (
            <Filters ctx={ctx} />
          )}
          {!scenario && !planner && (
            <select
              className="mode"
              aria-label="Map layer"
              value={layer}
              onChange={(e) => setMode(e.target.value as Layer)}
            >
              {!recon || !result ? <option>Stations</option> : null}
              <option>Context</option>
              {result && (
                <>
                  <option>Estimate</option>
                  <option>Uncertainty</option>
                </>
              )}
            </select>
          )}
        </div>
        <AtlasMap
          key={s.env || "preview"}
          geo={geo}
          demo={!!ctx.demo}
          env={env}
          cells={cells}
          selected={selected}
          sites={scenario ? [] : sites}
          index={s.selected}
          category={s.category}
          onSite={onSite}
          onCell={onCell}
          layer={layer}
          values={values}
          ranks={planner ? s.ranking?.choices : undefined}
          legend={
            scenario
              ? compare === "delta"
                ? "Change · dB"
                : "Level · dB(A)"
              : layer === "Uncertainty"
                ? "Uncertainty · score SD"
                : layer === "Estimate"
                  ? "Inferred raw score"
                  : "Score halo · raw"
          }
          low={scenario && nums.length ? Math.min(...nums, 0) : 0}
          high={
            scenario && nums.length
              ? Math.max(...nums, 0)
              : layer === "Uncertainty"
                ? Math.max(0.001, ...nums)
                : 1
          }
        />
        <footer>
          <span>
            <Radio />
            {scenario
              ? cells.length + " receivers"
              : sites.length + (sites.length === 1 ? " station" : " stations")}
          </span>
          <span>
            <Layers3 />
            {env
              ? env.cell_count + " cells · " + env.cell_size_m + " m"
              : "Synthetic preview · seed 41"}
          </span>
          <span>
            {scenario
              ? "SIMULATED"
              : values
                ? "INFERRED"
                : s.recording
                  ? "OBSERVED"
                  : ctx.demo
                    ? "SIMULATED"
                    : "CONTEXT"}
          </span>
        </footer>
      </div>
      {recon ? (
        <Reconstruction ctx={ctx} />
      ) : planner ? (
        <Planner ctx={ctx} />
      ) : scenario ? (
        <Scenario ctx={ctx} />
      ) : (
        <Inspector ctx={ctx} />
      )}
    </div>
  );
}
function App() {
  const ctx = useStudio();
  const { route, ready, worker, session: s, blocked } = ctx;
  const [open, toggle] = useState(false);
  return (
    <div className={"shell " + (open ? "expanded" : "")}>
      <aside className="nav">
        <a href="#/atlas" className="brand" onClick={() => toggle(false)}>
          <svg viewBox="0 0 40 40" aria-hidden>
            {[8, 18, 30, 14, 36, 22, 10].map((v, i) => (
              <path
                key={i}
                d={"M" + (3 + i * 5.5) + " " + (20 - v / 2) + "v" + v}
                stroke="currentColor"
                strokeWidth="3.3"
                strokeLinecap="round"
              />
            ))}
          </svg>
          SONARIS
        </a>
        <nav>
          {routes.map((r, i) => {
            const Icon = icons[i];
            return (
              <div key={r}>
                {i === 0 && <small>Workspace</small>}
                {i === 2 && <small>Modeling</small>}
                {i === 6 && <small>System</small>}
                <a
                  href={url(r)}
                  aria-current={r === route ? "page" : undefined}
                  onClick={() => toggle(false)}
                >
                  <Icon />
                  {r}
                </a>
              </div>
            );
          })}
        </nav>
        <div className="health">
          <div>
            <i className={worker ? "on" : ""} />
            {worker
              ? "Worker online"
              : ready
                ? "Worker offline"
                : "API offline"}
          </div>
          <small>
            {ready?.services.model_available
              ? "YAMNet available"
              : "Model unavailable"}
          </small>
        </div>
      </aside>
      <main>
        <header className="top">
          <button
            className="hamburger"
            aria-label="Toggle navigation"
            onClick={() => toggle(!open)}
          >
            <Menu />
          </button>
          <FolderOpen />
          <button className="project" onClick={() => go("Settings")}>
            {ctx.env?.name || (!s.env ? "Meridian" : "Loading…")}
            <ChevronDown />
          </button>
          <ChevronRight />
          <span>{route}</span>
          <div className="right">
            {ctx.demo && !s.recording && (
              <span className="tag">
                <FlaskConical />
                {s.demo ? "Synthetic demo" : "Demo preview"}
              </span>
            )}
            {!s.env ? (
              <button
                className="primary"
                disabled={blocked || !ready}
                onClick={ctx.create}
              >
                <Plus />
                Create demo
              </button>
            ) : route !== "Spectral Lab" ? (
              <button onClick={() => go("Spectral Lab")}>
                <Upload />
                Add recording
              </button>
            ) : (
              <button onClick={() => go("Atlas")}>
                <MapIcon />
                Atlas
              </button>
            )}
          </div>
        </header>
        {(ctx.error ||
          ctx.notice ||
          ctx.busy ||
          s.job ||
          (!ready && ctx.demo)) && (
          <div role="status" className={"notice " + (ctx.error ? "error" : "")}>
            {(s.job || ctx.busy) && <LoaderCircle className="spin" />}
            {ctx.error ||
              ctx.busy ||
              (s.job
                ? (ctx.job?.type || "Job") +
                  " · " +
                  (ctx.job?.status || "submitted") +
                  " · " +
                  short(s.job)
                : ctx.notice || "Waiting for local service")}
            {s.job ? (
              <button
                onClick={() =>
                  ctx.run("Cancelling", async () => {
                    await api("jobs/" + s.job + "/cancel", {});
                  })
                }
              >
                Cancel job
              </button>
            ) : (
              !ctx.busy && (
                <button
                  aria-label="Dismiss"
                  onClick={() => {
                    ctx.setError("");
                    ctx.setNotice("");
                  }}
                >
                  <X />
                </button>
              )
            )}
          </div>
        )}
        <div className="content">
          <div className="heading">
            <h1>
              {route === "Atlas"
                ? "Acoustic Atlas"
                : route === "Reconstruction"
                  ? "Reconstruction Studio"
                  : route === "Research"
                    ? "Research Console"
                    : route === "Sampling"
                      ? "Sampling Planner"
                      : route === "Scenarios"
                        ? "Scenario Lab"
                        : route}
            </h1>
            {route === "Atlas" && (
              <button
                className="link"
                onClick={() => go(s.env ? "Reconstruction" : "Settings")}
              >
                {s.env ? "Reconstruct field" : "Import environment"}
                <ArrowRight />
              </button>
            )}
          </div>
          {route === "Acoustic World" ? (
            <Suspense fallback={<p>Loading Acoustic World...</p>}>
              <World ctx={ctx} />
            </Suspense>
          ) : route === "Settings" ? (
            <Settings ctx={ctx} />
          ) : route === "Spectral Lab" ? (
            <Spectral ctx={ctx} />
          ) : route === "Research" ? (
            <Research ctx={ctx} />
          ) : (
            <Workspace key={route} ctx={ctx} />
          )}
        </div>
      </main>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
