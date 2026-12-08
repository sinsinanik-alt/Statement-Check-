import os
import unittest
from unittest.mock import patch

from starlette.testclient import TestClient

from app.main import app
from app.parser import StatementParseError, parse_statement_pdf


def _escape_pdf_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_digital_pdf(pages_lines: list[list[str]]) -> bytes:
    """Build a minimal valid multi-page digital PDF with selectable text lines."""
    objects: list[bytes] = []

    # 1: Catalog, 2: Pages, 3: Font
    num_pages = len(pages_lines)
    page_ids = [4 + i * 2 for i in range(num_pages)]
    kids_str = " ".join(f"{pid} 0 R" for pid in page_ids)

    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{kids_str}] /Count {num_pages} >>".encode("ascii"))
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>")

    for i, lines in enumerate(pages_lines):
        page_id = 4 + i * 2
        content_id = page_id + 1
        stream_cmds = ["BT", "/F1 9 Tf"]
        y = 750
        for line in lines:
            stream_cmds.append(f"1 0 0 1 40 {y} Tm ({_escape_pdf_text(line)}) Tj")
            y -= 14
        stream_cmds.append("ET")
        stream_bytes = "\n".join(stream_cmds).encode("latin-1")

        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>".encode("ascii")
        )
        objects.append(
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        )

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode("ascii"))
        out.extend(obj)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


class TestParserAndApi(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_parse_digital_pdf_with_multiline_and_mismatch(self) -> None:
        pdf_bytes = _build_digital_pdf([
            [
                "Opening Balance: 0.00",
                "Date        Description          Amount      Balance",
                "2026-01-01  Opening Deposit      1000.00     1000.00",
                "2026-01-02  Coffee Shop          -12.50       987.50",
                "            Downtown Branch",
                "2026-01-03  Misread Row          -20.00       970.00",
                "Closing Balance: 970.00",
            ]
        ])
        result = parse_statement_pdf(pdf_bytes)
        self.assertEqual(len(result.rows), 3)
        self.assertIn("Downtown Branch", result.rows[1].description)
        self.assertEqual(result.mismatch_count, 1)
        self.assertTrue(result.rows[2].mismatch)

    def test_reject_scanned_or_empty_pdf(self) -> None:
        blank_pdf = _build_digital_pdf([[""]])
        with self.assertRaises(StatementParseError) as ctx:
            parse_statement_pdf(blank_pdf)
        self.assertIn("Scanned or image-only", str(ctx.exception))

    def test_reject_malformed_pdf(self) -> None:
        with self.assertRaises(StatementParseError):
            parse_statement_pdf(b"not a real pdf file")

    def test_api_index_parse_revalidate_and_export(self) -> None:
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("StatementCheck", home.text)

        pdf_bytes = _build_digital_pdf([
            [
                "Date        Description          Amount      Balance",
                "2026-01-01  Deposit              500.00      500.00",
                "2026-01-02  =FORMULA             -50.00      440.00",
            ]
        ])
        res = self.client.post(
            "/api/parse",
            files={"file": ("statement.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["mismatch_count"], 1)

        # Fix debit 50.00 -> 60.00 and revalidate
        data["rows"][1]["debit"] = "60.00"
        reval = self.client.post("/api/revalidate", json=data)
        self.assertEqual(reval.status_code, 200)
        fixed = reval.json()
        self.assertEqual(fixed["mismatch_count"], 0)

        # Export QuickBooks CSV and verify formula sanitization
        exp = self.client.post("/api/export", json={**fixed, "preset": "quickbooks"})
        self.assertEqual(exp.status_code, 200)
        self.assertIn("'=FORMULA", exp.text)

    def test_five_column_debit_credit_blank_cells_and_us_dates(self) -> None:
        pdf_bytes = _build_digital_pdf([
            [
                "Date          Description      Debit      Credit     Balance",
                "Jan 15, 2026  Opening                  1000.00     1000.00",
                "Jan 16, 2026  Coffee Shop      25.00                975.00",
            ]
        ])
        result = parse_statement_pdf(pdf_bytes)
        self.assertEqual(len(result.rows), 2)
        self.assertEqual(result.rows[0].date, "Jan 15, 2026")
        self.assertEqual(str(result.rows[0].credit), "1000.00")
        self.assertEqual(str(result.rows[1].debit), "25.00")
        self.assertEqual(str(result.rows[1].credit), "0.00")
        self.assertEqual(result.mismatch_count, 0)

    def test_no_cross_page_description_bleed(self) -> None:
        pdf_bytes = _build_digital_pdf([
            [
                "Date        Description          Amount      Balance",
                "2026-01-01  Deposit              500.00      500.00",
            ],
            [
                "Account Summary - Page 2",
                "2026-01-02  Coffee               -10.00      490.00",
            ],
        ])
        result = parse_statement_pdf(pdf_bytes)
        self.assertEqual(len(result.rows), 2)
        self.assertEqual(result.rows[0].description, "Deposit")

    def test_malformed_json_returns_400(self) -> None:
        res1 = self.client.post(
            "/api/revalidate",
            content=b"{bad json",
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(res1.status_code, 400)
        res2 = self.client.post(
            "/api/export",
            json={"rows": [{"row_index": "not-an-int"}]},
        )
        self.assertEqual(res2.status_code, 400)

    def test_health_and_checkout_env_links(self) -> None:
        health_res = self.client.get("/health")
        self.assertEqual(health_res.status_code, 200)
        self.assertEqual(health_res.json(), {"status": "ok"})

        with patch.dict(
            os.environ,
            {
                "PACK_CHECKOUT_URL": "https://rzp.io/l/pack100",
                "PRO_CHECKOUT_URL": "javascript:alert(1)",
            },
            clear=False,
        ):
            home = self.client.get("/")
            self.assertEqual(home.status_code, 200)
            self.assertIn("PDF Bank Statements to Math-Checked CSVs in Seconds", home.text)
            self.assertIn('href="https://rzp.io/l/pack100"', home.text)
            self.assertNotIn("javascript:alert(1)", home.text)
            self.assertIn("Become Early Backer (Link Pending)", home.text)


if __name__ == "__main__":
    unittest.main()
