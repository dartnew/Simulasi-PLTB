import React, { useEffect, useRef } from 'react';
import { PlaybackState } from '../sim/playback';
import { fmt, formatUtcMs, formatWitaLabel, mix, T } from '../sim/theme';

const BLADE_PROFILE: ReadonlyArray<[number, number]> = [
  [0.06, 0.045],
  [0.22, 0.105],
  [0.55, 0.055],
  [1.0, 0.014],
  [1.0, -0.01],
  [0.55, -0.032],
  [0.22, -0.048],
  [0.06, -0.028],
];

const STATUS_TEXT: Record<PlaybackState['mode'], { text: string; color: string }> = {
  stop: { text: 'BERHENTI  |  di bawah cut-in (< 3 m/s)', color: T.MUTED },
  run: { text: 'BEROPERASI  |  daya parsial (kurva kubik)', color: T.GREEN },
  rated: { text: 'DAYA NOMINAL  |  di atas rated speed', color: T.AMBER },
  cutout: { text: 'CUT-OUT  |  angin terlalu kencang, turbin berhenti', color: T.RED },
};

interface Props {
  stateRef: React.MutableRefObject<PlaybackState | null>;
  angleRef: React.MutableRefObject<number>;
  hubHeight: number;
  rotorDiameter: number;
  className?: string;
}

export const TurbineScene: React.FC<Props> = ({ stateRef, angleRef, hubHeight, rotorDiameter, className }) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const animRef = useRef({
    time: 0,
    internalAngle: 0,
    clouds: [
      { x: 0.15, y: 0.16, scale: 1.0, speed: 0.85 },
      { x: 0.48, y: 0.24, scale: 0.78, speed: 0.6 },
      { x: 0.8, y: 0.14, scale: 1.1, speed: 1.0 },
      { x: 0.3, y: 0.31, scale: 0.65, speed: 0.48 },
    ],
    streaks: Array.from({ length: 14 }, (_, i) => ({
      x: (i * 0.37) % 1.0,
      y: 0.11 + 0.64 * ((i * 0.6180339) % 1.0),
      amp: 2.2 + (i % 3) * 1.1,
      phase: i * 1.2,
      speedMult: 0.85 + (i % 4) * 0.12,
    })),
    particles: Array.from({ length: 16 }, (_, i) => ({
      x: (i * 0.29) % 1.0,
      y: 0.1 + 0.66 * ((i * 0.4142135) % 1.0),
      speedMult: 0.95 + (i % 4) * 0.16,
    })),
    stars: Array.from({ length: 25 }, (_, i) => ({
      x: ((i * 7919) % 997) / 997.0,
      y: (((i * 104729) % 991) / 991.0) * 0.52,
      phase: i * 0.8,
    })),
  });

  useEffect(() => {
    let rafId = 0;
    let lastT = performance.now();

    const draw = (now: number) => {
      const dt = Math.max(0.005, Math.min((now - lastT) / 1000, 0.08));
      lastT = now;

      const canvas = canvasRef.current;
      if (canvas) {
        const rect = canvas.getBoundingClientRect();
        const w = Math.max(rect.width, 320);
        const h = Math.max(rect.height, 180);
        const dpr = Math.min(window.devicePixelRatio || 1, 2);
        if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
          canvas.width = Math.round(w * dpr);
          canvas.height = Math.round(h * dpr);
        }
        const ctx = canvas.getContext('2d');
        if (ctx) {
          ctx.save();
          ctx.scale(dpr, dpr);

          const st = stateRef.current;
          const anim = animRef.current;
          anim.time += dt;

          const groundY = h * 0.84;
          const hour = st?.hour_local ?? 12.0;
          const day = Math.max(0, Math.min(1, 0.5 + 0.8 * Math.sin((2 * Math.PI * (hour - 6)) / 24)));
          const v = st?.v ?? 0;
          const rpmNow = st?.rpm ?? 0;

          if (rpmNow > 0.1) {
            anim.internalAngle = (anim.internalAngle + ((rpmNow * 9.5 * Math.PI) / 180) * dt) % (2 * Math.PI);
          }
          const renderAngle = Math.abs(angleRef.current) > 1e-6 ? angleRef.current : anim.internalAngle;

          // 1. Sky gradient
          const topCol = mix('#050a1a', '#2f6fb3', day);
          const horCol = mix('#14233f', '#cfe9f7', day);
          const grad = ctx.createLinearGradient(0, 0, 0, groundY);
          grad.addColorStop(0, topCol);
          grad.addColorStop(1, horCol);
          ctx.fillStyle = grad;
          ctx.fillRect(0, 0, w, groundY + 2);

          // 2. Twinkling stars at night
          if (day < 0.5) {
            for (const s of anim.stars) {
              const twinkle = 0.5 + 0.5 * Math.sin(anim.time * 3.0 + s.phase);
              ctx.fillStyle = mix('#ffffff', topCol, Math.min(1, day * 1.7 + (1 - twinkle) * 0.45));
              ctx.beginPath();
              ctx.arc(s.x * w, s.y * h, 1.2, 0, Math.PI * 2);
              ctx.fill();
            }
          }

          // 3. Sun / Moon
          const pulse = 2.0 * Math.sin(anim.time * 2.0);
          if (hour >= 6 && hour <= 18) {
            const fr = (hour - 6) / 12;
            const sx = w * (0.08 + 0.84 * fr);
            const sy = groundY - Math.sin(Math.PI * fr) * h * 0.58;
            ctx.fillStyle = mix('#fff3b0', horCol, 0.42);
            ctx.beginPath();
            ctx.arc(sx, sy, 26 + pulse, 0, Math.PI * 2);
            ctx.fill();
            ctx.fillStyle = '#ffe27a';
            ctx.beginPath();
            ctx.arc(sx, sy, 15, 0, Math.PI * 2);
            ctx.fill();
          } else {
            const fr = (((hour - 18) % 24 + 24) % 24) / 12;
            const sx = w * (0.08 + 0.84 * fr);
            const sy = groundY - Math.sin(Math.PI * fr) * h * 0.5;
            ctx.fillStyle = '#dbe7f5';
            ctx.beginPath();
            ctx.arc(sx, sy, 13, 0, Math.PI * 2);
            ctx.fill();
            ctx.fillStyle = topCol;
            ctx.beginPath();
            ctx.arc(sx + 5, sy - 4, 11, 0, Math.PI * 2);
            ctx.fill();
          }

          // 4. Parallax clouds
          const cloudVel = ((0.016 + 0.015 * v) * dt) / 6.0;
          ctx.fillStyle = mix('#ffffff', topCol, 0.42 + 0.42 * (1 - day));
          for (const cl of anim.clouds) {
            cl.x = (cl.x + cloudVel * cl.speed) % 1.36;
            const cx = (cl.x - 0.18) * w;
            const cy = h * cl.y;
            const sc = cl.scale;
            for (const [dx, dy, rx] of [
              [-32 * sc, 3 * sc, 32 * sc],
              [0, -5 * sc, 40 * sc],
              [34 * sc, 4 * sc, 30 * sc],
            ]) {
              ctx.beginPath();
              ctx.ellipse(cx + dx, cy + dy, rx, 13 * sc, 0, 0, Math.PI * 2);
              ctx.fill();
            }
          }

          // 5. Wavy wind streaks & air particles
          const nStreak = v > 0.2 ? Math.min(anim.streaks.length, Math.floor(3 + v * 1.1)) : 0;
          const speedPx = 70.0 + v * 54.0;
          ctx.strokeStyle = mix('#ffffff', topCol, 0.54 - 0.12 * day);
          ctx.lineWidth = 1.4 + Math.min(v, 14) / 11;
          for (let k = 0; k < nStreak; k++) {
            const sk = anim.streaks[k];
            sk.x = (sk.x + (speedPx * sk.speedMult * dt) / (w + 220)) % 1.0;
            const xStart = sk.x * (w + 220) - 110;
            const yBase = h * sk.y;
            const ln = 34.0 + v * 5.0;
            ctx.beginPath();
            for (let si = 0; si < 5; si++) {
              const px = xStart + ln * si * 0.25;
              const py = yBase + sk.amp * Math.sin(px * 0.04 - anim.time * 5.0 + sk.phase);
              if (si === 0) ctx.moveTo(px, py);
              else ctx.lineTo(px, py);
            }
            ctx.stroke();
          }

          const nPart = v > 0.5 ? Math.min(anim.particles.length, Math.floor(v * 1.3)) : 0;
          ctx.strokeStyle = mix('#e0f2fe', topCol, 0.45 - 0.1 * day);
          ctx.lineWidth = 1.6;
          for (let k = 0; k < nPart; k++) {
            const pt = anim.particles[k];
            pt.x = (pt.x + (speedPx * 1.25 * pt.speedMult * dt) / (w + 100)) % 1.0;
            const px = pt.x * (w + 100) - 50;
            const py = h * pt.y + 2.0 * Math.sin(anim.time * 4.0 + k);
            ctx.beginPath();
            ctx.moveTo(px, py);
            ctx.lineTo(px + 6, py);
            ctx.stroke();
          }

          // 6. Sea with waves
          const seaCol = mix('#0c3b5a', '#06121f', 1 - day);
          ctx.fillStyle = seaCol;
          ctx.fillRect(0, groundY - 6, w, h - groundY + 6);
          ctx.strokeStyle = mix('#38bdf8', seaCol, 0.65);
          ctx.lineWidth = 1.3;
          const waveT = anim.time * (1.2 + v * 0.25);
          for (let row = 0; row < 2; row++) {
            const wyBase = groundY + 5 + row * ((h - groundY) * 0.42);
            if (wyBase < h - 2) {
              for (let colI = 0; colI < 6; colI++) {
                const wx = (((colI / 5.5 + row * 0.2 + waveT * 0.025) % 1.15) - 0.08) * w;
                const wy = wyBase + 1.5 * Math.sin(waveT + colI + row);
                ctx.beginPath();
                ctx.moveTo(wx, wy);
                ctx.lineTo(wx + 28 + row * 8, wy);
                ctx.stroke();
              }
            }
          }

          // 7. Rolling land & hills
          const sway = Math.min(v * 0.28, 4.5) * Math.sin(anim.time * (2.5 + v * 0.35));
          const landCol = mix('#1f6b45', '#0b2a1c', 1 - day);
          ctx.fillStyle = landCol;
          ctx.beginPath();
          ctx.moveTo(0, h);
          for (let i = 0; i <= 24; i++) {
            const x = (w * i) / 24;
            const hill = 12 * Math.sin((i / 24) * Math.PI * 2.2 + 0.8) + 6 * Math.sin(i * 1.4);
            const ripple = sway * Math.sin(i * 0.85 - anim.time * 3.0) * 0.45;
            ctx.lineTo(x, groundY - 10 - hill + ripple);
          }
          ctx.lineTo(w, h);
          ctx.closePath();
          ctx.fill();

          // 8. Wind Turbine
          const Rpx = Math.max(22, Math.min(h * 0.23, w * 0.11, 78));
          const topClear = 62;
          const towerSpace = Math.max(24, groundY - topClear - Rpx);
          const towerPx = towerSpace * Math.min(Math.max(hubHeight / 70, 0), 1);
          const bx = w * 0.42;
          const hubY = groundY - towerPx;
          const baseW = Math.max(Rpx * 0.17, 9);
          const topW = Math.max(Rpx * 0.075, 4);

          const towerLight = mix('#e8edf5', '#243248', 1 - day * 0.8);
          const towerDark = mix('#b8c4d4', '#172030', 1 - day * 0.8);

          ctx.fillStyle = towerLight;
          ctx.beginPath();
          ctx.moveTo(bx - baseW, groundY);
          ctx.lineTo(bx + baseW, groundY);
          ctx.lineTo(bx + topW, hubY);
          ctx.lineTo(bx - topW, hubY);
          ctx.closePath();
          ctx.fill();

          ctx.fillStyle = towerDark;
          ctx.beginPath();
          ctx.moveTo(bx, groundY);
          ctx.lineTo(bx + baseW, groundY);
          ctx.lineTo(bx + topW, hubY);
          ctx.lineTo(bx, hubY);
          ctx.closePath();
          ctx.fill();

          // Nacelle
          ctx.fillStyle = mix('#cfd8e6', '#2a3a55', 1 - day * 0.85);
          ctx.fillRect(bx - Rpx * 0.12, hubY - Rpx * 0.055, Rpx * 0.34, Rpx * 0.11);

          // Sweep circle
          if (rpmNow > 1.0) {
            ctx.save();
            ctx.strokeStyle = mix('#ffffff', topCol, 0.84);
            ctx.lineWidth = 1;
            ctx.setLineDash([4, 6]);
            ctx.beginPath();
            ctx.arc(bx, hubY, Rpx * 0.96, 0, Math.PI * 2);
            ctx.stroke();
            ctx.restore();
          }

          // 3 Blades
          const bladeCol = mix('#f4f7fb', '#3b4f72', 1 - day * 0.85);
          const bladeEdge = mix(bladeCol, '#000000', 0.35);
          ctx.fillStyle = bladeCol;
          ctx.strokeStyle = bladeEdge;
          ctx.lineWidth = 1;
          for (let b = 0; b < 3; b++) {
            const bAngle = renderAngle + (b * 2 * Math.PI) / 3 - Math.PI / 2;
            const cs = Math.cos(bAngle);
            const sn = Math.sin(bAngle);
            ctx.beginPath();
            BLADE_PROFILE.forEach(([u, vv], idx) => {
              const uu = u * Rpx;
              const v2 = vv * Rpx;
              const px = bx + uu * cs - v2 * sn;
              const py = hubY + uu * sn + v2 * cs;
              if (idx === 0) ctx.moveTo(px, py);
              else ctx.lineTo(px, py);
            });
            ctx.closePath();
            ctx.fill();
            ctx.stroke();
          }

          // Center hub
          const mode = st?.mode ?? 'stop';
          const modeCol = { stop: T.MUTED, run: T.GREEN, rated: T.AMBER, cutout: T.RED }[mode];
          ctx.fillStyle = modeCol;
          ctx.strokeStyle = '#ffffff';
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          ctx.arc(bx, hubY, Rpx * 0.075, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();

          // Grass blades
          ctx.strokeStyle = mix('#34d399', landCol, 0.45);
          ctx.lineWidth = 1.6;
          for (let gi = -3; gi <= 3; gi++) {
            const gx = bx + gi * 11;
            const gy = groundY - 2;
            const tipX = gx + sway * 1.4 + gi * 1.5;
            ctx.beginPath();
            ctx.moveTo(gx, gy);
            ctx.lineTo(tipX, gy - 8 - (Math.abs(gi) % 3) * 2);
            ctx.stroke();
          }

          // 9. Dimensions & Labels
          const dx = Math.max(Rpx * 1.35, bx - Rpx * 1.28);
          ctx.strokeStyle = T.AMBER;
          ctx.lineWidth = 1.2;
          ctx.beginPath();
          ctx.moveTo(dx, groundY);
          ctx.lineTo(dx, hubY);
          ctx.stroke();
          ctx.fillStyle = T.AMBER;
          ctx.font = 'bold 11px Inter, sans-serif';
          ctx.textAlign = 'right';
          ctx.textBaseline = 'middle';
          ctx.fillText(`hub ${fmt(hubHeight, 0)} m`, dx - 6, (groundY + hubY) / 2);

          ctx.save();
          ctx.strokeStyle = T.MUTED;
          ctx.setLineDash([3, 3]);
          ctx.beginPath();
          ctx.moveTo(bx - Rpx, hubY - Rpx - 12);
          ctx.lineTo(bx + Rpx, hubY - Rpx - 12);
          ctx.stroke();
          ctx.restore();
          ctx.fillStyle = T.TEXT;
          ctx.font = '11px Inter, sans-serif';
          ctx.textAlign = 'left';
          ctx.fillText(`rotor Ø ${fmt(rotorDiameter, 1)} m`, bx + Rpx + 12, hubY + Rpx * 0.48);

          // 10. Status Pill & Timestamps
          const stInfo = STATUS_TEXT[mode];
          ctx.font = 'bold 12px Inter, sans-serif';
          const tw = ctx.measureText(stInfo.text).width;
          ctx.fillStyle = mix(stInfo.color, T.BG, 0.8);
          ctx.strokeStyle = stInfo.color;
          ctx.lineWidth = 1.2;
          ctx.fillRect(12, 12, tw + 24, 28);
          ctx.strokeRect(12, 12, tw + 24, 28);
          ctx.fillStyle = stInfo.color;
          ctx.textAlign = 'left';
          ctx.textBaseline = 'middle';
          ctx.fillText(stInfo.text, 24, 26);

          if (st) {
            ctx.fillStyle = T.TEXT;
            ctx.font = 'bold 15px Inter, sans-serif';
            ctx.textAlign = 'right';
            ctx.fillText(formatWitaLabel(st.ts_utc_ms, 8) + ' WITA', w - 14, 22);
            ctx.fillStyle = T.MUTED;
            ctx.font = '11px Inter, sans-serif';
            ctx.fillText(formatUtcMs(st.ts_utc_ms) + ' UTC', w - 14, 42);
          }

          ctx.fillStyle = T.TEAL;
          ctx.font = 'bold 12px Inter, sans-serif';
          ctx.textAlign = 'left';
          ctx.fillText(`RPM ≈ ${fmt(rpmNow, 1)}`, 14, h - 14);

          ctx.fillStyle = T.SUBTLE;
          ctx.font = '10px Inter, sans-serif';
          ctx.textAlign = 'right';
          ctx.fillText('RPM perkiraan ilustrasi; putaran layar diperlambat', w - 14, h - 14);

          ctx.restore();
        }
      }
      rafId = requestAnimationFrame(draw);
    };

    rafId = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(rafId);
  }, [stateRef, angleRef, hubHeight, rotorDiameter]);

  return (
    <canvas
      ref={canvasRef}
      className={className ?? 'w-full h-full block rounded border border-[#263553]'}
    />
  );
};
