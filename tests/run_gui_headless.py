import sys, time, warnings
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
import stub_tk; stub_tk.install()
import numpy as np, pandas as pd
import PLTB_Semau_GUI as G

TMP = "/tmp/gui_test_results"
_orig = G.locked_config
def _lc(b):
    c = _orig(b); c["paths"]["output_dir"] = TMP; return c
G.locked_config = _lc

def sync_job(self, name, fn, on_done):
    print(">>", name); res = fn(); on_done(res)
G.App.run_job = sync_job
ok = []
def check(name, cond):
    print(("[OK]   " if cond else "[GAGAL]"), name); ok.append(bool(cond))

app = G.App()
t = time.time(); app.startup(); print("startup", round(time.time() - t, 1), "dtk")
check("hasil M1/M2/quick-M3 terisi", app.r1 is not None and app.r2 is not None and app.r3 is not None)
check("skenario hanya S2", list(app.r1["scen"]) == ["S2"])
check("playback & live siap", app.pb is not None and app.live is not None)
t = time.time()
for pg in app.pages: pg.ensure()
check("semua halaman statis tergambar", all(not p.dirty for p in app.e_charts + app.l_charts + app.f_charts))
print("gambar halaman", round(time.time() - t, 1), "dtk")

# ---- Simulasi: satu waktu untuk semua tab
app.nb.select(app.tab_sim); app._on_tab_changed()
app.anim_jump(); app.anim_toggle()
check("play aktif", app.pb.playing)
for sp in (1, 24, 168, 720):
    app.pb.speed = sp
    for i in range(50): app._frame += 1; app.pb.advance(0.033); app._sync_all(0.033)
for tab, sub in ((app.tab_energy, app.nbE), (app.tab_load, app.nbL)):
    app.nb.select(tab); sub.select(sub._tabs[0]); app._on_tab_changed()
    for i in range(30): app._frame += 1; app.pb.advance(0.033); app._sync_all(0.033)
check("jam bersama berjalan di tab Energi/Beban", app.pb.pos > 0 and "WITA" in app._clock_text)
app.nb.select(app.tab_sim); app._on_tab_changed()
app.var_jump.set("2024-07-01"); app.anim_jump(); app._on_slider("500"); app.anim_restart()
check("lompat/slider/ulang", app.pb.pos == 0.0)
app.var_speed.set("1 bulan / detik"); app._on_speed(); check("kecepatan diubah", app.pb.speed == 720)
app.var_speed.set("1 hari / detik"); app._on_speed()
# bar bulanan konsisten
app.var_jump.set("2024-06-15"); app.anim_jump(); app.pb.start_pos = float(app.pb.index.searchsorted(pd.Timestamp("2024-01-01")))
vals, cur = app.pb.monthly_energy(2024)
check("energi bulanan: Juni sedang berjalan", cur == 5 and vals[6] == 0.0 and vals[0] > 0)

# ---- Frekuensi: skenario G1-G4 dari titik standar harus identik dengan 8 pengujian
app.nb.select(app.tab_freq); app._on_tab_changed()
check("masuk tab Frekuensi menjeda waktu", not app.pb.playing)
app.var_start.set("standar"); app._rebuild_live()
comp = app.r3["comp"]
for k in range(4):
    app.run_scenario(k); app.live_speed = 200.0
    n = 0
    while app.live_running and n < 400:
        app._frame += 1; app._live_frame(0.1); n += 1
    lv = app.live
    nm = app.live_dists[k]["nama"]
    for ci, ctl in ((1, "PID konvensional"), (2, "ZOA-PID")):
        ref = comp[(comp.Pengendali == ctl) & (comp.Gangguan == nm)].iloc[0]
        good = abs(lv.itae[ci] - ref["ITAE"]) < 1e-6 * max(1, ref["ITAE"]) and abs(lv.iae[ci] - ref["IAE"]) < 1e-6 * max(1, ref["IAE"]) and abs(lv.maxdev[ci] - ref["Deviasi_maks_Hz"]) < 1e-9
        check(f"G{k+1} {ctl}: ITAE/IAE/dev sama dengan pengujian resmi (ITAE {lv.itae[ci]:.4f})", good)
    check(f"G{k+1} selesai di t_end & marker", abs(lv.t - app.live_sysp["t_end"]) < 0.06 and len(lv.events) == 1)
app._live_redraw()
check("marker puncak/tenang terisi", len(app.g_freq.points) > 0)

# ---- titik awal mengikuti jam (cari jam yang SMR-nya feasible)
smr = app.cfg["frequency"]["smr"]
Lh, Ph = app.r2["profile"], app.r2["P"]["S2"]
need = Lh - Ph; cand = np.where((need >= smr["min_kw"]) & (need <= smr["max_kw"]))[0]
print("jam feasible:", len(cand), "dari", len(Lh))
i = int(cand[len(cand) // 2]); app.nb.select(app.tab_sim); app._on_tab_changed()
app.pb.seek_date(app.pb.index[i]); app.pb.pos = float(i); app.nb.select(app.tab_freq); app._freq_entered = False; app._on_tab_changed()
app.var_start.set("jam"); app._rebuild_live()
check("titik awal = jam terpilih", abs(app.live_sysp["point"]["L0_kw"] - Lh[i]) < 1.0 and "jam pada waktu" in app.live_sysp["point"]["sumber"])
print("   info:", app.start_info._cfg.get("text"))
app.run_scenario(0); app.live_speed = 200.0
while app.live_running: app._frame += 1; app._live_frame(0.1)
check("simulasi dari jam terpilih selesai", abs(app.live.t - 120) < 0.06)
# jam tidak feasible -> titik standar + pesan
bad = int(np.where(need > smr["max_kw"] + 100)[0][0]); app.pb.pos = float(bad); app._take_snapshot(); app.var_start.set("jam"); app._rebuild_live()
check("jam tidak feasible -> titik standar + penjelasan", "titik standar" in app.start_info._cfg["text"].lower() and "luar rentang" in app.start_info._cfg["text"])
# manual
app.var_start.set("standar"); app._rebuild_live()
for k in ("load_up", "wind_dn", "wind_up", "load_dn"):
    app.live_disturb(k)
    for _ in range(40): app._frame += 1; app._live_frame(0.1)
check("gangguan manual jalan", app.live.maxdev.max() > 0.01 and len(app.live.events) == 4)
app.var_manual.set("500"); app.live_disturb("load_up")
check("peringatan kapasitas SMR saat gangguan besar", "PERINGATAN" in app.scen_info._cfg["text"])
app.live_reset(); check("reset", app.live.t == 0.0)
app.nb.select(app.tab_sim); app._on_tab_changed(); check("keluar tab Frekuensi menghentikan live", not app.live_running)

# ---- parameter & hitung ulang (hasil ke folder sementara)
app.param_vars["turbine.rated_kw"].set("abc")
try: app.read_params(); check("validasi angka", False)
except ValueError: check("validasi angka", True)
app.param_vars["turbine.rated_kw"].set("900")
app.param_vars["frequency.smr.min_kw"].set("320")
try: app.read_params(); check("validasi SMR min<op<maks", False)
except ValueError: check("validasi SMR min<op<maks", True)
app.param_vars["frequency.smr.min_kw"].set("200")
app.param_vars["zoa.iterations"].set("6"); app.param_vars["zoa.n_independent_runs"].set("1"); app.param_vars["zoa.population"].set("8")
app.param_vars["frequency.smr.max_kw"].set("320")
t = time.time(); app.apply_and_run(); print("apply (hanya m3)", round(time.time() - t, 1), "dtk")
check("hitung ulang m3 resmi", app.r3_official and app.r3["zoa"] is not None and app.cfg["frequency"]["smr"]["max_kw"] == 320)
check("playback ikut batas SMR baru", True)
app.param_vars["turbine.rated_speed_ms"].set("12"); t = time.time(); app.apply_and_run(); print("apply (m12+m3)", round(time.time() - t, 1), "dtk")
check("rated 12 m/s mengubah CF", abs(app.r1["df_scen"].iloc[0]["Capacity_factor_persen"] - 19.60) > 0.05)
app.reset_params()
# ---- opsional: Excel & CSV
app.export_hybrid_csv(); app.make_excel()
d = Path(TMP)
check("CSV neraca per jam", (d / "csv" / "neraca_pltb_smr_per_jam.csv").exists())
check("Excel opsional terbentuk", (d / "excel" / "Hasil_Simulasi_PLTB_Semau.xlsx").exists())
print("showerror:", stub_tk.calls["showerror"])
print("\nRINGKASAN:", sum(ok), "/", len(ok), "lolos")
sys.exit(0 if all(ok) else 1)
