"""Themed Tkinter modal dialog for exporting scanned CCCD records to Word (.docx)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable

from src.docx_exporter import (
    DocxExportOptions,
    build_ldd_filename,
    export_ldd,
    export_ldd_batch,
    export_ly_lich_trich_ngang,
)
from src.failed_handler import open_path


class DocxExportDialog(tk.Toplevel):
    """Modal dialog allowing users to choose template type and optional fill-in fields."""

    def __init__(
        self,
        parent: tk.Tk,
        records: list[dict[str, Any]],
        theme: dict[str, Any],
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.parent = parent
        self.records = records
        self.t = theme
        self.on_status = on_status

        self.title("Xuất file Word (.docx) từ thông tin CCCD")
        self.configure(bg=self.t["frame_bg"])
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        # State variables
        default_mode = "ldd" if len(records) == 1 else "lltn"
        self.template_var = tk.StringVar(value=default_mode)
        self.target_var = tk.StringVar(value="")
        self.target_addr_var = tk.StringVar(value="")
        self.start_date_var = tk.StringVar(value="")
        self.sign_date_var = tk.StringVar(value="")
        self.position_var = tk.StringVar(value="")
        self.note_var = tk.StringVar(value="")
        self.include_photos_var = tk.BooleanVar(value=True)

        self._build_ui()
        self._on_template_changed()
        self._center_on_parent()
        self.bind("<Escape>", lambda _e: self.destroy())

    def _center_on_parent(self) -> None:
        self.update_idletasks()
        w = self.winfo_reqwidth()
        h = self.winfo_reqheight()
        px = self.parent.winfo_rootx() + (self.parent.winfo_width() - w) // 2
        py = self.parent.winfo_rooty() + (self.parent.winfo_height() - h) // 2
        self.geometry(f"+{max(20, px)}+{max(20, py)}")

    def _make_label(self, parent: tk.Widget, text: str, bold: bool = False, muted: bool = False) -> tk.Label:
        font = ("Segoe UI", 9, "bold") if bold else ("Segoe UI", 9)
        fg = self.t["text_muted"] if muted else self.t["text_main"]
        return tk.Label(parent, text=text, bg=self.t["frame_bg"], fg=fg, font=font, anchor="w")

    def _make_entry(self, parent: tk.Widget, var: tk.StringVar, width: int = 44) -> tk.Entry:
        return tk.Entry(
            parent,
            textvariable=var,
            width=width,
            bg=self.t["entry_bg"],
            fg=self.t["entry_fg"],
            insertbackground=self.t["entry_caret"],
            relief="solid",
            bd=1,
            highlightthickness=1,
            highlightbackground=self.t["border_col"],
            highlightcolor=self.t["primary_btn_bg"],
            font=("Segoe UI", 9),
        )

    def _build_ui(self) -> None:
        container = tk.Frame(self, bg=self.t["frame_bg"], padx=16, pady=14)
        container.pack(fill=tk.BOTH, expand=True)

        # Header summary
        names_preview = ", ".join(
            str(r.get("full_name") or "").strip() or str(r.get("cccd_number") or "")
            for r in self.records[:3]
        )
        if len(self.records) > 3:
            names_preview += f" (+{len(self.records) - 3} người khác)"

        self._make_label(
            container,
            f"Đã chọn {len(self.records)} CCCD hợp lệ để xuất Word:",
            bold=True,
        ).pack(fill=tk.X)
        self._make_label(container, names_preview, muted=True).pack(fill=tk.X, pady=(2, 10))

        # Section 1: Template choice
        tpl_frame = tk.LabelFrame(
            container,
            text=" 1. Chọn mẫu văn bản ",
            bg=self.t["frame_bg"],
            fg=self.t["text_main"],
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=8,
            relief="solid",
            bd=1,
        )
        tpl_frame.pack(fill=tk.X, pady=(0, 10))

        rb_ldd = tk.Radiobutton(
            tpl_frame,
            text="Lệnh Điều Động (LĐĐ) — 1 CCCD / 1 file .docx",
            variable=self.template_var,
            value="ldd",
            command=self._on_template_changed,
            bg=self.t["frame_bg"],
            fg=self.t["text_main"],
            selectcolor=self.t["entry_bg"],
            activebackground=self.t["frame_bg"],
            activeforeground=self.t["text_main"],
            font=("Segoe UI", 9),
            anchor="w",
        )
        rb_ldd.pack(fill=tk.X, pady=(0, 4))

        rb_lltn = tk.Radiobutton(
            tpl_frame,
            text="Lý Lịch Trích Ngang — gộp nhiều CCCD vào 1 bảng + ảnh CCCD",
            variable=self.template_var,
            value="lltn",
            command=self._on_template_changed,
            bg=self.t["frame_bg"],
            fg=self.t["text_main"],
            selectcolor=self.t["entry_bg"],
            activebackground=self.t["frame_bg"],
            activeforeground=self.t["text_main"],
            font=("Segoe UI", 9),
            anchor="w",
        )
        rb_lltn.pack(fill=tk.X)

        # Section 2: Optional user fields
        self.fields_frame = tk.LabelFrame(
            container,
            text=" 2. Thông tin bổ sung (không bắt buộc — bỏ trống để tự điền trong Word) ",
            bg=self.t["frame_bg"],
            fg=self.t["text_main"],
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=8,
            relief="solid",
            bd=1,
        )
        self.fields_frame.pack(fill=tk.X, pady=(0, 12))

        # Shared: Mục tiêu
        self.row_target = tk.Frame(self.fields_frame, bg=self.t["frame_bg"])
        self._make_label(self.row_target, "Mục tiêu:").pack(side=tk.LEFT, padx=(0, 8))
        self._make_entry(self.row_target, self.target_var, width=42).pack(side=tk.RIGHT, fill=tk.X, expand=True)

        # LLTN only: Địa chỉ mục tiêu
        self.row_addr = tk.Frame(self.fields_frame, bg=self.t["frame_bg"])
        self._make_label(self.row_addr, "Địa chỉ mục tiêu:").pack(side=tk.LEFT, padx=(0, 8))
        self._make_entry(self.row_addr, self.target_addr_var, width=42).pack(side=tk.RIGHT, fill=tk.X, expand=True)

        # LDD only: Kể từ ngày
        self.row_start_date = tk.Frame(self.fields_frame, bg=self.t["frame_bg"])
        self._make_label(self.row_start_date, "Kể từ ngày (DD/MM/YYYY):").pack(side=tk.LEFT, padx=(0, 8))
        self._make_entry(self.row_start_date, self.start_date_var, width=22).pack(side=tk.LEFT)
        ttk.Button(
            self.row_start_date,
            text="Hôm nay",
            style="Small.TButton",
            command=lambda: self.start_date_var.set(datetime.now().strftime("%d/%m/%Y")),
        ).pack(side=tk.LEFT, padx=(6, 0))

        # Shared: Ngày ký
        self.row_sign_date = tk.Frame(self.fields_frame, bg=self.t["frame_bg"])
        self._make_label(self.row_sign_date, "Ngày ký (DD/MM/YYYY):").pack(side=tk.LEFT, padx=(0, 8))
        self._make_entry(self.row_sign_date, self.sign_date_var, width=22).pack(side=tk.LEFT)
        ttk.Button(
            self.row_sign_date,
            text="Hôm nay",
            style="Small.TButton",
            command=lambda: self.sign_date_var.set(datetime.now().strftime("%d/%m/%Y")),
        ).pack(side=tk.LEFT, padx=(6, 0))

        # LLTN only: Chức vụ & Ghi chú & Đính kèm ảnh
        self.row_pos_note = tk.Frame(self.fields_frame, bg=self.t["frame_bg"])
        self._make_label(self.row_pos_note, "Chức vụ:").pack(side=tk.LEFT, padx=(0, 4))
        self._make_entry(self.row_pos_note, self.position_var, width=18).pack(side=tk.LEFT, padx=(0, 12))
        self._make_label(self.row_pos_note, "Ghi chú:").pack(side=tk.LEFT, padx=(0, 4))
        self._make_entry(self.row_pos_note, self.note_var, width=14).pack(side=tk.LEFT)

        self.row_photos = tk.Frame(self.fields_frame, bg=self.t["frame_bg"])
        tk.Checkbutton(
            self.row_photos,
            text="Đính kèm ảnh CCCD đã quét (tách rõ theo từng nhân viên từ trang 2)",
            variable=self.include_photos_var,
            bg=self.t["frame_bg"],
            fg=self.t["text_main"],
            selectcolor=self.t["entry_bg"],
            activebackground=self.t["frame_bg"],
            activeforeground=self.t["text_main"],
            font=("Segoe UI", 9),
        ).pack(side=tk.LEFT)

        # Action buttons
        btn_row = tk.Frame(container, bg=self.t["frame_bg"])
        btn_row.pack(fill=tk.X)

        self.lbl_mode_hint = self._make_label(btn_row, "", muted=True)
        self.lbl_mode_hint.pack(side=tk.LEFT)

        ttk.Button(btn_row, text="Hủy", command=self.destroy).pack(side=tk.RIGHT, padx=(6, 0))
        self.btn_export = ttk.Button(
            btn_row,
            text="📄 Xuất file Word...",
            style="Word.TButton",
            command=self._on_confirm_export,
        )
        self.btn_export.pack(side=tk.RIGHT)

    def _on_template_changed(self) -> None:
        mode = self.template_var.get()
        for row in (
            self.row_target,
            self.row_addr,
            self.row_start_date,
            self.row_sign_date,
            self.row_pos_note,
            self.row_photos,
        ):
            row.pack_forget()

        self.row_target.pack(fill=tk.X, pady=(0, 6))
        if mode == "ldd":
            self.row_start_date.pack(fill=tk.X, pady=(0, 6))
            self.row_sign_date.pack(fill=tk.X, pady=(0, 2))
            if len(self.records) == 1:
                self.lbl_mode_hint.config(text="Sẽ tạo 1 file LĐĐ (.docx)")
            else:
                self.lbl_mode_hint.config(text=f"Sẽ tạo {len(self.records)} file LĐĐ riêng trong 1 thư mục")
        else:
            self.row_addr.pack(fill=tk.X, pady=(0, 6))
            self.row_sign_date.pack(fill=tk.X, pady=(0, 6))
            self.row_pos_note.pack(fill=tk.X, pady=(0, 6))
            self.row_photos.pack(fill=tk.X, pady=(0, 2))
            self.lbl_mode_hint.config(text=f"Sẽ gộp {len(self.records)} người vào 1 file Lý Lịch Trích Ngang")

    def _build_options(self) -> DocxExportOptions:
        return DocxExportOptions(
            target=self.target_var.get().strip(),
            target_address=self.target_addr_var.get().strip(),
            start_date=self.start_date_var.get().strip(),
            sign_date=self.sign_date_var.get().strip(),
            default_position=self.position_var.get().strip(),
            default_note=self.note_var.get().strip(),
            include_photos=bool(self.include_photos_var.get()),
        )

    def _on_confirm_export(self) -> None:
        mode = self.template_var.get()
        opts = self._build_options()

        try:
            if mode == "ldd":
                if len(self.records) == 1:
                    default_name = build_ldd_filename(self.records[0])
                    save_path = filedialog.asksaveasfilename(
                        parent=self,
                        title="Lưu file Lệnh Điều Động (.docx)",
                        initialfile=default_name,
                        defaultextension=".docx",
                        filetypes=[("File Word (*.docx)", "*.docx")],
                    )
                    if not save_path:
                        return
                    out = export_ldd(self.records[0], save_path, options=opts)
                    if self.on_status:
                        self.on_status(f"Đã xuất LĐĐ: {out.name}")
                    open_now = messagebox.askyesno(
                        "Xuất file thành công",
                        f"Đã tạo thành công file Lệnh Điều Động:\n{out}\n\n"
                        "Bạn có muốn mở file vừa tạo ngay bây giờ không?",
                        parent=self,
                    )
                    self.destroy()
                    if open_now:
                        open_path(str(out))
                else:
                    out_dir = filedialog.askdirectory(
                        parent=self,
                        title=f"Chọn thư mục lưu {len(self.records)} file Lệnh Điều Động (.docx)",
                    )
                    if not out_dir:
                        return
                    created = export_ldd_batch(self.records, out_dir, options=opts)
                    if self.on_status:
                        self.on_status(f"Đã xuất {len(created)} file LĐĐ vào {out_dir}")
                    open_now = messagebox.askyesno(
                        "Xuất hàng loạt thành công",
                        f"Đã tạo thành công {len(created)} file Lệnh Điều Động tại:\n{out_dir}\n\n"
                        "Bạn có muốn mở thư mục chứa file ngay bây giờ không?",
                        parent=self,
                    )
                    self.destroy()
                    if open_now:
                        open_path(str(out_dir))
            else:
                stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
                default_name = f"Ly_Lich_Trich_Ngang_{len(self.records)}_NV_{stamp}.docx"
                save_path = filedialog.asksaveasfilename(
                    parent=self,
                    title="Lưu file Lý Lịch Trích Ngang (.docx)",
                    initialfile=default_name,
                    defaultextension=".docx",
                    filetypes=[("File Word (*.docx)", "*.docx")],
                )
                if not save_path:
                    return
                out = export_ly_lich_trich_ngang(self.records, save_path, options=opts)
                if self.on_status:
                    self.on_status(f"Đã xuất Lý Lịch Trích Ngang ({len(self.records)} người): {out.name}")
                open_now = messagebox.askyesno(
                    "Xuất file thành công",
                    f"Đã tạo thành công file Lý Lịch Trích Ngang ({len(self.records)} nhân viên):\n{out}\n\n"
                    "Bạn có muốn mở file vừa tạo ngay bây giờ không?",
                    parent=self,
                )
                self.destroy()
                if open_now:
                    open_path(str(out))
        except Exception as e:
            messagebox.showerror(
                "Lỗi khi xuất file Word",
                f"Không thể xuất file .docx do sự cố:\n{e}\n\n"
                "Gợi ý: Kiểm tra xem file đích có đang bị mở trong Microsoft Word hay không.",
                parent=self,
            )


def open_docx_export_dialog(
    parent: tk.Tk,
    records: list[dict[str, Any]],
    theme: dict[str, Any],
    on_status: Callable[[str], None] | None = None,
) -> DocxExportDialog:
    """Instantiate and display the modal Word export dialog."""
    return DocxExportDialog(parent, records, theme, on_status=on_status)
