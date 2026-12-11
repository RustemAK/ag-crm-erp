from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
from typing import Any

import qrcode
from jinja2 import BaseLoader, select_autoescape
from jinja2.sandbox import SandboxedEnvironment
from pypdf import PdfReader, PdfWriter
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

jinja_env = SandboxedEnvironment(
    loader=BaseLoader(),
    autoescape=select_autoescape(["html", "xml"]),
)

_FONTS_REGISTERED = False
FONT_REGULAR = "Helvetica"
FONT_BOLD = "Helvetica-Bold"


def _ensure_unicode_fonts() -> tuple[str, str]:
    global _FONTS_REGISTERED, FONT_REGULAR, FONT_BOLD
    if _FONTS_REGISTERED:
        return FONT_REGULAR, FONT_BOLD

    candidates = [
        (
            Path("C:/Windows/Fonts/arial.ttf"),
            Path("C:/Windows/Fonts/arialbd.ttf"),
        ),
        (
            Path("C:/Windows/Fonts/calibri.ttf"),
            Path("C:/Windows/Fonts/calibrib.ttf"),
        ),
        (
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ),
        (
            Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
            Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
        ),
    ]
    for reg_path, bold_path in candidates:
        if reg_path.exists():
            pdfmetrics.registerFont(TTFont("CRMUnicode", str(reg_path)))
            FONT_REGULAR = "CRMUnicode"
            if bold_path.exists():
                pdfmetrics.registerFont(TTFont("CRMUnicode-Bold", str(bold_path)))
                FONT_BOLD = "CRMUnicode-Bold"
            else:
                FONT_BOLD = "CRMUnicode"
            pdfmetrics.registerFontFamily(
                "CRMUnicode", normal=FONT_REGULAR, bold=FONT_BOLD
            )
            break

    _FONTS_REGISTERED = True
    return FONT_REGULAR, FONT_BOLD


@dataclass(frozen=True)
class StampSignerInfo:
    subject_cn: str
    bin_iin: str
    serial_number: str
    signed_at: datetime
    ocsp_status: str
    signer_type: str = "INTERNAL_USER"


def validate_template_syntax(template_str: str) -> None:
    jinja_env.parse(template_str)


def render_html(template_str: str, context: dict[str, Any]) -> str:
    template = jinja_env.from_string(template_str)
    return template.render(**context)


class _PlatypusHtmlBuilder(HTMLParser):
    """Lightweight HTML-to-ReportLab-Platypus converter for structured business PDFs."""

    def __init__(self, regular_font: str, bold_font: str) -> None:
        super().__init__(convert_charrefs=True)
        self.regular_font = regular_font
        self.bold_font = bold_font
        self.flowables: list[Any] = []
        self._block_tag: str | None = None
        self._block_align: int = TA_LEFT
        self._buf: list[str] = []
        self._in_style = False
        self._inline_stack: list[str] = []

        self._in_table = False
        self._table_rows: list[list[tuple[str, bool, int]]] = []
        self._current_row: list[tuple[str, bool, int]] = []
        self._in_cell = False
        self._cell_is_header = False
        self._cell_colspan = 1
        self._cell_buf: list[str] = []
        self._cell_inline_stack: list[str] = []

        self.styles = {
            "h1": ParagraphStyle(
                "H1", fontName=bold_font, fontSize=14, leading=18, spaceBefore=4, spaceAfter=8,
                textColor=colors.HexColor("#0f172a"),
            ),
            "h2": ParagraphStyle(
                "H2", fontName=bold_font, fontSize=11.5, leading=15, spaceBefore=8, spaceAfter=4,
                textColor=colors.HexColor("#065f46"),
            ),
            "h3": ParagraphStyle(
                "H3", fontName=bold_font, fontSize=10.5, leading=14, spaceBefore=6, spaceAfter=3,
                textColor=colors.HexColor("#1e293b"),
            ),
            "p": ParagraphStyle(
                "P", fontName=regular_font, fontSize=10, leading=14, spaceBefore=2, spaceAfter=5,
                textColor=colors.HexColor("#1e293b"),
            ),
            "li": ParagraphStyle(
                "LI", fontName=regular_font, fontSize=10, leading=14, leftIndent=14, spaceAfter=3,
                textColor=colors.HexColor("#1e293b"),
            ),
            "td": ParagraphStyle(
                "TD", fontName=regular_font, fontSize=9, leading=12, textColor=colors.HexColor("#1e293b"),
            ),
            "th": ParagraphStyle(
                "TH", fontName=bold_font, fontSize=9, leading=12, textColor=colors.HexColor("#064e3b"),
            ),
        }

    @staticmethod
    def _escape_rl(text: str) -> str:
        return (
            text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )

    @staticmethod
    def _parse_align(attrs: list[tuple[str, str | None]]) -> int:
        attr_map = dict(attrs)
        style_val = (attr_map.get("style") or "") + " " + (attr_map.get("align") or "")
        low = style_val.lower()
        if "center" in low:
            return TA_CENTER
        if "right" in low:
            return TA_RIGHT
        return TA_LEFT

    def _safe_paragraph(self, markup: str, style: ParagraphStyle) -> Paragraph:
        try:
            return Paragraph(markup, style)
        except Exception:
            import re

            plain = re.sub(r"<[^>]+>", "", markup)
            return Paragraph(plain or " ", style)

    @staticmethod
    def _close_inline(buf: list[str], stack: list[str]) -> None:
        while stack:
            t = stack.pop()
            buf.append(f"</{t}>")

    def _flush_block(self) -> None:
        if not self._block_tag:
            return
        self._close_inline(self._buf, self._inline_stack)
        raw = "".join(self._buf).strip()
        tag = self._block_tag
        align = self._block_align
        self._block_tag = None
        self._block_align = TA_LEFT
        self._buf.clear()
        if not raw:
            return
        if tag == "li":
            raw = f"• {raw}"
        base_style = self.styles.get(tag, self.styles["p"])
        style = (
            base_style
            if align == TA_LEFT
            else ParagraphStyle(f"{tag}_{align}", parent=base_style, alignment=align)
        )
        self.flowables.append(self._safe_paragraph(raw, style))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag == "style":
            self._in_style = True
            return
        if self._in_style:
            return

        if tag == "table":
            self._flush_block()
            self._in_table = True
            self._table_rows = []
            return
        if self._in_table:
            if tag == "tr":
                self._current_row = []
            elif tag in {"td", "th"}:
                attr_map = dict(attrs)
                try:
                    span = max(1, int(attr_map.get("colspan") or 1))
                except ValueError:
                    span = 1
                self._in_cell = True
                self._cell_is_header = tag == "th"
                self._cell_colspan = span
                self._cell_buf = []
                self._cell_inline_stack = []
            elif self._in_cell:
                if tag in {"b", "strong"}:
                    self._cell_buf.append("<b>")
                    self._cell_inline_stack.append("b")
                elif tag in {"i", "em"}:
                    self._cell_buf.append("<i>")
                    self._cell_inline_stack.append("i")
                elif tag == "u":
                    self._cell_buf.append("<u>")
                    self._cell_inline_stack.append("u")
                elif tag == "br":
                    self._cell_buf.append("<br/>")
                elif tag in {"p", "div"} and self._cell_buf:
                    if not "".join(self._cell_buf).endswith("<br/>"):
                        self._cell_buf.append("<br/>")
            return

        if tag in {"h1", "h2", "h3", "p", "div", "li"}:
            self._flush_block()
            self._block_tag = tag if tag in self.styles else "p"
            self._block_align = self._parse_align(attrs)
        elif tag == "hr":
            self._flush_block()
            self.flowables.append(Spacer(1, 4))
            self.flowables.append(HRFlowable(width="100%", thickness=0.8, color=colors.HexColor("#cbd5e1")))
            self.flowables.append(Spacer(1, 6))
        elif tag == "br":
            if self._block_tag:
                self._buf.append("<br/>")
        elif tag in {"b", "strong"}:
            if not self._block_tag:
                self._block_tag = "p"
            self._buf.append("<b>")
            self._inline_stack.append("b")
        elif tag in {"i", "em"}:
            if not self._block_tag:
                self._block_tag = "p"
            self._buf.append("<i>")
            self._inline_stack.append("i")
        elif tag == "u":
            if not self._block_tag:
                self._block_tag = "p"
            self._buf.append("<u>")
            self._inline_stack.append("u")
        elif tag == "span":
            attr_map = dict(attrs)
            st = (attr_map.get("style") or "").lower()
            if not self._block_tag:
                self._block_tag = "p"
            if "font-weight: bold" in st or "font-weight:700" in st or "font-weight: 700" in st:
                self._buf.append("<b>")
                self._inline_stack.append("span_b")
            elif "font-style: italic" in st:
                self._buf.append("<i>")
                self._inline_stack.append("span_i")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "style":
            self._in_style = False
            return
        if self._in_style:
            return

        if tag == "table" and self._in_table:
            self._in_table = False
            if self._table_rows:
                col_count = max(sum(span for _, _, span in r) for r in self._table_rows)
                avail_width = A4[0] - 36 * mm
                col_width = avail_width / max(col_count, 1)
                data = []
                header_rows = []
                span_cmds: list[tuple[Any, ...]] = []
                for r_idx, row in enumerate(self._table_rows):
                    expanded: list[tuple[str, bool]] = []
                    c_idx = 0
                    for txt, is_h, span in row:
                        expanded.append((txt, is_h))
                        if span > 1:
                            span_cmds.append(("SPAN", (c_idx, r_idx), (c_idx + span - 1, r_idx)))
                            expanded.extend([("", is_h)] * (span - 1))
                        c_idx += span
                    while len(expanded) < col_count:
                        expanded.append(("", False))
                    if any(is_h for _, is_h in expanded):
                        header_rows.append(r_idx)
                    data.append(
                        [
                            self._safe_paragraph(
                                txt or " ",
                                self.styles["th"] if is_h else self.styles["td"],
                            )
                            for txt, is_h in expanded
                        ]
                    )
                tbl = Table(data, colWidths=[col_width] * col_count, repeatRows=1 if 0 in header_rows else 0)
                style_cmds = [
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
                style_cmds.extend(span_cmds)
                for hr in header_rows:
                    style_cmds.append(("BACKGROUND", (0, hr), (-1, hr), colors.HexColor("#ecfdf5")))
                tbl.setStyle(TableStyle(style_cmds))
                self.flowables.append(Spacer(1, 4))
                self.flowables.append(tbl)
                self.flowables.append(Spacer(1, 6))
            self._table_rows = []
            return

        if self._in_table:
            if tag in {"td", "th"} and self._in_cell:
                self._close_inline(self._cell_buf, self._cell_inline_stack)
                self._in_cell = False
                self._current_row.append(
                    ("".join(self._cell_buf).strip(), self._cell_is_header, self._cell_colspan)
                )
                self._cell_colspan = 1
                self._cell_buf = []
            elif tag == "tr":
                if self._current_row:
                    self._table_rows.append(self._current_row)
                self._current_row = []
            elif self._in_cell:
                if tag in {"b", "strong"} and self._cell_inline_stack and self._cell_inline_stack[-1] == "b":
                    self._cell_inline_stack.pop()
                    self._cell_buf.append("</b>")
                elif tag in {"i", "em"} and self._cell_inline_stack and self._cell_inline_stack[-1] == "i":
                    self._cell_inline_stack.pop()
                    self._cell_buf.append("</i>")
                elif tag == "u" and self._cell_inline_stack and self._cell_inline_stack[-1] == "u":
                    self._cell_inline_stack.pop()
                    self._cell_buf.append("</u>")
            return

        if tag in {"b", "strong"} and self._block_tag and self._inline_stack and self._inline_stack[-1] == "b":
            self._inline_stack.pop()
            self._buf.append("</b>")
        elif tag in {"i", "em"} and self._block_tag and self._inline_stack and self._inline_stack[-1] == "i":
            self._inline_stack.pop()
            self._buf.append("</i>")
        elif tag == "u" and self._block_tag and self._inline_stack and self._inline_stack[-1] == "u":
            self._inline_stack.pop()
            self._buf.append("</u>")
        elif tag == "span" and self._inline_stack:
            if self._inline_stack[-1] == "span_b":
                self._inline_stack.pop()
                self._buf.append("</b>")
            elif self._inline_stack[-1] == "span_i":
                self._inline_stack.pop()
                self._buf.append("</i>")
        elif tag in {"h1", "h2", "h3", "p", "div", "li"}:
            self._flush_block()

    def handle_data(self, data: str) -> None:
        if self._in_style:
            return
        escaped = self._escape_rl(" ".join(data.split()))
        if not escaped:
            return
        if self._in_cell:
            self._cell_buf.append(escaped + " ")
        else:
            if not self._block_tag:
                self._block_tag = "p"
            self._buf.append(escaped + " ")


def _safe_weasyprint_url_fetcher(url: str, *args: object, **kwargs: object) -> dict[str, object]:
    """Block all external network and local filesystem access during WeasyPrint HTML->PDF rendering."""
    raise ValueError(f"External or local resource loading is disabled in PDF rendering: {url}")


def html_to_pdf_bytes(html_content: str) -> bytes:
    """Render HTML to vector A4 PDF via WeasyPrint when available, or ReportLab Platypus."""
    try:
        from weasyprint import HTML  # type: ignore

        return HTML(string=html_content, url_fetcher=_safe_weasyprint_url_fetcher).write_pdf()
    except Exception:
        reg_font, bold_font = _ensure_unicode_fonts()
        builder = _PlatypusHtmlBuilder(reg_font, bold_font)
        builder.feed(html_content)
        builder._flush_block()

        if not builder.flowables:
            builder.flowables.append(
                Paragraph("Пустой документ", builder.styles["p"])
            )

        buf = BytesIO()
        doc = SimpleDocTemplate(
            buf,
            pagesize=A4,
            leftMargin=18 * mm,
            rightMargin=18 * mm,
            topMargin=16 * mm,
            bottomMargin=16 * mm,
        )

        def _draw_footer(canv: canvas.Canvas, _doc: Any) -> None:
            canv.saveState()
            canv.setFont(reg_font, 8)
            canv.setFillColor(colors.HexColor("#64748b"))
            canv.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Стр. {canv.getPageNumber()}")
            canv.restoreState()

        doc.build(builder.flowables, onFirstPage=_draw_footer, onLaterPages=_draw_footer)
        return buf.getvalue()


def generate_qr_png(payload: str) -> bytes:
    qr = qrcode.QRCode(version=2, box_size=8, border=2)
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def stamp_pdf_with_eds(
    pdf_bytes: bytes,
    *,
    verify_url: str,
    doc_number: str,
    signers: list[StampSignerInfo],
) -> bytes:
    """Append a crisp vector EDS verification sheet with QR code and signer metadata."""
    reg_font, bold_font = _ensure_unicode_fonts()
    reader = PdfReader(BytesIO(pdf_bytes))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)

    stamp_buf = BytesIO()
    c = canvas.Canvas(stamp_buf, pagesize=A4)
    w, h = A4
    margin = 18 * mm

    # Header banner
    banner_y = h - 42 * mm
    c.setFillColor(colors.HexColor("#ecfdf5"))
    c.setStrokeColor(colors.HexColor("#059669"))
    c.setLineWidth(1.5)
    c.roundRect(margin, banner_y, w - 2 * margin, 26 * mm, 4, fill=1, stroke=1)

    c.setFillColor(colors.HexColor("#064e3b"))
    c.setFont(bold_font, 12)
    c.drawString(margin + 6 * mm, banner_y + 17 * mm, f"ЛИСТ ПОДТВЕРЖДЕНИЯ ЭЦП РК — {doc_number}")
    c.setFont(reg_font, 9)
    c.setFillColor(colors.HexColor("#065f46"))
    c.drawString(margin + 6 * mm, banner_y + 11 * mm, "ҚР ЭЦҚ РАСТАУ ПАРАҒЫ / ЭЛЕКТРОННАЯ ЦИФРОВАЯ ПОДПИСЬ")
    c.setFont(reg_font, 8)
    c.setFillColor(colors.HexColor("#334155"))
    c.drawString(margin + 6 * mm, banner_y + 5 * mm, f"Проверка подлинности: {verify_url[:85]}")

    # QR Code on right side below header
    qr_png = generate_qr_png(verify_url)
    qr_size = 34 * mm
    qr_x = w - margin - qr_size
    qr_y = banner_y - qr_size - 8 * mm
    c.drawImage(ImageReader(BytesIO(qr_png)), qr_x, qr_y, width=qr_size, height=qr_size)
    c.setFont(reg_font, 7.5)
    c.setFillColor(colors.HexColor("#475569"))
    c.drawCentredString(qr_x + qr_size / 2, qr_y - 4 * mm, "Сканируйте QR для проверки")

    # Signer cards
    card_w = w - 2 * margin - qr_size - 8 * mm
    card_h = 34 * mm
    cur_y = banner_y - 10 * mm - card_h

    for idx, signer in enumerate(signers, start=1):
        if cur_y < 25 * mm:
            c.showPage()
            cur_y = h - margin - card_h

        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#94a3b8"))
        c.setLineWidth(0.9)
        c.roundRect(margin, cur_y, card_w, card_h, 3, fill=1, stroke=1)

        # Left accent bar
        c.setFillColor(colors.HexColor("#059669"))
        c.rect(margin, cur_y, 2.5 * mm, card_h, fill=1, stroke=0)

        c.setFillColor(colors.HexColor("#0f172a"))
        c.setFont(bold_font, 10)
        c.drawString(margin + 5 * mm, cur_y + card_h - 7 * mm, f"Подпись №{idx}: {signer.subject_cn}")

        c.setFont(reg_font, 8.5)
        c.setFillColor(colors.HexColor("#334155"))
        c.drawString(margin + 5 * mm, cur_y + card_h - 13 * mm, f"БИН / ИИН сертификата: {signer.bin_iin}")
        c.drawString(margin + 5 * mm, cur_y + card_h - 19 * mm, f"Серийный №: {signer.serial_number}")
        c.setFillColor(colors.HexColor("#047857"))
        c.setFont(bold_font, 8.5)
        c.drawString(
            margin + 5 * mm,
            cur_y + card_h - 26 * mm,
            f"OCSP: {signer.ocsp_status}  |  TSP: {signer.signed_at.strftime('%Y-%m-%d %H:%M:%S UTC')}",
        )
        cur_y -= card_h + 6 * mm

    c.setFont(reg_font, 8)
    c.setFillColor(colors.HexColor("#64748b"))
    c.drawString(
        margin,
        14 * mm,
        "Документ сформирован в CRM/ERP ТОО «AG DISINFECTION SERVICES» и подписан ЭЦП в соответствии с законодательством РК.",
    )
    c.save()

    stamp_reader = PdfReader(BytesIO(stamp_buf.getvalue()))
    for spage in stamp_reader.pages:
        writer.add_page(spage)

    out = BytesIO()
    writer.write(out)
    return out.getvalue()
