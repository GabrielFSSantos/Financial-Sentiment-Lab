import json
from pathlib import Path

from modules.scrapers.cli.matrix_run import load_completed_cells


def test_load_completed_cells_ok_only(tmp_path: Path) -> None:
    p = tmp_path / "attempts.jsonl"
    p.write_text(
        "\n".join(
            [
                json.dumps({"site": "a", "since": "2022-01-01", "until": "2022-01-31", "status": "ok"}),
                json.dumps({"site": "a", "since": "2022-02-01", "until": "2022-02-28", "status": "error"}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    done = load_completed_cells(p)
    assert done == {("a", "2022-01-01", "2022-01-31")}