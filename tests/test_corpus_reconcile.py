from modules.datasets.corpus_reconcile import (
    DocumentRelation,
    build_reconcile_inventory,
    compare_url_sets,
    content_fingerprint,
    reconcile_documents,
)


def test_same_url_changed_vs_same_body() -> None:
    hist = [
        {"url": "https://exemplo.com/a", "titulo": "T", "noticia": "T", "id": "h1"},
    ]
    rec = [
        {
            "url": "https://exemplo.com/a",
            "titulo": "T",
            "noticia": "Corpo completo da matéria.",
            "id": "r1",
        },
    ]
    doc = reconcile_documents(hist, rec)
    assert doc.by_relation.get(DocumentRelation.SAME_URL_INCOMPLETE_HIST.value) == 1

    hist2 = [
        {"url": "https://exemplo.com/b", "titulo": "T", "noticia": "Corpo", "id": "h2"},
    ]
    rec2 = [{"url": "https://exemplo.com/b", "titulo": "T", "noticia": "Corpo", "id": "r2"}]
    doc2 = reconcile_documents(hist2, rec2)
    assert doc2.by_relation.get(DocumentRelation.SAME_URL_SAME_BODY.value) == 1


def test_compare_url_sets_counts() -> None:
    h = [{"url": "https://a.com/1"}]
    r = [{"url": "https://a.com/1"}, {"url": "https://b.com/2"}]
    s = compare_url_sets(h, r)
    assert s.n_url_intersection == 1
    assert s.n_recollect_only == 1


def test_inventory_lists_all_urls() -> None:
    hist = [{"url": "https://exemplo.com/a", "titulo": "T", "noticia": "Corpo", "id": "h1"}]
    rec = [{"url": "https://exemplo.com/b", "titulo": "T2", "noticia": "Corpo2", "id": "r1"}]
    inv = build_reconcile_inventory(hist, rec)
    assert inv["n_decisions"] == 2


def test_content_fingerprint_stable() -> None:
    row = {"titulo": "X", "noticia": "Y"}
    assert content_fingerprint(row) == content_fingerprint(dict(row))