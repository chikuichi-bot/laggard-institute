# Sakura SEO package (GSC indexing)

Upload to sakura `www/` (no `--delete`, no passwords in docs):

| Local | Remote |
|-------|--------|
| `htaccess` | `www/.htaccess` |
| `sitemap.xml` | `www/sitemap.xml` |
| `apple-touch-icon.png` | `www/apple-touch-icon.png` |
| `apple-touch-icon-precomposed.png` | `www/apple-touch-icon-precomposed.png` |
| `index.html` | `www/index.html` (canonical only) |
| `about/index.html` | `www/about/index.html` |
| `drops/index.html` | `www/drops/index.html` |
| `flotsam/index.html` | `www/flotsam/index.html` |
| `map/index.html` | `www/map/index.html` |

Do **not** upload into `preview-apps-intro/`, `preview-tv/`, or rewrite `lagado2026/.htaccess`.

After upload, submit `https://lagado.jp/sitemap.xml` in Google Search Console → Sitemaps.
 Cloudflare manages `robots.txt`; a `Sitemap:` line there is not reliable.
