# Simulasi Terintegrasi PLTB Pulau Semau

Satu program Python dengan tiga modul yang saling terhubung:
1. **Modul 1** - produksi daya dan energi PLTB (EWT DW61, 900 kW, kurva daya pendekatan akademik)
2. **Modul 2** - operasi PLTB terhadap beban (surplus, defisit, ramp rate, kontribusi)
3. **Modul 3** - kestabilan frekuensi: PID konvensional vs ZOA-PID

## Persiapan
```
pip install -r requirements.txt
```
Letakkan `NASA_POWER_Semau_Sensitivitas_HOURLY_REVISI_v4_WSC.zip` di folder `data/` (atau ubah `paths.zip_path` di `config.json`). ZIP dibaca langsung, tidak diekstrak, tidak diubah.


## Versi jendela (GUI) - cara termudah
Jalankan **`PLTB_Semau_GUI.py`** (buka di VS Code lalu tekan Run, atau klik dua kali `Jalankan_GUI.bat`, atau `python PLTB_Semau_GUI.py`).
Konfigurasi dikunci: EWT DW61, 900 kW, hub 69 m, `vegtype_7`. Pastikan ZIP data ada di folder `data/`.

Tab:
- **Simulasi**: turbin berputar mengikuti data angin per jam (siang/malam sesuai jam WITA), alur daya angin -> rotor -> generator
  (penggerak langsung) -> konverter -> trafo -> titik sambung -> beban, dengan SMR di titik sambung. Di sini ada **satu pengatur waktu**
  (putar, jeda, kecepatan, tanggal, slider) yang juga menggerakkan semua grafik di tab Energi dan Beban.
- **Energi** dan **Beban**: grafik langsung yang mengikuti waktu simulasi; sub-tab Ringkasan berisi grafik dan tabel diam.
- **Frekuensi** (per detik): pilih gangguan G1-G4, lihat PID konvensional vs ZOA-PID memulihkan 50 Hz, dengan penanda titik terendah/tertinggi
  dan waktu tenang. Kondisi awal mengikuti jam simulasi bila SMR (200-300 kW) dapat menutup selisih beban-PLTB; bila tidak, dipakai titik standar.
- **Hasil (opsional)**: Excel dan CSV neraca per jam, hanya jika diperlukan.

Catatan: rentang SMR 200-300 kW (titik standar 250 kW), H, D, T, droop, dan skala gangguan adalah ASUMSI model akademik. RPM animasi hanya perkiraan.
Perhitungan memakai modul yang sama dengan `main.py`.

## Menjalankan (baris perintah)
```
python main.py --modul all        # Modul 1 -> 2 -> 3, lalu Excel dan laporan (+/- 80 detik)
python main.py --modul 1          # hanya Modul 1
python main.py --modul 2          # hanya Modul 2 (memakai hasil Modul 1 yang tersimpan)
python main.py --modul 3          # hanya Modul 3 (memakai hasil Modul 2 yang tersimpan)
python main.py --modul report     # susun ulang Excel dan laporan dari hasil tersimpan
python main.py --check            # hanya periksa data masukan
python main.py                    # menu interaktif
```
Jika hasil modul sebelumnya belum ada atau dibuat dengan parameter berbeda, program menjalankannya otomatis.

## Mengubah parameter tanpa mengedit kode
Semua parameter ada di `config.json`. Contoh pengubahan lewat perintah:
```
python main.py --modul all --hub-height 46 --surface vegtype_11     # skenario utama
python main.py --modul all --rated-kw 900
python main.py --modul all --set turbine.rated_speed_ms=12 --set frequency.H_s=6 --set zoa.iterations=120
python main.py --modul all --out hasil_uji                          # folder hasil lain
```
Nilai yang bertanda ASUMSI di `config.json` (kurva daya, profil beban, parameter SMR, gain PID awal, skala gangguan) bukan data aktual.

## Struktur
```
main.py                  program utama
config.json              seluruh parameter
requirements.txt
modules/common.py        konfigurasi, pembacaan + validasi data, penyimpanan
modules/m1_wind_energy.py
modules/m2_load_operation.py
modules/m3_frequency.py  model frekuensi, PID, ZOA, indikator
modules/reporting.py     Excel (12 sheet) dan laporan (.md + .docx)
results/csv              tabel hasil per modul
results/grafik           grafik PNG
results/excel            Hasil_Simulasi_PLTB_Semau.xlsx
results/laporan          Laporan_Akhir_PLTB_Semau.docx / .md
results/cache            cache perantara (boleh dihapus)
```

## Catatan penting
- Kurva daya = pendekatan akademik (bukan kurva resmi EWT); rated speed 11,5 m/s adalah asumsi.
- Energi = energi BRUTO. BESS tidak dihitung.
- Profil beban per jam = SINTETIS (rata-rata 225,625 kW dan puncak 1.005,38 kW persis sesuai jurnal).
- Timestamp data UTC; jam lokal WITA (UTC+8) hanya untuk bentuk profil beban.
- Model frekuensi = model akademik sederhana; H, D, K, T, droop adalah asumsi, bukan data SMR.
- Data hourly tidak dipakai sebagai sinyal frekuensi; hanya titik operasi dan amplitudo gangguan yang diambil dari Modul 2.
# Simulasi-PLTB
