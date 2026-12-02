export const T = {
  BG: '#0a1120',
  PANEL: '#0f1830',
  CARD: '#15213b',
  CARD2: '#1b2a4a',
  BORDER: '#263553',
  TEXT: '#e8eefb',
  MUTED: '#8fa1c0',
  SUBTLE: '#5d6f90',
  TEAL: '#2dd4bf',
  GREEN: '#34d399',
  ORANGE: '#fb923c',
  BLUE: '#60a5fa',
  RED: '#f87171',
  AMBER: '#fbbf24',
  PURPLE: '#a78bfa',
  PINK: '#f472b6',
} as const;

export const SCEN_COLORS: Record<string, string> = {
  S1: T.ORANGE,
  S2: T.GREEN,
  S3: T.PURPLE,
  S4: T.PINK,
};

export const SURFACES = ['vegtype_7', 'vegtype_8', 'vegtype_11', 'airportgrass'] as const;
export const HEIGHTS = [30, 40, 46, 50, 60, 69, 70] as const;
export const MONTH_NAMES = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des'];
export const TOTAL_HOURS = 219144;
export const START_UTC_MS = Date.UTC(2001, 0, 1, 0, 0, 0);

function parseHex(hex: string): [number, number, number] {
  const h = hex.replace('#', '');
  return [
    parseInt(h.slice(0, 2), 16),
    parseInt(h.slice(2, 4), 16),
    parseInt(h.slice(4, 6), 16),
  ];
}

export function mix(c1: string, c2: string, t: number): string {
  const tc = Math.max(0, Math.min(1, t));
  const [r1, g1, b1] = parseHex(c1);
  const [r2, g2, b2] = parseHex(c2);
  const r = Math.round(r1 + (r2 - r1) * tc);
  const g = Math.round(g1 + (g2 - g1) * tc);
  const b = Math.round(b1 + (b2 - b1) * tc);
  return `#${r.toString(16).padStart(2, '0')}${g.toString(16).padStart(2, '0')}${b.toString(16).padStart(2, '0')}`;
}

export function fmt(x: number | string | null | undefined, nd = 1): string {
  if (x === null || x === undefined) return '-';
  const num = typeof x === 'number' ? x : Number(x);
  if (!Number.isFinite(num)) return '-';
  const fixed = num.toFixed(nd);
  const [intPart, decPart] = fixed.split('.');
  const neg = intPart.startsWith('-');
  const digits = neg ? intPart.slice(1) : intPart;
  const grouped = digits.replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  return (neg ? '-' : '') + grouped + (decPart !== undefined ? ',' + decPart : '');
}

const MONTH_ID = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des'];

export function formatUtcMs(ms: number, includeSec = false): string {
  const d = new Date(ms);
  const yr = d.getUTCFullYear();
  const mo = String(d.getUTCMonth() + 1).padStart(2, '0');
  const da = String(d.getUTCDate()).padStart(2, '0');
  const hr = String(d.getUTCHours()).padStart(2, '0');
  const mn = String(d.getUTCMinutes()).padStart(2, '0');
  if (!includeSec) return `${yr}-${mo}-${da} ${hr}:${mn}`;
  const sc = String(d.getUTCSeconds()).padStart(2, '0');
  return `${yr}-${mo}-${da} ${hr}:${mn}:${sc}`;
}

export function formatWitaLabel(msUtc: number, offsetHours = 8): string {
  const d = new Date(msUtc + offsetHours * 3600_000);
  const da = String(d.getUTCDate()).padStart(2, '0');
  const mo = MONTH_ID[d.getUTCMonth()];
  const yr = d.getUTCFullYear();
  const hr = String(d.getUTCHours()).padStart(2, '0');
  const mn = String(d.getUTCMinutes()).padStart(2, '0');
  return `${da} ${mo} ${yr}  ${hr}:${mn}`;
}

export function formatDateShort(msUtc: number): string {
  const d = new Date(msUtc);
  const yr = d.getUTCFullYear();
  const mo = String(d.getUTCMonth() + 1).padStart(2, '0');
  const da = String(d.getUTCDate()).padStart(2, '0');
  return `${yr}-${mo}-${da}`;
}
