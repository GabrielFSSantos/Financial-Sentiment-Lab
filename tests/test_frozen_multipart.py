import hashlib
import sys
from pathlib import Path

FORMATION_RT = Path.home() / "GitHub/Workspaces/projects/financial-sentiment-lab/harness/stages/formation/deliverables/rotulacao_sheets"
sys.path.insert(0, str(FORMATION_RT))

from lib.frozen_text import (  # noqa: E402
    build_noticia_part_rows,
    reconstruct_body_from_parts,
    split_body_parts,
)


def test_multipart_reconstructs_body():
    body = "A" * 60_000
    parts = split_body_parts(body, chunk=20_000)
    assert len(parts) == 3
    rows = build_noticia_part_rows(
        {"id": "infomoney_test", "titulo": "T", "noticia": body, "fonte": "Info", "data": "2022-05-06", "url": "u"},
        corpus_version="v",
    )
    rebuilt = reconstruct_body_from_parts(rows)
    assert rebuilt == body
    assert rows[0]["texto_truncado"] == "nao"
    assert hashlib.sha256(rebuilt.encode()).hexdigest() == rows[0]["published_text_sha256"]