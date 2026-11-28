"""python-docx exporter for generating Lệnh Điều Động (LĐĐ) and Lý Lịch Trích Ngang (.docx) files."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from datetime import datetime
import io
from pathlib import Path
import re
import sys
from typing import Any

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from PIL import Image, ImageOps


# Blank fill-in defaults when optional user fields are omitted
BLANK_TARGET = ".................................................."
BLANK_ADDRESS = "........................................................................"
BLANK_DATE_FULL = "...../...../202.."
BLANK_DAY = "....."
BLANK_MONTH = "....."
BLANK_YEAR = "202..."

_INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


@dataclass
class DocxExportOptions:
    """Optional user-supplied fields for Word (.docx) document export.

    Any field left empty ("") is rendered as a clean blank placeholder so the
    user can fill it in manually in Microsoft Word after export.
    """

    target: str = ""
    target_address: str = ""
    start_date: str = ""
    sign_date: str = ""
    default_position: str = ""
    default_note: str = ""
    include_photos: bool = True


def get_template_path(template_filename: str) -> Path:
    """Resolve bundled .docx template path for both source and PyInstaller frozen runs."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        base_dir = Path(sys._MEIPASS)
    else:
        base_dir = Path(__file__).resolve().parent.parent
    return base_dir / "assets" / "templates" / template_filename


def sanitize_filename_part(value: str, fallback: str = "CCCD") -> str:
    """Remove Windows-invalid filename characters while preserving Vietnamese text."""
    cleaned = _INVALID_FILENAME_CHARS.sub("", (value or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    return cleaned or fallback


def _gender_titles(sex: str) -> tuple[str, str]:
    """Return (Capitalized, lowercase) Vietnamese salutation from CCCD sex field."""
    s = (sex or "").strip().lower()
    if s in ("nữ", "nu", "f", "female"):
        return ("Bà", "bà")
    return ("Ông", "ông")


def _extract_birth_year(dob: str) -> str:
    """Extract 4-digit birth year from DD/MM/YYYY date string."""
    s = (dob or "").strip()
    if not s:
        return ""
    m = re.search(r"(\d{4})", s)
    return m.group(1) if m else s


def _format_title_name(full_name: str) -> str:
    """Format full name in Title Case for table display while preserving normal casing."""
    s = (full_name or "").strip()
    if not s:
        return ""
    if s.isupper():
        return s.title()
    return s


def _parse_sign_date(sign_date: str) -> tuple[str, str, str]:
    """Parse DD/MM/YYYY into (day, month, year), returning clean blanks if empty."""
    s = (sign_date or "").strip()
    if not s:
        return (BLANK_DAY, BLANK_MONTH, BLANK_YEAR)
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(s, fmt)
            return (f"{dt.day:02d}", f"{dt.month:02d}", f"{dt.year:04d}")
        except ValueError:
            continue
    # Fallback: split by / or -
    parts = re.split(r"[/\-.\s]+", s)
    if len(parts) >= 3 and all(p.isdigit() for p in parts[:3]):
        return (parts[0].zfill(2), parts[1].zfill(2), parts[2])
    return (BLANK_DAY, BLANK_MONTH, BLANK_YEAR)


def _replace_tokens_in_paragraph(paragraph: Any, replacements: dict[str, str]) -> None:
    """Replace placeholder tokens run-by-run without disturbing drawings or formatting."""
    for run in paragraph.runs:
        text = run.text
        if not text:
            continue
        updated = text
        for token, val in replacements.items():
            if token in updated:
                updated = updated.replace(token, val)
        if updated != text:
            run.text = updated


def _replace_tokens_in_cell(cell: Any, replacements: dict[str, str]) -> None:
    """Replace placeholder tokens across all paragraphs in a table cell."""
    for p in cell.paragraphs:
        _replace_tokens_in_paragraph(p, replacements)


def _set_paragraph_bottom_border(paragraph: Any, color_hex: str = "CBD5E1") -> None:
    """Add a subtle bottom divider rule to a paragraph."""
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:space"), "3")
    bottom.set(qn("w:color"), color_hex)
    p_bdr.append(bottom)
    p_pr.append(p_bdr)


def _open_image_pil(file_path: Path) -> Image.Image | None:
    """Safely open JPG/PNG/BMP/WEBP/HEIC/HEIF image with Pillow."""
    if not file_path.exists():
        return None
    suffix = file_path.suffix.lower()
    if suffix in (".heic", ".heif"):
        try:
            import pillow_heif

            pillow_heif.register_heif_opener()
        except Exception:
            pass
    try:
        with Image.open(file_path) as raw_img:
            transposed = ImageOps.exif_transpose(raw_img)
            return transposed.convert("RGB")
    except Exception:
        return None


def _prepare_image_bytes(
    image_path: str | Path,
    max_width_px: int = 1400,
) -> tuple[io.BytesIO, float] | None:
    """Load, orient, resize, and JPEG-encode an image in memory for Word embedding.

    Returns (BytesIO, width_over_height_aspect_ratio) or None if unavailable.
    """
    if not image_path:
        return None
    p = Path(image_path)
    img = _open_image_pil(p)
    if img is None:
        return None

    w, h = img.size
    if w <= 0 or h <= 0:
        return None
    if w > max_width_px:
        scale = max_width_px / float(w)
        img = img.resize((max_width_px, max(1, int(round(h * scale)))), Image.Resampling.LANCZOS)
        w, h = img.size

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88, optimize=True)
    buf.seek(0)
    return buf, (w / float(h))


def _fit_dimensions_inches(
    aspect_ratio: float,
    max_width_in: float = 5.0,
    max_height_in: float = 2.8,
) -> tuple[float, float]:
    """Compute (width_in, height_in) preserving aspect ratio within bounding box."""
    if aspect_ratio <= 0:
        return (max_width_in, max_height_in)
    width = max_width_in
    height = width / aspect_ratio
    if height > max_height_in:
        height = max_height_in
        width = height * aspect_ratio
    return (width, height)


def export_ldd(
    record: dict[str, Any],
    output_path: str | Path,
    options: DocxExportOptions | None = None,
    template_path: str | Path | None = None,
) -> Path:
    """Export a single CCCD record into a Lệnh Điều Động (.docx) file."""
    opts = options or DocxExportOptions()
    tpl = Path(template_path) if template_path else get_template_path("template_ldd.docx")
    if not tpl.exists():
        raise FileNotFoundError(f"Không tìm thấy file mẫu Lệnh Điều Động: {tpl}")

    doc = docx.Document(str(tpl))

    title_cap, title_lower = _gender_titles(str(record.get("sex") or ""))
    full_name_upper = str(record.get("full_name") or "").strip().upper()
    sign_day, sign_month, sign_year = _parse_sign_date(opts.sign_date)

    target_val = (opts.target or "").strip() or BLANK_TARGET
    start_date_val = (opts.start_date or "").strip() or BLANK_DATE_FULL

    replacements = {
        "{{TITLE_CAP}}": title_cap,
        "{{TITLE_LOWER}}": title_lower,
        "{{FULL_NAME_UPPER}}": full_name_upper,
        "{{DOB}}": str(record.get("dob") or "").strip(),
        "{{CCCD}}": str(record.get("cccd_number") or "").strip(),
        "{{ISSUE_DATE}}": str(record.get("issue_date") or "").strip(),
        "{{ADDRESS}}": str(record.get("permanent_address") or "").strip(),
        "{{TARGET}}": target_val,
        "{{START_DATE}}": start_date_val,
        "{{SIGN_DAY}}": sign_day,
        "{{SIGN_MONTH}}": sign_month,
        "{{SIGN_YEAR}}": sign_year,
    }

    for p in doc.paragraphs:
        _replace_tokens_in_paragraph(p, replacements)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out))
    return out


def build_ldd_filename(record: dict[str, Any]) -> str:
    """Build a clean default filename for a Lệnh Điều Động document."""
    name_part = sanitize_filename_part(str(record.get("full_name") or ""), fallback="NhanVien")
    cccd_part = sanitize_filename_part(str(record.get("cccd_number") or ""), fallback="")
    if cccd_part:
        return f"LĐĐ_{name_part}_{cccd_part}.docx"
    return f"LĐĐ_{name_part}.docx"


def export_ldd_batch(
    records: list[dict[str, Any]],
    output_dir: str | Path,
    options: DocxExportOptions | None = None,
    template_path: str | Path | None = None,
) -> list[Path]:
    """Export one Lệnh Điều Động (.docx) file per record into output_dir."""
    if not records:
        raise ValueError("Danh sách CCCD để xuất Lệnh Điều Động đang trống.")

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    created: list[Path] = []
    used_names: set[str] = set()

    for rec in records:
        base_name = build_ldd_filename(rec)
        stem = Path(base_name).stem
        candidate = base_name
        suffix_idx = 2
        while candidate.lower() in used_names or (out_dir / candidate).exists():
            candidate = f"{stem}_{suffix_idx}.docx"
            suffix_idx += 1
        used_names.add(candidate.lower())

        out_path = export_ldd(
            rec,
            out_dir / candidate,
            options=options,
            template_path=template_path,
        )
        created.append(out_path)

    return created


def export_ly_lich_trich_ngang(
    records: list[dict[str, Any]],
    output_path: str | Path,
    options: DocxExportOptions | None = None,
    template_path: str | Path | None = None,
) -> Path:
    """Export 1 or multiple CCCD records into a single Lý Lịch Trích Ngang (.docx) file.

    - Dynamically clones the styled data row in Table[0] for all selected records.
    - Leaves Mục tiêu, Địa chỉ, and Ngày ký blank unless supplied in options.
    - Appends each employee's scanned CCCD photo clearly separated starting on Page 2.
    """
    if not records:
        raise ValueError("Danh sách CCCD để xuất Lý Lịch Trích Ngang đang trống.")

    opts = options or DocxExportOptions()
    tpl = Path(template_path) if template_path else get_template_path("template_lltn.docx")
    if not tpl.exists():
        raise FileNotFoundError(f"Không tìm thấy file mẫu Lý Lịch Trích Ngang: {tpl}")

    doc = docx.Document(str(tpl))

    sign_day, sign_month, sign_year = _parse_sign_date(opts.sign_date)
    target_val = (opts.target or "").strip() or BLANK_TARGET
    addr_val = (opts.target_address or "").strip() or BLANK_ADDRESS

    header_replacements = {
        "{{TARGET}}": target_val,
        "{{TARGET_ADDRESS}}": addr_val,
        "{{SIGN_DAY}}": sign_day,
        "{{SIGN_MONTH}}": sign_month,
        "{{SIGN_YEAR}}": sign_year,
    }
    for p in doc.paragraphs:
        _replace_tokens_in_paragraph(p, header_replacements)

    # Populate Table[0]: rows 0-1 are merged headers, row 2 is the styled template row
    if not doc.tables or len(doc.tables[0].rows) < 3:
        raise ValueError("File mẫu Lý Lịch Trích Ngang không đúng định dạng bảng.")

    table = doc.tables[0]
    template_tr = table.rows[2]._tr

    # Clone template row for records 2..N before replacing tokens
    for _ in range(1, len(records)):
        new_tr = copy.deepcopy(template_tr)
        table._tbl.append(new_tr)

    # Fill every row
    for idx, rec in enumerate(records, start=1):
        row = table.rows[1 + idx]  # row 2 for idx=1, row 3 for idx=2, ...
        row_replacements = {
            "{{STT}}": str(idx),
            "{{FULL_NAME}}": _format_title_name(str(rec.get("full_name") or "")),
            "{{BIRTH_YEAR}}": _extract_birth_year(str(rec.get("dob") or "")),
            "{{CCCD}}": str(rec.get("cccd_number") or "").strip(),
            "{{ISSUE_DATE}}": str(rec.get("issue_date") or "").strip(),
            "{{ADDRESS}}": str(rec.get("permanent_address") or "").strip(),
            "{{POSITION}}": (opts.default_position or "").strip(),
            "{{NOTE}}": (opts.default_note or "").strip(),
        }
        for cell in row.cells:
            _replace_tokens_in_cell(cell, row_replacements)

    # Embed scanned CCCD photos clearly separated starting on Page 2
    if opts.include_photos:
        # Use existing empty anchor paragraph on Page 2 (P[19]) if present
        first_photo_anchor = doc.paragraphs[-1] if doc.paragraphs else doc.add_paragraph()

        for idx, rec in enumerate(records, start=1):
            # Place 2 employee photo blocks per landscape page for clean readability
            if idx > 1 and (idx - 1) % 2 == 0:
                doc.add_page_break()

            heading_p = first_photo_anchor if idx == 1 else doc.add_paragraph()
            heading_p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            heading_p.paragraph_format.space_before = Pt(4 if (idx - 1) % 2 == 0 else 14)
            heading_p.paragraph_format.space_after = Pt(6)
            heading_p.paragraph_format.keep_with_next = True
            _set_paragraph_bottom_border(heading_p, "94A3B8")

            emp_name = str(rec.get("full_name") or "").strip().upper() or "KHÔNG RÕ TÊN"
            emp_cccd = str(rec.get("cccd_number") or "").strip()
            label_text = f"{idx}. {emp_name}" + (f"  –  CCCD: {emp_cccd}" if emp_cccd else "")
            h_run = heading_p.add_run(label_text)
            h_run.bold = True
            h_run.font.name = "Times New Roman"
            h_run.font.size = Pt(11)
            h_run.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)

            img_p = doc.add_paragraph()
            img_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            img_p.paragraph_format.space_before = Pt(2)
            img_p.paragraph_format.space_after = Pt(8)

            img_path = rec.get("_full_path") or ""
            prepared = _prepare_image_bytes(img_path)
            if prepared is not None:
                bio, aspect = prepared
                w_in, h_in = _fit_dimensions_inches(aspect, max_width_in=5.2, max_height_in=2.75)
                img_run = img_p.add_run()
                img_run.add_picture(bio, width=Inches(w_in), height=Inches(h_in))
            else:
                src_name = rec.get("source_file") or str(img_path)
                miss_run = img_p.add_run(f"[Không tìm thấy ảnh CCCD: {src_name}]")
                miss_run.italic = True
                miss_run.font.name = "Times New Roman"
                miss_run.font.size = Pt(10)
                miss_run.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out))
    return out
