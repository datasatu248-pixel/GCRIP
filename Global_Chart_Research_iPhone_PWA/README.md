# Global Chart Research v0.3

Aplikasi riset lokal: screenshot chart lintas platform + market data publik + indikator + backtest sederhana.

## Yang aktif
- Upload dan arsip screenshot JPG/PNG/WebP dari platform apa pun.
- Pilih instrumen/timeframe secara eksplisit agar simbol tidak ditebak dari piksel.
- Data OHLC live/history dari Binance untuk crypto global (public market-data endpoint).
- Data publik Indodax untuk ticker BTC/IDR, order book, dan recent trades.
- Kraken sebagai sumber pembanding OHLC crypto.
- Twelve Data untuk XAU/USD/forex/komoditas jika API key gratis dimasukkan.
- EMA 9/21/50/200, RSI-14, MACD, ATR-14, volume.
- Analisis multi-timeframe jika data tersedia.
- Backtest historis sederhana dengan pembagian kronologis train/test, metrik win rate, profit factor, expectancy R, max drawdown, jumlah trade.
- Simpan screenshot dan catatan paper trading di SQLite.

## Batas penting
1. Screenshot dari platform apa pun dapat diunggah, tetapi versi ini TIDAK mengklaim mampu mengurai OHLC presisi dari setiap tampilan screenshot. Screenshot adalah bukti visual/arsip; data numerik analisis diambil dari sumber pasar terpilih.
2. Pilih simbol yang sesuai dengan chart. Data Binance BTCUSDT tidak identik dengan BTC/IDR Indodax. Spread, basis, biaya, dan likuiditas berbeda.
3. Indodax public endpoint yang dipakai pada versi ini menyediakan ticker/depth/trades, bukan seri candle historis lengkap. Untuk pengujian candle BTC/IDR gunakan sumber pasangan yang jelas dan jangan menganggapnya identik.
4. XAU/USD memerlukan API key Twelve Data. Free plan memiliki batas penggunaan dan cakupan simbol; periksa akun dan ketentuan penyedia.
5. Strategi contoh EMA trend + RSI adalah baseline riset, bukan strategi yang terbukti menghasilkan profit. Backtest sederhana belum mencakup seluruh biaya, spread, slippage, latency, survivorship bias, dan perbedaan broker.
6. Tidak ada eksekusi order, tidak ada akses akun broker, tidak ada rekomendasi transaksi live. Sinyal berstatus paper/research.
7. Tidak ada sumber data yang mencakup “seluruh dunia” tanpa batas. Coverage tergantung bursa, simbol, lisensi, paket API, dan rate limit.

## Install (Windows)
1. Install Python 3.10+.
2. Ekstrak ZIP.
3. Buka terminal pada folder proyek.
4. `python -m venv .venv`
5. Aktifkan: `.venv\\Scripts\\activate`
6. `pip install -r requirements.txt`
7. Salin `.env.example` menjadi `.env`, masukkan Twelve Data API key bila ingin XAU/USD.
8. `uvicorn app.main:app --host 127.0.0.1 --port 8000`
9. Buka http://127.0.0.1:8000

## iPhone
Untuk akses melalui Safari, PC dan iPhone harus satu Wi-Fi. Jalankan:
`uvicorn app.main:app --host 0.0.0.0 --port 8000`
Lalu buka `http://IP-LOKAL-PC:8000`.

## Sumber resmi
- Binance market data: https://developers.binance.com/docs/binance-spot-api-docs/rest-api/market-data-endpoints
- Binance market-data-only host: https://developers.binance.com/docs/binance-spot-api-docs/faqs/market_data_only
- Indodax API: https://indodax.com/downloads/INDODAXCOM-API-DOCUMENTATION.pdf
- Kraken OHLC: https://docs.kraken.com/api/docs/rest-api/get-ohlc-data
- Twelve Data: https://twelvedata.com/docs

Data disimpan lokal pada folder `data/`. Jangan menghapus folder ini jika ingin mempertahankan arsip dan database.


## Jalankan sebagai aplikasi iPhone (PWA)
Paket ini sudah memiliki manifest, ikon iPhone, dan service worker. Setelah di-deploy ke alamat HTTPS:
1. Buka URL aplikasi di Safari iPhone.
2. Tekan tombol Share.
3. Pilih **Add to Home Screen / Tambahkan ke Layar Utama**.
4. Buka ikon **Chart Research** dari Home Screen.

## Deploy online gratis (uji coba)
1. Buat akun GitHub, lalu upload seluruh isi folder proyek ke repository baru.
2. Buat akun Render dan pilih **New > Blueprint**.
3. Hubungkan repository GitHub tadi; Render akan membaca `render.yaml`.
4. Tunggu deploy selesai, lalu buka URL `*.onrender.com` di Safari iPhone.
5. Ikuti langkah Add to Home Screen di atas.

**Peringatan penyimpanan:** konfigurasi Render Free untuk demo memakai filesystem sementara. Screenshot dan SQLite lokal dapat hilang saat service restart, spin-down, atau deploy ulang. Jangan gunakan untuk arsip penting. Agar data persisten, perlu integrasi object storage/database eksternal atau hosting berbayar. Free Render juga dapat tidur setelah 15 menit tanpa trafik dan butuh sekitar satu menit untuk bangun.

## Status PWA
PWA membuat aplikasi bisa dibuka dari ikon Home Screen dan menyimpan shell UI dasar. Analisis market tetap membutuhkan internet; mode offline tidak menjalankan provider data.
