from modules.datasets.document_views import DocumentView, classify_document_view


def test_institutional_corporate_ri():
    v = classify_document_view(fonte="Sabesp RI", url="https://ri.sabesp.com.br/...")
    assert v == DocumentView.INSTITUTIONAL_CORPORATE


def test_journalistic_default():
    v = classify_document_view(fonte="Agência Brasil", url="https://agenciabrasil.ebc.com.br/...")
    assert v == DocumentView.JOURNALISTIC_CORE


def test_quarantine_flag():
    v = classify_document_view(fonte="Exame", extraction_failed=True)
    assert v == DocumentView.QUARANTINE