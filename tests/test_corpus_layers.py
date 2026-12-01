from modules.datasets.corpus_layers import build_layer_counts


def test_layer_counts_nonempty_strict():
    rows = [
        {
            "id": "x1",
            "titulo": "Sabesp lucra",
            "noticia": "A Sabesp reportou lucro no trimestre.",
            "fonte": "Test",
            "url": "https://example.com/a",
            "data": "2023-01-01",
        }
    ]
    counts = build_layer_counts(rows, blocks_only=frozenset(), holdout=frozenset())
    assert counts.n_strict == 1
    assert counts.n_annotation_population <= counts.n_entity_eligible