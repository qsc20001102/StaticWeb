import { h } from "vue";

// The front edge of a sheet is a cubic Bézier curve. Its back edge is
// the same curve translated along the binding by (158, -106).
type Point = [number, number];
type Curve = [Point, Point, Point, Point];

function path([a, b, c, d]: Curve, depth = 0, closed = false) {
  const point = ([x, y]: Point, z = depth) =>
    Math.round((x + 158 * z) * 10) / 10 +
    " " +
    Math.round((y - 106 * z) * 10) / 10;
  const edge = `M${point(a)}C${point(b)} ${point(c)} ${point(d)}`;
  return closed
    ? edge + `L${point(d, 1)}C${point(c, 1)} ${point(b, 1)} ${point(a, 1)}Z`
    : edge;
}

function sheet(right: boolean, t: number): Curve {
  const root: Point = [268, 329 - 12 * t];
  return right
    ? [
        root,
        [337 - 50 * t, 281 - 128 * t],
        [428 - 24 * t, 286 - 231 * t],
        [534 - 72 * t * t, 233 - 58 * t],
      ]
    : [
        root,
        [208 + 48 * t, 267 - 65 * t],
        [123 + 5 * t, 232 - 95 * t],
        [14 + 95 * t * t, 223 - 105 * t],
      ];
}

// Split the upper right sheet at its silhouette, where the tangent
// runs parallel to the binding. The underside is solid ink.
const fold: Point = [356.5, 135.1];
const underside: Curve = [[268, 317], [278, 230.7], [315.1, 162.7], fold];
const face: Curve = [fold, [393.8, 110.2], [434.5, 118.1], [462, 175]];

function stack(right: boolean) {
  return h(
    "g",
    Array.from({ length: 25 }, (_, i) => {
      const t = i / 24;
      return h("path", {
        d: path(sheet(right, 0.52 * t * t + 0.48 * t), 0, true),
      });
    }),
  );
}

function ruling(curve: Curve) {
  return h(
    "g",
    { fill: "none" },
    Array.from({ length: 42 }, (_, i) => h("path", { d: path(curve, i / 42) })),
  );
}

export function book() {
  return h(
    "svg",
    {
      class: "book",
      viewBox: "0 0 710 350",
      "aria-hidden": "true",
      fill: "var(--paper)",
      stroke: "currentColor",
    },
    [
      stack(false),
      ruling(sheet(false, 1)),
      stack(true),
      h("path", { d: path(underside, 0, true), fill: "currentColor" }),
      ruling(face),
    ],
  );
}
