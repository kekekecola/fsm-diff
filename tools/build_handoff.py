"""Build a private, reproducible handoff from committed sources and local batches."""
import argparse
from email.parser import BytesParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

from fsm_diff.demo import build_demo

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def wheels(folder):
    pins = set((ROOT / "requirements.txt").read_text(encoding="utf-8").lower().splitlines())
    selected = []
    for pkg in sorted(folder.glob("*.whl")):
        with ZipFile(pkg) as wheel:
            meta = next(x for x in wheel.namelist() if x.endswith(".dist-info/METADATA"))
            headers = BytesParser().parsebytes(wheel.read(meta), headersonly=True)
            pin = (headers["Name"] + "==" + headers["Version"]).lower()
            if pin in pins:
                pins.remove(pin)
                selected.append(pkg)
    if pins:
        raise ValueError(f"Missing offline dependencies: {sorted(pins)}")
    return selected


def assemble(dest: Path, wheel_dir: Path):
    if git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Commit tracked changes before exporting")
    commit = git("rev-parse", "HEAD").decode().strip()
    content = {}
    sources = ["fsm_diff", "tests", "examples", "evidence", "tools", "check.cmd",
               "requirements.txt", "pyproject.toml", "README.md", "PLAN.md", ".gitignore",
               ".gitattributes", "LICENSE", "开始使用.txt"]
    with ZipFile(BytesIO(git("archive", "--format=zip", commit, "--", *sources))) as code:
        for item in code.namelist():
            if not item.endswith("/"):
                content[item] = code.read(item)
    for pkg in wheels(wheel_dir):
        content["wheels/" + pkg.name] = pkg.read_bytes()
    with TemporaryDirectory() as tmp:
        page = build_demo(ROOT / "runs", Path(tmp) / "demo.html")
        content["状态机差分回放.html"] = page.read_bytes()
    for group in ("baseline", "shared"):
        folder = ROOT / "runs" / group
        summary = json.loads((folder / "summary.json").read_bytes())
        if json.loads(content[f"evidence/{group}/summary.json"]) != summary:
            raise ValueError(f"Summary differs from committed evidence for {group}")
        cfg = summary["config"]
        names = ["summary.json", "settings.json"]
        names.extend(f"{s}-{m}.json" for s in range(cfg["start"], cfg["start"] + cfg["graphs"])
                     for m in ("random", "z3"))
        names.extend(f"reduced-{m}.json" for m in summary["samples"])
        for name in names:
            content[f"runs/{group}/{name}"] = (folder / name).read_bytes()

    manifest = {"revision": commit, "sha256": {name: sha256(data).hexdigest()
                                             for name, data in sorted(content.items())}}
    content["manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=2).encode()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(dest, "x", compression=ZIP_DEFLATED) as out:
        for name, data in sorted(content.items()):
            out.writestr("fsm-diff/" + name, data)
    with ZipFile(dest) as bundle:
        if bundle.testzip() is not None:
            raise ValueError("Archive integrity check failed")
    print(f"{len(content)} files, {sha256(dest.read_bytes()).hexdigest()}  {dest.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--wheels", type=Path, default=ROOT / ".venv" / "wheels")
    args = parser.parse_args()
    assemble(args.out, args.wheels)
