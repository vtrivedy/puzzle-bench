"use strict";

// Drag to rotate, scroll to zoom: an orthographic voxel renderer for the 3D tasks. Camera angles
// follow the view tool (azimuth from +x toward +y, elevation above the xy plane, z up).
const NORMALS = [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]];
const CORNERS = [[0, 0], [1, 0], [1, 1], [0, 1]];
const HOME = {azimuth: 45, elevation: 30, zoom: 1};

class Explorer {
  constructor(canvas) {
    this.canvas = canvas;
    this.view = {...HOME};
    this.faces = [];
    this.labels = [];
    let drag = null;
    canvas.addEventListener("pointerdown", (event) => {
      drag = {x: event.clientX, y: event.clientY};
      canvas.setPointerCapture(event.pointerId);
    });
    canvas.addEventListener("pointermove", (event) => {
      if (!drag) return;
      this.view.azimuth -= (event.clientX - drag.x) * 0.5;
      this.view.elevation = Math.max(-89, Math.min(89, this.view.elevation + (event.clientY - drag.y) * 0.5));
      drag = {x: event.clientX, y: event.clientY};
      this.draw();
    });
    canvas.addEventListener("pointerup", () => { drag = null; });
    canvas.addEventListener("wheel", (event) => {
      event.preventDefault();
      this.view.zoom = Math.max(0.3, Math.min(8, this.view.zoom * Math.exp(-event.deltaY * 0.0015)));
      this.draw();
    }, {passive: false});
    canvas.addEventListener("dblclick", () => { this.view = {...HOME}; this.draw(); });
    new ResizeObserver(() => this.draw()).observe(canvas);
  }

  reset() {
    this.view = {...HOME};
  }

  frameOf(objects) {
    const low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
    for (const o of objects) for (const v of o.voxels) for (let a = 0; a < 3; a++) {
      low[a] = Math.min(low[a], v[a]);
      high[a] = Math.max(high[a], v[a] + 1);
    }
    return {centre: low.map((l, a) => (l + high[a]) / 2), radius: Math.max(1, Math.hypot(...high.map((h, a) => h - low[a])) / 2)};
  }

  show(objects, {labels = true, layout = false, frame = null} = {}) {
    const placed = layout ? this.layout(objects) : objects.map((o) => ({...o, offset: [0, 0, 0]}));
    const occupied = new Set();
    for (const o of placed) for (const v of o.voxels) occupied.add(key(add(v, o.offset)));
    this.faces = [];
    this.labels = [];
    const low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
    for (const o of placed) {
      const colours = new Map(o.faces.map((f) => [`${f[0]},${f[1]},${f[2]},${f[3]}`, f.slice(4, 7)]));
      const sum = [0, 0, 0];
      let top = -Infinity;
      for (const local of o.voxels) {
        const v = add(local, o.offset);
        for (let a = 0; a < 3; a++) { low[a] = Math.min(low[a], v[a]); high[a] = Math.max(high[a], v[a] + 1); sum[a] += v[a] + 0.5; }
        top = Math.max(top, v[2] + 1);
        NORMALS.forEach((n, index) => {
          if (occupied.has(key(add(v, n)))) return;
          this.faces.push({corners: faceCorners(v, n), normal: n,
            colour: colours.get(`${local[0]},${local[1]},${local[2]},${index}`) || o.color});
        });
      }
      if (labels && o.voxels.length) this.labels.push({text: o.id, at: [sum[0] / o.voxels.length, sum[1] / o.voxels.length, top]});
    }
    this.centre = frame ? frame.centre : low.map((l, a) => (l + high[a]) / 2);
    this.radius = frame ? frame.radius : Math.max(1, Math.hypot(...high.map((h, a) => h - low[a])) / 2);
    this.draw();
  }

  layout(objects) {
    // Pieces side by side in rows, each in its own local frame.
    const side = Math.max(...objects.map((o) => Math.max(...o.voxels.flat()) + 1)) + 2;
    const columns = Math.ceil(Math.sqrt(objects.length));
    return objects.map((o, i) => ({...o, offset: [(i % columns) * side, -Math.floor(i / columns) * side, 0]}));
  }

  draw() {
    const canvas = this.canvas, ratio = window.devicePixelRatio || 1;
    const width = canvas.clientWidth, height = canvas.clientHeight;
    if (!width || !height) return;
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    const context = canvas.getContext("2d");
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.fillStyle = "#f1f4f8";
    context.fillRect(0, 0, width, height);
    if (!this.faces.length) {
      context.fillStyle = "#5d6962";
      context.font = "15px system-ui";
      context.textAlign = "center";
      context.fillText(this.empty || "Nothing here: the board starts empty.", width / 2, height / 2);
      return;
    }
    const az = this.view.azimuth * Math.PI / 180, el = this.view.elevation * Math.PI / 180;
    const eye = [Math.cos(el) * Math.cos(az), Math.cos(el) * Math.sin(az), Math.sin(el)];
    const right = [-Math.sin(az), Math.cos(az), 0];
    const up = cross(eye, right);
    const scale = Math.min(width, height) * 0.45 / this.radius * this.view.zoom;
    const project = (p) => {
      const d = sub(p, this.centre);
      return [width / 2 + dot(d, right) * scale, height / 2 - dot(d, up) * scale, dot(d, eye)];
    };
    const light = norm(add(add(eye, up), [0, 0, 0.6]));
    const visible = [];
    for (const face of this.faces) {
      if (dot(face.normal, eye) <= 0) continue;
      const points = face.corners.map(project);
      visible.push({points, depth: points.reduce((s, p) => s + p[2], 0) / 4, face});
    }
    visible.sort((a, b) => a.depth - b.depth);
    context.lineWidth = 0.6;
    context.strokeStyle = "rgba(20, 30, 40, 0.35)";
    for (const {points, face} of visible) {
      const shade = 0.55 + 0.45 * Math.max(0, dot(face.normal, light));
      context.fillStyle = `rgb(${face.colour.map((c) => Math.round(c * shade)).join(",")})`;
      context.beginPath();
      points.forEach(([x, y], i) => (i ? context.lineTo(x, y) : context.moveTo(x, y)));
      context.closePath();
      context.fill();
      context.stroke();
    }
    context.font = "12px system-ui";
    context.textAlign = "center";
    for (const label of this.labels) {
      const [x, y] = project(label.at);
      const w = context.measureText(label.text).width + 8;
      context.fillStyle = "rgba(255, 255, 255, 0.9)";
      context.fillRect(x - w / 2, y - 16, w, 16);
      context.fillStyle = "#202b33";
      context.fillText(label.text, x, y - 4);
    }
  }
}

function faceCorners(v, n) {
  const axis = n.findIndex((c) => c !== 0);
  const [b, c] = [0, 1, 2].filter((a) => a !== axis);
  return CORNERS.map(([i, j]) => {
    const p = [...v];
    p[axis] += n[axis] > 0 ? 1 : 0;
    p[b] += i;
    p[c] += j;
    return p;
  });
}

const key = (v) => v.join(",");
const add = (a, b) => a.map((x, i) => x + b[i]);
const sub = (a, b) => a.map((x, i) => x - b[i]);
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const norm = (a) => { const l = Math.hypot(...a); return a.map((x) => x / l); };

window.Explorer = Explorer;
