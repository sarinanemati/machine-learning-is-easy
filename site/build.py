"""Build the course site into _site/.  Usage: python site/build.py"""
import shutil
import subprocess
import tempfile
from pathlib import Path

import markdown
import nbformat
import yaml
from jinja2 import Environment, FileSystemLoader, select_autoescape
from nbconvert import HTMLExporter

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
OUT = ROOT / "_site"

cfg = yaml.safe_load((SITE / "config.yml").read_text(encoding="utf-8"))
env = Environment(loader=FileSystemLoader(SITE / "templates"),
                  autoescape=select_autoescape(["html"]))
md = lambda text: markdown.markdown(text or "", extensions=["fenced_code", "tables"])

episodes = cfg["episodes"]
for i, ep in enumerate(episodes, 1):
    ep["number"] = i
    ep.setdefault("status", "published")
    ep["description_html"] = md((ep.get("project") or {}).get("description"))
    nb = ep.get("notebook")
    ep["notebook_url"] = f'{cfg["repo"]}/blob/{cfg["branch"]}/{nb}'.replace(" ", "%20") if nb else None
    ep["colab_url"] = (
        f'https://colab.research.google.com/github/{cfg["repo"].split("github.com/")[1]}/blob/{cfg["branch"]}/{nb}'
        .replace(" ", "%20") if nb else None)

if OUT.exists():
    shutil.rmtree(OUT)
OUT.mkdir()
shutil.copytree(SITE / "static", OUT / "static")
(OUT / ".nojekyll").touch()

exporter = HTMLExporter(template_name="lab")
exporter.exclude_output_prompt = True


def render(template, path, root, **ctx):
    target = OUT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(env.get_template(template).render(site=cfg, root=root, **ctx), encoding="utf-8")


render("index.html", "index.html", "", episodes=episodes, title=cfg["title"])

def add_slides(ep):
    """Copy the .pptx into the site and convert it to PDF (needs LibreOffice) for in-page viewing."""
    src = ROOT / ep["slides"]
    if not src.exists():
        raise SystemExit(f'Slides not found: {ep["slides"]} (episode "{ep["slug"]}")')
    dest = OUT / "episodes" / ep["slug"]
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy(src, dest / "slides.pptx")
    ep["has_slides_pdf"] = False
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        print(f'  ! LibreOffice not found: "{ep["slug"]}" gets a download link only')
        return
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", tmp, str(src)],
                       check=True, capture_output=True, timeout=300)
        shutil.copy(Path(tmp) / (src.stem + ".pdf"), dest / "slides.pdf")
    ep["has_slides_pdf"] = True


for i, ep in enumerate(episodes):
    if ep.get("slides"):
        add_slides(ep)
    has_notebook = False
    if ep.get("notebook"):
        src = ROOT / ep["notebook"]
        if not src.exists():
            raise SystemExit(f'Notebook not found: {ep["notebook"]} (episode "{ep["slug"]}")')
        body, _ = exporter.from_notebook_node(nbformat.read(src, as_version=4))
        out = OUT / "episodes" / ep["slug"] / "notebook.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(body, encoding="utf-8")
        has_notebook = True
    render("episode.html", f'episodes/{ep["slug"]}/index.html', "../../",
           ep=ep, has_notebook=has_notebook,
           prev=episodes[i - 1] if i > 0 else None,
           next=episodes[i + 1] if i + 1 < len(episodes) else None,
           title=f'{ep["number"]}. {ep["title"]} | {cfg["title"]}')

print(f"Built {len(episodes)} episode pages into {OUT}")
