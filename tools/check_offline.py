"""Offline validation for an extracted Windows handoff. Standard library only."""
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]


def check_files(root):
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if not manifest["sha256"]:
        raise ValueError("Empty package manifest")
    for name, expected in manifest["sha256"].items():
        file = (root / name).resolve()
        if not file.is_relative_to(root) or not file.is_file():
            raise ValueError(f"文件缺失或路径错误 — {name}")
        if hashlib.sha256(file.read_bytes()).hexdigest() != expected:
            raise ValueError(f"文件与打包时不一致 — {name}")
    return len(manifest["sha256"])


def check():
    if (sys.version_info[:2] != (3, 11) or sys.platform != "win32"
            or platform.python_implementation() != "CPython"
            or sys.maxsize < 2**32 or platform.machine().lower() not in ("amd64", "x86_64")):
        raise ValueError("本离线包需要 Windows x64 和 64 位 CPython 3.11。")
    print("[1/5] 核对交接包中每个文件的 SHA-256", flush=True)
    print(f"已核对 {check_files(ROOT)} 个文件。", flush=True)
    env = os.environ.copy()
    env.update(PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1", PYTHONUTF8="1",
               PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1")
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)
    env.pop("PYTEST_ADDOPTS", None)
    with TemporaryDirectory(prefix="fsm-check-") as temp:
        temp = Path(temp)
        env["HYPOTHESIS_STORAGE_DIRECTORY"] = str(temp / "hypothesis")
        env["COVERAGE_FILE"] = str(temp / ".coverage")
        venv = temp / "env"
        py = venv / "Scripts" / "python.exe"

        def call(*args):
            subprocess.run([str(py), "-m", *args], cwd=ROOT, env=env, check=True)

        print("[2/5] 创建独立临时环境，使用包内依赖离线安装", flush=True)
        subprocess.run([sys.executable, "-m", "venv", str(venv)], env=env, check=True)
        call("pip", "--isolated", "--disable-pip-version-check", "install", "--quiet",
             "--no-index", "--only-binary=:all:", "--find-links", str(ROOT / "wheels"),
             "-r", "requirements.txt")
        call("pip", "--isolated", "--disable-pip-version-check", "check")
        print("[3/5] 运行测试。xfail 标记保留的上游行为差异。", flush=True)
        call("coverage", "run", "-m", "pytest", "-q", "-p", "no:cacheprovider")
        call("coverage", "report")
        for i, (group, label) in enumerate((("baseline", "普通组"), ("shared", "同名条件组")), 4):
            print(f"[{i}/5] {label} · 按种子重新生成输入、回放并穷举核验", flush=True)
            call("fsm_diff", "verify", "runs/" + group, "--regenerate")
    print("核验通过。记录中的差异已复现，临时环境已清理。", flush=True)


if __name__ == "__main__":
    try:
        check()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as err:
        print(f"核验未完成 — {err}", file=sys.stderr)
        raise SystemExit(1)
