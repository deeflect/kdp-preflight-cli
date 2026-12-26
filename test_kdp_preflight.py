import io
import json
import tempfile
import time
import tracemalloc
import unittest
import zlib
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import kdp_preflight as kdp


class TestKdpPreflight(unittest.TestCase):
    def test_canonical_174_white_paperback(self) -> None:
        res = kdp.compute_cover(5.5, 8.5, 174, paper="white", binding="paperback")
        self.assertAlmostEqual(res["spine_in"], 0.392, places=3)
        self.assertAlmostEqual(res["wrap_width_in"], 11.642, places=3)
        self.assertAlmostEqual(res["wrap_height_in"], 8.750, places=3)
        self.assertTrue(res["spine_text_allowed"])
        self.assertEqual(res["min_inside_margin_in"], 0.5)

    def test_hardcover_case_wrap_matches_kdp(self) -> None:
        res = kdp.compute_cover(6.0, 9.0, 300, paper="white", binding="hardcover")
        self.assertAlmostEqual(res["spine_in"], 0.865, places=3)
        self.assertAlmostEqual(res["wrap_width_in"], 14.439, places=3)
        self.assertAlmostEqual(res["wrap_height_in"], 10.417, places=3)

    def test_gutter_step_ups(self) -> None:
        self.assertEqual(kdp.kdp_inside_min(150), 0.375)
        self.assertEqual(kdp.kdp_inside_min(151), 0.5)
        self.assertEqual(kdp.kdp_inside_min(301), 0.625)
        self.assertEqual(kdp.kdp_inside_min(501), 0.75)
        self.assertEqual(kdp.kdp_inside_min(701), 0.875)

    def test_preflight_catches_bad_margin_and_low_dpi(self) -> None:
        checks = kdp.run_preflight(
            6.0,
            9.0,
            320,
            paper="white",
            binding="paperback",
            inside=0.5,
            outside=0.25,
            bleed=True,
            image_px=(1200, 1800),
            image_in=(6.0, 9.0),
        )
        by_id = {c["id"]: c["ok"] for c in checks}
        self.assertTrue(by_id["page-count"])
        self.assertFalse(by_id["inside-margin"])
        self.assertFalse(by_id["outside-margin"])
        self.assertFalse(by_id["image-dpi"])

    def test_hardcover_unsupported_trim_fails(self) -> None:
        checks = kdp.run_preflight(5.0, 8.0, 120, paper="white", binding="hardcover")
        by_id = {c["id"]: c["ok"] for c in checks}
        self.assertFalse(by_id["hardcover-trim"])

    def test_inspect_pdf_reads_pages_and_trim_size(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "book.pdf"
            pdf.write_bytes(
                b"%PDF-1.4\n"
                b"1 0 obj << /Type /Pages /Count 174 >> endobj\n"
                b"2 0 obj << /Type /Page /MediaBox [0 0 396 612] >> endobj\n"
                b"%%EOF\n"
            )
            info = kdp.inspect_pdf(pdf)
            self.assertEqual(info["pages"], 174)
            self.assertEqual(info["size_in"], [5.5, 8.5])
            self.assertFalse(info["mixed_page_sizes"])
            self.assertEqual(kdp.main(["pdf", str(pdf), "--paper", "white", "--json"]), 0)

    def test_inspect_pdf_reads_compressed_objstm_and_flags_mixed_sizes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "compressed.pdf"
            inner = zlib.compress(
                b"<< /Type /Pages /Count 200 >> "
                b"<< /Type /Page /MediaBox [0 0 432 648] >> "
                b"<< /Type /Page /MediaBox [0 0 612 792] >>"
            )
            pdf.write_bytes(
                b"%PDF-1.5\n1 0 obj << /Type /ObjStm /Filter /FlateDecode /Length "
                + str(len(inner)).encode()
                + b" >>\nstream\n"
                + inner
                + b"\nendstream\nendobj\n%%EOF\n"
            )
            info = kdp.inspect_pdf(pdf)
            self.assertEqual(info["pages"], 200)
            self.assertTrue(info["mixed_page_sizes"])
            self.assertEqual(kdp.main(["pdf", str(pdf), "--paper", "cream"]), 1)

    def test_objstm_nested_dictionary_header_extracted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "nested_objstm.pdf"
            inner = zlib.compress(
                b"<< /Type /Pages /Count 180 >> "
                b"<< /Type /Page /MediaBox [0 0 432 648] >>"
            )
            pdf.write_bytes(
                b"%PDF-1.5\n1 0 obj << /Meta << /Tag <AABB> >> /Type /ObjStm "
                b"/Filter /FlateDecode /DecodeParms << /Columns 5 /Predictor 1 >> /Length "
                + str(len(inner)).encode()
                + b" >>\nstream\n"
                + inner
                + b"\nendstream\nendobj\n%%EOF\n"
            )
            info = kdp.inspect_pdf(pdf)
            self.assertEqual(info["pages"], 180)
            self.assertEqual(info["size_in"], [6.0, 9.0])
            self.assertFalse(info["mixed_page_sizes"])

    def test_objstm_lexical_constructs_in_dict_header(self) -> None:
        inner = zlib.compress(
            b"<< /Type /Pages /Count 144 >> "
            b"<< /Type /Page /MediaBox [0 0 432 648] >>"
        )
        cases = {
            "hex_touching_dict_close": (
                b"%PDF-1.5\n1 0 obj << /Type /ObjStm /Filter /FlateDecode /ID <AABB>>>\nstream\n"
                + inner
                + b"\nendstream\nendobj\n%%EOF\n"
            ),
            "literal_string_with_dict_close": (
                b"%PDF-1.5\n1 0 obj << /Note (a >> b) /Type /ObjStm /Filter /FlateDecode >>\nstream\n"
                + inner
                + b"\nendstream\nendobj\n%%EOF\n"
            ),
            "literal_string_nested_and_escaped": (
                rb"%PDF-1.5" + b"\n"
                + rb"1 0 obj << /Note (a (nested \) >>) \\) /Type /ObjStm /Filter /FlateDecode >>" + b"\nstream\n"
                + inner
                + b"\nendstream\nendobj\n%%EOF\n"
            ),
            "comment_with_dict_close": (
                b"%PDF-1.5\n1 0 obj << % >>\n /Type /ObjStm /Filter /FlateDecode >>\nstream\n"
                + inner
                + b"\nendstream\nendobj\n%%EOF\n"
            ),
            "preceding_binary_stream_with_unbalanced_tokens": (
                b"%PDF-1.5\n1 0 obj << /Length 12 >>\nstream\n<<(binary<<(\nendstream\nendobj\n"
                b"2 0 obj << /Type /ObjStm /Filter /FlateDecode >>\nstream\n"
                + inner
                + b"\nendstream\nendobj\n%%EOF\n"
            ),
        }
        with tempfile.TemporaryDirectory() as tmp:
            for name, payload in cases.items():
                with self.subTest(case=name):
                    pdf = Path(tmp) / f"{name}.pdf"
                    pdf.write_bytes(payload)
                    info = kdp.inspect_pdf(pdf)
                    self.assertEqual(info["pages"], 144)
                    self.assertEqual(info["size_in"], [6.0, 9.0])

    def test_objstm_scanner_linear_time_on_adversarial_inputs(self) -> None:
        inputs = {
            "repeated_open_objstm": b"%PDF-1.5\n" + b"<< /Type /ObjStm " * 8000,
            "deeply_nested_open_dicts": b"%PDF-1.5\n" + b"<<" * 32000 + b"/Type /ObjStm " * 500,
        }
        for name, raw in inputs.items():
            with self.subTest(case=name):
                t0 = time.perf_counter()
                streams = kdp._iter_pdf_objstms(raw)
                elapsed = time.perf_counter() - t0
                self.assertEqual(streams, [])
                self.assertLess(elapsed, 0.5, f"{name} took {elapsed:.3f}s")

    def test_inspect_pdf_rejects_non_positive_max_pdf_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "book.pdf"
            pdf.write_bytes(
                b"%PDF-1.4\n1 0 obj << /Type /Pages /Count 100 >> endobj\n"
                b"2 0 obj << /Type /Page /MediaBox [0 0 432 648] >> endobj\n%%EOF\n"
            )
            for bad_cap in (0, -1, -1024):
                with self.subTest(max_pdf_bytes=bad_cap):
                    with self.assertRaisesRegex(ValueError, "must be positive"):
                        kdp.inspect_pdf(pdf, max_pdf_bytes=bad_cap)

    def test_objstm_decompression_bomb_rejected(self) -> None:
        bomb = zlib.compress(b"\x00" * (kdp.MAX_OBJSTM_STREAM_BYTES + 1024 * 1024))
        raw = (
            b"%PDF-1.5\n1 0 obj << /Type /ObjStm /Filter /FlateDecode /Length "
            + str(len(bomb)).encode()
            + b" >>\nstream\n"
            + bomb
            + b"\nendstream\nendobj\n%%EOF\n"
        )
        # Small cap must reject without expanding the multi-MiB bomb payload.
        tracemalloc.start()
        try:
            with self.assertRaisesRegex(ValueError, "decompression limit"):
                kdp._extract_pdf_text_blobs(raw, max_stream_bytes=4096, max_total_bytes=16384)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 1024 * 1024)

        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "bomb.pdf"
            pdf.write_bytes(raw)
            with self.assertRaisesRegex(ValueError, "decompression limit"):
                kdp.inspect_pdf(pdf)
            err = io.StringIO()
            with self.assertRaises(SystemExit) as cm, redirect_stderr(err):
                kdp.main(["pdf", str(pdf)])
            self.assertEqual(cm.exception.code, 2)
            self.assertIn("decompression limit", err.getvalue())

    def test_objstm_cumulative_decompression_limit_rejected(self) -> None:
        chunk = zlib.compress(b"A" * 4096)
        obj = (
            b"1 0 obj << /Type /ObjStm /Filter /FlateDecode /Length "
            + str(len(chunk)).encode()
            + b" >>\nstream\n"
            + chunk
            + b"\nendstream\nendobj\n"
        )
        raw = b"%PDF-1.5\n" + obj * 3 + b"%%EOF\n"
        with self.assertRaisesRegex(ValueError, "cumulative decompression limit"):
            kdp._extract_pdf_text_blobs(raw, max_stream_bytes=8192, max_total_bytes=10000)

    def test_inspect_pdf_rejects_oversized_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "book.pdf"
            data = (
                b"%PDF-1.4\n"
                b"1 0 obj << /Type /Pages /Count 120 >> endobj\n"
                b"2 0 obj << /Type /Page /MediaBox [0 0 432 648] >> endobj\n"
                b"%%EOF\n"
            )
            pdf.write_bytes(data)
            info = kdp.inspect_pdf(pdf, max_pdf_bytes=len(data))
            self.assertEqual(info["pages"], 120)
            with self.assertRaisesRegex(ValueError, "byte limit"):
                kdp.inspect_pdf(pdf, max_pdf_bytes=len(data) - 1)
            err = io.StringIO()
            with mock.patch.object(kdp, "MAX_PDF_BYTES", len(data) - 1):
                with self.assertRaises(SystemExit) as cm, redirect_stderr(err):
                    kdp.main(["pdf", str(pdf)])
            self.assertEqual(cm.exception.code, 2)
            self.assertIn("byte limit", err.getvalue())

    def test_bleed_flag_does_not_shrink_trimbox(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "bleed.pdf"
            pdf.write_bytes(
                b"%PDF-1.4\n1 0 obj << /Type /Pages /Count 120 >> endobj\n"
                b"2 0 obj << /Type /Page /MediaBox [0 0 441 666] /TrimBox [9 9 441 657] >> endobj\n%%EOF\n"
            )
            with redirect_stdout(io.StringIO()) as out:
                kdp.main(["pdf", str(pdf), "--bleed", "--json"])
            self.assertEqual(json.loads(out.getvalue())["cover"]["trim_in"], [6.0, 9.0])

    def test_bad_input_exits_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            notpdf = Path(tmp) / "x.pdf"
            notpdf.write_text("hello")
            for argv in (["pdf", str(notpdf)], ["pdf", str(Path(tmp) / "missing.pdf")], ["cover", "--trim", "6by9", "--pages", "100"], ["check", "--trim", "6x9", "--pages", "100", "--image-px", "1800x2700", "--image-in", "0x9"]):
                with self.assertRaises(SystemExit) as cm, redirect_stderr(io.StringIO()):
                    kdp.main(argv)
                self.assertEqual(cm.exception.code, 2, argv)

    def test_trim_limits(self):
        limits = json.loads((Path(kdp.__file__).parent / "kdp-rules.json").read_text())["paperback"]["max_pages_by_trim"]
        for trim, papers in limits.items():
            for paper, limit in papers.items():
                size = kdp.parse_pair(trim)
                self.assertEqual(kdp.compute_cover(*size, limit, paper)["page_range"], [24, limit])
                self.assertFalse(kdp.run_preflight(*size, limit + 1, paper)[0]["ok"])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(kdp.main(["cover", "--trim", "8.5x11", "--pages", "600"]), 1)
            self.assertEqual(kdp.main(["check", "--trim", "8.5x11", "--pages", "590"]), 0)

    def test_code_constants_match_published_rules_json(self) -> None:
        rules = json.loads((Path(kdp.__file__).parent / "kdp-rules.json").read_text())
        pb, hc = rules["paperback"], rules["hardcover"]
        self.assertEqual(kdp.PAPER, rules["paper_thickness"])
        self.assertEqual(kdp.BLEED, pb["bleed"])
        self.assertEqual(kdp.SPINE_TEXT_MIN_PAPERBACK, pb["spine_text_min_pages"])
        self.assertEqual(kdp.MIN_DPI, rules["min_image_dpi"])
        self.assertEqual(kdp.kdp_page_range("white", "paperback"), (pb["min_pages"], pb["max_pages"]["white"]))
        self.assertEqual(kdp.kdp_page_range("cream", "paperback"), (pb["min_pages"], pb["max_pages"]["cream"]))
        self.assertEqual((kdp.CASE["min_pages"], kdp.CASE["max_pages"], kdp.CASE["spine"]), (hc["min_pages"], hc["max_pages"], hc["spine_addition_in"]))
        self.assertEqual(kdp.CASE_TRIMS, [tuple(t) for t in hc["supported_trims"]])
        for step in rules["inside_margin_steps"]:
            self.assertEqual(kdp.kdp_inside_min(step["max_pages"]), step["min_in"])


if __name__ == "__main__":
    unittest.main()
