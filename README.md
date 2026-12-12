<div align="center">

<img src="umaps-app/public/icon.png" alt="UmaServer-DMM" width="140" />

# UmaServer-DMM

**Private Server *Umamusume: Pretty Derby* untuk DMM GAMES JP (`umamusume.exe`) & Steam (Global / JP), lengkap dengan Admin Panel Bahasa Indonesia**

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue?style=plastic)](LICENSE)
[![Last commit](https://img.shields.io/github/last-commit/Zyronx1206/UmaServer-DMM?style=plastic&color=f59e0b)](https://github.com/Zyronx1206/UmaServer-DMM/commits/main)
[![Python](https://img.shields.io/badge/Python-3.11--3.14-3776AB?style=plastic&logo=python&logoColor=white)](https://www.python.org/)
[![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?style=plastic)]()
[![Client](https://img.shields.io/badge/Client-DMM%20JP%20%7C%20Steam-ec4899?style=plastic)]()

**Bahasa Indonesia** · [English](README.en.md) · [Español](README.es.md) · [简体中文](README.zh.md) · [日本語](README.ja.md)

Server JP (`https://127.0.0.1:8444` · Admin `http://localhost:8190`) · Server Global (`https://127.0.0.1:8443` · Admin `http://localhost:8189`)

</div>

---

## Tentang Fork Ini

Repositori ini adalah **fork modifikasi** dari [**jhon1466/UmaServer**](https://github.com/jhon1466/UmaServer) (dimodifikasi mulai **12 Desember 2026**) yang menambahkan dukungan penuh untuk **client DMM GAMES JP (`umamusume.exe`)**, antarmuka Admin Panel berbahasa **Indonesia**, serta beberapa perbaikan kompatibilitas client JP terbaru.

### Perubahan Utama di `UmaServer-DMM`
- **Dukungan Client DMM GAMES JP (`umamusume.exe`):**
  - Deteksi otomatis lokasi instalasi DMM JP lewat `dmmgame.cnf` maupun folder default (`C:\Umamusume`, `D:\Umamusume`, `Program Files\DMM GAMES\Umamusume`).
  - Prioritas folder data `umamusume_Data/Persistent` dengan fallback otomatis ke `AppData\LocalLow\Cygames\umamusume`.
  - Mendukung loader Hachimi Edge yang sudah terpasang (`umamusume.exe.local\apphelp.dll`, `winhttp.dll`, `version.dll`, `opengl32.dll`, `dxgi.dll`, `cri_mana_vpx.dll`).
  - Plugin `runtime/hachimi_redirect.dll` (Windows x64) sudah dikompilasi ulang dengan deteksi `umamusume.exe`, opsi `region=jp` di `redirect.cfg`, serta sensor `dmm_viewer_id` & `dmm_onetime_token`.
- **Admin Panel Bahasa Indonesia & Auto-Reconnect:**
  - Bahasa default **Indonesia (`ID`)** dengan pilihan `ID | EN | ES`.
  - Otomatis memilih region sesuai server yang aktif (`JP` di port `8190`) dan **auto-reconnect** tanpa perlu refresh browser berkali-kali.
  - Ekstraksi tekstur ikon item, karakter, kartu support, dan skill langsung dari aset lokal game (`Persistent/meta` + `dat/`) dengan fallback ke GameTora.
- **Perbaikan Fitur JP:**
  - Implementasi endpoint **Transfer Rotation** (`transfer/rotation_index`, `transfer/rotation_detail`, `transfer/rotation_exec_multi`).
  - Perbaikan layar **Pilih Warisan** (*Succession Legacy*) agar tidak menampilkan teks placeholder.
  - Filter otomatis banner **Stamp Sheet Gacha** yang belum didukung agar layar Gacha tidak soft-lock.
  - Opsi `custom_support=true` aktif otomatis di `redirect.cfg` untuk **Studio Support Kustom**.

---

## Fitur Utama

- **15 Skenario Mode Karir (Training):** URA Finale, Unity Cup, Grand Live, Trackblazer, Grand Masters (Venus), Project L'Arc, U.A.F. Ready GO!, Great Food Festival (Cook), Run! Mecha Umamusume, The Twinkle Legends, Design Your Island (Pioneer), Yukoma Onsen, Beyond Dreams (Breeders), Ramen, dan Shuntaisai (Festa).
- **Simulasi Balapan Rust (`race_exact_rs` / `race_engine_rs`)** memakai geometri lintasan asli dari instalasi game kamu.
- **Gacha, Koleksi & Studio Support Kustom:** Gacha berbasis `master.mdb`, pity exchange, custom banner/odds, unlock & max karakter/support card, serta pembuatan Custom Support Card (`.umapack`).
- **Admin Panel Web (`http://localhost:8190`):** Atur Carat, Monies, TP/RP, Item, Karakter (Uma), Uma Veteran, Kartu Support, Mode Karir, Pengaturan Karir, dan kirim hadiah langsung lewat **Kotak Hadiah (Mail / Present Box)**.
- **Backup Save Resmi Otomatis:** `SaveData.db` resmi otomatis di-backup ke `SaveData.db.bak` saat server berjalan, dan dikembalikan otomatis saat server dihentikan (`Ctrl+C`).

---

## Persyaratan

- **Windows 10 / 11 (64-bit)**.
- **Python 3.12** *(disarankan; mendukung 3.11 – 3.14. Hindari Python 3.15 karena `apsw-sqlite3mc` belum menyediakan prebuilt wheel Windows)*.
- **Umamusume: Pretty Derby** versi **DMM GAMES JP** (`umamusume.exe`) atau **Steam** (Global / JP) yang sudah pernah dibuka minimal sekali agar `master.mdb` dan `meta` tersedia.
- **Hachimi Edge** terpasang di folder game (untuk DMM, pasang menggunakan `hachimi_installer.exe` dengan opsi DMM).

---

## Cara Instalasi & Menjalankan (DMM JP)

### 1. Clone Repositori
```bash
git clone https://github.com/Zyronx1206/UmaServer-DMM.git
cd UmaServer-DMM
```

### 2. Jalankan Server
**Cara paling mudah (klik 2x):**
- Klik 2x file **`Start-UmaServer-DMM.bat`** di folder repo.

**Atau lewat terminal (Git Bash / PowerShell):**
```bash
py -3.12 server/launcher.py --region jp --client dmm
```
*(Jika folder game tidak terdeteksi otomatis, tambahkan `--game-dir "C:\Path\Ke\Folder\Umamusume"`).*

### 3. Mainkan Game
1. Tunggu sampai terminal menampilkan `Uvicorn running on https://127.0.0.1:8444` dan Admin Panel terbuka di `http://localhost:8190`.
2. Nyalakan VPN JP → buka **DMM Game Player** → klik **Play** Umamusume JP seperti biasa.
3. Setelah selesai bermain, tutup game lalu tekan **`Ctrl+C`** di terminal launcher agar redirect dimatikan (`enabled=false`) dan `SaveData.db` resmi dikembalikan.

### Tips Admin Panel (Tanpa Restart Game)
- **Kirim Karakter / Carat / Item instan:** buka **Lainnya → Mail → Kirim hadiah**, lalu klaim di **Kotak Hadiah** dalam game.
- **Edit langsung di menu *Uma (Karakter)* / *Dompet*:** klik **Simpan**, lalu di dalam game pilih **Menu → Kembali ke Layar Judul (`タイトルへ戻る`) → Tap to Start** (tidak perlu menutup `umamusume.exe`).

---

## Build Aplikasi Desktop (`.exe`)

Project aplikasi desktop Tauri ada di folder `umaps-app/`. Kamu bisa mem-build `.exe` sendiri di Windows:
```bash
cd umaps-app
npm ci
npm run tauri:build
```
Atau jalankan workflow **Build Desktop App (Windows)** di tab **GitHub Actions** repositori ini untuk menghasilkan file `umaps-app.exe` otomatis.

---

## Kontribusi

Kontribusi sangat terbuka! Silakan baca [CONTRIBUTING.md](CONTRIBUTING.md) untuk panduan membuat branch, pengujian, dan Pull Request.

---

## Lisensi & Atribusi

Proyek ini adalah **perangkat lunak sumber terbuka (open source)** di bawah lisensi [**GNU Affero General Public License v3.0 (AGPL-3.0)**](LICENSE) — mengikuti lisensi proyek asal.

- **Proyek Asal (Upstream):** [`jhon1466/UmaServer`](https://github.com/jhon1466/UmaServer) (AGPL-3.0).
- **Modifikasi Fork Ini (`Zyronx1206/UmaServer-DMM`):** Dukungan DMM GAMES JP, plugin redirect `umamusume.exe`, Admin Panel Bahasa Indonesia & ekstraksi ikon lokal, Transfer Rotation JP, dan perbaikan kompatibilitas client JP.
- Sesuai **AGPL-3.0**:
  - Kamu bebas menggunakan, memodifikasi, dan mendistribusikan ulang kode ini.
  - Setiap versi modifikasi atau server publik yang dijalankan dari kode ini **wajib** tetap menggunakan lisensi **AGPL-3.0**, menyertakan pemberitahuan perubahan & atribusi, serta menyediakan kode sumbernya secara terbuka.
  - Perangkat lunak disediakan *"sebagaimana adanya" (AS IS)* tanpa jaminan apa pun.

*Umamusume: Pretty Derby* adalah merek dagang milik Cygames, Inc. Proyek ini adalah proyek komunitas non-komersial dan tidak berafiliasi dengan Cygames atau DMM GAMES.
