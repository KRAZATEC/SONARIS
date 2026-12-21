import { useState, useMemo, useEffect, useRef, memo } from "react";
import { Plus, Minus, Scan, Layers, Navigation2, MapPin } from "lucide-react";
import type { S, Point, District } from "./api";
import { center, stationName } from "./api";
type XY = (p: Point) => Point;
export type Site = {
  index: number;
  longitude: number;
  latitude: number;
  scores: Record<string, number>;
  recording_id?: string | null;
};
export type Layer =
  | "Stations"
  | "Estimate"
  | "Uncertainty"
  | "Context"
  | "Scenario";
interface Props {
  env?: S["Environment"];
  geo: District;
  cells: S["Cell"][];
  selected?: string;
  sites: Site[];
  index: number;
  category: string;
  onCell: (c: S["Cell"]) => void;
  onSite: (i: number) => void;
  layer: Layer;
  values?: Map<string, number | null>;
  ranks?: S["Choice"][];
  demo: boolean;
  legend?: string;
  low?: number;
  high?: number;
  interactive?: boolean;
}
function path(g: District["features"][number]["geometry"], xy: XY) {
  const coords =
    g.type === "LineString"
      ? [g.coordinates as Point[]]
      : g.type === "MultiPolygon"
        ? (g.coordinates as Point[][][]).flat()
        : (g.coordinates as Point[][]);
  return coords
    .map(
      (r) =>
        "M" +
        r
          .map((p) =>
            xy(p)
              .map((n) => n.toFixed(2))
              .join(","),
          )
          .join("L") +
        (g.type === "LineString" ? "" : "Z"),
    )
    .join(" ");
}
const ramp = ["#594bba", "#6a75de", "#229fcb", "#1bd8ca", "#b7f798", "#ffdc73"];
function color(v: number) {
  const n = Math.max(0, Math.min(1, v)) * (ramp.length - 1);
  return ramp[Math.round(n)];
}
const Streets = memo(function Streets({
  geo,
  xy,
  demo,
}: {
  geo: District;
  xy: XY;
  demo: boolean;
}) {
  const paths = geo.features.map((f) => ({
    kind: f.properties.category || f.properties.kind,
    d: path(f.geometry, xy),
  }));
  const join = (name: string) =>
    paths
      .filter((p) => p.kind === name)
      .map((p) => p.d)
      .join("");
  const roads = paths.filter((p) => p.kind === "road");
  const arterial = roads
    .slice(0, demo ? 4 : 0)
    .map((p) => p.d)
    .join("");
  return (
    <g className="streets" fillRule="evenodd">
      <path
        d={join("vegetation")}
        fill="#244339"
        stroke="#385946"
        strokeWidth={2}
      />
      <path
        d={join("building")}
        fill="#303c4a"
        stroke="#44515e"
        strokeWidth=".8"
      />
      <path d={join("road")} stroke="#43505f" strokeWidth="3" fill="none" />
      <path d={join("water")} fill="#0c202e" stroke="#325168" strokeWidth={5} />
      <path d={arterial} stroke="#0a131f" strokeWidth="15" fill="none" />
      <path d={arterial} stroke="#566373" strokeWidth="11" fill="none" />
      <path d={arterial} stroke="#242f40" strokeWidth="7" fill="none" />
      {!demo && (
        <path
          d={join("boundary")}
          fill="none"
          stroke="#90a2bb"
          strokeWidth="2"
        />
      )}
    </g>
  );
});
// A smoothed visual footprint for each sample. No prediction is assigned to empty cells.
const Footprints = memo(function Footprints({
  sites,
  xy,
  category,
}: {
  sites: Site[];
  xy: XY;
  category: string;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const ctx = ref.current?.getContext("2d");
    if (!ctx) return;
    const w = 600,
      h = 450,
      img = ctx.createImageData(w, h);
    const pts = sites.map((s) => {
      const [x, y] = xy([s.longitude, s.latitude]);
      return { x: x / 2, y: y / 2, v: s.scores[category] };
    });
    const rgb = ramp.map((c) =>
      [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16)),
    );
    for (let j = 0; j < h; j++)
      for (let i = 0; i < w; i++) {
        let strength = 0;
        for (const p of pts) {
          const r = (i - p.x) ** 2 + (j - p.y) ** 2;
          strength = Math.max(strength, p.v * Math.exp(-r / 4200));
        }
        const t = Math.min(4.999, Math.max(0, strength * 5)),
          k = Math.floor(t),
          index = (j * w + i) * 4;
        const line = t > 0.25 && t % 0.5 < 0.024;
        for (let c = 0; c < 3; c++)
          img.data[index + c] =
            rgb[k][c] + (rgb[k + 1][c] - rgb[k][c]) * (t - k) + (line ? 34 : 0);
        img.data[index + 3] =
          Math.min(190, Math.sqrt(strength) * 245) + (line ? 23 : 0);
      }
    ctx.putImageData(img, 0, 0);
  }, [sites, xy, category]);
  return (
    <foreignObject x="0" y="0" width="1200" height="900" pointerEvents="none">
      <canvas
        width="600"
        height="450"
        style={{ width: "100%", height: "100%", opacity: 0.86 }}
        ref={ref}
      />
    </foreignObject>
  );
});
function VectorBase({
  geo,
  bounds,
  onError,
}: {
  geo: District;
  bounds: number[];
  onError: () => void;
}) {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let disposed = false,
      instance: import("maplibre-gl").Map | undefined;
    import("maplibre-gl")
      .then(({ Map }) => {
        if (disposed || !host.current) return;
        const [a, b, c, d] = bounds;
        instance = new Map({
          container: host.current,
          interactive: false,
          attributionControl: false,
          style: {
            version: 8,
            sources: {
              district: {
                type: "geojson",
                data: geo as unknown as import("geojson").FeatureCollection,
              },
            },
            layers: [
              {
                id: "base",
                type: "background",
                paint: { "background-color": "#18212b" },
              },
              {
                id: "blocks",
                type: "fill",
                source: "district",
                filter: [
                  "all",
                  ["!=", "kind", "boundary"],
                  ["!=", "kind", "road"],
                ],
                paint: {
                  "fill-color": [
                    "match",
                    ["get", "kind"],
                    "vegetation",
                    "#244339",
                    "land_use",
                    "#102837",
                    "#344151",
                  ],
                },
              },
              {
                id: "ways",
                type: "line",
                source: "district",
                filter: ["==", "kind", "road"],
                paint: { "line-color": "#566373", "line-width": 3 },
              },
            ],
          },
        });
        instance.on("idle", () => {
          if (host.current) host.current.dataset.ready = "true";
        });
        instance.on("error", () => {
          if (!disposed) onError();
        });
        instance.fitBounds(
          [
            [a, b],
            [c, d],
          ],
          { duration: 0, padding: 0 },
        );
      })
      .catch(() => {
        if (!disposed) onError();
      });
    return () => {
      disposed = true;
      instance?.remove();
    };
  }, [geo, bounds, onError]);
  return <div className="vector" ref={host} />;
}
export default function AtlasMap({
  geo,
  env,
  cells,
  selected,
  sites,
  index,
  category,
  onCell,
  onSite,
  layer,
  values,
  ranks,
  demo,
  legend,
  low = 0,
  high = 1,
}: Props) {
  const [zoom, setZoom] = useState(1),
    [pan, setPan] = useState<Point>([0, 0]);
  const [menu, setMenu] = useState(false),
    [base, setBase] = useState(false),
    [failed, setFailed] = useState(false),
    [showGrid, setShowGrid] = useState(false),
    [pins, setPins] = useState(true);
  const mapHost = useRef<HTMLElement>(null);
  const [markerScale, setScale] = useState(1);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) =>
      setScale(Math.min(2.35, Math.max(1, 700 / entry.contentRect.width))),
    );
    if (mapHost.current) observer.observe(mapHost.current);
    return () => observer.disconnect();
  }, []);
  const drag = useRef<Point | null>(null),
    moved = useRef(false);
  const bounds = useMemo(
    () =>
      env?.bounds_wgs84 ||
      (() => {
        const r = geo.features.find((f) => f.properties.kind === "boundary")!
          .geometry.coordinates as Point[][];
        const x = r[0].map((p) => p[0]),
          y = r[0].map((p) => p[1]);
        return [Math.min(...x), Math.min(...y), Math.max(...x), Math.max(...y)];
      })(),
    [geo, env],
  );
  const [w, s, e, n] = useMemo(() => {
    const [a, b, c, d] = bounds;
    const latitude = Math.cos((((b + d) / 2) * Math.PI) / 180);
    const height = Math.max(d - b, (c - a) * 0.75 * latitude);
    const width = (height * 4) / 3 / latitude;
    return [
      (a + c - width) / 2,
      (b + d - height) / 2,
      (a + c + width) / 2,
      (b + d + height) / 2,
    ];
  }, [bounds]);
  const xy = useMemo<XY>(
    () => (p) => [((p[0] - w) / (e - w)) * 1200, ((n - p[1]) / (n - s)) * 900],
    [w, s, e, n],
  );
  const frame = useMemo(() => [w, s, e, n], [w, s, e, n]);
  const fail = useMemo(
    () => () => {
      setFailed(true);
      setBase(false);
    },
    [],
  );
  const clamp = (p: Point, z = zoom): Point =>
    p.map((x, i) =>
      Math.max(-[600, 450][i] * (z - 1), Math.min([600, 450][i] * (z - 1), x)),
    ) as Point;
  const change = (z: number) => {
    z = Math.max(1, Math.min(5, z));
    setZoom(z);
    setPan(clamp(pan, z));
  };
  const transform =
    "translate(" +
    (600 + pan[0]) +
    " " +
    (450 + pan[1]) +
    ") scale(" +
    zoom +
    ") translate(-600 -450)";
  const paths = useMemo(
    () => cells.map((c) => path(c.geometry, xy)),
    [cells, xy],
  );
  const active = cells.find((c) => c.id === selected);
  const markers = ranks?.map((r, i) => ({
    c: cells.find((c) => c.id === r.cell_id),
    rank: i + 1,
  }));
  const widthM = (e - w) * 111320 * Math.cos((((s + n) / 2) * Math.PI) / 180);
  return (
    <section className="map" ref={mapHost} aria-label="District map">
      <svg
        className="viewport"
        viewBox="0 0 1200 900"
        tabIndex={0}
        aria-label="Map. Use arrows to move between cells and plus or minus to zoom."
        onKeyDown={(ev) => {
          if (ev.key === "+" || ev.key === "=") change(zoom + 0.5);
          if (ev.key === "-") change(zoom - 0.5);
          const direction: Record<string, Point> = {
            ArrowRight: [1, 0],
            ArrowLeft: [-1, 0],
            ArrowUp: [0, 1],
            ArrowDown: [0, -1],
          };
          if (ev.key in direction) {
            ev.preventDefault();
            const [dx, dy] = direction[ev.key];
            const a = active || cells[0];
            const next =
              a &&
              cells.find(
                (c) => c.column === a.column + dx && c.row === a.row + dy,
              );
            if (!active && a) onCell(a);
            else if (next) onCell(next);
          }
        }}
        onPointerDown={(ev) => {
          drag.current = [ev.clientX, ev.clientY];
          moved.current = false;
        }}
        onPointerMove={(ev) => {
          if (!drag.current || !ev.buttons || zoom === 1) return;
          const scale = 1200 / ev.currentTarget.clientWidth;
          const dx = ev.clientX - drag.current[0],
            dy = ev.clientY - drag.current[1];
          if (!moved.current && Math.abs(dx) + Math.abs(dy) < 4) return;
          moved.current = true;
          drag.current = [ev.clientX, ev.clientY];
          setPan(clamp([pan[0] + dx * scale, pan[1] + dy * scale]));
        }}
        onPointerUp={() => (drag.current = null)}
      >
        <defs>
          <pattern
            id="missing"
            patternUnits="userSpaceOnUse"
            width="8"
            height="8"
            patternTransform="rotate(40)"
          >
            <path stroke="#8290ac" strokeWidth={3} d="M0 0V8" />
          </pattern>
        </defs>
        <g transform={transform}>
          {base ? (
            <foreignObject width="1200" height="900">
              <VectorBase geo={geo} bounds={frame} onError={fail} />
            </foreignObject>
          ) : (
            <Streets geo={geo} xy={xy} demo={demo} />
          )}
          {layer === "Stations" && sites.length > 0 && (
            <Footprints sites={sites} xy={xy} category={category} />
          )}
          {demo && (
            <g className="labels" pointerEvents="none">
              {[
                [236, 270, "Alder Park"],
                [534, 230, "Northbank"],
                [917, 168, "East Quay"],
                [259, 710, "West End"],
                [810, 645, "South Wharf"],
              ].map(([x, y, name]) => (
                <text x={x} y={y} key={name}>
                  {name}
                </text>
              ))}
              <text
                x="700"
                y="445"
                transform="rotate(-60 700 445)"
                className="water"
              >
                River Aster
              </text>
            </g>
          )}
          {cells.map((c, i) => {
            const v = values?.get(c.id),
              sel = selected === c.id;
            return (
              <path
                key={c.id}
                d={paths[i]}
                className="cell"
                fill={
                  values
                    ? v == null
                      ? "url(#missing)"
                      : color((v - low) / (high - low || 1))
                    : "transparent"
                }
                fillOpacity={0.64}
                stroke={
                  sel ? "#fff" : showGrid || values ? "#cfecff42" : "none"
                }
                strokeWidth={sel ? 3 : 1}
                onClick={() => {
                  if (!moved.current) onCell(c);
                }}
              />
            );
          })}
          {pins &&
            sites.map((site) => {
              const [x, y] = xy([site.longitude, site.latitude]),
                sel = site.index === index;
              return (
                <g
                  key={site.index}
                  role="button"
                  tabIndex={0}
                  aria-label={"Station " + stationName(site.index)}
                  onKeyDown={(ev) => {
                    if (["Enter", " "].includes(ev.key)) {
                      ev.preventDefault();
                      onSite(site.index);
                    }
                  }}
                  className={"marker" + (sel ? " chosen" : "")}
                  transform={
                    "translate(" +
                    x +
                    " " +
                    y +
                    ") scale(" +
                    markerScale / zoom +
                    ")"
                  }
                  onClick={() => {
                    if (!moved.current) onSite(site.index);
                  }}
                >
                  <circle r="26" fill="transparent" />
                  {sel && (
                    <>
                      <circle
                        r="30"
                        fill="#68fff42b"
                        stroke="#98fff4"
                        strokeWidth={2}
                      />
                      <rect
                        x="-40"
                        y="-85"
                        width="80"
                        height="40"
                        rx="9"
                        fill="#e1fffb"
                      />
                      <text
                        y="-58"
                        textAnchor="middle"
                        fontSize={22}
                        fontWeight={700}
                        fill="#092329"
                      >
                        {stationName(site.index)}
                      </text>
                    </>
                  )}
                  <circle
                    r={sel ? 16 : 12}
                    fill="#101720"
                    stroke="#effeff"
                    strokeWidth={3}
                  />
                  <circle r={sel ? 9 : 6} fill={sel ? "#43f6db" : "#ebfaff"} />
                </g>
              );
            })}
          {markers?.map(({ c, rank }) => {
            if (!c) return null;
            const [x, y] = xy(center(c));
            return (
              <g
                key={rank}
                className="marker"
                transform={"translate(" + x + " " + y + ")"}
                onClick={() => onCell(c)}
              >
                <circle r={19} fill="#a99aff" stroke="white" />
                <text textAnchor="middle" y={7} fontSize={21}>
                  {rank}
                </text>
              </g>
            );
          })}
        </g>
      </svg>
      <div className="mapTools">
        <button
          className="glass"
          aria-expanded={menu}
          onClick={() => setMenu(!menu)}
        >
          <Layers />
          Layers
        </button>
        {menu && (
          <div className="popover">
            {[
              ["Station markers", pins, setPins],
              ["Cell grid", showGrid, setShowGrid],
              ["MapLibre base", base, setBase],
            ].map(([label, v, fn]) => (
              <label className="check" key={String(label)}>
                <input
                  type="checkbox"
                  checked={Boolean(v)}
                  onChange={() => {
                    (fn as (b: boolean) => void)(!v);
                    setFailed(false);
                  }}
                />
                {String(label)}
              </label>
            ))}
            <small>
              Halos fade away from station scores. Only field layers estimate
              other cells.
            </small>
          </div>
        )}
        {failed && (
          <span role="status">WebGL unavailable · local SVG active</span>
        )}
      </div>
      <div className="zoom">
        <Navigation2 aria-label="North" size={19} />
        <button
          aria-label="Zoom in"
          disabled={zoom >= 5}
          onClick={() => change(zoom + 0.5)}
        >
          <Plus />
        </button>
        <button
          aria-label="Zoom out"
          disabled={zoom <= 1}
          onClick={() => change(zoom - 0.5)}
        >
          <Minus />
        </button>
        <button aria-label="Fit district" onClick={() => change(1)}>
          <Scan />
        </button>
      </div>
      {layer !== "Context" && (values || sites.length > 0) && (
        <div className="legend">
          <span>{legend || "Raw score"}</span>
          <div
            className="ramp"
            style={low === high ? { background: ramp[0] } : undefined}
          />
          <div>
            {Number(low.toFixed(2))}
            <span>{Number(high.toFixed(2))}</span>
          </div>
          {values && <small>▧ Unsupported / missing</small>}
        </div>
      )}
      <div className="credit">
        <MapPin size={12} />
        {env?.attribution || "SONARIS synthetic district"} ·{" "}
        {base ? "MapLibre" : "Local SVG"} · ≈ {Math.round(widthM / zoom)} m
        across
      </div>
    </section>
  );
}
