import { useEffect, useRef, useState, useMemo } from "react";
import {
  Volume2,
  VolumeX,
  RotateCcw,
  Download,
  Focus,
  Box,
  ChevronUp,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import type { Context } from "./main";
import { api, download, fmt, go, short } from "./api";
import { Sound, mix, type Mode, type Point, type WorldData } from "./spatial";
import { city } from "./city";
import "./world.css";

function Player({ world }: { world: WorldData }) {
  const host = useRef<HTMLDivElement>(null),
    view = useRef<ReturnType<typeof city> | null>(null);
  const sound = useRef<Sound | null>(null);
  const [position, set] = useState(world.listener),
    [heading, turn] = useState(0),
    [mode, select] = useState<Mode>("baseline");
  const [field, show] = useState(true),
    [volume, level] = useState(25),
    [playing, play] = useState(false);
  const [failed, fail] = useState(false),
    [audioError, warn] = useState("");
  const [lo, hi] = world.asset.bounds_enu;
  const yaw = (heading * Math.PI) / 180;
  const levels = useMemo(
    () => mix(world, position, mode),
    [world, position, mode],
  );
  function stop() {
    sound.current?.close();
    sound.current = null;
    play(false);
  }
  async function toggle() {
    if (sound.current) {
      stop();
      return;
    }
    try {
      const engine = new Sound(world);
      sound.current = engine;
      await engine.context.resume();
      if (sound.current !== engine) return;
      if (engine.context.state !== "running") throw Error();
      warn("");
      play(true);
    } catch {
      stop();
      warn(
        "Audio unavailable. Check browser permissions or use the visual comparison.",
      );
    }
  }
  useEffect(() => {
    const silence = () => {
      if (document.hidden) stop();
    };
    document.addEventListener("visibilitychange", silence);
    const hide = () => stop();
    window.addEventListener("pagehide", hide);
    return () => {
      document.removeEventListener("visibilitychange", silence);
      window.removeEventListener("pagehide", hide);
      sound.current?.close();
      sound.current = null;
    };
  }, []);
  useEffect(() => {
    if (!host.current || failed) return;
    try {
      view.current = city(
        host.current,
        world,
        (p) =>
          set([
            Math.min(hi[0], Math.max(lo[0], p[0])),
            Math.min(hi[1], Math.max(lo[1], p[1])),
            p[2],
          ]),
        () => fail(true),
      );
    } catch {
      fail(true);
    }
    return () => {
      view.current?.dispose();
      view.current = null;
    };
  }, [world, failed, hi, lo]);
  useEffect(() => {
    view.current?.update(position, yaw, mode, field);
    if (playing) {
      try {
        sound.current?.update(position, yaw, levels, volume / 100);
      } catch {
        stop();
        warn("Spatial audio unavailable in this browser.");
      }
    }
  }, [position, yaw, mode, field, playing, levels, volume]);
  function move(e: number, n: number) {
    set(([x, y, z]) => [
      Math.max(lo[0], Math.min(hi[0], x + e * 5)),
      Math.max(lo[1], Math.min(hi[1], y + n * 5)),
      z,
    ]);
  }
  const reset = () => {
    stop();
    set(world.listener);
    turn(0);
    select("baseline");
    level(25);
    show(true);
    requestAnimationFrame(() => view.current?.focus());
  };
  const steps: Record<string, Point> = {
    ArrowUp: [0, 1, 0],
    ArrowDown: [0, -1, 0],
    ArrowRight: [1, 0, 0],
    ArrowLeft: [-1, 0, 0],
  };
  const src = world.result.spec.baseline.sources;
  return (
    <div className="workspace world">
      <div className="mapSide">
        <div className="toolbar">
          <div className="tabs">
            {(["baseline", "scenario"] as const).map((m) => (
              <button
                key={m}
                aria-pressed={m === mode}
                onClick={() => select(m)}
              >
                {m}
              </button>
            ))}
          </div>
          <label className="check">
            <input
              type="checkbox"
              checked={field}
              disabled={failed}
              onChange={() => show(!field)}
            />
            Receiver field
          </label>
        </div>
        <div
          className="city"
          tabIndex={0}
          aria-label="Acoustic scene. Arrow keys move the listener five metres."
          onKeyDown={(e) => {
            const step = steps[e.key];
            if (step) {
              e.preventDefault();
              move(step[0], step[1]);
            }
          }}
        >
          <div ref={host} className="renderHost" />
          {failed ? (
            <div className="fallback">
              <h2>3D unavailable</h2>
              <p>
                WebGL 2 could not start. Listener controls and model results
                remain available.
              </p>
              <button onClick={() => go("Atlas")}>Open 2D Atlas</button>
              <button onClick={() => go("Scenarios")}>Open Scenario Lab</button>
            </div>
          ) : (
            <>
              <div className="key">
                <span>● Listener</span>
                <span>● Source</span>
              </div>
              <div className="viewTools">
                <button
                  aria-label="Center listener"
                  onClick={() => view.current?.focus()}
                >
                  <Focus />
                </button>
                <button
                  aria-label="View district"
                  onClick={() => view.current?.focus(true)}
                >
                  <Box />
                </button>
              </div>
              {field && (
                <div className="legend">
                  Receivers · dB({world.asset.scenario.baseline.unit.weighting})
                  <div className="heat" />
                  <div>
                    ≤10 <span>42</span>
                    <span>≥66</span>
                  </div>
                  <small>Grey · no signal</small>
                </div>
              )}
            </>
          )}
        </div>
        <div className="transport">
          <button
            className={playing ? "" : "primary"}
            onClick={toggle}
            disabled={!window.AudioContext}
          >
            {playing ? <VolumeX /> : <Volume2 />}
            {playing ? "Mute" : "Play"}
          </button>
          <label>
            Master · {volume}%
            <input
              type="range"
              min="0"
              max="100"
              value={volume}
              onChange={(e) => level(+e.target.value)}
            />
          </label>
          <button onClick={reset}>
            <RotateCcw />
            Reset
          </button>
        </div>
        <footer>
          {!window.AudioContext || audioError ? (
            <span role="alert">
              {audioError || "Web Audio unavailable · visual comparison only"}
            </span>
          ) : (
            <span>
              {playing && volume ? "Audio enabled" : "Muted"} ·{" "}
              {world.audio_credit}
            </span>
          )}
          <span>Simulated</span>
        </footer>
      </div>
      <aside className="inspector">
        <header>Listener & sources</header>
        <div className="panelBody controls">
          <span className="tag">Illustrative simulated auralization</span>
          <small>Generated ambience · no recorded audio</small>
          <div className="walk">
            <button aria-label="Move west" onClick={() => move(-1, 0)}>
              <ChevronLeft />
            </button>
            <button aria-label="Move north" onClick={() => move(0, 1)}>
              <ChevronUp />
            </button>
            <button aria-label="Move south" onClick={() => move(0, -1)}>
              <ChevronDown />
            </button>
            <button aria-label="Move east" onClick={() => move(1, 0)}>
              <ChevronRight />
            </button>
          </div>
          <div className="coords" data-testid="listener">
            E {fmt(position[0], 1)} · N {fmt(position[1], 1)} · U{" "}
            {fmt(position[2], 1)} m
          </div>
          <label>
            Listener heading · {heading}° from north
            <input
              type="range"
              min="0"
              max="359"
              value={heading}
              onChange={(e) => turn(+e.target.value)}
            />
          </label>
          <small>
            Click ground or use 5 m steps. Drag to orbit, scroll to zoom. Camera
            motion leaves hearing direction fixed.
          </small>
          {levels.map((m, i) => (
            <div className="emitter" key={src[i].id}>
              <h3>
                Source {i + 1} · {short(src[i].id)}
              </h3>
              <dl>
                <dt>Distance</dt>
                <dd>{fmt(m.distance, 1)} m</dd>
                <dt>Level at ear*</dt>
                <dd data-testid="level">
                  {m.db === null
                    ? "Silence"
                    : fmt(m.db, 2) + " dB(" + src[i].unit.weighting + ")"}
                </dd>
                <dt>Occlusion</dt>
                <dd>{m.occluded ? "900 Hz low-pass" : "Clear"}</dd>
              </dl>
              <small>
                {src[i].level_db} dB({src[i].unit.weighting}) at{" "}
                {src[i].reference_distance_m} m · {src[i].unit.band}
              </small>
            </div>
          ))}
          <small>
            *Model level before illustrative filtering. Playback is
            uncalibrated.
          </small>
          <details>
            <summary>Assumptions & provenance</summary>
            <p>
              {world.asset.attribution} · {world.asset.license}
            </p>
            <p>
              {world.result.spec.model_version} · {world.result.spec.hour_utc}
              :00 UTC · {world.receivers.length} receivers
            </p>
            <p>Run {world.scenario_id || world.result.input_fingerprint}</p>
            {[...world.assumptions, ...world.result.assumptions].map((a) => (
              <p key={a}>{a}</p>
            ))}
          </details>
        </div>
      </aside>
    </div>
  );
}
export default function World({ ctx }: { ctx: Context }) {
  const sid = ctx.session.scenario;
  const [source, choose] = useState(sid ? "run" : "fixture"),
    [scene, setScene] = useState<WorldData>(),
    [error, setError] = useState("");
  const [upload, setUpload] = useState<File>();
  const [revision, bump] = useState(0);
  useEffect(() => {
    let active = true;
    setScene(undefined);
    setError("");
    async function load() {
      if (source === "import") {
        if (
          !upload ||
          upload.size > 2_000_000 ||
          !upload.name.toLowerCase().endsWith(".json")
        )
          throw Error("Select a local scene JSON under 2 MB.");
        return api<WorldData>("world/import", JSON.parse(await upload.text()));
      }
      return api<WorldData>(
        "world" + (source === "run" && sid ? "?scenario_id=" + sid : ""),
      );
    }
    load()
      .then((w) => {
        if (active) setScene(w);
      })
      .catch((e: Error) => {
        if (active) setError(e.message);
      });
    return () => {
      active = false;
    };
  }, [source, upload, sid, revision]);
  return (
    <>
      <div className="worldTools">
        <select
          aria-label="Scene"
          value={source}
          onChange={(e) => choose(e.target.value)}
        >
          <option value="fixture">Meridian · procedural city</option>
          {sid && <option value="run">Scenario Lab · {short(sid)}</option>}
          {upload && <option value="import">Imported · {upload.name}</option>}
        </select>
        <label className="button import">
          Import scene
          <input
            type="file"
            accept=".json"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) {
                setUpload(file);
                choose("import");
                bump((v) => v + 1);
              }
              e.target.value = "";
            }}
          />
        </label>
        {scene && (
          <button
            onClick={() =>
              download(
                scene.asset,
                "sonaris-city-" + short(scene.result.input_fingerprint),
                0,
              )
            }
          >
            <Download />
            Export scene
          </button>
        )}
      </div>
      {error ? (
        <div role="alert" className="sheet">
          <p>{error}</p>
          <button
            onClick={() => {
              choose("fixture");
              bump((v) => v + 1);
            }}
          >
            Load procedural city
          </button>
          <button onClick={() => go("Scenarios")}>Open Scenario Lab</button>
        </div>
      ) : scene ? (
        <Player world={scene} key={scene.result.input_fingerprint + revision} />
      ) : (
        <p role="status">Loading local geometry…</p>
      )}
    </>
  );
}
