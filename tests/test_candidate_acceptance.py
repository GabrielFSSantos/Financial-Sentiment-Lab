from modules.datasets.candidate_acceptance import audit_candidate_build, build_acceptance_report


def test_final_exec_acceptance() -> None:
    report = build_acceptance_report(build_id="20261202_final_exec")
    assert report["matrix_recollect"]["matrix_complete"] is True
    assert report["matrix_recollect"]["physical_matches_sum_all_attempts"] is True
    assert report["candidate_build"]["counts"]["consolidated"] == 576
    assert report["candidate_build"]["counts"]["incremental"] == 75
    assert report["ok"] is True