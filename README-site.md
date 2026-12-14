# Course website

1. Copy `site/`, `.github/workflows/pages.yml` and `requirements-site.txt` into the repo root.
2. In `site/config.yml`, fill in `video` (YouTube ID) and `notebook` (path) for each episode.
3. On GitHub: Settings > Pages > Source: **GitHub Actions**.
4. Push to `main`. The site appears at https://sarinanemati.github.io/machine-learning-is-easy/

Preview locally: `pip install -r requirements-site.txt && python site/build.py && python -m http.server -d _site`
Add `_site/` to `.gitignore`.
