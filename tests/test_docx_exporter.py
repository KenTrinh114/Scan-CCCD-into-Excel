"""Unit tests for src/docx_exporter.py (Lệnh Điều Động & Lý Lịch Trích Ngang export)."""

from pathlib import Path
import tempfile
import unittest

import docx
from docx.oxml.ns import qn
from PIL import Image

from src.docx_exporter import (
    BLANK_ADDRESS,
    BLANK_DATE_FULL,
    BLANK_DAY,
    BLANK_MONTH,
    BLANK_TARGET,
    BLANK_YEAR,
    DocxExportOptions,
    build_ldd_filename,
    export_ldd,
    export_ldd_batch,
    export_ly_lich_trich_ngang,
    get_template_path,
)


def _make_sample_image(path: Path, color: tuple[int, int, int], size: tuple[int, int] = (600, 380)) -> Path:
    img = Image.new("RGB", size, color=color)
    img.save(path, format="JPEG")
    return path


class TestDocxExporter(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.img1 = _make_sample_image(self.tmp_dir / "nv1.jpg", (45, 110, 180))
        self.img2 = _make_sample_image(self.tmp_dir / "nv2.jpg", (50, 150, 90))
        self.img3 = _make_sample_image(self.tmp_dir / "nv3.jpg", (180, 90, 50))

        self.rec_male = {
            "source_file": "nv1.jpg",
            "status": "Thành công",
            "cccd_number": "079090001234",
            "old_cmnd": "",
            "full_name": "Nguyễn Văn An",
            "dob": "15/05/1990",
            "age": "36",
            "sex": "Nam",
            "birth_province": "TP. Hồ Chí Minh",
            "permanent_address": "123 Lê Lợi, Phường Bến Nghé, Quận 1, TP.HCM",
            "issue_date": "10/03/2022",
            "expiry_date": "15/05/2030",
            "extra_info": "",
            "_is_error": False,
            "_full_path": str(self.img1),
        }
        self.rec_female = {
            "source_file": "nv2.jpg",
            "status": "Thành công",
            "cccd_number": "079195005678",
            "old_cmnd": "",
            "full_name": "TRẦN THỊ BÌNH",
            "dob": "20/11/1995",
            "age": "31",
            "sex": "Nữ",
            "birth_province": "TP. Hồ Chí Minh",
            "permanent_address": "45 Cộng Hòa, Phường 4, Quận Tân Bình, TP.HCM",
            "issue_date": "22/08/2021",
            "expiry_date": "20/11/2035",
            "extra_info": "",
            "_is_error": False,
            "_full_path": str(self.img2),
        }
        self.rec_third = {
            "source_file": "nv3.jpg",
            "status": "Thành công",
            "cccd_number": "080085009999",
            "old_cmnd": "",
            "full_name": "Phạm Minh Cường",
            "dob": "03/02/1985",
            "age": "41",
            "sex": "Nam",
            "birth_province": "Long An",
            "permanent_address": "88 Nguyễn Trãi, Phường 3, Quận 5, TP.HCM",
            "issue_date": "01/06/2023",
            "expiry_date": "03/02/2045",
            "extra_info": "",
            "_is_error": False,
            "_full_path": str(self.img3),
        }

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_bundled_templates_exist(self) -> None:
        self.assertTrue(get_template_path("template_ldd.docx").exists())
        self.assertTrue(get_template_path("template_lltn.docx").exists())

    def test_export_ldd_defaults_blank_fields_and_preserves_drawings(self) -> None:
        out = self.tmp_dir / "ldd_female.docx"
        export_ldd(self.rec_female, out)
        self.assertTrue(out.exists())

        doc = docx.Document(str(out))
        full_text = "\n".join(p.text for p in doc.paragraphs)

        # Female salutation + uppercase name + CCCD fields replaced
        self.assertIn("Bà TRẦN THỊ BÌNH", full_text)
        self.assertIn("bà TRẦN THỊ BÌNH", full_text)
        self.assertIn("20/11/1995", full_text)
        self.assertIn("079195005678", full_text)
        self.assertIn("22/08/2021", full_text)
        self.assertIn("45 Cộng Hòa, Phường 4, Quận Tân Bình, TP.HCM", full_text)
        self.assertIn("Cục Cảnh Sát", full_text)

        # Kept static Nơi nhận
        self.assertIn("Phòng nghiệp vụ", full_text)
        self.assertIn("Lưu Vp", full_text)

        # Unfilled fields left as clean blanks
        self.assertIn(BLANK_TARGET, full_text)
        self.assertIn(BLANK_DATE_FULL, full_text)
        self.assertIn(BLANK_DAY, full_text)
        self.assertIn(BLANK_MONTH, full_text)
        self.assertIn(BLANK_YEAR, full_text)

        # No leftover placeholder tokens
        self.assertNotIn("{{", full_text)
        self.assertNotIn("}}", full_text)

        # Letterhead + stamp/signature drawings must be preserved
        total_drawings = sum(len(p._element.findall(".//" + qn("w:drawing"))) for p in doc.paragraphs)
        self.assertGreaterEqual(total_drawings, 10)

    def test_export_ldd_with_optional_ui_fields(self) -> None:
        out = self.tmp_dir / "ldd_filled.docx"
        opts = DocxExportOptions(
            target="Tòa nhà Landmark 81",
            start_date="01/12/2026",
            sign_date="28/11/2026",
        )
        export_ldd(self.rec_male, out, options=opts)

        doc = docx.Document(str(out))
        full_text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("Ông NGUYỄN VĂN AN", full_text)
        self.assertIn("Tòa nhà Landmark 81", full_text)
        self.assertIn("kể từ ngày 01/12/2026.", full_text)
        self.assertIn("ngày 28 Tháng 11 Năm 2026", full_text)

    def test_export_ldd_batch_creates_unique_files(self) -> None:
        batch_dir = self.tmp_dir / "ldd_batch"
        created = export_ldd_batch([self.rec_male, self.rec_female, self.rec_male], batch_dir)
        self.assertEqual(len(created), 3)
        self.assertEqual(len({p.name for p in created}), 3)
        self.assertTrue(build_ldd_filename(self.rec_male).startswith("LĐĐ_"))

    def test_export_ly_lich_trich_ngang_multiple_rows_and_photos(self) -> None:
        out = self.tmp_dir / "lltn_multi.docx"
        export_ly_lich_trich_ngang([self.rec_male, self.rec_female, self.rec_third], out)
        self.assertTrue(out.exists())

        doc = docx.Document(str(out))
        full_text = "\n".join(p.text for p in doc.paragraphs)

        # Optional fields left blank by default
        self.assertIn(f"Mục tiêu: {BLANK_TARGET}", full_text)
        self.assertIn(f"Địa chỉ: {BLANK_ADDRESS}", full_text)
        self.assertIn(f"ngày {BLANK_DAY} tháng {BLANK_MONTH} năm {BLANK_YEAR}", full_text)
        self.assertNotIn("{{", full_text)

        # Table has 2 header rows + 3 data rows = 5 rows
        table = doc.tables[0]
        self.assertEqual(len(table.rows), 5)

        r1 = [c.text.strip() for c in table.rows[2].cells]
        r2 = [c.text.strip() for c in table.rows[3].cells]
        r3 = [c.text.strip() for c in table.rows[4].cells]

        self.assertEqual(r1[0], "1")
        self.assertEqual(r1[1], "Nguyễn Văn An")
        self.assertEqual(r1[2], "1990")
        self.assertEqual(r1[3], "079090001234")
        self.assertEqual(r1[5], "Cục Cảnh Sát")

        self.assertEqual(r2[0], "2")
        self.assertEqual(r2[1], "Trần Thị Bình")
        self.assertEqual(r2[2], "1995")
        self.assertEqual(r2[8], "")  # Sample TVS36 cleared

        self.assertEqual(r3[0], "3")
        self.assertEqual(r3[1], "Phạm Minh Cường")
        self.assertEqual(r3[2], "1985")

        # 3 clearly labeled employee photo sections + 3 embedded inline images
        self.assertIn("1. NGUYỄN VĂN AN", full_text)
        self.assertIn("2. TRẦN THỊ BÌNH", full_text)
        self.assertIn("3. PHẠM MINH CƯỜNG", full_text)
        self.assertEqual(len(doc.inline_shapes), 3)

        # Stamp drawing on Page 1 still intact
        p14_drawings = len(doc.paragraphs[14]._element.findall(".//" + qn("w:drawing")))
        self.assertEqual(p14_drawings, 1)

    def test_none_record_values_do_not_leak_literal_none(self) -> None:
        sparse_rec = {
            "source_file": None,
            "cccd_number": None,
            "full_name": None,
            "dob": None,
            "sex": None,
            "permanent_address": None,
            "issue_date": None,
            "_full_path": None,
        }
        self.assertEqual(build_ldd_filename(sparse_rec), "LĐĐ_NhanVien.docx")

        out_ldd = self.tmp_dir / "ldd_none.docx"
        export_ldd(sparse_rec, out_ldd)
        ldd_text = "\n".join(p.text for p in docx.Document(str(out_ldd)).paragraphs)
        self.assertNotIn("None", ldd_text)

        out_lltn = self.tmp_dir / "lltn_none.docx"
        export_ly_lich_trich_ngang([sparse_rec], out_lltn)
        doc_lltn = docx.Document(str(out_lltn))
        lltn_text = "\n".join(p.text for p in doc_lltn.paragraphs)
        table_text = "\n".join(c.text for r in doc_lltn.tables[0].rows for c in r.cells)
        self.assertNotIn("None", lltn_text)
        self.assertNotIn("None", table_text)
        self.assertIn("KHÔNG RÕ TÊN", lltn_text)

    def test_invalid_and_partial_sign_dates_fall_back_to_blanks(self) -> None:
        for bad_date in ("28/11", "abc/def/ghi", "not-a-date"):
            out = self.tmp_dir / "ldd_bad_date.docx"
            export_ldd(self.rec_male, out, options=DocxExportOptions(sign_date=bad_date))
            full_text = "\n".join(p.text for p in docx.Document(str(out)).paragraphs)
            self.assertIn(f"ngày {BLANK_DAY} Tháng {BLANK_MONTH} Năm {BLANK_YEAR}", full_text)

    def test_sanitize_filename_removes_windows_invalid_chars(self) -> None:
        dirty_rec = {
            "full_name": 'Nguyễn / Văn : * ? "An" <1> |',
            "cccd_number": "079090/001234*",
        }
        fname = build_ldd_filename(dirty_rec)
        for ch in '<>:"/\\|?*':
            self.assertNotIn(ch, fname)
        self.assertTrue(fname.startswith("LĐĐ_Nguyễn Văn An 1_079090001234"))

    def test_ly_lich_trich_ngang_without_photos_and_with_corrupt_image(self) -> None:
        out_no_photos = self.tmp_dir / "lltn_no_photos.docx"
        export_ly_lich_trich_ngang(
            [self.rec_male],
            out_no_photos,
            options=DocxExportOptions(include_photos=False),
        )
        doc_no_photos = docx.Document(str(out_no_photos))
        self.assertEqual(len(doc_no_photos.inline_shapes), 0)

        corrupt_path = self.tmp_dir / "corrupt.jpg"
        corrupt_path.write_bytes(b"not-a-valid-jpeg")
        corrupt_rec = dict(self.rec_male, source_file="corrupt.jpg", _full_path=str(corrupt_path))
        out_corrupt = self.tmp_dir / "lltn_corrupt.docx"
        export_ly_lich_trich_ngang([corrupt_rec], out_corrupt)
        doc_corrupt = docx.Document(str(out_corrupt))
        self.assertEqual(len(doc_corrupt.inline_shapes), 0)
        full_text = "\n".join(p.text for p in doc_corrupt.paragraphs)
        self.assertIn("[Không tìm thấy ảnh CCCD: corrupt.jpg]", full_text)

    def test_oversized_portrait_image_is_resized_and_fitted(self) -> None:
        portrait_path = _make_sample_image(self.tmp_dir / "portrait.jpg", (90, 90, 200), size=(2000, 3000))
        portrait_rec = dict(self.rec_male, source_file="portrait.jpg", _full_path=str(portrait_path))
        out = self.tmp_dir / "lltn_portrait.docx"
        export_ly_lich_trich_ngang([portrait_rec], out)
        doc = docx.Document(str(out))
        self.assertEqual(len(doc.inline_shapes), 1)


def test_docx_export_dialog_ui_modes(shared_root) -> None:
    from src.docx_export_dialog import DocxExportDialog
    from src.gui import THEMES

    rec = {
        "full_name": "Nguyễn Văn An",
        "cccd_number": "079090001234",
        "dob": "15/05/1990",
        "sex": "Nam",
        "permanent_address": "123 Lê Lợi",
        "issue_date": "10/03/2022",
    }
    dlg = DocxExportDialog(shared_root, [rec], THEMES["light"])
    try:
        assert dlg.template_var.get() == "ldd"
        dlg.template_var.set("lltn")
        dlg._on_template_changed()
        opts = dlg._build_options()
        assert opts.include_photos is True
    finally:
        dlg.destroy()


if __name__ == "__main__":
    unittest.main()
