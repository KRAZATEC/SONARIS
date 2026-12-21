import type { S } from "./api";
export type WorldData = S["World"];
export type Point = S["P"];
export type Mode = "baseline" | "scenario";
export const render = ([east, north, up]: Point): Point => [east, up, -north];
export function blocked(from: Point, to: Point, shapes: S["Shape"][]) {
  const dx = to[0] - from[0],
    dy = to[1] - from[1];
  return shapes.some(
    (shape) =>
      shape.kind === "building" &&
      shape.rings.some((ring) =>
        ring.slice(1).some((b, i) => {
          const a = ring[i],
            x = b[0] - a[0],
            y = b[1] - a[1],
            det = dx * y - dy * x;
          if (Math.abs(det) < 1e-9) return false;
          const ax = a[0] - from[0],
            ay = a[1] - from[1];
          const t = (ax * y - ay * x) / det,
            u = (ax * dy - ay * dx) / det;
          return (
            t >= 0 &&
            t <= 1 &&
            u >= 0 &&
            u <= 1 &&
            from[2] + t * (to[2] - from[2]) <= shape.height_m
          );
        }),
      ),
  );
}
export function mix(world: WorldData, position: Point, mode: Mode) {
  const { baseline, edits, hour_utc } = world.result.spec;
  const { minimum_distance_m, atmospheric_db_per_m } = baseline.propagation;
  return world.sources.map((point, i) => {
    const s = baseline.sources[i],
      edit =
        mode === "scenario"
          ? edits.find((e) => e.source_id === s.id)
          : undefined;
    const factor = (edit?.active_hours_utc ?? s.active_hours_utc).includes(
      hour_utc,
    )
      ? (edit?.energy_factor ?? 1)
      : 0;
    const distance = Math.hypot(...position.map((v, k) => v - point[k]));
    const range = Math.max(distance, minimum_distance_m);
    const air =
      atmospheric_db_per_m * Math.max(0, range - s.reference_distance_m);
    const db =
      factor === 0
        ? null
        : s.level_db -
          20 * Math.log10(range / s.reference_distance_m) -
          air +
          10 * Math.log10(factor);
    return {
      point,
      distance,
      db,
      occluded: blocked(point, position, world.shapes),
      gain:
        db == null
          ? 0
          : Math.min(1, 10 ** ((db - 55) / 20)) / world.sources.length,
    };
  });
}
// A seeded, four-second mechanical wash. All oscillations complete whole cycles.
function ambience(context: AudioContext, index: number, seed: number) {
  const buffer = context.createBuffer(
    1,
    4 * context.sampleRate,
    context.sampleRate,
  );
  const data = buffer.getChannelData(0);
  let state = (seed + index * 131 + 1) >>> 0,
    slow = 0;
  for (let i = 0; i < data.length; i++) {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    const noise = state / 2147483648 - 1;
    slow = 0.955 * slow + 0.045 * noise;
    const phase = (i / context.sampleRate) * 2 * Math.PI;
    const hum = Math.sin(
      phase * (86 + index * 5) + 0.3 * Math.sin(phase * 0.5),
    );
    data[i] =
      (0.15 * noise +
        1.15 * slow +
        0.14 * hum +
        0.045 * Math.sin(phase * 172)) *
      (0.76 + 0.15 * Math.sin(phase * 0.25) + 0.08 * Math.sin(phase * 2));
  }
  return buffer;
}
export class Sound {
  readonly context = new AudioContext();
  private master = this.context.createGain();
  private nodes: {
    source: AudioBufferSourceNode;
    filter: BiquadFilterNode;
    pan: PannerNode;
    gain: GainNode;
  }[] = [];
  constructor(world: WorldData) {
    const c = this.context;
    this.master.gain.value = 0;
    this.master.connect(c.destination);
    try {
      world.sources.forEach((point, i) => {
        const source = c.createBufferSource(),
          filter = c.createBiquadFilter(),
          pan = c.createPanner(),
          gain = c.createGain();
        this.nodes.push({ source, filter, pan, gain });
        source.buffer = ambience(c, i, world.asset.scenario.seed);
        source.loop = true;
        filter.type = "lowpass";
        filter.Q.value = -3;
        pan.panningModel = "HRTF";
        pan.rolloffFactor = 0;
        const [x, y, z] = render(point);
        pan.positionX.value = x;
        pan.positionY.value = y;
        pan.positionZ.value = z;
        gain.gain.value = 0;
        source.connect(filter).connect(gain).connect(pan).connect(this.master);
        source.start();
      });
    } catch (e) {
      this.close();
      throw e;
    }
  }
  update(
    position: Point,
    heading: number,
    levels: ReturnType<typeof mix>,
    volume: number,
  ) {
    const c = this.context,
      l = c.listener,
      now = c.currentTime;
    const [x, y, z] = render(position);
    l.positionX.value = x;
    l.positionY.value = y;
    l.positionZ.value = z;
    l.forwardX.value = Math.sin(heading);
    l.forwardY.value = 0;
    l.forwardZ.value = -Math.cos(heading);
    this.nodes.forEach(({ gain, filter }, i) => {
      gain.gain.setTargetAtTime(levels[i].gain, now, 0.035);
      filter.frequency.setTargetAtTime(
        levels[i].occluded ? 900 : Math.min(c.sampleRate * 0.45, 18000),
        now,
        0.03,
      );
    });
    this.master.gain.setTargetAtTime(volume * 0.4, now, 0.025);
  }
  close() {
    for (const n of this.nodes) {
      if (n.source.buffer) n.source.stop();
      n.source.disconnect();
      n.pan.disconnect();
      n.filter.disconnect();
      n.gain.disconnect();
    }
    this.nodes = [];
    this.master.disconnect();
    if (this.context.state !== "closed") void this.context.close();
  }
}
