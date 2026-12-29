"""Plot configuration restoration, paper checks and no-clobber delivery."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

import jsonschema
from pypdf import PdfReader, PdfWriter

import addons
from sheet_export import assemble, deliver, output_path, sheets, staging
from t20_arch_mcp.plot_export import foreground_plot


class SheetTests(unittest.TestCase):
    def test_our_examples_are_preview_only(self):
        root = Path(__file__).resolve().parents[1] / "examples"
        for file, tool in (("linked-plan", "build_plan"), ("plot-sheets", "export_sheets")):
            args = json.loads((root / (file + ".json")).read_text(encoding="utf-8"))
            jsonschema.validate(args, addons.TOOLS[tool].schema)
            if tool == "build_plan":
                self.assertIs(args["dry_run"], True)
            else:
                self.assertIs(args["apply"], False)

    def test_local_pdf_only(self):
        for name in [r"new.pdf", r"C:new.pdf", r"C:\foo.bar", r"C:\c\..\test.pdf",
                     r"C:\a.pdf:alt.pdf", r"\\server\share\a.pdf", r"\\?\C:\a.pdf",
                     r"C:\LPT2.pdf", r"C:\aux\test.pdf", r"C:\x.\test.pdf", r"C:\a?.pdf"]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                output_path(name)
        self.assertEqual(output_path(r"C:\CAD\新图 01.pdf"), Path(r"C:\CAD\新图 01.pdf"))

    def test_restore_application_settings_if_com_fails(self):
        for bg in range(4):
            state = {"BACKGROUNDPLOT": bg}
            d = NS(Plot=NS(QuietErrorMode=False), GetVariable=state.get, SetVariable=state.__setitem__)
            with self.assertRaisesRegex(RuntimeError, "driver"):
                with foreground_plot(d) as p:
                    self.assertTrue(p.QuietErrorMode)
                    self.assertEqual(state["BACKGROUNDPLOT"], 0)
                    raise RuntimeError("driver")
            self.assertEqual(state["BACKGROUNDPLOT"], bg)
            self.assertFalse(d.Plot.QuietErrorMode)

    def test_preview_never_stages_a_file(self):
        with patch("native_bridge.call", return_value={"success":True,"applied":False}) as call, \
             patch("sheet_export.staging") as temp:
            result = sheets(Mock(), r"C:\CAD\preview-only-14.pdf", [{"media":"A3"}])
            self.assertFalse(result["applied"])
            self.assertFalse(call.call_args.kwargs["apply"])
            temp.assert_not_called()

    def test_bad_data_leaves_no_target(self):
        with staging() as (_, f):
            target = f.with_name("target.pdf")
            for data in (b"", b"XXX-1.5\n%%EOF", b"%PDF-1.5\npartial"):
                f.write_bytes(data)
                with self.assertRaises(RuntimeError):
                    deliver(f, target)
                self.assertFalse(target.exists())
        self.assertFalse(f.parent.exists())

    def test_copy_failure_and_destination_race(self):
        with staging() as (_, f):
            f.write_bytes(b"%PDF-1.5\n%%EOF")
            target = f.with_name("target.pdf")
            with patch("sheet_export.shutil.copyfileobj", side_effect=OSError("test")):
                with self.assertRaises(OSError):
                    deliver(f, target)
            self.assertFalse(target.exists())
            target.write_bytes(b"prior content")
            with self.assertRaises(FileExistsError):
                deliver(f, target)
            self.assertEqual(target.read_bytes(), b"prior content")

    @staticmethod
    def make(path, width, height, rotation=0, count=1):
        with PdfWriter() as writer:
            for _ in range(count):
                page = writer.add_blank_page(width=width * 72 / 25.4, height=height * 72 / 25.4)
                page.rotate(rotation)
            with path.open("wb") as file:
                writer.write(file)

    def test_mixed_stock_rotation_and_order(self):
        with staging() as (_, f), tempfile.TemporaryDirectory() as tmp:
            self.make(f.parent / "01.pdf", 297, 420, rotation=90)
            self.make(f.parent / "02.pdf", 594, 420)
            assemble(f, [{"paper_mm":[420,297]}, {"paper_mm":[594,420]}])
            target = Path(tmp) / "新建目录" / "合订.pdf"
            result = deliver(f, target)
            with PdfReader(target) as doc:
                self.assertEqual([page.rotation for page in doc.pages], [90, 0])
                self.assertEqual(result["size"], target.stat().st_size)

    def test_reject_wrong_paper_or_count(self):
        for count in (1, 2):
            with staging() as (_, f):
                self.make(f.parent / "01.pdf", 210, 297, count=count)
                with self.assertRaisesRegex(RuntimeError, "Sheet 1"):
                    assemble(f, [{"paper_mm":[420,297]}])
                self.assertFalse(f.exists())

    def test_failed_host_confirmation_never_delivers(self):
        doc = Mock()
        with patch("native_bridge.call", return_value={"applied":True, "page_count":0}), \
             patch("sheet_export.deliver") as publish:
            with self.assertRaisesRegex(RuntimeError, "all requested"):
                sheets(doc, r"C:\CAD\partial-job-14.pdf", [{"media":"A3"}], apply=True)
            publish.assert_not_called()
