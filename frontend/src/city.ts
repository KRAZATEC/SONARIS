import * as T from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { render, type Point, type WorldData, type Mode } from "./spatial";

function buildingMesh(encoded: string) {
  // The server has verified the canonical single unindexed FLOAT/VEC3 primitive.
  const bytes = Uint8Array.from(atob(encoded), (c) => c.charCodeAt(0));
  const view = new DataView(bytes.buffer);
  const offset = 28 + view.getUint32(12, true);
  const geometry = new T.BufferGeometry();
  geometry.setAttribute(
    "position",
    new T.BufferAttribute(new Float32Array(bytes.buffer, offset), 3),
  );
  geometry.computeVertexNormals();
  return new T.Mesh(
    geometry,
    new T.ShaderMaterial({
      side: T.DoubleSide,
      vertexShader: `varying vec3 pos; varying vec3 n;
 void main(){pos=position;n=normal;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,
      fragmentShader: `varying vec3 pos; varying vec3 n;
 float hash(vec2 p){return fract(sin(dot(p,vec2(32.13,67.71)))*4567.83);}
 void main(){
 vec3 light=normalize(vec3(.7,.9,.2));
 float sun=abs(dot(light,n));
 vec3 col=mix(vec3(.014,.03,.055),vec3(.086,.135,.21),sun);
 float along=dot(vec2(n.z,-n.x),pos.xz);
 vec2 uv=vec2(along/3.1,pos.y/3.5);
 if(abs(n.y)>.85){
 col=vec3(.15,.22,.30)*(.75+.35*hash(vec2(floor(pos.y),1.)));
 }else{
 vec2 tile=fract(uv);
 if(tile.x>.18&&tile.x<.83&&tile.y>.28&&tile.y<.78){
 float rand=hash(floor(uv));
 col=rand>.69?mix(vec3(.14,.5,.65),vec3(.97,.61,.28),step(.88,rand)):col*.45;
 }
 }
 float haze=smoothstep(190.,1150.,distance(cameraPosition,pos));
 gl_FragColor=vec4(mix(col,vec3(.016,.03,.055),haze),1.);
 #include <colorspace_fragment>
 }`,
    }),
  );
}
function surface(rings: Point[][]) {
  const lines = rings.map((r) => r.map((p) => new T.Vector2(p[0], p[1])));
  const s = new T.Shape(lines[0]);
  s.holes = lines.slice(1).map((r) => new T.Path(r));
  return new T.ShapeGeometry(s).rotateX(-Math.PI / 2);
}
function marker(color: number, height: number) {
  const g = new T.Group();
  const mat = new T.MeshBasicMaterial({ color, depthTest: false });
  const sphere = new T.Mesh(new T.SphereGeometry(3.7, 24, 16), mat);
  sphere.position.y = height;
  g.add(sphere);
  const ring = new T.Mesh(new T.TorusGeometry(6.5, 0.68, 6, 32), mat);
  ring.position.y = height;
  ring.userData.face = true;
  g.add(ring);
  const pole = new T.Mesh(new T.CylinderGeometry(0.42, 0.42, height), mat);
  pole.position.y = height / 2;
  g.add(pole);
  const base = new T.Mesh(new T.RingGeometry(4.2, 5.5, 40), mat);
  base.rotation.x = -Math.PI / 2;
  g.add(base);
  g.children.forEach((m) => (m.renderOrder = 5));
  return g;
}
export function city(
  host: HTMLDivElement,
  world: WorldData,
  move: (p: Point) => void,
  failure: () => void,
) {
  const canvas = document.createElement("canvas");
  const gl = canvas.getContext("webgl2", { antialias: true });
  if (!gl) throw Error("WebGL 2 unavailable");
  const renderer = new T.WebGLRenderer({
    canvas,
    context: gl,
    antialias: true,
  });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.6));
  renderer.setClearColor(0x101c2c);
  const scene = new T.Scene(),
    camera = new T.PerspectiveCamera(42, 1, 0.5, 60000);
  const controls = new OrbitControls(camera, canvas);
  controls.maxPolarAngle = Math.PI * 0.465;
  controls.minDistance = 35;
  controls.maxDistance = 32000;
  const ray = new T.Raycaster(),
    ground = new T.Plane(new T.Vector3(0, 1, 0), 0);
  const listener = marker(0x54ffde, 27);
  const sources = world.sources.map((v, i) => {
    const g = marker(0xffb95a, 34);
    g.position.set(...render(v));
    scene.add(g);
    for (let j = 1; j < 4; j++) {
      const ring = new T.Mesh(
        new T.RingGeometry(12 * j - 0.7, 12 * j + 0.7, 72),
        new T.MeshBasicMaterial({
          color: 0xffb95a,
          transparent: true,
          opacity: 0.8 - j * 0.15,
          side: T.DoubleSide,
        }),
      );
      ring.rotation.x = -Math.PI / 2;
      g.add(ring);
    }
    g.name = world.asset.scenario.baseline.sources[i].id;
    return g;
  });
  const arrow = new T.Mesh(
    new T.ConeGeometry(3.8, 8, 3),
    new T.MeshBasicMaterial({ color: 0x54ffde, depthTest: false }),
  );
  arrow.rotation.x = -Math.PI / 2;
  arrow.position.z = -10;
  arrow.renderOrder = 6;
  listener.add(arrow);
  scene.add(listener);
  const field = new T.InstancedMesh(
    new T.CircleGeometry(1, 24).rotateX(-Math.PI / 2),
    new T.MeshBasicMaterial({
      transparent: true,
      opacity: 0.53,
      depthWrite: false,
    }),
    world.receivers.length,
  );
  const boundary = world.shapes
    .filter((s) => s.kind === "boundary")
    .flatMap((s) => s.rings[0]);
  const width =
    Math.max(...boundary.map((p) => p[0])) -
    Math.min(...boundary.map((p) => p[0]));
  const depth =
    Math.max(...boundary.map((p) => p[1])) -
    Math.min(...boundary.map((p) => p[1]));
  const radius = Math.min(
    60,
    0.55 * Math.sqrt((width * depth) / world.receivers.length),
  );
  const matrix = new T.Matrix4();
  world.receivers.forEach(([e, n], i) =>
    field.setMatrixAt(
      i,
      matrix.makeScale(radius, 1, radius).setPosition(e, 0.65, -n),
    ),
  );
  scene.add(field);
  function draw() {
    // Preserve depth precision between road, grid and receiver planes at district scale.
    const distance = camera.position.distanceTo(controls.target);
    camera.near = Math.max(0.5, distance / 40);
    camera.updateProjectionMatrix();
    for (const group of [listener, ...sources])
      for (const child of group.children)
        if (child.userData.face) {
          child.scale.setScalar(Math.max(1, distance / 560));
          child.quaternion.copy(
            group.quaternion.clone().invert().multiply(camera.quaternion),
          );
        }
    renderer.render(scene, camera);
  }
  function resize() {
    const { clientWidth: w, clientHeight: h } = host;
    if (!w || !h) return;
    renderer.setSize(w, h);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    draw();
  }
  const resizeObserver = new ResizeObserver(resize);
  let start = [0, 0];
  function down(e: PointerEvent) {
    start = [e.clientX, e.clientY];
  }
  function pick(e: PointerEvent) {
    if (
      e.button !== 0 ||
      Math.hypot(e.clientX - start[0], e.clientY - start[1]) > 4
    )
      return;
    const r = canvas.getBoundingClientRect();
    ray.setFromCamera(
      new T.Vector2(
        ((e.clientX - r.left) / r.width) * 2 - 1,
        1 - ((e.clientY - r.top) / r.height) * 2,
      ),
      camera,
    );
    const p = ray.ray.intersectPlane(ground, new T.Vector3());
    if (p) move([p.x, -p.z, world.listener[2]]);
  }
  function focus(full = false) {
    const v = listener.position;
    controls.target.set(full ? 0 : v.x, 0, full ? 0 : v.z);
    const scale = full
      ? Math.max(width, depth) * 1.14
      : Math.min(235, Math.max(55, width * 0.24));
    camera.position
      .copy(controls.target)
      .add(new T.Vector3(0.48, 0.75, 1).multiplyScalar(scale));
    controls.update();
    draw();
  }
  function update(p: Point, yaw: number, mode: Mode, overlay: boolean) {
    listener.position.set(...render(p));
    listener.rotation.y = -yaw;
    field.visible = overlay;
    world.result.cells.forEach((c, i) => {
      const db = c[mode].level_db;
      field.setColorAt(
        i,
        new T.Color(db == null ? 0x343b45 : 0x5644c9)
          .lerp(
            new T.Color(0x34ead4),
            db == null ? 0 : T.MathUtils.clamp((db - 10) / 32, 0, 1),
          )
          .lerp(
            new T.Color(0xffbd53),
            db == null ? 0 : T.MathUtils.clamp((db - 42) / 24, 0, 1),
          ),
      );
    });
    if (field.instanceColor) field.instanceColor.needsUpdate = true;
    draw();
  }
  function dispose() {
    resizeObserver.disconnect();
    controls.removeEventListener("change", draw);
    controls.dispose();
    canvas.removeEventListener("pointerdown", down);
    canvas.removeEventListener("pointerup", pick);
    canvas.removeEventListener("webglcontextlost", failure);
    scene.traverse((obj) => {
      if (obj instanceof T.Mesh || obj instanceof T.Line) {
        obj.geometry.dispose();
        for (const material of Array.isArray(obj.material)
          ? obj.material
          : [obj.material])
          material.dispose();
        if (obj instanceof T.InstancedMesh) obj.dispose();
      }
    });
    renderer.dispose();
    renderer.forceContextLoss();
    canvas.remove();
  }
  try {
    const groundMesh = new T.Mesh(
      new T.PlaneGeometry(32000, 32000).rotateX(-Math.PI / 2),
      new T.MeshBasicMaterial({ color: 0x182635 }),
    );
    groundMesh.position.y = -0.5;
    scene.add(groundMesh);
    const grid = new T.GridHelper(4800, 192, 0x385067, 0x26394b);
    grid.position.y = -0.25;
    scene.add(grid);
    const roads: T.BufferGeometry[] = [],
      dashes: T.BufferGeometry[] = [];
    for (const s of world.shapes) {
      if (s.kind === "vegetation" || s.kind === "water") {
        const plane = new T.Mesh(
          surface(s.rings),
          new T.MeshBasicMaterial({
            color: s.kind === "water" ? 0x104561 : 0x216051,
            side: T.DoubleSide,
          }),
        );
        scene.add(plane);
      } else if (s.kind === "road") {
        const r = s.rings[0];
        for (let i = 1; i < r.length; i++) {
          const [x, y] = r[i - 1],
            [a, b] = r[i],
            len = Math.hypot(a - x, b - y);
          if (!len) continue;
          const segment = (w: number, h: number) =>
            new T.PlaneGeometry(w, len)
              .rotateX(-Math.PI / 2)
              .rotateY(Math.atan2(x - a, b - y))
              .translate((x + a) / 2, h, -(y + b) / 2);
          roads.push(segment(8, 0.15));
          dashes.push(segment(0.42, 0.21));
        }
      }
    }
    for (const [list, color] of [
      [roads, 0x394c61],
      [dashes, 0x829aae],
    ] as const)
      if (list.length) {
        scene.add(
          new T.Mesh(mergeGeometries(list), new T.MeshBasicMaterial({ color })),
        );
        list.forEach((g) => g.dispose());
      }
    const buildings = buildingMesh(world.asset.glb_base64);
    scene.add(
      buildings,
      new T.LineSegments(
        new T.EdgesGeometry(buildings.geometry, 24),
        new T.LineBasicMaterial({
          color: 0x7997ad,
          transparent: true,
          opacity: 0.55,
        }),
      ),
    );
    canvas.addEventListener("webglcontextlost", failure);
    canvas.addEventListener("pointerdown", down);
    canvas.addEventListener("pointerup", pick);
    host.appendChild(canvas);
    controls.addEventListener("change", draw);
    resizeObserver.observe(host);
    listener.position.set(...render(world.listener));
    resize();
    focus();
    return { update, focus, dispose };
  } catch (error) {
    dispose();
    throw error;
  }
}
