"""Convert uploaded Microsoft Word (.docx) files into styled CRM HTML templates."""

from __future__ import annotations

import html
import re
import zipfile
from io import BytesIO
import xml.etree.ElementTree as ET

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _w(tag: str) -> str:
    return f"{W_NS}{tag}"


def _bool_prop(el: ET.Element | None) -> bool:
    if el is None:
        return False
    val = el.attrib.get(_w("val"))
    if val is None:
        return True
    return val.lower() not in {"0", "false", "off"}


def _extract_run_text(run_el: ET.Element) -> str:
    parts: list[str] = []
    for child in run_el:
        if child.tag == _w("t"):
            if child.text:
                parts.append(child.text)
        elif child.tag == _w("tab"):
            parts.append("    ")
        elif child.tag in {_w("br"), _w("cr")}:
            parts.append("\n")
    return "".join(parts)


def _collect_runs(container: ET.Element) -> list[tuple[str, bool, bool]]:
    runs: list[tuple[str, bool, bool]] = []
    for child in container:
        if child.tag == _w("r"):
            text = _extract_run_text(child)
            if not text:
                continue
            rpr = child.find(_w("rPr"))
            is_bold = _bool_prop(rpr.find(_w("b"))) if rpr is not None else False
            is_italic = _bool_prop(rpr.find(_w("i"))) if rpr is not None else False
            runs.append((text, is_bold, is_italic))
        elif child.tag not in {_w("pPr"), _w("rPr")}:
            # Recurse into hyperlinks / structured document tags / ins wrappers
            runs.extend(_collect_runs(child))
    return _merge_adjacent_and_jinja_runs(runs)


def _merge_adjacent_and_jinja_runs(
    runs: list[tuple[str, bool, bool]],
) -> list[tuple[str, bool, bool]]:
    """Merge adjacent runs of identical style and keep broken {{ ... }} tokens intact."""
    if not runs:
        return []

    # First protect {{ ... }} expressions split across Word XML runs
    protected: list[tuple[str, bool, bool]] = []
    idx = 0
    while idx < len(runs):
        text, b, i = runs[idx]
        open_pos = text.rfind("{{")
        close_after = text.find("}}", open_pos) if open_pos != -1 else -1
        if open_pos != -1 and close_after == -1 and idx + 1 < len(runs):
            # Gather forward until we find closing }}
            combined = [text]
            j = idx + 1
            while j < len(runs):
                next_text, _, _ = runs[j]
                combined.append(next_text)
                if "}}" in next_text:
                    j += 1
                    break
                j += 1
            merged_str = "".join(combined)
            # Strip extra accidental whitespace inside single token boundaries if clean
            protected.append((merged_str, b, i))
            idx = j
            continue
        protected.append((text, b, i))
        idx += 1

    # Collapse neighboring runs with identical (bold, italic)
    collapsed: list[tuple[str, bool, bool]] = []
    for text, b, i in protected:
        if collapsed and collapsed[-1][1] == b and collapsed[-1][2] == i:
            collapsed[-1] = (collapsed[-1][0] + text, b, i)
        else:
            collapsed.append((text, b, i))
    return collapsed


def _format_runs_html(runs: list[tuple[str, bool, bool]]) -> str:
    out: list[str] = []
    for text, is_bold, is_italic in runs:
        escaped = html.escape(text).replace("\n", "<br/>")
        if is_bold:
            escaped = f"<b>{escaped}</b>"
        if is_italic:
            escaped = f"<i>{escaped}</i>"
        out.append(escaped)
    return "".join(out)


def _detect_paragraph_tag(p_el: ET.Element) -> tuple[str, str | None, bool]:
    ppr = p_el.find(_w("pPr"))
    tag = "p"
    align: str | None = None
    has_bottom_border = False
    if ppr is not None:
        pstyle = ppr.find(_w("pStyle"))
        if pstyle is not None:
            style_val = (pstyle.attrib.get(_w("val")) or "").lower()
            if style_val in {"heading1", "heading 1", "1", "title"}:
                tag = "h1"
            elif style_val in {"heading2", "heading 2", "2", "subtitle"}:
                tag = "h2"
            elif style_val in {"heading3", "heading 3", "3"}:
                tag = "h3"
        if tag == "p" and ppr.find(_w("numPr")) is not None:
            tag = "li"
        jc = ppr.find(_w("jc"))
        if jc is not None:
            jc_val = (jc.attrib.get(_w("val")) or "").lower()
            if jc_val in {"center", "right"}:
                align = jc_val
        pbdr = ppr.find(_w("pBdr"))
        if pbdr is not None and pbdr.find(_w("bottom")) is not None:
            has_bottom_border = True
    return tag, align, has_bottom_border


def _convert_paragraph(p_el: ET.Element) -> str:
    tag, align, has_bottom_border = _detect_paragraph_tag(p_el)
    runs = _collect_runs(p_el)
    inner = _format_runs_html(runs).strip()
    if not inner:
        if has_bottom_border:
            return "<hr/>"
        return ""
    align_attr = f' align="{align}"' if align else ""
    line = f"<{tag}{align_attr}>{inner}</{tag}>"
    if has_bottom_border:
        line += "\n<hr/>"
    return line


def _convert_table(tbl_el: ET.Element) -> str:
    rows_html: list[str] = ["<table>"]
    tr_els = tbl_el.findall(_w("tr"))
    for r_idx, tr_el in enumerate(tr_els):
        trpr = tr_el.find(_w("trPr"))
        explicit_header = trpr is not None and trpr.find(_w("tblHeader")) is not None

        cell_els = tr_el.findall(_w("tc"))
        parsed_cells: list[tuple[str, int, bool, bool]] = []
        for tc_el in cell_els:
            tcpr = tc_el.find(_w("tcPr"))
            colspan = 1
            has_shading = False
            if tcpr is not None:
                gs = tcpr.find(_w("gridSpan"))
                if gs is not None:
                    try:
                        colspan = max(1, int(gs.attrib.get(_w("val")) or "1"))
                    except ValueError:
                        colspan = 1
                shd = tcpr.find(_w("shd"))
                if shd is not None:
                    fill = (shd.attrib.get(_w("fill")) or "").lower()
                    if fill and fill not in {"auto", "ffffff", "none"}:
                        has_shading = True

            p_parts: list[str] = []
            cell_all_bold = True
            has_text = False
            for p_el in tc_el.findall(_w("p")):
                runs = _collect_runs(p_el)
                if runs:
                    has_text = True
                    if not all(b for _, b, _ in runs):
                        cell_all_bold = False
                inner = _format_runs_html(runs).strip()
                if inner:
                    p_parts.append(inner)
            cell_html = "<br/>".join(p_parts)
            parsed_cells.append((cell_html, colspan, has_shading, has_text and cell_all_bold))

        is_header_row = explicit_header or (
            r_idx == 0 and parsed_cells and (
                all(shd for _, _, shd, _ in parsed_cells)
                or all(bold for _, _, _, bold in parsed_cells)
            )
        )
        cell_tag = "th" if is_header_row else "td"
        row_cells = []
        for cell_html, colspan, _, _ in parsed_cells:
            span_attr = f' colspan="{colspan}"' if colspan > 1 else ""
            row_cells.append(f"<{cell_tag}{span_attr}>{cell_html}</{cell_tag}>")
        rows_html.append(f"<tr>{''.join(row_cells)}</tr>")
    rows_html.append("</table>")
    return "\n".join(rows_html)


MAX_DOCX_XML_BYTES = 10 * 1024 * 1024  # 10 MB uncompressed XML guard against zip-bombs


def docx_bytes_to_html_template(docx_bytes: bytes, *, fallback_title: str = "Документ") -> str:
    """Convert a .docx file to a clean HTML template compatible with PDF rendering & WYSIWYG."""
    try:
        with zipfile.ZipFile(BytesIO(docx_bytes)) as zf:
            if "word/document.xml" not in zf.namelist():
                raise ValueError("Файл не содержит word/document.xml (некорректный .docx)")
            info = zf.getinfo("word/document.xml")
            if info.file_size > MAX_DOCX_XML_BYTES:
                raise ValueError("Распакованный XML документа .docx превышает допустимый лимит 10 МБ")
            with zf.open(info, "r") as stream:
                xml_data = stream.read(MAX_DOCX_XML_BYTES + 1)
            if len(xml_data) > MAX_DOCX_XML_BYTES:
                raise ValueError("Распакованный XML документа .docx превышает допустимый лимит 10 МБ")
    except zipfile.BadZipFile as exc:
        raise ValueError("Загруженный файл не является корректным документом .docx") from exc

    if b"<!DOCTYPE" in xml_data[:4096].upper() or b"<!ENTITY" in xml_data[:4096].upper():
        raise ValueError("Запрещённые XML-конструкции (DTD/ENTITY) в .docx")

    try:
        root = ET.fromstring(xml_data)
    except ET.ParseError as exc:
        raise ValueError("Не удалось прочитать XML-структуру .docx") from exc

    body = root.find(_w("body"))
    if body is None:
        raise ValueError("Документ .docx пуст")

    blocks: list[str] = []
    for child in body:
        if child.tag == _w("p"):
            rendered = _convert_paragraph(child)
            if rendered:
                blocks.append(rendered)
        elif child.tag == _w("tbl"):
            blocks.append(_convert_table(child))

    if not blocks:
        safe_title = re.sub(r"\s+", " ", fallback_title).strip() or "Документ"
        blocks.append(f'<h1 align="center">{html.escape(safe_title)} № {{{{ doc_number }}}}</h1>')
        blocks.append("<p>{{ title }}</p>")

    body_html = "\n".join(blocks)
    return (
        "<html><head><style>\n"
        "body { font-family: Arial, sans-serif; font-size: 10pt; color: #1e293b; }\n"
        "h1 { text-align: center; font-size: 14pt; }\n"
        "h2 { font-size: 11.5pt; color: #065f46; }\n"
        "table { width: 100%; border-collapse: collapse; margin-top: 8px; }\n"
        "th, td { border: 1px solid #cbd5e1; padding: 6px; text-align: left; }\n"
        "th { background-color: #ecfdf5; }\n"
        "</style></head><body>\n"
        f"{body_html}\n"
        "</body></html>"
    )
