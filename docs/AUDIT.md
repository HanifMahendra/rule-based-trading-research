# Audit Repositori — Self-Improving AI Trading Agent

Tanggal audit: 2026-10-18. Commit yang diaudit: `d296402` (branch `main`, working tree bersih).
Auditor: agen implementasi (asisten coding AI, sesi baru, tanpa konteks selain isi repo). Audit dilakukan read-only. Satu-satunya
file yang ditulis adalah laporan ini. Tidak ada request jaringan, order, atau API berbayar.

Aturan penilaian: bila dokumentasi dan kode berbeda, **kode** dianggap sumber kebenaran tentang
perilaku aktual. Setiap perbedaan dicatat di bagian 3.D.

> **Tindak lanjut 2026-10-18.** Owner sudah menjawab pertanyaan di bagian 5 dan menetapkan arah
> baru di [VISION.md](VISION.md). Q8 terjawab: "Astra" adalah sebutan untuk model ChatGPT yang
> dipakai sebelumnya. Semua referensinya sudah dinetralkan menjadi peran "reviewer" atau "owner
> approval". PIT-1 saham dibatalkan dan digantikan oleh desain Langkah 8. Isi audit di bawah
> dipertahankan sebagai snapshot pada commit `d296402`.

---

## 1. Ringkasan pemahaman project

**Apa ini.** Sistem riset kuantitatif lokal untuk **saham AS harian** (bukan crypto). Universe default
berisi 8 simbol (AAPL, MSFT, AMZN, GOOGL, META, NVDA, JPM, SPY), data diambil dari Yahoo chart
API tanpa kredensial. Prinsip utamanya: *self-improvement ≠ self-deployment*. Promosi model selalu
tindakan manusia, dan sistem hanya paper (`PAPER`), tanpa broker apa pun.

**Sejauh mana.** Fase 0–5 dari roadmap 18 fase (0–17) sudah selesai: ingest dan validasi data,
fitur teknikal kausal, backtester Decimal dengan eksekusi next-open, 4 baseline deterministik, dan
3 model ML research-only (LR/RF/XGBoost) dengan purged expanding folds. Fase 6–17 (regime
detection, alokasi adaptif, RL, risk engine, paper broker, API, dashboard, champion/challenger,
LLM) **belum dimulai**.

**Arti "adaptive" / "self-improving" di kode saat ini.** Mekanisme adaptif **belum ada**. Yang ada
hanya retrain per fold secara expanding window dalam eksperimen riset offline
([data.py:186-190](../src/trading_agent/ml/data.py#L186-L190), [experiment.py:77-89](../src/trading_agent/ml/experiment.py#L77-L89)).
Retrain ini terbukti hanya memakai data masa lalu (lihat 3.A). Belum ada retraining online, regime
switching, update alokasi, maupun loop champion/challenger. Semuanya masih ada di roadmap (Fase 6,
7, 13). Nama repo memakai "Self-Improving", sedangkan Anda menyebutnya "Adaptive". Lihat
pertanyaan Q1.

**Alur data end-to-end (kode aktual):**

```text
                 ┌───────────── sia ingest / ingest-csv ──────────────┐
Yahoo chart JSON │ providers.py   normalize_and_validate   write_cache │
Stooq CSV (mati) ├──► (adj OHLC) ──► (UTC-midnight, dedup, ──► data/cache/daily/<src>/
CSV lokal        │                   OHLC check, gap report)   SYM.csv.gz + manifest(sha256)
                 └────────────────────────────────────────────────────┘
                                         │ read_cache (verifikasi sha256, tier=RESEARCH_ONLY)
                 ┌───────────────────────┴──────────────────────────┐
                 ▼                                                   ▼
   prepare_bars (panel selaras, hanya 'adjusted')          build_examples
                 │                                          ├─ build_features (kausal per simbol)
   run_backtest: loop per sesi                              ├─ 12 fitur rasio (tanpa level harga)
   ├─ OPEN(t): isi order dari CLOSE(t-1) @ open*(1±slip)    ├─ label DOWN/FLAT/UP close(t+5)/close(t)
   ├─ mark OPEN, mark CLOSE                                 └─ label_end = t+5 sesi
   └─ strategy(history ≤ t) ─► Intent ─► Order (t+1)                 │
                 │                                          split_examples (purge label_end)
   Ledger Decimal immutable (fee, slippage, PnL)                     │
                 │                                          fit_research (train-only) ─► predict
   metrics.evaluate ─► compare_baselines ─► JSON audit      classification_metrics vs dummy
   (artifacts/research/*.json, tolak overwrite)             (artifacts/research/<run>/, joblib)

   governance.require_data_use: semua use non-riset → DatasetUseDenied (tidak ada jalur sukses)
   PostgreSQL/Alembic: skema 2 tabel ada, tetapi TIDAK ada kode yang menulis/membaca DB
```

**Catatan penting.** Sinyal ML **tidak** terhubung ke backtester. Probabilitas model hanya dinilai
dengan metrik klasifikasi, tidak pernah diubah menjadi order. Hal ini memang dirancang begitu
(PHASE5_METHODOLOGY.md:59-60).

---

## 2. Status

### Berfungsi (diverifikasi di sesi ini)

| Komponen | Bukti |
|---|---|
| Lint, typing, test | `ruff` lulus; `mypy --strict` lulus (28 file); **119 test lulus**, coverage 91% (sama persis dengan klaim di PROJECT_STATE.md) |
| Integritas cache | 8 simbol × 2.181 sesi = 17.448 bar, 2018-01-02 s.d. 2026-09-04; checksum lulus; hash panel `495d3f10…54fd` **cocok** dengan PHASE4_BASELINES.md |
| Kausalitas fitur | Rolling/EWM per simbol, `min_periods` penuh, tanpa backfill; test mutasi masa depan lulus |
| Eksekusi backtest | Order dari keputusan di CLOSE(t) diisi di OPEN(t+1); tidak ada fill di close yang sama; order sesi terakhir kedaluwarsa |
| Akuntansi | Ledger Decimal, identitas ekuitas diperiksa di setiap transisi, fee dan slippage tidak dihitung ganda |
| Validasi ML | Split per sesi (bukan acak), purge `label_end ≤ train_end`, scaler hanya di-fit di train (Pipeline), seed tetap, 1 thread |
| Governance | Semua use produksi ditolak (fail-closed), termasuk saat tier "certified" dipalsukan |
| Artefak riset | Laporan Phase 4 (~64 MiB) dan run ML terverifikasi ada di `artifacts/research/` (di-ignore Git) |

### Setengah jadi / dorman

- **PostgreSQL**: model dan migrasi ada, tetapi tidak ada kode aplikasi yang memakainya. Coverage
  `db/*` 0%, dan migrasi belum pernah dijalankan ke DB nyata.
- **`trading_halted`, `broker_mode`, `environment`** di [config.py:28-31](../src/trading_agent/config.py#L28-L31)
  tidak pernah dibaca kode lain. Status "halted" hanya berupa nilai default, belum ditegakkan.
- **Stooq provider** ada, tetapi endpoint-nya mengembalikan browser challenge. Datanya juga bertanda
  `provider_adjusted_unverified`, sehingga ditolak oleh backtest dan ML.
- **Corporate actions**: diambil dari Yahoo dan disimpan di `frame.attrs`, lalu dibuang dan tidak
  dipersist ke cache.
- **Path CLI `ingest` / `ingest-csv`** dan `service.py` tidak dites (coverage 56%).

### Rusak

Tidak ada komponen yang rusak dalam arti gagal berjalan atau gagal test. Yang ada adalah celah
validitas dan reproducibility (bagian 3).

### Hasil riset yang tersimpan (deskriptif, bukan bukti edge)

Baseline Phase 4 (biaya 1 bp komisi + 5 bp slippage, modal 100.000):

| Strategi | Return kumulatif | CAGR | Sharpe | Max DD (close) | Fill | Win rate* | Biaya eksekusi |
|---|---:|---:|---:|---:|---:|---:|---:|
| Buy & hold (equal-weight 8 simbol) | 840,2% | 29,6% | 1,06 | 40,6% | 8 | – | 54 |
| Momentum 20 | 140,1% | 10,7% | 0,83 | 25,6% | 11.556 | 84,3% | 17.153 |
| Mean reversion | 78,5% | 6,9% | 0,55 | 20,3% | 3.381 | 48,3% | 4.402 |
| Trend 20/50 | 181,9% | 12,7% | 0,93 | 26,3% | 11.219 | 84,1% | 5.624 |

\* Win rate dihitung **per disposal** (setiap penjualan parsial), bukan per round-trip. Lihat A-4.

ML Phase 5 (12 run). Dibandingkan dengan dummy benchmark (frekuensi kelas di train), akurasi
berbeda **−1,4 s.d. +1,5 poin persentase**, dan log loss hanya membaik sekitar 0–2%. Contohnya,
fold 2022: akurasi 0,366–0,371 vs 0,367. Hasil ini **tidak menunjukkan sinyal prediktif yang
berarti**. Dengan label yang tumpang tindih (5 hari) dan 8 simbol yang berkorelasi, ukuran sampel
efektifnya jauh lebih kecil daripada ~2.000 baris per fold.

---

## 3. Temuan audit

Skala severity:
- **Critical**: hasil yang ada sekarang tidak valid, atau ada pelanggaran keamanan aktif.
- **High**: mengubah kesimpulan secara material atau menghalangi tujuan project.
- **Medium**: celah nyata dengan dampak terbatas saat ini.
- **Low**: kebersihan, hardening, atau dokumentasi.

**Tidak ada temuan Critical.** Mekanisme anti look-ahead dan anti-leakage di kode sudah benar dan
dites dengan baik. Masalah terbesar ada pada **data** (bias seleksi dan penyesuaian retrospektif).
Kedua masalah ini sudah diakui di dokumentasi dan dijaga oleh governance.

### A. Validitas backtest

**A-1 · High · Universe dipilih dengan hindsight (survivorship/selection bias)**
- Lokasi: [config.py:35-37](../src/trading_agent/config.py#L35-L37), [.env.example:13](../.env.example#L13),
  batas 5–10 simbol di [config.py:49-50](../src/trading_agent/config.py#L49-L50).
- Dampak: NVDA, META, AAPL, dan lainnya adalah pemenang besar 2018–2026 yang baru diketahui
  belakangan. Return buy & hold 840% dan semua perbandingan strategi terdistorsi ke atas. Setiap
  strategi long-only "terlihat bagus" di universe ini. Dokumentasi sudah mengakuinya
  (PHASE5_ENTRY_REVIEW.md:33-34), dan governance menandai hasil sebagai RESEARCH_ONLY.
- Usulan: (1) jangka pendek, tambahkan universe pembanding yang tidak dipilih berdasarkan kinerja
  (misalnya ETF sektor, atau keranjang acak dari daftar yang ditetapkan sebelumnya) dan jalankan
  baseline di sana; (2) jangka panjang, gunakan keanggotaan indeks historis dan simbol delisted
  (bagian dari PIT-1). Batas 5–10 simbol perlu dilonggarkan untuk itu.

**A-2 · High · Harga disesuaikan secara retrospektif, tanpa jejak corporate action**
- Lokasi: [providers.py:104-115](../src/trading_agent/market_data/providers.py#L104-L115) (faktor adjclose
  diterapkan ke OHLC), `frame.attrs["corporate_actions"]` tidak ditulis oleh
  [cache.py:28-38](../src/trading_agent/market_data/cache.py#L28-L38).
- Dampak: level harga masa lalu bergantung pada dividen dan split yang terjadi kemudian. Fitur rasio
  dan baseline sebagian besar invarian terhadap skala, jadi dampaknya pada sinyal kecil. Namun
  kuantitas unit, fee tetap (`fixed_fee`), dan semua level harga bersifat sintetis. Data juga tidak
  bisa direkonstruksi as-of. Dokumentasi sudah mengakui ini dan mengarahkannya ke milestone PIT-1.
- Usulan: mulai PIT-1 dengan langkah termurah, yaitu menyimpan respons mentah provider
  (termasuk `events`) secara content-addressed bersama `retrieved_at` dan parameter request.

**A-3 · Medium · Bar sesi yang belum close bisa masuk ke cache**
- Lokasi: [cli.py:27](../src/trading_agent/cli.py#L27) (`--end` default `date.today()` waktu lokal),
  [providers.py:70-71](../src/trading_agent/market_data/providers.py#L70-L71) (`period2 = end + 1 hari`),
  dan tidak ada pemeriksaan di [validation.py](../src/trading_agent/market_data/validation.py).
- Dampak: di WIB, sesi AS berjalan sekitar pukul 20:30–04:00. Bila `sia ingest` dijalankan di jam
  itu, endpoint chart Yahoo umumnya ikut mengembalikan bar hari berjalan, dengan "close" = harga
  terakhir. Perilaku endpoint ini belum saya verifikasi lewat jaringan di sesi ini. Kode tidak punya
  guard sama sekali. Bar parsial akan diperlakukan sebagai candle close, sehingga fitur, sinyal,
  dan mark terakhir menjadi salah. Cache yang ada sekarang aman: bar terakhirnya Jumat 2026-09-04,
  dan ingest dilakukan Sabtu WIB. Risiko ini menjadi High bila jalur ingest yang sama dipakai untuk
  paper trading (Fase 10).
- Usulan: buang bar dengan tanggal sesi ≥ tanggal sesi berjalan di zona waktu bursa
  (America/New_York) kecuali pasar sudah tutup. Bisa juga memakai `meta.currentTradingPeriod`
  dari Yahoo. Tambahkan test regresi.

**A-4 · Medium · Baseline aktif rebalance harian dengan micro-trade; win rate menyesatkan**
- Lokasi: [baselines.py:54](../src/trading_agent/backtest/baselines.py#L54), [baselines.py:81-88](../src/trading_agent/backtest/baselines.py#L81-L88),
  [metrics.py:75-76](../src/trading_agent/backtest/metrics.py#L75-L76).
- Dampak: setiap sleeve aktif disesuaikan ke 90%·equity/N setiap hari, tanpa toleransi. Akibatnya
  momentum menghasilkan 11.556 fill, turnover dua arah 188×, dan biaya eksekusi 17.153 (~17% modal
  awal). Win rate 84% sebagian besar berasal dari ribuan penjualan kecil saat rebalancing, bukan
  dari kualitas sinyal. Baseline adalah tolok ukur untuk ML/RL nanti, jadi ketidakadilan
  perbandingan ini ikut terbawa. Semua ini sesuai spesifikasi (PHASE4_BASELINES.md:15-23), jadi
  bukan bug. Namun hasilnya mudah disalahartikan.
- Usulan: tambahkan baseline **v2** dengan band toleransi rebalance (misalnya hanya trade bila
  deviasi > 10% dari target) tanpa mengubah v1. Laporkan juga jumlah round-trip (entry→exit penuh)
  dan win rate per round-trip di samping metrik per disposal.

**A-5 · Medium · Tidak ada baseline random-entry dan benchmark SPY tunggal**
- Lokasi: [baselines.py:92-94](../src/trading_agent/backtest/baselines.py#L92-L94) (hanya 4 strategi).
- Dampak: buy & hold yang ada adalah equal-weight 8 simbol, bukan benchmark pasar. Tanpa
  distribusi random-entry (banyak seed dengan exposure dan turnover yang sama), kita tidak bisa
  membedakan "skill" dari keberuntungan atau bias universe.
- Usulan: tambahkan `random_entry-v1` (seeded, exposure dicocokkan dengan strategi uji, dijalankan
  untuk N seed sebagai distribusi) dan `spy_hold-v1`. Keduanya versioned, tanpa mengubah v1.

**A-6 · Low · Asumsi eksekusi yang optimistis (sudah didokumentasikan)**
- Lokasi: [engine.py:150-160](../src/trading_agent/backtest/engine.py#L150-L160), [accounting.py:102-108](../src/trading_agent/backtest/accounting.py#L102-L108).
- Fakta: eksekusi di next open dengan slippage tetap 5 bp dan komisi 1 bp. Spread tidak dimodelkan
  terpisah (dianggap tercakup dalam slippage). Likuiditas tidak terbatas, tanpa batas volume.
  Long-only tanpa leverage (overdraft ditolak). Kas hasil jual bisa langsung dipakai (tanpa T+1).
  Untuk 8 mega-cap, asumsi ini wajar. Untuk universe yang lebih luas atau small-cap, asumsi ini
  terlalu optimistis.
- Usulan: saat universe diperluas, tambahkan batas partisipasi volume (berbasis volume **historis**,
  bukan volume hari eksekusi) dan slippage yang bergantung pada volatilitas.

**A-7 · Low · Kalender bursa berbasis hari kerja; tidak ada holdout yang benar-benar baru**
- Lokasi: [validation.py:97-103](../src/trading_agent/market_data/validation.py#L97-L103); [data.py:186-190](../src/trading_agent/ml/data.py#L186-L190).
- Fakta: 83 "gap" per simbol sebagian besar adalah hari libur bursa (false positive). Periode 2025+
  sudah dilihat di Phase 4, sehingga bukan holdout murni. Fold ML di-hardcode untuk 2021–2024.
  Dokumentasi sudah mengakui semuanya.
- Usulan: kalender bursa (misalnya `exchange_calendars`, gratis) bila dependency baru disetujui;
  bekukan holdout prospektif sebelum eksperimen berikutnya.

**A-8 · Low · Label dengan band tetap ±1% untuk semua simbol**
- Lokasi: [data.py:41-43](../src/trading_agent/ml/data.py#L41-L43).
- Dampak: "FLAT" berarti hal berbeda untuk SPY (volatilitas rendah) dan NVDA (volatilitas tinggi),
  sehingga distribusi kelas dan interpretasi metrik bercampur. Ini pilihan desain yang sudah
  dideklarasikan sebelumnya. Mengubahnya berarti eksperimen baru, bukan perbaikan.

**Verifikasi positif (tidak ada temuan):**
- *Look-ahead fitur*: semua indikator dihitung per simbol dengan jendela ke belakang; EWM
  `adjust=False` bersifat kausal ([engine.py:50-102](../src/trading_agent/features/engine.py#L50-L102)).
  Indikator dihitung atas seluruh dataset, tetapi setiap baris hanya bergantung pada baris ≤ t
  (dites dengan mutasi masa depan).
- *Shift label*: `shift(-5)` per simbol dipakai **hanya** untuk label dan `label_end`, tidak pernah
  untuk fitur ([data.py:83-85](../src/trading_agent/ml/data.py#L83-L85)).
- *Leakage scaler/model*: StandardScaler ada di dalam Pipeline dan di-fit hanya pada baris train
  ([models.py:153-159](../src/trading_agent/ml/models.py#L153-L159)). Tidak ada tuning, early stopping,
  atau eval_set di data test.
- *Skema validasi*: expanding walk-forward per tahun kalender, seluruh simbol satu sesi berada di
  fold yang sama, dan purge berdasarkan `label_end` ([data.py:150-175](../src/trading_agent/ml/data.py#L150-L175)).
  Embargo tidak diperlukan karena fitur hanya melihat ke belakang dan label train selesai sebelum
  test dimulai.
- *Mekanisme adaptif*: retrain per fold hanya memakai `label_end ≤ train_end`. Inferensi menolak
  baris dengan `feature_time ≤ train_end` ([models.py:115-116](../src/trading_agent/ml/models.py#L115-L116)).
- *Harga eksekusi*: open sesi berikutnya, bukan close sinyal. Strategi hanya menerima kolom OHLCV
  hingga sesi t ([engine.py:168](../src/trading_agent/backtest/engine.py#L168)).

### B. Keamanan

**B-1 · Low · Tidak ada secret yang di-commit**
- Pemeriksaan: seluruh history (`git log --all -p`) dipindai untuk pola key/token/password/private
  key/AWS/GitHub/OpenAI. Tidak ditemukan secret. Yang cocok hanya teks dokumentasi.
- `.env` tidak ada di working tree, hanya `.env.example`. `.gitignore`
  ([.gitignore:1-8](../.gitignore#L1-L8)) mencakup `.env*`, `secrets/`, `*.pem`, `*.key`, dan
  artefak model/data. Kredensial dimuat lewat `pydantic-settings` dari environment/`.env`.

**B-2 · Low · Kredensial DB placeholder sebagai default kode**
- Lokasi: [config.py:32](../src/trading_agent/config.py#L32), [alembic.ini:5](../alembic.ini#L5) (`change-me`).
- Dampak: tidak bocor, karena ini placeholder. Namun bila `.env` tidak ada, kode diam-diam mencoba
  login dengan kredensial default. Ini tidak fail-closed.
- Usulan: jadikan `database_url` wajib saat fitur DB dipakai, misalnya dengan validasi yang menolak
  password `change-me` di luar test.

**B-3 · Low · Artefak joblib/pickle**
- Lokasi: [experiment.py:101](../src/trading_agent/ml/experiment.py#L101).
- Dampak: memuat pickle dari sumber tidak tepercaya sama dengan eksekusi kode. Saat ini tidak ada
  loader, dan risikonya sudah didokumentasikan.
- Usulan: sebelum ada loader, verifikasi SHA256 artefak dari `report.json` sebelum `joblib.load`,
  atau ekspor ke format non-executable (misalnya JSON milik XGBoost).

**B-4 · Low · Tidak ada CI atau secret scanning otomatis**
- Tidak ada `.github/workflows`. Semua klaim "verified" bergantung pada eksekusi manual
  `scripts/check.ps1`.
- Usulan: workflow GitHub Actions untuk ruff, mypy, dan pytest, ditambah `gitleaks`. Butuh push,
  jadi menunggu izin Anda.

### C. Kualitas kode

Secara umum kualitasnya **tinggi**: typed strict, dataclass immutable, fail-fast, dan test
adversarial. Tidak ditemukan duplikasi atau versi kode yang saling bertentangan, yang sering muncul
pada kode hasil sesi LLM panjang.

**C-1 · Medium · Cache bisa ditimpa diam-diam; reproducibility hanya prosedural**
- Lokasi: [cache.py:20-38](../src/trading_agent/market_data/cache.py#L20-L38) (`os.replace` tanpa cek).
- Dampak: menjalankan ulang `sia ingest` menimpa `SYM.csv.gz` dan manifest. Hash panel yang dicatat
  di dokumentasi lalu tidak bisa direproduksi, dan run ML/backtest lama kehilangan inputnya.
  Manifest juga tidak menyimpan `retrieved_at`, rentang request, atau versi parser. Klaim "existing
  cache bytes unchanged" hanya benar karena disiplin manual.
- Usulan: tolak overwrite secara default (seperti `write_report`), atau tulis ke direktori
  versioned/content-addressed. Tambahkan metadata retrieval di manifest (format_version 2) tanpa
  mengubah file lama.

**C-2 · Low · Performa O(n²) di loop backtest**
- Lokasi: [engine.py:168](../src/trading_agent/backtest/engine.py#L168) (copy seluruh history setiap sesi),
  [accounting.py:190-201](../src/trading_agent/backtest/accounting.py#L190-L201) (scan semua fill setiap apply).
- Dampak: run penuh butuh hitungan menit (sudah didokumentasikan). Ini akan menjadi penghambat
  untuk RL (Fase 8) yang butuh ribuan episode, atau untuk distribusi random-entry (A-5).
- Usulan: index fill/order berbasis dict di ledger; berikan view history yang dihitung bertahap
  (tetap read-only); pertahankan test kesetaraan hasil.

**C-3 · Low · Pengaturan keselamatan yang tidak dipakai**
- Lokasi: [config.py:28-31](../src/trading_agent/config.py#L28-L31).
- `trading_halted`, `broker_mode`, dan `environment` tidak dibaca di mana pun. Saat ini aman karena
  belum ada jalur eksekusi. Namun README menyebut "trading starts halted" seolah-olah sudah
  ditegakkan.

**C-4 · Low · Layering, redundansi, identitas model**
- ML bergantung pada modul backtest: [data.py:14](../src/trading_agent/ml/data.py#L14) (`prepare_bars`)
  dan [experiment.py:13](../src/trading_agent/ml/experiment.py#L13) (`write_report`). Sebaiknya
  dipindah ke modul bersama.
- `prepare_bars` dipanggil dua kali di [data.py:81-82](../src/trading_agent/ml/data.py#L81-L82).
- `model_id` hanya meng-hash `models.py` ([models.py:196](../src/trading_agent/ml/models.py#L196)).
  Perubahan pada `features/engine.py` atau `ml/data.py` tidak mengubah `model_id`. `source_sha256`
  di level eksperimen sudah menutup celah ini, tetapi identitas model per artefak jadi kurang
  lengkap.
- `except Exception` yang luas di [experiment.py:138](../src/trading_agent/ml/experiment.py#L138).
  Kegagalan tetap dipersist dan membuat exit nonzero, jadi bisa diterima, tetapi bug pemrograman
  ikut tercatat sebagai "fold gagal".
- Nama logger `market_data_cli` dipakai juga untuk ML dan backtest ([cli.py:65](../src/trading_agent/cli.py#L65)).

**C-5 · Low · Reproducibility environment**
- `requirements-dev.lock` hanya untuk Windows/CPython 3.12, tanpa hash (`--require-hashes`).
  Seed sudah tetap (42) dan thread tunggal. Bagian ini baik.
- Usulan: lock dengan hash (misalnya `pip-compile --generate-hashes` atau `uv`) bila nanti ada CI
  Linux.

**C-6 · Low · Celah test coverage**
- `db/*` 0%, `service.py` 56%, cabang CLI `ingest`/`ingest-csv` tidak dites, dan validasi kolom/parse
  error di `validation.py` sebagian tidak tercakup. Belum ada test untuk A-3 (bar parsial) dan C-1
  (overwrite).

### D. Kesenjangan dokumentasi vs kode

| # | Dokumentasi | Kode aktual | Severity |
|---|---|---|---|
| D-1 | PHASE5_METHODOLOGY.md:10-11 dan PHASE5_RESULTS.md:23: file cache lama "retained unchanged" | `write_cache` menimpa tanpa pengaman (C-1). Hanya benar secara prosedural | Medium |
| D-2 | README.md:58-60: "Corporate-action event metadata is inspected at the provider boundary" | Event hanya ditaruh di `frame.attrs` lalu dibuang. Tidak ada inspeksi atau validasi apa pun ([providers.py:115](../src/trading_agent/market_data/providers.py#L115)) | Low |
| D-3 | README.md:10 dan PROJECT_STATE.md:27: "point-in-time feature engineering" | Fitur kausal pada snapshot tetap. Dokumen lain sendiri menyatakan data **tidak** point-in-time | Low |
| D-4 | README.md:17-18: "trading starts halted" | Flag `trading_halted` tidak dipakai (C-3). Tidak ada jalur trading untuk di-halt | Low |
| D-5 | DECISIONS.md: PostgreSQL adalah "operational source of truth" | Tidak ada kode yang menulis atau membaca DB. Coverage 0%, migrasi belum pernah dijalankan ke DB nyata (PROJECT_STATE mengakui yang terakhir) | Low |
| D-6 | ROADMAP.md:4-6: "Commit and push verified milestones… Continue automatically" | Bertentangan dengan aturan kerja baru Anda (tidak push tanpa izin, berhenti di checkpoint) | Low (proses) |
| D-7 | Nama project/brief Anda: "Adaptive AI Trading Agent" | Repo: "Self-Improving AI Trading Agent". Komponen adaptif belum ada (Fase 6–7, 13 belum dimulai) | Info |
| D-8 | Istilah "Astra review" di banyak dokumen | Tidak diketahui merujuk ke siapa atau apa (Q8) | Info |

Klaim yang **cocok** dengan kode/eksekusi: jumlah test (119), coverage (91%; governance dan cache
100%), mypy 28 file, hash panel input, 12/12 run ML sukses, konfigurasi estimator, semantik
next-open, dan aturan purge.

---

## 4. Rencana kerja yang diusulkan

Tidak ada temuan Critical, jadi urutan disusun berdasarkan dampak pada validitas hasil, dengan
perubahan kecil dan aman lebih dulu. Setiap langkah: test lebih dulu, implementasi minimal, update
dokumentasi (PROJECT_STATE/DECISIONS), lalu satu commit lokal kecil. **Tidak ada push** tanpa izin.
Hasil versi lama (v1) tidak diubah; perilaku baru diberi versi baru.

| Langkah | Isi | Temuan | Butuh keputusan Anda? |
|---|---|---|---|
| 0 | Buat `CLAUDE.md` (arsitektur, cara menjalankan, konvensi, aturan kerja sesi ini) | – | Tidak (sudah diminta) |
| 1 | Guard bar sesi yang belum close di ingest + test regresi | A-3 | Tidak |
| 2 | Cache: tolak overwrite secara default (`--replace` eksplisit dengan versi baru), manifest v2 dengan `retrieved_at`, rentang request, dan `events` mentah. File lama tidak disentuh | C-1, D-1, awal A-2 | Ya: setuju format manifest v2? (Q4) |
| 3 | Baseline pembanding: `spy_hold-v1`, `random_entry-v1` (distribusi multi-seed), baseline v2 dengan band rebalance, metrik round-trip. Laporan v1 tetap utuh | A-4, A-5 | Ya: parameter band dan jumlah seed (Q9) |
| 4 | Optimasi performa ledger/engine dengan test kesetaraan hasil bit-for-bit terhadap v1 | C-2 | Tidak (prasyarat langkah 3 bila banyak seed) |
| 5 | Kebersihan: pindahkan `prepare_bars`/`write_report` ke modul bersama, hapus pemanggilan ganda, perluas hash `model_id`, nama logger, validasi kredensial DB default | C-4, B-2 | Tidak |
| 6 | Perbaiki dokumentasi D-1 s.d. D-6, termasuk menyelaraskan ROADMAP dengan aturan kerja baru | D | Tidak |
| 7 | CI GitHub Actions + gitleaks | B-4, C-5 | Ya: butuh push (Q6) |
| 8 | Keputusan arah: **PIT-1** (provenance data, universe historis) atau **Fase 6** (regime detection, research-only) | A-1, A-2 | **Ya**: keputusan scope utama (Q3, Q5) |

Perkiraan: langkah 0–2 kecil (masing-masing satu commit). Langkah 3–4 menengah. Langkah 8 adalah
pekerjaan besar yang memerlukan desain terpisah dan persetujuan.

---

## 5. Pertanyaan untuk Anda

1. **Q1 — Arti "adaptive".** Yang Anda maksud regime detection lalu alokasi adaptif (Fase 6–7),
   retraining berkala dengan champion/challenger (Fase 13), atau RL (Fase 8)? Kode saat ini belum
   punya satu pun.
2. **Q2 — Kelas aset.** Repo ini saham AS harian via Yahoo. Brief Anda menyebut "exchange" dan
   "API key". Apakah ada rencana ke crypto atau broker tertentu? (Tidak diketahui dari repo.)
3. **Q3 — Keputusan scope yang tertunda** (PROJECT_STATE.md:131-137): perluas pengecualian
   research-only ke Fase 6, atau kerjakan PIT-1 lebih dulu?
4. **Q4 — Perubahan format cache.** Bolehkan saya menambah manifest v2 dan direktori cache
   versioned? File cache lama dijamin tidak disentuh.
5. **Q5 — Universe dan anggaran data.** Tetap 8 simbol, atau diperluas? Untuk PIT-1 (keanggotaan
   indeks historis, delisting), apakah sumber data berbayar boleh dipertimbangkan, atau harus
   gratis?
6. **Q6 — Push dan CI.** ROADMAP menyuruh push di setiap milestone, sedangkan aturan Anda melarang
   push tanpa izin. Saya anggap aturan Anda yang berlaku. Apakah CI (GitHub Actions) diinginkan?
7. **Q7 — AGENTS.md.** File ini ditujukan untuk agent sebelumnya. Dipertahankan berdampingan dengan
   `CLAUDE.md`, atau isinya digabung?
8. **Q8 — "Astra review".** Siapa atau apa "Astra" yang disebut di banyak dokumen? (Tidak diketahui.)
9. **Q9 — Baseline baru.** Setuju band rebalance (misalnya 10%) dan random-entry dengan, misalnya,
   100 seed? Apakah perubahan ini boleh menjadi baseline resmi v2?
10. **Q10 — PostgreSQL.** Apakah Anda punya atau ingin menyiapkan PostgreSQL lokal sekarang? Kalau
    tidak, lapisan DB tetap dorman.
11. **Q11 — Timeframe.** Tetap harian, atau ada rencana intraday?

---

## Follow-up status (2026-10-18, English per the owner's documentation-language decision)

| Finding | Status | Where |
|---|---|---|
| A-1 hindsight universe | Accepted for the frozen equity testbed; target universe is the five instruments | `VISION.md` |
| A-2 retrospective adjustment, discarded events | Events now stored verbatim (manifest v2); equity PIT-1 cancelled | Step 2, `VISION.md` |
| A-3 unclosed bar ingestion | Fixed: calendar-based closed-candle guard | Step 1 (`d98e060`) |
| A-4 daily micro-rebalancing, misleading win rate | Fixed in v2: 10% band, round-trip metrics (v1 unchanged) | Step 3 (`ebca041`) |
| A-5 no random-entry or single-asset benchmark | Fixed: random_entry-v1 distributions, spy_hold-v1, equal_weight-v1 | Step 3 |
| A-6 to A-8 execution realism, calendar, label band | Open; handled in the Step 8 design | `DESIGN_STEP8.md` |
| B-1 secrets | No findings; gitleaks added to CI | Step 7 |
| B-2 placeholder DB credentials | Fixed: online migrations refuse the placeholder | Step 5 (`b7b63e3`) |
| B-3 pickle artifacts | Open (no loader exists); see Step 8 risks | `DESIGN_STEP8.md` |
| B-4 no CI | Workflow prepared locally; push awaits owner permission | Step 7 |
| C-1 silent cache overwrite | Fixed: versioned, never-overwritten snapshots | Step 2 (`4b8574d`) |
| C-2 O(n²) backtest | Fixed: 6x faster, byte-identical v1 report | Step 4 (`f393481`) |
| C-3 unused safety settings | Documented as reserved | Step 5 |
| C-4 layering, double validation, model identity | Fixed | Step 5 |
| C-5 lock without hashes | Open (CI uses the exact lock) | Step 7 |
| C-6 coverage gaps | Improved (validation 100%, service 100%); total 95% | Steps 1–5 |
| D-1 to D-6 documentation gaps | Fixed | Step 6 |
| D-7/D-8 naming, "Astra" | Resolved | Step 0 (`18c7b57`) |

