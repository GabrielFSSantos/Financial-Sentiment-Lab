from modules.datasets.matrix_validation import validate_matrix_run


def test_matrix_sabesp_validation_complete() -> None:
    report = validate_matrix_run(
        campaign_id="sabesp_scraper_validation",
        run_id="sabesp_validation_20261201",
    )
    assert report["matrix_complete"] is True
    assert report["expected_cells"] == 120
    assert report["missing_cells_count"] == 0
    assert report["matrix_summary_sha256"]
    assert report["by_site_added_rows"]["exame"]["added_rows"] == 1