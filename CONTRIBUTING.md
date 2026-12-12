# Panduan Kontribusi (`UmaServer-DMM`)

Terima kasih sudah tertarik berkontribusi ke **UmaServer-DMM**!

Proyek ini adalah fork open source dari [`jhon1466/UmaServer`](https://github.com/jhon1466/UmaServer) di bawah lisensi **GNU AGPL-3.0**.

## Cara Berkontribusi

1. **Fork** repositori ini ke akun GitHub kamu.
2. **Clone** fork kamu dan buat branch baru dari `main`:
   ```bash
   git checkout -b fix/nama-perbaikan
   ```
3. Lakukan perubahan dengan rapi dan fokus pada satu topik per Pull Request.
4. **Uji perubahanmu sebelum commit:**
   - **Python (`server/`):**
     ```bash
     python -m py_compile server/launcher.py server/app/master_data.py
     ```
   - **JavaScript Admin UI (`server/admin_ui/static/`):**
     ```bash
     node --check server/admin_ui/static/i18n.js
     node --check server/admin_ui/static/core.js
     node --check server/admin_ui/static/desktop.js
     ```
   - **Plugin Rust (`plugin/hachimi_redirect/`):**
     ```bash
     cd plugin/hachimi_redirect
     cargo build --release --target x86_64-pc-windows-gnu
     ```
     Lalu salin hasil build ke `runtime/hachimi_redirect.dll` jika ada perubahan pada plugin.
5. **Commit & Push** ke branch kamu, lalu buka **Pull Request** ke branch `main` di `Zyronx1206/UmaServer-DMM`.

## Melaporkan Bug

Saat membuat **Issue**, mohon sertakan:
- Versi client game (DMM JP / Steam JP / Steam Global) dan versi app (`APP-VER` di log).
- Potongan log dari terminal launcher (Git Bash / PowerShell) atau `server/logs/server_jp.log`.
- Jika berkaitan dengan plugin/Hachimi, sertakan bagian error dari `hachimi.log`.
- Jangan sertakan data sensitif (seperti `dmm_viewer_id`, `dmm_onetime_token`, atau `auth_key`).

## Lisensi Kontribusi

Dengan mengirimkan Pull Request ke repositori ini, kamu setuju bahwa kontribusimu akan dilisensikan di bawah **GNU Affero General Public License v3.0 (AGPL-3.0)** sesuai file [LICENSE](LICENSE).
