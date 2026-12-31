import hashlib
import io
import json
import zipfile

import pytest
import requests

from bakken_production.download import (
    DownloadError,
    Month,
    RateLimiter,
    download_month,
    main,
    months_between,
    validate_xlsx,
)


def workbook_bytes() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("xl/workbook.xml", "<workbook/>")
        archive.writestr("xl/worksheets/sheet1.xml", "<worksheet/>")
    return buffer.getvalue()


class FakeResponse:
    def __init__(self, status=200, body=b"", url="https://example.test/report"):
        self.status_code = status
        self.body = body
        self.url = url
        self.headers = {"Content-Type": "application/octet-stream"}
        self.closed = False

    def iter_content(self, chunk_size):
        for start in range(0, len(self.body), chunk_size):
            yield self.body[start : start + chunk_size]

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self, outcomes):
        self.outcomes = iter(outcomes)
        self.calls = []

    def get(self, url, *, stream, timeout):
        self.calls.append((url, stream, timeout))
        outcome = next(self.outcomes)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None


def test_month_range_crosses_year_and_rejects_reverse():
    assert list(months_between(Month.parse("2024-12"), Month.parse("2025-02"))) == [
        Month(2024, 12),
        Month(2025, 1),
        Month(2025, 2),
    ]
    with pytest.raises(ValueError):
        Month.parse("2025-13")
    with pytest.raises(ValueError):
        list(months_between(Month(2025, 2), Month(2025, 1)))


def test_download_preserves_bytes_and_records_provenance(tmp_path):
    body = workbook_bytes()
    response = FakeResponse(body=body)
    session = FakeSession([response])
    output = tmp_path / "raw"
    path = download_month(
        Month(2025, 1), output, session=session, limiter=RateLimiter(0)
    )
    assert path.read_bytes() == body
    assert session.calls == [
        ("https://www.dmr.nd.gov/oilgas/mpr/2025_01.xlsx", True, 30.0)
    ]
    metadata = json.loads((output / "2025_01.json").read_text())
    assert metadata["sha256"] == hashlib.sha256(body).hexdigest()
    assert metadata["size_bytes"] == len(body)
    assert metadata["source_url"] == session.calls[0][0]
    assert response.closed
    assert (
        download_month(Month(2025, 1), output, session=session, limiter=RateLimiter(0))
        == path
    )
    assert len(session.calls) == 1


def test_invalid_response_is_rejected_without_raw_file(tmp_path):
    with pytest.raises(DownloadError, match="Invalid XLSX"):
        download_month(
            Month(2025, 2),
            tmp_path,
            session=FakeSession([FakeResponse(body=b"html")]),
            limiter=RateLimiter(0),
        )
    assert list(tmp_path.iterdir()) == []


def test_invalid_existing_raw_file_is_not_overwritten(tmp_path):
    path = tmp_path / "2025_03.xlsx"
    path.write_bytes(b"original invalid data")
    with pytest.raises(DownloadError):
        download_month(
            Month(2025, 3),
            tmp_path,
            session=FakeSession([]),
            limiter=RateLimiter(0),
        )
    assert path.read_bytes() == b"original invalid data"


def test_retryable_http_and_network_errors(tmp_path):
    response = FakeResponse(status=503)
    session = FakeSession(
        [
            requests.ConnectionError("temporary"),
            response,
            FakeResponse(body=workbook_bytes()),
        ]
    )
    delays = []
    download_month(
        Month(2025, 1),
        tmp_path,
        session=session,
        limiter=RateLimiter(0),
        retries=2,
        backoff=0.5,
        sleep=delays.append,
    )
    assert len(session.calls) == 3
    assert delays == [0.5, 1.0]
    assert response.closed


def test_not_found_is_reported_without_retry(tmp_path):
    session = FakeSession([FakeResponse(status=404)])
    with pytest.raises(DownloadError, match="HTTP 404"):
        download_month(
            Month(2025, 1), tmp_path, session=session, limiter=RateLimiter(0)
        )
    assert len(session.calls) == 1


def test_rate_limiter_spaces_attempts():
    times = iter([0.0, 0.0, 0.25, 1.0])
    delays = []
    limiter = RateLimiter(1.0, clock=lambda: next(times), sleep=delays.append)
    limiter.wait()
    limiter.wait()
    assert delays == [0.75]


def test_validation_requires_workbook_members(tmp_path):
    path = tmp_path / "fake.xlsx"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("arbitrary.txt", "hello")
    with pytest.raises(DownloadError, match="Not an XLSX"):
        validate_xlsx(path)


def test_cli_records_unavailable_month(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "bakken_production.download.requests.Session",
        lambda: FakeSession([FakeResponse(status=404)]),
    )
    coverage = tmp_path / "coverage.json"
    assert (
        main(
            [
                "--start",
                "2015-01",
                "--end",
                "2015-01",
                "--output-dir",
                str(tmp_path / "raw"),
                "--results-json",
                str(coverage),
                "--retries",
                "0",
                "--min-interval",
                "0",
            ]
        )
        == 1
    )
    assert json.loads(coverage.read_text())["months"] == [
        {
            "month": "2015-01",
            "status": "unavailable",
            "error": "HTTP 404 for https://www.dmr.nd.gov/oilgas/mpr/2015_01.xlsx",
            "http_status": 404,
        }
    ]
