"""Evidência individual jornalística."""

from modules.datasets.p8_journalistic_evidence import (
    lookup_url_attempt,
    structural_status_for_journalistic_row,
)


def test_url_outcome_eligible_infomoney_q2_sample() -> None:
    attempt = lookup_url_attempt(
        campaign_id="sabesp_expansao_2026",
        run_id="wave_b_backlog_infomoney_2023q2_20261206",
        record_id="infomoney_22198e2f09a9",
        url=None,
    )
    assert attempt is not None
    assert attempt.get("outcome") == "eligible"
    structural, link = structural_status_for_journalistic_row(
        campaign_id="sabesp_expansao_2026",
        run_id="wave_b_backlog_infomoney_2023q2_20261206",
        source="infomoney",
        row_date_raw="2023-04-15",
        body="texto de teste com Sabesp.",
        record_id="infomoney_22198e2f09a9",
        url=str(attempt.get("url")),
    )
    assert structural == "journalistic_window_evidence_ok"
    assert link == "url_outcome_eligible"