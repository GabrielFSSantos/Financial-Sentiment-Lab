"""Identidade de arquivos MZIQ — regressões."""

from modules.scrapers.core.mziq_ri import (
    parse_mziq_download_url,
    resolve_file_identity,
)

_COMPANY = "9e47ee51-f833-4a23-af98-2bac9e54e0b3"
_FILE_A = "e733c17c-4713-cf96-e581-b72d86978fc1"
_FILE_B = "a1111111-4713-cf96-e581-b72d86978fc1"


def test_parse_file_id_with_origin_query() -> None:
    url = (
        f"https://api.mziq.com/mzfilemanager/v2/d/{_COMPANY}/{_FILE_A}?origin=2"
    )
    company, file_id, _version = parse_mziq_download_url(
        url, expected_company_id=_COMPANY
    )
    assert company == _COMPANY
    assert file_id == _FILE_A


def test_two_distinct_files_same_company() -> None:
    url_a = f"https://api.mziq.com/mzfilemanager/v2/d/{_COMPANY}/{_FILE_A}?origin=2"
    url_b = f"https://api.mziq.com/mzfilemanager/v2/d/{_COMPANY}/{_FILE_B}"
    _, id_a, _ = parse_mziq_download_url(url_a, expected_company_id=_COMPANY)
    _, id_b, _ = parse_mziq_download_url(url_b, expected_company_id=_COMPANY)
    assert id_a != id_b
    assert id_a == _FILE_A
    assert id_b == _FILE_B


def test_api_meta_priority_over_url() -> None:
    meta = {"file_id": _FILE_B, "link_url": f"https://x/v2/d/{_COMPANY}/{_FILE_A}"}
    file_id, _, _, source = resolve_file_identity(
        meta=meta,
        download_url=str(meta["link_url"]),
        company_id=_COMPANY,
    )
    assert file_id == _FILE_B.lower()
    assert source == "api_meta"


def test_fragment_version_hint() -> None:
    url = f"https://cdn.example/v2/d/{_COMPANY}/{_FILE_A}#rev2"
    _, file_id, version = parse_mziq_download_url(url, expected_company_id=_COMPANY)
    assert file_id == _FILE_A
    assert version == "rev2"