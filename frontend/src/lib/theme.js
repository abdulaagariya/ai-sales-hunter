// White-label theming: derive the full palette from a client's three branding colours.

export function hexToRgb(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");
  if (!m) return null;
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

const mix = (a, b, t) => a.map((x, i) => Math.round(x + (b[i] - x) * t));
const luminance = ([r, g, b]) => (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
const triplet = (rgb) => rgb.join(" ");

export function paletteFor(branding = {}) {
  const bg = hexToRgb(branding.background_color) || [10, 10, 10];
  const brand = hexToRgb(branding.primary_color) || [16, 185, 129];
  const ink = hexToRgb(branding.secondary_color) || [201, 206, 214];
  const dark = luminance(bg) < 0.5;
  const toward = dark ? [255, 255, 255] : [0, 0, 0];
  return {
    bg: triplet(bg),
    surface: triplet(mix(bg, toward, 0.04)),
    surface2: triplet(mix(bg, toward, 0.08)),
    line: triplet(mix(bg, toward, 0.15)),
    ink: triplet(ink),                       // silver: headings and secondary text
    strong: triplet(mix(ink, toward, 0.85)), // near-white: values and KPI numbers
    muted: triplet(mix(ink, bg, 0.3)),       // dimmed silver: hints and captions
    brand: triplet(brand),
    scheme: dark ? "dark" : "light",
  };
}

export function applyBranding(branding) {
  const p = paletteFor(branding);
  const root = document.documentElement;
  ["bg", "surface", "surface2", "line", "ink", "strong", "muted", "brand"].forEach((k) =>
    root.style.setProperty(`--c-${k}`, p[k]),
  );
  root.style.colorScheme = p.scheme;
  return p;
}

/** Hex colour for charts (Recharts needs real colour strings, not CSS variables). */
export function cssColor(name, alpha = 1) {
  const v = getComputedStyle(document.documentElement).getPropertyValue(`--c-${name}`).trim();
  return v ? `rgb(${v.split(" ").join(",")}${alpha < 1 ? `,${alpha}` : ""})` : "#10B981";
}
