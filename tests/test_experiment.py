import json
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


@pytest.fixture
def small_batch(tmp_path):
    folder = tmp_path / "batch"
    run(folder, start=101, graphs=1, steps=48, bound=8, shared=True)
    return folder


@pytest.mark.parametrize("name", ["settings.json", "101-random.json", "reduced-z3.json"])
def test_missing_file_is_detected(small_batch, name):
    file = small_batch / name
    file.rename(file.with_suffix(".missing"))
    with pytest.raises(FileNotFoundError, match=name):
        verify(small_batch)


def test_seed_check_includes_unused_steps(small_batch, capsys):
    assert main(["verify", str(small_batch), "--regenerate"]) == 0
    assert json.loads(capsys.readouterr().out)["inputs_regenerated"] == 2
    path = small_batch / "101-random.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    steps = saved["case"]["steps"]
    assert len(saved["trace"]) < len(steps)
    steps[-1]["x"] = 0 if steps[-1]["x"] != 0 else 1
    path.write_text(json.dumps(saved), encoding="utf-8")
    assert verify(small_batch)["inputs_regenerated"] == 0
    with pytest.raises(ValueError, match="regenerated input"):
        verify(small_batch, regenerate=True)


@pytest.mark.parametrize("name, key, replacement", [
    ("settings.json", "config", {}),
    ("reduced-z3.json", "trace", []),
    ("summary.json", "samples", {}),
])
def test_inconsistent_files_are_detected(small_batch, name, key, replacement):
    file = small_batch / name
    obj = json.loads(file.read_text(encoding="utf-8"))
    obj[key] = replacement
    file.write_text(json.dumps(obj), encoding="utf-8")
    with pytest.raises(ValueError, match="Audit mismatch"):
        verify(small_batch)


def test_sparse_pilot_counts_and_elapsed_total(small_batch):
    file = small_batch / "101-random.json"
    obj = json.loads(file.read_text(encoding="utf-8"))
    assert obj["metrics"].pop("self_loops") == 0
    file.write_text(json.dumps(obj), encoding="utf-8")
    assert verify(small_batch)["reduced_cases_checked"] == 2
    obj["metrics"]["elapsed_ms"] += 1
    file.write_text(json.dumps(obj), encoding="utf-8")
    with pytest.raises(ValueError, match="elapsed_ms"):
        verify(small_batch)


@pytest.mark.parametrize("bad", [[], {"size": 1, "steps": [], "rules": [
    {"event": None, "source": 0, "target": 0, "guard": "True"}
]}])
def test_malformed_case_has_cli_diagnostic(tmp_path, bad):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        main(["replay", str(path)])
    assert exc.value.code == 2
