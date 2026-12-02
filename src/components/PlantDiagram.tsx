import React, { useEffect, useRef } from 'react';
import { PlaybackState } from '../sim/playback';
import { fmt, mix, T } from '../sim/theme';

const BLOCKS = ['ANGIN', 'ROTOR', 'GENERATOR', 'KONVERTER', 'TRAFO', 'TITIK SAMBUNG', 'BEBAN'] as const;

interface Props {
  stateRef: React.MutableRefObject<PlaybackState | null>;
  smrMin: number;
  smrMax: number;
}

export const PlantDiagram: React.FC<Props> = ({ stateRef, smrMin, smrMax }) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const phaseRef = useRef({ phase: 0, smrPhase: 0 });

  useEffect(() => {
    let rafId = 0;
    let lastT = performance.now();

    const draw = (now: number) => {
      const dt = Math.max(0.005, Math.min((now - lastT) / 1000, 0.08));
      lastT = now;

      const canvas = canvasRef.current;
      if (canvas) {
        const rect = canvas.getBoundingClientRect();
        const w = Math.max(rect.width, 520);
        const h = Math.max(rect.height, 148);
        const dpr = Math.min(window.devicePixelRatio || 1, 2);
        if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
          canvas.width = Math.round(w * dpr);
          canvas.height = Math.round(h * dpr);
        }
        const ctx = canvas.getContext('2d');
        const st = stateRef.current;
        if (ctx && st) {
          ctx.save();
          ctx.scale(dpr, dpr);
          ctx.fillStyle = T.CARD;
          ctx.fillRect(0, 0, w, h);

          phaseRef.current.phase = (phaseRef.current.phase + dt * (0.45 + (Math.min(st.p, 900) / 900) * 1.4)) % 1.0;
          phaseRef.current.smrPhase =
            (phaseRef.current.smrPhase + dt * (0.45 + (Math.min(st.smr, smrMax) / Math.max(smrMax, 1)) * 1.1)) % 1.0;

          const n = BLOCKS.length;
          const gap = 12;
          const pad = 10;
          const bw = (w - 2 * pad - (n - 1) * gap) / n;
          const bh = Math.min(60, Math.max(44, (h - 58) / 2));
          const y = 24;

          const modeCol = { stop: T.MUTED, run: T.GREEN, rated: T.AMBER, cutout: T.RED }[st.mode];
          const running = st.mode === 'run' || st.mode === 'rated';
          const pitch = {
            stop: 'pitch: bilah diam',
            run: 'pitch: optimal',
            rated: 'pitch: batasi daya',
            cutout: 'pitch: bendera',
          }[st.mode];

          const vals: Array<[string, string, string, boolean]> = [
            [`${fmt(st.v, 1)} m/s`, 'WSC 69 m', T.BLUE, true],
            [`${fmt(st.rpm, 1)} rpm`, pitch, modeCol, running],
            [`${fmt(st.p, 0)} kW`, 'sinkron multi-kutub', T.GREEN, running],
            [`${fmt(st.p, 0)} kW`, 'AC-DC-AC, 50 Hz', T.TEAL, running],
            [`${fmt(st.p, 0)} kW`, '690 V ke jaringan', T.PURPLE, running],
            [`${fmt(st.supply, 0)} kW`, 'PLTB + SMR', T.AMBER, true],
            [`${fmt(st.load, 0)} kW`, 'sintetis (asumsi)', T.ORANGE, true],
          ];

          const drawBlock = (bx: number, by: number, bw2: number, bh2: number, title: string, val: string, sub: string, color: string, active: boolean) => {
            const col = active ? color : T.SUBTLE;
            ctx.fillStyle = mix(col, T.CARD, active ? 0.84 : 0.9);
            ctx.strokeStyle = col;
            ctx.lineWidth = active ? 1.8 : 1;
            ctx.fillRect(bx, by, bw2, bh2);
            ctx.strokeRect(bx, by, bw2, bh2);

            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillStyle = col;
            ctx.font = 'bold 9.5px Inter, sans-serif';
            ctx.fillText(title, bx + bw2 / 2, by + 11);

            ctx.fillStyle = active ? T.TEXT : T.MUTED;
            ctx.font = 'bold 13px Inter, sans-serif';
            ctx.fillText(val, bx + bw2 / 2, by + bh2 * 0.52);

            ctx.fillStyle = T.MUTED;
            ctx.font = '9px Inter, sans-serif';
            ctx.fillText(sub, bx + bw2 / 2, by + bh2 - 10);
          };

          const drawArrow = (x1: number, y1: number, x2: number, y2: number, power: number, ref: number, color: string, flow: boolean, phVal: number) => {
            if (power < 0.5) {
              ctx.save();
              ctx.strokeStyle = T.BORDER;
              ctx.lineWidth = 2;
              ctx.setLineDash([4, 3]);
              ctx.beginPath();
              ctx.moveTo(x1, y1);
              ctx.lineTo(x2, y2);
              ctx.stroke();
              ctx.restore();
              return;
            }
            const wd = 2 + 7 * Math.pow(Math.min(power / ref, 1), 0.6);
            ctx.strokeStyle = mix(color, T.CARD, 0.45);
            ctx.lineWidth = wd;
            ctx.beginPath();
            ctx.moveTo(x1, y1);
            ctx.lineTo(x2, y2);
            ctx.stroke();

            if (flow) {
              for (let k = 0; k < 3; k++) {
                const ph = (phVal + k / 3) % 1.0;
                const px = x1 + (x2 - x1) * ph;
                const py = y1 + (y2 - y1) * ph;
                ctx.fillStyle = '#ffffff';
                ctx.strokeStyle = color;
                ctx.lineWidth = 1.2;
                ctx.beginPath();
                ctx.arc(px, py, 3.0, 0, Math.PI * 2);
                ctx.fill();
                ctx.stroke();
              }
            }
          };

          ctx.fillStyle = T.MUTED;
          ctx.font = 'bold 10px Inter, sans-serif';
          ctx.textAlign = 'left';
          ctx.textBaseline = 'middle';
          ctx.fillText('ALUR DAYA  EWT DW61  (penggerak langsung, tanpa gearbox)', pad + 2, 12);

          const posX: number[] = [];
          for (let i = 0; i < n; i++) {
            const x = pad + i * (bw + gap);
            posX.push(x);
            drawBlock(x, y, bw, bh, BLOCKS[i], vals[i][0], vals[i][1], vals[i][2], vals[i][3]);
          }

          const ref = Math.max(smrMax + 900, 1000);
          const powers = [st.v * 20, st.p, st.p, st.p, st.p, st.supply];
          const cols = [T.BLUE, modeCol, T.GREEN, T.TEAL, T.PURPLE, T.AMBER];
          for (let i = 0; i < n - 1; i++) {
            const isFlow = i === 0 ? st.v > 0.3 : powers[i] > 0.5;
            drawArrow(posX[i] + bw + 1, y + bh / 2, posX[i + 1] - 1, y + bh / 2, powers[i], i === 0 ? 600 : ref, cols[i], isFlow, phaseRef.current.phase);
          }

          // SMR block below Titik Sambung
          const sx = posX[5];
          const sy = y + bh + 18;
          drawBlock(
            sx - bw * 0.2,
            sy,
            bw * 1.4,
            bh,
            'SMR (DASAR)',
            `${fmt(st.smr, 0)} kW`,
            `rentang ${fmt(smrMin, 0)}-${fmt(smrMax, 0)} kW (asumsi)`,
            T.BLUE,
            true
          );
          drawArrow(sx + bw / 2, sy, sx + bw / 2, y + bh + 1, st.smr, ref, T.BLUE, st.smr > 0.5, phaseRef.current.smrPhase);

          let statusTxt = 'SEIMBANG';
          let statusCol: string = T.GREEN;
          if (st.surplus > 0.5) {
            statusTxt = `SURPLUS ${fmt(st.surplus, 0)} kW (belum ada BESS)`;
            statusCol = T.AMBER;
          } else if (st.deficit > 0.5) {
            statusTxt = `DEFISIT ${fmt(st.deficit, 0)} kW (pasokan kurang)`;
            statusCol = T.RED;
          }
          ctx.textAlign = 'left';
          ctx.fillStyle = statusCol;
          ctx.font = 'bold 12px Inter, sans-serif';
          ctx.fillText(statusTxt, pad + 2, sy + 14);

          ctx.fillStyle = T.SUBTLE;
          ctx.font = '10px Inter, sans-serif';
          ctx.fillText('Daya bruto; rugi-rugi tiap blok belum dimodelkan.', pad + 2, sy + 32);

          ctx.restore();
        }
      }
      rafId = requestAnimationFrame(draw);
    };

    rafId = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(rafId);
  }, [stateRef, smrMin, smrMax]);

  return (
    <canvas
      ref={canvasRef}
      className="w-full h-[156px] block rounded border border-[#263553] bg-[#15213b]"
    />
  );
};
