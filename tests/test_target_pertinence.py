"""Pertinência Sabesp — regras de triagem automatizada."""

from modules.scrapers.campaign.target_pertinence import classify_campaign_row


def test_sbsp3_em_lista_ibovespa_incidental() -> None:
    body = (
        "Composição do Ibovespa: PETR4, VALE3, SBSP3 e ITUB4 subiram no pregão."
    )
    out = classify_campaign_row(empresa="Outro", body=body)
    assert out["pertinence_disposition"] == "incidental_mention"
    assert out["target_view_eligible"] == "false"


def test_sabesp_ultimo_paragrafo_substantiva() -> None:
    body = "Mercado fechou em alta. A Sabesp anunciou obras de manutenção na rede."
    out = classify_campaign_row(empresa="Sabesp", body=body)
    assert out["pertinence_disposition"] == "target_substantive"


def test_outra_concessionaria_sem_sabesp() -> None:
    body = "Copasa registrou lucro no trimestre."
    out = classify_campaign_row(empresa="Copasa", body=body)
    assert out["pertinence_disposition"] == "other_entity_primary"


def test_sbsp3_corpo_sem_substantivo_revisao() -> None:
    out = classify_campaign_row(empresa="Outro", body="Papel SBSP3 fechou estável no pregão.")
    assert out["pertinence_disposition"] == "inconclusive"
    assert out["target_view_eligible"] == "false"