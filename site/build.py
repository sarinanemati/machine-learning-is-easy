"""Build the course site into _site/. Usage: python site/build.py"""
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlparse

import markdown
import nbformat
import yaml
from jinja2 import Environment, FileSystemLoader, select_autoescape
from nbconvert import HTMLExporter

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
OUT = ROOT / "_site"

cfg = yaml.safe_load((SITE / "config.yml").read_text(encoding="utf-8"))
env = Environment(
    loader=FileSystemLoader(SITE / "templates"),
    autoescape=select_autoescape(["html"]),
)
md = lambda text: markdown.markdown(
    text or "", extensions=["fenced_code", "tables"]
)

REPO = cfg["repo"].rstrip("/")
BRANCH = cfg["branch"]


def resolve_notebook(value, slug):
    """
    Accept a repository-relative file/folder path or a GitHub tree/blob URL.
    If a folder is supplied, use its only .ipynb file (including subfolders).
    """
    if not value:
        return None

    raw = str(value).strip()
    parsed = urlparse(raw)

    if parsed.scheme in ("http", "https") and parsed.netloc.lower() in (
        "github.com", "www.github.com"
    ):
        parts = [unquote(part) for part in parsed.path.strip("/").split("/") if part]
        if len(parts) < 4 or parts[0] != REPO.split("github.com/")[-1].split("/")[0]:
            # Validate the full owner/repository path below instead of guessing.
            expected = REPO.split("github.com/")[-1].strip("/").split("/")
            if parts[:2] != expected:
                raise SystemExit(
                    f'Notebook URL for "{slug}" is not inside {REPO}: {raw}'
                )
        expected = REPO.split("github.com/")[-1].strip("/").split("/")
        if parts[:2] != expected:
            raise SystemExit(
                f'Notebook URL for "{slug}" is not inside {REPO}: {raw}'
            )
        if len(parts) >= 4 and parts[2] in ("tree", "blob"):
            if parts[3] != BRANCH:
                raise SystemExit(
                    f'Notebook URL for "{slug}" uses branch "{parts[3]}"; '
                    f'expected "{BRANCH}".'
                )
            relative = Path(*parts[4:])
        else:
            raise SystemExit(
                f'Cannot understand GitHub Notebook URL for "{slug}": {raw}'
            )
    else:
        relative = Path(raw)

    if relative.is_absolute() or ".." in relative.parts:
        raise SystemExit(f'Invalid Notebook path for "{slug}": {raw}')

    candidate = (ROOT / relative).resolve()
    root_resolved = ROOT.resolve()
    if candidate != root_resolved and root_resolved not in candidate.parents:
        raise SystemExit(f'Notebook path for "{slug}" escapes the repository.')

    if candidate.is_file():
        if candidate.suffix.lower() != ".ipynb":
            raise SystemExit(
                f'Notebook path for "{slug}" is not an .ipynb file: {relative}'
            )
        return candidate

    if candidate.is_dir():
        matches = sorted(candidate.rglob("*.ipynb"))
        if len(matches) == 1:
            return matches[0]
        if not matches:
            raise SystemExit(
                f'No .ipynb file found in "{relative}" '
                f'(episode "{slug}"). Add a notebook or set notebook: null.'
            )
        names = "\n  - ".join(
            p.relative_to(ROOT).as_posix() for p in matches
        )
        raise SystemExit(
            f'More than one Notebook found for episode "{slug}" in "{relative}". '
            f'Set notebook to one exact file path:\n  - {names}'
        )

    raise SystemExit(
        f'Notebook path not found: "{relative}" (episode "{slug}"). '
        f'Check the folder/file name in config.yml.'
    )


episodes = cfg["episodes"]
resolved_notebooks = {}

for i, ep in enumerate(episodes, 1):
    ep["number"] = i
    ep.setdefault("status", "published")
    ep["description_html"] = md((ep.get("project") or {}).get("description"))

    notebook_path = resolve_notebook(ep.get("notebook"), ep["slug"])
    resolved_notebooks[ep["slug"]] = notebook_path

    if notebook_path:
        relative = notebook_path.relative_to(ROOT).as_posix()
        encoded = relative.replace(" ", "%20")
        ep["notebook_url"] = f"{REPO}/blob/{BRANCH}/{encoded}"
        repo_path = REPO.split("github.com/")[-1]
        ep["colab_url"] = (
            f"https://colab.research.google.com/github/"
            f"{repo_path}/blob/{BRANCH}/{encoded}"
        )
    else:
        ep["notebook_url"] = None
        ep["colab_url"] = None

if OUT.exists():
    shutil.rmtree(OUT)
OUT.mkdir(parents=True)
shutil.copytree(SITE / "static", OUT / "static")
(OUT / ".nojekyll").touch()

exporter = HTMLExporter(template_name="lab")
exporter.exclude_output_prompt = True


def render(template, path, root, **ctx):
    target = OUT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        env.get_template(template).render(site=cfg, root=root, **ctx),
        encoding="utf-8",
    )


render("index.html", "index.html", "", episodes=episodes, title=cfg["title"])


def add_slides(ep):
    """Copy the PowerPoint and convert it to PDF when LibreOffice is available."""
    src = ROOT / ep["slides"]
    if not src.is_file():
        raise SystemExit(
            f'Slides not found: {ep["slides"]} (episode "{ep["slug"]}")'
        )

    dest = OUT / "episodes" / ep["slug"]
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest / "slides.pptx")
    ep["has_slides_pdf"] = False

    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        print(
            f'  ! LibreOffice not found: "{ep["slug"]}" '
            "gets a download link only"
        )
        return

    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            [
                soffice,
                "--headless",
                "--convert-to",
                "pdf",
                "--outdir",
                tmp,
                str(src),
            ],
            check=True,
            capture_output=True,
            timeout=300,
        )
        pdf_path = Path(tmp) / (src.stem + ".pdf")
        if not pdf_path.is_file():
            raise SystemExit(
                f'PDF conversion did not create an output for "{ep["slug"]}".'
            )
        shutil.copy2(pdf_path, dest / "slides.pdf")

    ep["has_slides_pdf"] = True


for i, ep in enumerate(episodes):
    if ep.get("slides"):
        add_slides(ep)

    notebook_path = resolved_notebooks[ep["slug"]]
    has_notebook = notebook_path is not None

    if has_notebook:
        body, _ = exporter.from_notebook_node(
            nbformat.read(notebook_path, as_version=4)
        )
        out = OUT / "episodes" / ep["slug"] / "notebook.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(body, encoding="utf-8")

    render(
        "episode.html",
        f'episodes/{ep["slug"]}/index.html',
        "../../",
        ep=ep,
        has_notebook=has_notebook,
        prev=episodes[i - 1] if i > 0 else None,
        next=episodes[i + 1] if i + 1 < len(episodes) else None,
        title=f'{ep["number"]}. {ep["title"]} | {cfg["title"]}',
    )

print(f"Built {len(episodes)} episode pages into {OUT}")
