import { useState, useEffect, useRef, type ReactNode } from "react";
import {
  AudioLines,
  ChartNoAxesCombined,
  Download,
  FlaskConical,
  Layers,
  Play,
  SlidersHorizontal,
  Upload,
  Waypoints,
} from "lucide-react";
import type { Context } from "./main";
import { RecordingMenu } from "./RecordingMenu";
import {
  type S,
  api,
  fmt,
  go,
  pad,
  short,
  classes,
  center,
  stationName,
  download,
  fresh,
} from "./api";
type Props = { ctx: Context };
function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <aside className="inspector">
      <header>
        <SlidersHorizontal />
        {title}
      </header>
      <div className="panelBody controls">{children}</div>
    </aside>
  );
}
function Needs({ ctx }: { ctx: Context }) {
  if (!ctx.session.env)
    return <p>Create a demo or import an environment in Settings.</p>;
  if (!ctx.worker)
    return <p role="alert">Start the local worker to submit a job.</p>;
  return null;
}
function Submit({
  ctx,
  children,
  disabled = false,
}: {
  ctx: Context;
  children: ReactNode;
  disabled?: boolean;
}) {
  return (
    <button
      className="primary wide"
      disabled={ctx.blocked || !ctx.worker || disabled}
    >
      <Play />
      {children}
    </button>
  );
}
export function Reconstruction({ ctx }: Props) {
  const { result, session: s, env, cell } = ctx;
  const [method, set] = useState<S["Method"]>("gp"),
    [range, rangeSet] = useState(150),
    [cut, cutSet] = useState(450);
  const p = result?.cells.find((c) => c.cell_id === cell?.id);
  const model = s.recording ? ctx.audio?.result.model.id : ctx.demo?.model_id;
  const date = s.recording
    ? ctx.audio?.result.observed_at_utc
    : "2026-01-01T" + pad(s.hour) + ":00:00Z";
  const m = result?.manifest;
  return (
    <Panel title="Field configuration">
      <Needs ctx={ctx} />
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (!date || !env) return;
          const start = new Date(date);
          start.setUTCMinutes(0, 0, 0);
          ctx.run("Submitting reconstruction", () =>
            ctx.submit("reconstructions", {
              environment_id: env.id,
              seed: 41,
              config: {
                model_id: model,
                class_id: s.category,
                input_origin: s.recording
                  ? ctx.audio?.result.metadata.input_origin
                  : "synthetic",
                start: start.toISOString(),
                end: new Date(+start + 3600000).toISOString(),
                parameters: {
                  method,
                  max_distance_m: cut,
                  ...(method === "gp" ? { length_m: range } : {}),
                },
              },
            }),
          );
        }}
      >
        <label>
          Method
          <select
            value={method}
            onChange={(e) => set(e.target.value as S["Method"])}
          >
            <option value="gp">Gaussian process</option>
            <option value="graph">Graph regularization</option>
            <option value="idw">Inverse distance</option>
            <option value="nearest">Nearest neighbor</option>
            <option value="context">Context regression</option>
          </select>
        </label>
        {method === "gp" && (
          <label>
            Length scale (m)
            <input
              type="number"
              required
              min="1"
              max="10000"
              value={range}
              onChange={(e) => rangeSet(+e.target.value)}
            />
          </label>
        )}
        <label>
          Support radius (m)
          <input
            type="number"
            required
            min="1"
            max="20000"
            value={cut}
            onChange={(e) => cutSet(+e.target.value)}
          />
        </label>
        <small>
          {date
            ? date.slice(0, 10) +
              " · UTC hour · " +
              (s.recording ? "YAMNet" : "Synthetic bands")
            : "Select a located recording in Spectral Lab."}
        </small>
        <Submit
          ctx={ctx}
          disabled={
            !env ||
            !model ||
            !date ||
            (!!s.recording && !ctx.audio?.result.location?.cell_id)
          }
        >
          Reconstruct field
        </Submit>
      </form>
      {m && (
        <>
          <h3>Inferred · {m.request.config.parameters.method.toUpperCase()}</h3>
          <dl>
            <dt>Run</dt>
            <dd>{short(m.run_id)}</dd>
            <dt>Supported</dt>
            <dd>
              {m.supported} / {m.cell_count}
            </dd>
            <dt>Observed cells</dt>
            <dd>{m.observed_cells}</dd>
          </dl>
          {p && (
            <>
              <h3>Cell {cell?.key}</h3>
              <dl>
                <dt>Raw estimate</dt>
                <dd>{fmt(p.estimate)}</dd>
                <dt>Uncertainty</dt>
                <dd>{fmt(p.uncertainty)}</dd>
                <dt>Nearest evidence</dt>
                <dd>{fmt(p.nearest_m, 1)} m</dd>
                <dt>Recordings</dt>
                <dd>{p.evidence_count}</dd>
              </dl>
              <small>
                {p.reason || p.uncertainty_kind} · {p.observed_provenance}
              </small>
            </>
          )}
          <button onClick={() => download(m, "reconstruction-" + m.run_id)}>
            <Download />
            Run manifest
          </button>
          <button className="wide" onClick={() => go("Sampling")}>
            <Waypoints />
            Plan samples
          </button>
        </>
      )}
      <p>
        Estimates use raw scores. They are neither probabilities nor physical
        sound levels. Select the uncertainty layer for available model spread.
      </p>
    </Panel>
  );
}
export function Planner({ ctx }: Props) {
  const [budget, setBudget] = useState(5),
    [policy, setPolicy] = useState<S["Policy"]>("diversity"),
    [allowed, setAllowed] = useState<string[]>([]);
  const { session: s, result, cells, cell } = ctx;
  const ranking = s.ranking;
  const candidates = cells.filter((c) =>
    s.demo
      ? c.context.land_use !== "water" &&
        (c.context.building_fraction ?? 1) < 0.55
      : allowed.includes(c.id),
  );
  return (
    <Panel title="Sampling strategy">
      {!result ? (
        <>
          <p>Reconstruct a field before ranking candidate cells.</p>
          <button onClick={() => go("Reconstruction")}>
            Open reconstruction
          </button>
        </>
      ) : (
        <>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              ctx.run("Ranking sites", async () =>
                ctx.patch({
                  ranking: await api<S["Ranking"]>("sampling/recommend", {
                    reconstruction_id: s.run,
                    plan: { policy, seed: 41, budget },
                    pool: {
                      held_out: [],
                      candidates: candidates.map((c) => ({
                        cell_id: c.id,
                        cost:
                          s.demo && (c.context.road_distance_m ?? 0) > 20
                            ? 2
                            : 1,
                        accessible: true,
                        private: false,
                        unsafe: false,
                      })),
                    },
                  }),
                }),
              );
            }}
          >
            <label>
              Policy
              <select
                value={policy}
                onChange={(e) => setPolicy(e.target.value as S["Policy"])}
              >
                {["diversity", "uncertainty", "cost", "coverage", "random"].map(
                  (k) => (
                    <option value={k} key={k}>
                      {k}
                    </option>
                  ),
                )}
              </select>
            </label>
            <label>
              Budget (cost units)
              <input
                type="number"
                required
                min="1"
                max="1000000"
                value={budget}
                onChange={(e) => setBudget(+e.target.value)}
              />
            </label>
            {s.demo ? (
              <small>
                Simulated access · dry cells below 55% building cover. Cost 1
                within 20 m of a road, otherwise 2.
              </small>
            ) : (
              <>
                <small>
                  Select cells on the map. Only approve safe, accessible public
                  sites. Each costs 1 unit.
                </small>
                <button
                  type="button"
                  disabled={!cell}
                  onClick={() =>
                    cell &&
                    setAllowed(
                      allowed.includes(cell.id)
                        ? allowed.filter((id) => id !== cell.id)
                        : [...allowed, cell.id],
                    )
                  }
                >
                  {cell && allowed.includes(cell.id) ? "Remove" : "Approve"}{" "}
                  cell {cell?.key}
                </button>
              </>
            )}
            <small>{candidates.length} candidates before exclusions</small>
            <button
              className="primary"
              disabled={ctx.blocked || !candidates.length}
            >
              Rank candidates
            </button>
          </form>
          {ranking && (
            <>
              <h3>Ranked sites · {ranking.plan.policy}</h3>
              <small>
                {ranking.spent} / {ranking.plan.budget} units ·{" "}
                {ranking.choices.length} sites
              </small>
              {ranking.reason && <p>{ranking.reason}</p>}
              {ranking.choices.map((v, i) => {
                const c = cells.find((x) => x.id === v.cell_id);
                return (
                  c && (
                    <button
                      className="spread"
                      key={c.id}
                      onClick={() => ctx.onCell(c)}
                    >
                      <b>#{i + 1}</b>
                      {c.key}
                      <span>Cost {v.cost}</span>
                    </button>
                  )
                );
              })}
              <button
                onClick={() => download(ranking, "sampling-" + ranking.id)}
              >
                <Download />
                Export ranking
              </button>
            </>
          )}
        </>
      )}
    </Panel>
  );
}
export function Scenario({ ctx }: Props) {
  const { env, cell, cells, comparison } = ctx;
  const [factor, setFactor] = useState(50),
    [db, setDb] = useState(75),
    [source, setSource] = useState<S["Cell"]>();
  const receiver = comparison?.cells.find((c) => c.cell_id === cell?.id);
  return (
    <Panel title="Hypothetical point source">
      <Needs ctx={ctx} />
      <p>
        Choose a cell on the map for a hypothetical emitter. Its location and
        level are independent of the classifier.
      </p>
      <button disabled={!cell} onClick={() => setSource(cell)}>
        Set source at {cell?.key || "selected cell"}
      </button>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (!source || !env) return;
          const unit = {
            reference: "dB SPL re 20 uPa",
            weighting: "A",
            band: "broadband",
          };
          ctx.run("Saving scenario", async () => {
            const saved = await api<S["Saved"]>("scenarios", {
              seed: 41,
              hour_utc: ctx.session.hour,
              baseline: {
                id: env.id,
                version: env.geometry_version,
                frame: env.projected_crs,
                attribution: env.attribution,
                origin: env.synthetic ? "synthetic" : "user",
                unit,
                propagation: { minimum_distance_m: 1 },
                sources: [
                  {
                    id: source.id,
                    xyz_m: [...source.centroid_m, 1.5],
                    reference_distance_m: 1,
                    level_db: db,
                    active_hours_utc: [ctx.session.hour],
                    unit,
                  },
                ],
                receivers: cells.map((c) => ({
                  cell_id: c.id,
                  xyz_m: [...c.centroid_m, 1.5],
                })),
              },
              edits: [
                { source_id: source.id, energy_factor: 1 - factor / 100 },
              ],
            });
            await ctx.submit("scenarios/" + saved.scenario_id + "/run", {});
          });
        }}
      >
        <small>
          Source {source?.key || "not set"} · height 1.5 m · free field
        </small>
        <label>
          Reference level (dB(A) at 1 m)
          <input
            type="number"
            value={db}
            min="0"
            max="150"
            required
            onChange={(e) => setDb(+e.target.value)}
          />
        </label>
        <label>
          Energy reduction · {factor}%
          <input
            type="range"
            min="0"
            max="100"
            value={factor}
            onChange={(e) => setFactor(+e.target.value)}
          />
        </label>
        {cells.length > 1600 && (
          <p>Choose a smaller grid. Limit 1,600 receivers.</p>
        )}
        <Submit ctx={ctx} disabled={!source || cells.length > 1600}>
          Run scenario
        </Submit>
      </form>
      {comparison && (
        <>
          <h3>Simulated · {comparison.spec.model_version}</h3>
          <small>
            Cell {cell?.key} · {short(ctx.session.scenario!)}
          </small>
          {receiver && (
            <dl>
              <dt>Baseline</dt>
              <dd>{fmt(receiver.baseline.level_db, 2)} dB(A)</dd>
              <dt>Scenario</dt>
              <dd>
                {receiver.scenario.state === "silence"
                  ? "Silence"
                  : fmt(receiver.scenario.level_db, 2) + " dB(A)"}
              </dd>
              <dt>Change</dt>
              <dd>{fmt(receiver.delta_db, 2)} dB</dd>
            </dl>
          )}
          <details>
            <summary>Model assumptions</summary>
            {comparison.assumptions.map((t) => (
              <p key={t}>{t}</p>
            ))}
          </details>
          <button
            onClick={() =>
              download(comparison, "scenario-" + ctx.session.scenario)
            }
          >
            <Download />
            Export comparison
          </button>
        </>
      )}
      <small>
        Conditional simulation only. No regulatory or causal validation.
      </small>
    </Panel>
  );
}
function Plot({ data }: { data: S["Spectrum"] }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const ctx = ref.current?.getContext("2d");
    if (!ctx) return;
    const image = ctx.createImageData(data.frames.length, 257);
    data.frames.forEach((row, x) =>
      row.forEach((amp, y) => {
        const v = Math.min(1, Math.log10(1 + amp * 1e6) / 5);
        image.data.set(
          [
            16 + 70 * v + 140 * v ** 5,
            23 + 205 * v ** 2,
            36 + 170 * Math.sin(v * 2),
            255,
          ],
          ((256 - y) * data.frames.length + x) * 4,
        );
      }),
    );
    ctx.putImageData(image, 0, 0);
  }, [data]);
  const w = data.waveform_peak;
  return (
    <>
      {w && (
        <>
          <h3>Waveform · peak FS</h3>
          <svg
            viewBox="0 0 1024 130"
            className="wave"
            role="img"
            aria-label="Windowed peak magnitude envelope"
          >
            {w.map((v, i) => (
              <path
                key={i}
                d={
                  "M" +
                  (i * 1024) / w.length +
                  " " +
                  (65 - v * 64) +
                  "v" +
                  v * 128
                }
                stroke="#55dccd"
                strokeWidth={Math.max(1, 925 / w.length)}
              />
            ))}
          </svg>
        </>
      )}
      <div className="spread">
        <h3>Spectrogram</h3>
        <small>8 kHz → 0 Hz · {data.hop_ms} ms hop</small>
      </div>
      <canvas
        className="spec"
        ref={ref}
        width={data.frames.length}
        height={257}
        aria-label="Relative spectral magnitude over time"
      />
      <small>Log magnitude · dark to bright · relative FS</small>
    </>
  );
}
export function Spectral({ ctx }: Props) {
  const [file, setFile] = useState<File>(),
    [retain, setRetain] = useState(false),
    [date, setDate] = useState(new Date().toISOString().slice(0, 16));
  const { session: s, env, cell, audio, ready } = ctx;
  const r = audio?.result;
  const analyze = (fixture: boolean) =>
    ctx.run("Uploading audio", async () => {
      const data = new FormData();
      if (fixture) {
        const response = await fetch("/api/v1/studio/fixture");
        if (!response.ok) throw Error("Fixture unavailable");
        data.append("file", await response.blob(), "synthetic.wav");
      } else if (file) data.append("file", file);
      ctx.patch({ pendingDate: date });
      const upload = await api<S["Upload"]>("recordings", data);
      const loc = cell ? center(cell) : null;
      await ctx.submit("recordings/" + upload.recording_id + "/analyze", {
        synthetic_input: fixture,
        retain_raw: retain,
        observed_at: new Date(date + "Z").toISOString(),
        location:
          env && loc
            ? { environment_id: env.id, longitude: loc[0], latitude: loc[1] }
            : null,
      });
    });
  const disabled =
    !ready?.services.model_available || ctx.blocked || !date || !env || !cell;
  return (
    <div className="columns">
      <div className="sheet">
        <div className="spread">
          <h2>
            <AudioLines />{" "}
            {s.recording
              ? "Recording"
              : ctx.site
                ? stationName(ctx.site.index) + " · Tone study"
                : "Signal analysis"}
          </h2>
          {r && (
            <span className="tag">
              {r.metadata.input_origin === "synthetic"
                ? "Synthetic input"
                : "Observed"}
            </span>
          )}
        </div>
        {r ? (
          <>
            <p>
              {r.model.adapter} · {r.metadata.duration_ms} ms ·{" "}
              {r.metadata.sample_rate_hz} Hz · {r.frames.length} frames
            </p>
            {audio?.spectrum ? (
              <Plot data={audio.spectrum} />
            ) : (
              <p>No spectrum stored.</p>
            )}
            <div className="spread">
              <small>0 ms</small>
              <small>{r.metadata.duration_ms} ms</small>
            </div>
            <h3>Event timeline</h3>
            {!r.events.length && (
              <p>No events crossed the grouping thresholds.</p>
            )}
            {r.events.map((v, i) => (
              <div className="event" key={i}>
                {classes[v.class_id]} · {v.start_ms}–{v.end_ms} ms
                <i>
                  <em
                    style={{
                      marginLeft:
                        (v.start_ms / r.metadata.duration_ms) * 100 + "%",
                      width:
                        ((v.end_ms - v.start_ms) / r.metadata.duration_ms) *
                          100 +
                        "%",
                    }}
                  />
                </i>
              </div>
            ))}
            <details>
              <summary>Evidence · {short(r.recording_id)}</summary>
              <p>
                {r.model.provenance_kind} · {r.model.version} · raw scores ·
                uncalibrated
              </p>
              {Object.keys(classes).map((k) => (
                <p key={k}>
                  {classes[k]} ·{" "}
                  {fmt(
                    r.frames.reduce((a, f) => a + f.scores[k], 0) /
                      r.frames.length,
                  )}
                </p>
              ))}
            </details>
            {s.recording && (
              <button
                disabled={ctx.blocked}
                onClick={() =>
                  ctx.run("Deleting", async () => {
                    if (!confirm("Delete recording and dependent results?"))
                      return;
                    await api(
                      "recordings/" + s.recording + "?confirm=true",
                      undefined,
                      "DELETE",
                    );
                    const library = s.library?.filter(
                      (r) => r.id !== s.recording,
                    );
                    ctx.patch({
                      recording: library?.[0]?.id,
                      library,
                      run: undefined,
                      ranking: undefined,
                      selected: library?.length ? 0 : 5,
                      cell: undefined,
                    });
                  })
                }
              >
                Delete recording
              </button>
            )}
          </>
        ) : (
          <p>
            {ctx.rid
              ? "Loading signal…"
              : "Create a demo or analyze an authorized recording to see the waveform, spectrum and timeline."}
          </p>
        )}
      </div>
      <Panel title="Analyze recording">
        <small>
          {ready?.services.model_available
            ? "YAMNet ready"
            : "YAMNet unavailable · check worker and weights in Settings"}
        </small>
        <label>
          Authorized WAV or FLAC
          <input
            type="file"
            accept=".wav,.flac"
            onChange={(e) => setFile(e.target.files?.[0])}
          />
        </label>
        <label>
          Capture time (UTC)
          <input
            type="datetime-local"
            value={date}
            onChange={(e) => setDate(e.target.value)}
          />
        </label>
        <p>
          {env && cell
            ? "Located at map cell " + cell.key
            : "Select an Atlas cell in a demo or imported environment before analysis."}
        </p>
        <label className="check">
          <input
            type="checkbox"
            checked={retain}
            onChange={(e) => setRetain(e.target.checked)}
          />
          Retain raw audio
        </label>
        <button
          disabled={disabled || !file}
          className="primary"
          onClick={() => analyze(false)}
        >
          <Upload />
          Analyze upload
        </button>
        <button disabled={disabled} onClick={() => analyze(true)}>
          <FlaskConical />
          Analyze fixture
        </button>
        {!!s.library?.length && (
          <div className="filters">
            <RecordingMenu ctx={ctx} />
          </div>
        )}
        <small>
          Raw retention is off by default. The local worker uses temporary
          audio. Derived measurements persist.
        </small>
      </Panel>
    </div>
  );
}
export function Research({ ctx }: Props) {
  const [layouts, set] = useState(2),
    [seed, setSeed] = useState(41);
  const r = ctx.experiment;
  const metrics = r?.metrics.overall as
    | Record<string, Record<string, { mean: number | null }>>
    | undefined;
  return (
    <div className="columns">
      <div className="sheet">
        <h2>
          <ChartNoAxesCombined />
          Sampling benchmark
        </h2>
        <p>SONARIS-SYNTH-v1 · simulated holdout · lower error is better</p>
        {metrics && r ? (
          <>
            <div className="table">
              <table>
                <thead>
                  <tr>
                    <th>Policy</th>
                    <th>MAE</th>
                    <th>RMSE</th>
                    <th>Coverage</th>
                    <th>Cost</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(metrics).map(([name, row]) => (
                    <tr key={name}>
                      <td>{name}</td>
                      {["mae", "rmse", "coverage", "spent"].map((k) => (
                        <td key={k}>{fmt(row[k].mean)}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p>
              Run {short(r.experiment_id)} ·{" "}
              {fmt(Number(r.manifest.runtime_s), 2)} s · seed{" "}
              {String(r.manifest.seed)}
            </p>
            <div className="actions">
              <button
                onClick={() => download(r, "benchmark-" + r.experiment_id)}
              >
                <Download />
                Export results
              </button>
              {r.parquet_id && (
                <a
                  className="button"
                  href={"/api/v1/artifacts/" + r.parquet_id}
                  download="curves.parquet"
                >
                  Parquet curves
                </a>
              )}
            </div>
          </>
        ) : (
          <p>
            Run a seeded comparison to compute errors, coverage and cost for
            five acquisition policies.
          </p>
        )}
      </div>
      <Panel title="Experiment">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            ctx.run("Submitting experiment", () =>
              ctx.submit("experiments", {
                seed,
                config: { layouts, side: 8, initial: 4, budget: 3 },
              }),
            );
          }}
        >
          <label>
            Independent layouts
            <input
              type="number"
              required
              min="1"
              max="20"
              value={layouts}
              onChange={(e) => set(+e.target.value)}
            />
          </label>
          <label>
            Seed
            <input
              type="number"
              required
              min="0"
              max="4294967295"
              value={seed}
              onChange={(e) => setSeed(+e.target.value)}
            />
          </label>
          <small>8 × 8 cells · 4 starting samples · 3 cost units</small>
          <Submit ctx={ctx}>Run benchmark</Submit>
        </form>
      </Panel>
    </div>
  );
}
export function Settings({ ctx }: Props) {
  const [file, setFile] = useState<File>(),
    [name, setName] = useState(""),
    [attr, setAttr] = useState(""),
    [size, setSize] = useState(50);
  const r = ctx.ready;
  return (
    <div className="columns">
      <div className="sheet">
        <h2>
          <Layers />
          Local workspace
        </h2>
        <dl>
          <dt>Database</dt>
          <dd>{r ? "Ready · " + r.revision : "Unavailable"}</dd>
          <dt>Disk free</dt>
          <dd>{fmt(r?.free_bytes ? r.free_bytes / 1e9 : null, 1)} GB</dd>
          <dt>Worker</dt>
          <dd>{ctx.worker ? "Online" : "Offline"}</dd>
          <dt>YAMNet</dt>
          <dd>{r?.services.model_available ? "Available" : "Unavailable"}</dd>
          <dt>Queue</dt>
          <dd>
            {r
              ? r.services.queued +
                " queued · " +
                r.services.running +
                " running"
              : "Unknown"}
          </dd>
        </dl>
        <button onClick={ctx.refresh}>Refresh status</button>
        <p>
          Start the worker with the same workspace and installed model. Uploaded
          audio is discarded after processing unless retention is enabled.
        </p>
        <h3>Demo and session</h3>
        <p>
          Meridian is a fictional district with 12 synthetic stations at 08:00
          and 20:00 UTC. Seven tone bands encode class activity. They are not
          real classifications. Reset removes the demo recordings and their
          dependent fields. Imported environments and separate API results
          remain on disk.
        </p>
        <button disabled={ctx.blocked} onClick={ctx.reset}>
          Reset session
        </button>
      </div>
      <Panel title="Import environment">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!file) return;
            ctx.run("Importing environment", async () => {
              if (file.size > 2e6) throw Error("GeoJSON exceeds 2 MB");
              const query = new URLSearchParams({
                name,
                attribution: attr,
                cell_size_m: String(size),
              });
              const env = await api<S["Environment"]>(
                "environments?" + query,
                JSON.parse(await file.text()),
              );
              ctx.patch({
                ...fresh(),
                env: env.id,
                selected: -1,
                cell: undefined,
                demo: undefined,
                recording: undefined,
                library: undefined,
                run: undefined,
                scenario: undefined,
                ranking: undefined,
                experiment: undefined,
              });
              go("Atlas");
            });
          }}
        >
          <label>
            SONARIS GeoJSON
            <input
              type="file"
              accept=".geojson,.json"
              required
              onChange={(e) => setFile(e.target.files?.[0])}
            />
          </label>
          <label>
            Environment name
            <input
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </label>
          <label>
            Attribution
            <input
              required
              value={attr}
              onChange={(e) => setAttr(e.target.value)}
            />
          </label>
          <label>
            Grid size (m)
            <input
              type="number"
              min="5"
              max="250"
              required
              value={size}
              onChange={(e) => setSize(+e.target.value)}
            />
          </label>
          <button className="primary" disabled={ctx.blocked}>
            Import GeoJSON
          </button>
        </form>
        <small>
          WGS84 · one boundary · source and license required. Import switches
          the active view. Reset a demo before switching to remove generated
          records.
        </small>
      </Panel>
    </div>
  );
}
