from modules.scrapers.schema.outcomes import ScrapeAttempt, ScrapeOutcome


def test_operational_vs_rejection():
    op = ScrapeAttempt("https://x", "valor", ScrapeOutcome.FETCH_ERROR)
    rej = ScrapeAttempt("https://x", "valor", ScrapeOutcome.QUALITY_REJECTED)
    assert op.is_operational_failure
    assert not rej.is_operational_failure
    assert rej.is_rejection