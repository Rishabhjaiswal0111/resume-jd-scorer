"""A student's resume library: PDF only, every unusable file refused in words a student can
act on, a preview of what we read, and removing one. Real Postgres, real PDFs."""

from pathlib import Path
from typing import Any

import httpx
import pytest
from httpx import AsyncClient

from tests.integration.test_openings_api import ok
from tests.integration.test_plans_and_limits import error, student
from tests.integration.test_prep_api import Env
from tests.integration.test_prep_api import env as env

pytestmark = pytest.mark.integration
PDFS = Path(__file__).parents[1] / "fixtures" / "pdfs"


async def upload(http: AsyncClient, name: str, data: bytes, **form: Any) -> httpx.Response:
    files = {"resume": (name, data, "application/pdf")}
    return await http.post(
        "/api/v1/me/resumes", files=files, data={"make_default": "false", **form}
    )


@pytest.mark.parametrize(
    ("name", "data", "status", "code", "says"),
    [
        ("empty.pdf", b"", 422, "PDF_UNREADABLE", "This file is empty"),
        ("resume.docx", b"PK\x03\x04 a Word file", 422, "PDF_UNREADABLE", "only take PDF"),
        ("named.pdf", b"John Doe, resume", 422, "PDF_UNREADABLE", "only take PDF"),
        ("corrupt.pdf", (PDFS / "corrupt.pdf").read_bytes(), 422, "PDF_UNREADABLE", "damaged"),
        (
            "truncated.pdf",
            (PDFS / "resume_single.pdf").read_bytes()[:1200],
            422,
            "PDF_UNREADABLE",
            "damaged",
        ),
        ("locked.pdf", (PDFS / "encrypted.pdf").read_bytes(), 422, "PDF_UNREADABLE", "password"),
        ("scan.pdf", (PDFS / "scanned_resume.pdf").read_bytes(), 422, "PDF_SCANNED", "a scan"),
        ("huge.pdf", b"%PDF-1.4\n" + b"0" * (10 * 1024 * 1024), 413, "PDF_TOO_LARGE", "10 MB"),
    ],
)
async def test_unusable_files_are_refused_in_plain_words(
    env: Env, name: str, data: bytes, status: int, code: str, says: str
) -> None:
    async with student(env, "Asha") as http:
        body = error(await upload(http, name, data), status, code)
        assert says in body["message"]
        assert ok(await http.get("/api/v1/me/resumes")) == []  # nothing was kept


async def test_too_many_pages(env: Env) -> None:
    before = env.db.settings.max_pdf_pages
    env.db.settings.max_pdf_pages = 1  # the multipage fixture has 2+ pages
    try:
        async with student(env, "Asha") as http:
            body = error(
                await upload(http, "cv.pdf", (PDFS / "resume_multipage.pdf").read_bytes()),
                413,
                "PDF_TOO_LARGE",
            )
            assert "A resume can have at most 1" in body["message"]
    finally:
        env.db.settings.max_pdf_pages = before


async def test_preview_duplicate_and_remove(env: Env) -> None:
    one = (PDFS / "resume_single.pdf").read_bytes()
    two = (PDFS / "resume_two_column.pdf").read_bytes()
    async with student(env, "Asha") as asha, student(env, "Bina") as bina:
        first = ok(await upload(asha, "asha.pdf", one), 201)
        assert first["is_default"]
        again = ok(await upload(asha, "asha.pdf", one), 201)
        assert again["id"] == first["id"]  # the same file: still one entry
        second = ok(await upload(asha, "asha_v2.pdf", two), 201)
        assert len(ok(await asha.get("/api/v1/me/resumes"))) == 2

        preview = ok(await asha.get(f"/api/v1/me/resumes/{second['id']}"))
        assert preview["filename"] == "asha_v2.pdf" and preview["page_count"] >= 1
        assert len(preview["text"]) > 100
        pdf = await asha.get(f"/api/v1/me/resumes/{second['id']}/file")
        assert pdf.status_code == 200 and pdf.content == two
        assert pdf.headers["content-type"] == "application/pdf"
        assert pdf.headers["content-disposition"].startswith("inline")

        # Not anyone else's.
        for path in ("", "/file"):
            res = await bina.get(f"/api/v1/me/resumes/{second['id']}{path}")
            assert res.status_code == 404
        assert (await bina.delete(f"/api/v1/me/resumes/{second['id']}")).status_code == 404

        # The default stays until another is the default.
        body = error(
            await asha.delete(f"/api/v1/me/resumes/{first['id']}"), 422, "VALIDATION_FAILED"
        )
        assert "default" in body["message"]
        left = ok(await asha.delete(f"/api/v1/me/resumes/{second['id']}"))
        assert [r["id"] for r in left] == [first["id"]]
        assert (await asha.get(f"/api/v1/me/resumes/{second['id']}")).status_code == 404
