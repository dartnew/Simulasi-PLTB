import { HEIGHTS, SURFACES, TOTAL_HOURS } from './theme';

export interface WindCheck {
  Pemeriksaan: string;
  Status: string;
  Rincian: string;
}

export interface DefaultZoaData {
  params: Array<{ Pengendali: string; Kp: string; Ki: string; Kd: string; Sumber: string }>;
  conv: Array<{ Iterasi: string; ITAE_total_terbaik: string }>;
}

export interface LoadedDataset {
  wscU16: Uint16Array; // 219144 * 28, scaled x100 (0.01 m/s)
  defaultLoadProfile: Float32Array; // 219144 kW
  checks: WindCheck[];
  defaultZoa: DefaultZoaData;
}

async function fetchGunzippedBuffer(url: string): Promise<ArrayBuffer> {
  const res = await fetch(url);
  if (!res.ok) {
    throw new Error(`Gagal mengunduh dataset (${res.status}): ${url}`);
  }
  if (typeof DecompressionStream !== 'undefined' && res.body) {
    const ds = new DecompressionStream('gzip');
    const decompressed = res.body.pipeThrough(ds);
    return await new Response(decompressed).arrayBuffer();
  }
  return await res.arrayBuffer();
}

export function getWindSeries(wscU16: Uint16Array, surface: string, heightM: number): Float32Array {
  const sIdx = SURFACES.indexOf(surface as (typeof SURFACES)[number]);
  const hIdx = HEIGHTS.indexOf(heightM as (typeof HEIGHTS)[number]);
  if (sIdx < 0 || hIdx < 0) {
    throw new Error(`Kombinasi tidak ada di dataset: ${surface}, ${heightM} m`);
  }
  const col = sIdx * HEIGHTS.length + hIdx;
  const out = new Float32Array(TOTAL_HOURS);
  for (let i = 0; i < TOTAL_HOURS; i++) {
    out[i] = wscU16[i * 28 + col] * 0.01;
  }
  return out;
}

export async function loadDataset(): Promise<LoadedDataset> {
  const [windBuf, loadBuf, checksRes, zoaRes] = await Promise.all([
    fetchGunzippedBuffer('/data/wind_28_u16.zbin'),
    fetchGunzippedBuffer('/data/load_default.zbin'),
    fetch('/data/wind_checks.json'),
    fetch('/data/default_zoa.json'),
  ]);

  if (!checksRes.ok || !zoaRes.ok) {
    throw new Error('Gagal memuat metadata dataset.');
  }

  const wscU16 = new Uint16Array(windBuf);
  const defaultLoadProfile = new Float32Array(loadBuf);
  const checks = (await checksRes.json()) as WindCheck[];
  const defaultZoa = (await zoaRes.json()) as DefaultZoaData;

  if (wscU16.length !== TOTAL_HOURS * 28) {
    throw new Error(`Ukuran data angin tidak sesuai (${wscU16.length}).`);
  }
  if (defaultLoadProfile.length !== TOTAL_HOURS) {
    throw new Error(`Ukuran profil beban tidak sesuai (${defaultLoadProfile.length}).`);
  }

  return { wscU16, defaultLoadProfile, checks, defaultZoa };
}
