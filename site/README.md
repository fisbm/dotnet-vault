# Dotnet Vault website

Edit `homepage.html` for the welcome and APT guide, `site.css` for the design,
and `site.js` for the tabs and compatibility filters. Maintain the downloadable APT setup
script in `install.sh` and the homepage comic in `dependency-handoff.webp`. The public site includes
[`index.html`](index.html), [`compatibility.html`](compatibility.html),
`results.json`, and the evidence in `cases/` and `logs/`. Serve `site/`
with a local static HTTP server to browse it. The published matrix has a
permanent address. [Compatibility matrix](https://dotnet-vault.fis.bm/compatibility.html)

If only the homepage text changed, regenerate its public HTML from the repo
root in the project venv:

```sh
. .venv/bin/activate
python - <<'PY'
from pathlib import Path
from vault.compatibility_site import page

site = Path("site")
(site / "index.html").write_text(page("Home", (site / "homepage.html").read_text()))
PY
```

For new compatibility results, generate and review a fresh export under
`artifacts/website/` before publishing the rolling update. Commit the reviewed
pages and redacted logs together so each Git revision retains the evidence it
links to. Use only the release runs for the revision 1 matrix. The
[export and publication guide](../docs/COMPATIBILITY-TESTING.md#build-the-public-compatibility-page)
has the refresh commands and instructions for publishing `site/` to S3.
