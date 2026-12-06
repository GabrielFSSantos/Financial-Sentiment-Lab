"""Métricas editoriais — casos sintéticos."""

from modules.scrapers.benchmark.editorial_metrics import token_multiset_prf, token_set_prf


def test_negation_loss_lowers_recall() -> None:
    ref = "a privatização não foi aprovada em 2024"
    hyp = "a privatização foi aprovada em 2024"
    s_set = token_set_prf(ref, hyp)
    assert s_set.recall is not None and s_set.recall < 1.0


def test_number_loss_detected() -> None:
    ref = "receita de 12 bilhões no trimestre"
    hyp = "receita no trimestre"
    s = token_multiset_prf(ref, hyp)
    assert s.recall is not None and s.recall < 1.0


def test_repetition_in_hypothesis_hurts_multiset_precision() -> None:
    ref = "Sabesp investe em saneamento"
    hyp = "Sabesp Sabesp Sabesp investe em saneamento"
    s = token_multiset_prf(ref, hyp)
    assert s.precision is not None and s.precision < 1.0