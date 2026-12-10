# Lagado private TV portal

Owner-only channel switcher (old TV UI) for three Lagado sites.
**Landscape / wide TV first** — three side-by-side channels, couch-sized type, overscan safe margins. Not a phone portrait stack.

| Channel | Label | Deep link (opens already in TV mode) |
|---------|-------|-----|
| 1 | おみくじ文庫 | https://lagado.jp/omikuji_bunko/?tv=1 |
| 2 | ランデヴーラジオ | https://lagado.jp/soba/crt.html |
| 3 | MUSICA PHYSICA | https://lagado.jp/musica/?tv=1 |

Mechanisms: omikuji `?tv=1` → 展示モード; soba `crt.html` (existing CRT page); musica `?tv=1` → `startTv()` (skips confirm).

## Deploy (Sakura · private)

Remote path: `www/preview-tv/`  
Live URL: `https://lagado.jp/preview-tv/`  
Basic user: `preview` (same password file as `preview-apps-intro`)

1. Copy `www/preview-apps-intro/.htpasswd` → `www/preview-tv/.htpasswd` (or regenerate with the same password).
2. Patch `.htaccess` `AuthUserFile` to the **absolute** Sakura path for that `.htpasswd` (replace `/HOME/`).
3. Upload `index.html` + `.htaccess` (+ `.htpasswd`) to `www/preview-tv/` only.
4. Do **not** touch `www/index.html`, `www/lagado2026/`, or `www/musica/`.
5. Verify: no-auth **401**, Basic `preview` **200**. Never leave this path public.
