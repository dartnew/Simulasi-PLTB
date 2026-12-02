import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
import stub_tk; stub_tk.install()
import numpy as np, pandas as pd
from modules import common as C, gui_anim as GA, gui_theme as T, m3_frequency as M3
cfg = C.load_config(); cfg["frequency"]["smr"]
st1 = C.load_state(cfg, "m1_state"); st2 = C.load_state(cfg, "m2_state")
idx = pd.DatetimeIndex(pd.to_datetime(st1["timestamps"]))
out = ROOT / "tests" / "preview"; out.mkdir(exist_ok=True)
pb = GA.Playback(idx, st1["v_S2"], st2["profile"], cfg["turbine"])
vs = st1["v_S2"]; hr = (idx.hour + 8) % 24
def pick(cond, k=300):
    w = np.where(cond)[0]; return int(w[min(len(w) - 1, k)])
cases = {"deficit_malam": pick((vs > 6) & (vs < 9) & (hr == 19) & (st2["profile"] > 700)), "surplus_pagi": pick((vs > 9) & (hr == 3)), "berhenti": pick((vs < 2) & (hr == 7))}
for name, i in cases.items():
    pb.pos = float(i) + 0.3; pb.start_pos = float(max(i - 200, 0)); pb.angle = 0.6
    st = pb.state()
    pl = GA.PlantDiagram(None); pl._w, pl._h = 900, 190; pl.render(st, 0.05); pl.snapshot(out / f"plant_{name}.png", bg=T.CARD)
    sc = GA.TurbineScene(None, 69, 60.9); sc._w, sc._h = 900, 330; sc.render(st, pb.angle, 0.033); sc.snapshot(out / f"scene_{name}.png")
    print(name, st["ts_local"], round(st["v"], 1), "P", round(st["p"]), "L", round(st["load"]), "SMR", round(st["smr"]), "dP", round(st["dP"]), st["mode"])
# grafik frekuensi dengan penanda
op = C.load_json(cfg, "m2_operating_point"); sysp = M3.system_params(cfg, op); d = M3.disturbances(cfg, op, sysp["base_kw"], sysp["Pw0_pu"] * sysp["base_kw"])
lv = M3.FreqLive(sysp, {"Hanya droop": (0, 0, 0), "PID konvensional": (2.0, .5, .5), "ZOA-PID": (8.3688, 0.4355, 4.5846)})
for k in range(int(80 / sysp["dt"])):
    if abs(lv.t - 5.0) < 1e-9: lv.mark_event("G1")
    on = lv.t >= 5.0 - 1e-12
    lv.step(d[0]["dPL"] if on else 0, d[0]["dPw"] if on else 0)
g = T.LineGraph(None, "Frekuensi sistem", "Hz", [("Hanya droop", T.SUBTLE), ("PID konvensional", T.ORANGE), ("ZOA-PID", T.BLUE)], height=300, decimals=2, hline=50.0, band=(49.95, 50.05))
g._w, g._h = 860, 300
xs = lv.hist_t; df = np.array(lv.hist_df)
for i, n in enumerate(lv.names): g.set_data(n, xs, (50 + df[:, i]).tolist())
g.x_range = (0, 120); g.vlines = [(t, T.AMBER, l) for t, l in lv.events]
pts = []
for i, (n, c) in enumerate((("Hanya droop", T.SUBTLE), ("PID konvensional", T.ORANGE), ("ZOA-PID", T.BLUE))):
    pts.append((float(lv.peak_t[i]), 50 + float(lv.peak_df[i]), c, "turun maks"))
    if n != "Hanya droop":
        st = lv.settling_estimate(i)
        if st is not None: pts.append((lv.event_t0 + st, 50.0, T.GREEN, f"tenang {st:.1f} s"))
g.points = pts; g.redraw(); g.snapshot(out / "freq_graph.png", bg=T.CARD)
m = T.FreqMeter(None, [("Hanya droop", T.SUBTLE), ("PID konvensional", T.ORANGE), ("ZOA-PID", T.BLUE)]); m._w, m._h = 860, 74
m.set({"Hanya droop": 49.86, "PID konvensional": 49.7, "ZOA-PID": 49.99}); m.redraw(); m.snapshot(out / "freq_meter.png", bg=T.CARD)
b = T.BarGraph(None, "Energi PLTB per bulan pada tahun berjalan", "MWh", C.MONTH_NAMES, color=T.GREEN, height=170); b._w, b._h = 700, 170
b.set_values([160, 36.6, 84, 157, 245, 109, 0, 0, 0, 0, 0, 0], 5, vmax=300, note="tahun 2024"); b.redraw(); b.snapshot(out / "bar.png", bg=T.CARD)
gp = T.LineGraph(None, "Daya (kW)", "kW", [("PLTB", T.GREEN, "area"), ("SMR", T.BLUE), ("Beban sintetis", T.ORANGE)], height=130, decimals=0); gp._w, gp._h = 860, 130
w = pb.window(72); xs = w["x"]; gp.set_data("PLTB", xs, w["p"]); gp.set_data("SMR", xs, w["smr"]); gp.set_data("Beban sintetis", xs, w["load"]); gp.vlines = [(0.0, T.AMBER, "sekarang")]; gp.redraw(); gp.snapshot(out / "power_graph.png", bg=T.CARD)
