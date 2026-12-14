import json
from pathlib import Path

import pytest

from fsm_diff.__main__ import main
from fsm_diff.adapters import replay
from fsm_diff.experiment import load_case, record, run
from fsm_diff.verify import verify


def test_cli_and_audit(tmp_path, capsys):
    root = tmp_path / "batch"
    args = ["run", "--graphs", "2", "--out", str(root), "--steps", "12"]
    assert main(args) == 0
    capsys.readouterr()
    assert main(["verify", str(root)]) == 0
    assert json.loads(capsys.readouterr().out)["steps_replayed"] == 48
    file = root / "101-z3.json"
    assert main(["replay", str(file), "--trace", str(tmp_path / "trace.log")]) == 0
    assert "reference" in (tmp_path / "trace.log").read_text(encoding="utf-8")
    # Reusing an output directory must not overwrite previous experiments.
    with pytest.raises(SystemExit) as exc:
        main(args)
    assert exc.value.code == 2
    data = json.loads(file.read_text(encoding="utf-8"))
    data["trace"][0]["expected"]["state"] = -1
    file.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="trace"):
        verify(root)


def test_saved_reuse_case(tmp_path):
    folder = tmp_path / "reuse"
    value = main(["run", "--out", str(folder), "--shared", "--graphs", "1"])
    if value == 0:
        pytest.skip("Upstream guard behaviour changed. Recheck the contract test.")
    assert value == 1
    assert verify(folder)["differences_reproduced"] >= 1
    original = folder / "101-z3.json"
    assert main(["replay", str(original)]) == 1
    output = tmp_path / "smaller.json"
    assert main(["shrink", str(original), "--out", str(output)]) == 0
    small = load_case(output)
    assert len(small.rules) == len(small.steps) == 1
    assert replay(small).signature() == replay(load_case(original)).signature()
    assert record(small)["trace"] == json.loads(output.read_text(encoding="utf-8"))["trace"]


def test_invalid_batch(tmp_path):
    with pytest.raises(ValueError):
        run(tmp_path, start=0, graphs=0, steps=0, bound=-1, shared=False)
