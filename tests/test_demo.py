import json
import re

import pytest

from fsm_diff.__main__ import main
from fsm_diff.experiment import run


def test_player_uses_only_recorded_steps(tmp_path):
    for name in ("baseline", "shared"):
        run(tmp_path / name, start=101, graphs=1, steps=48, bound=8, shared=name == "shared")
    page = tmp_path / "viewer.html"
    args = ["demo", "--runs", str(tmp_path), "--out", str(page)]
    assert main(args) == 0
    text = page.read_text(encoding="utf-8")
    data = json.loads(re.search(r'id="data">(.+?)</script>', text).group(1))
    assert "__RUN_DATA__" not in text
    assert "https://" not in text
    assert set(data["reduced"]) == {"random", "z3"}
    for group in ("baseline", "shared"):
        for name, sequence in data[group]["cases"].items():
            item = json.loads((tmp_path / group / (name + ".json")).read_text(encoding="utf-8"))
            assert len(sequence["frames"]) == len(item["trace"])
            for frame, row in zip(sequence["frames"], item["trace"]):
                assert frame[:4] == [row["source"], row["step"]["event"], row["step"]["x"],
                                      row["step"]["y"]]
                actual = [row["expected"], row["observed"]["python-statemachine"],
                          row["observed"]["transitions"]]
                assert frame[5] == [[v["enabled"], v["branch"], v["state"]] for v in actual]
    assert data["reduced"]["z3"]["frames"][0][4] == [[0, True, True, False]]
    with pytest.raises(SystemExit) as exc:
        main(args)
    assert exc.value.code == 2
