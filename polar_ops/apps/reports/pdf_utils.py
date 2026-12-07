"""Lightweight pure-Python PDF generator for low-dependency operational report exports."""


def _escape_pdf_text(text: str) -> str:
    ascii_text = text.encode("latin-1", errors="replace").decode("latin-1")
    return ascii_text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_simple_pdf(title: str, subtitle: str, lines: list[str]) -> bytes:
    """
    Generate a clean, standards-compliant multi-page PDF-1.4 document.
    Designed for minimal footprint over bandwidth-constrained links.
    """
    lines_per_page = 46
    wrapped_lines: list[str] = []
    for raw in lines:
        s = str(raw)
        while len(s) > 95:
            wrapped_lines.append(s[:95])
            s = "  " + s[95:]
        wrapped_lines.append(s)

    if not wrapped_lines:
        wrapped_lines = ["No records matched the selected filter criteria."]

    pages_content: list[str] = []
    total_pages = (len(wrapped_lines) + lines_per_page - 1) // lines_per_page

    for page_idx in range(total_pages):
        chunk = wrapped_lines[page_idx * lines_per_page : (page_idx + 1) * lines_per_page]
        ops = [
            "BT",
            "/F2 14 Tf",
            "50 760 Td",
            f"({_escape_pdf_text(title)}) Tj",
            "0 -18 Td",
            "/F1 9 Tf",
            f"({_escape_pdf_text(subtitle)} | Page {page_idx + 1} of {total_pages}) Tj",
            "0 -22 Td",
            "/F1 9 Tf",
        ]
        for line in chunk:
            ops.append(f"({_escape_pdf_text(line)}) Tj")
            ops.append("0 -14 Td")
        ops.append("ET")
        pages_content.append("\n".join(ops))

    # Build PDF object graph:
    # 1: Catalog, 2: Pages, 3: Font Helvetica, 4: Font Helvetica-Bold,
    # then pairs of (Page, ContentStream) starting at obj 5
    objects: list[bytes] = []
    page_obj_ids = []
    next_id = 5
    for _ in pages_content:
        page_obj_ids.append(next_id)
        next_id += 2

    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    kids_str = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objects.append(
        f"2 0 obj\n<< /Type /Pages /Kids [{kids_str}] /Count {len(page_obj_ids)} >>\nendobj\n".encode(
            "latin-1"
        )
    )
    objects.append(
        b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"
    )
    objects.append(
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n"
    )

    for idx, content in enumerate(pages_content):
        page_id = 5 + idx * 2
        stream_id = page_id + 1
        stream_bytes = content.encode("latin-1", errors="replace")
        page_obj = (
            f"{page_id} 0 obj\n"
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
            f"/Contents {stream_id} 0 R >>\n"
            f"endobj\n"
        ).encode("latin-1")
        stream_obj = (
            f"{stream_id} 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("latin-1")
            + stream_bytes
            + b"\nendstream\nendobj\n"
        )
        objects.append(page_obj)
        objects.append(stream_obj)

    header = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"
    body = bytearray(header)
    offsets = [0]
    for obj in objects:
        offsets.append(len(body))
        body.extend(obj)

    xref_pos = len(body)
    body.extend(f"xref\n0 {len(offsets)}\n".encode("latin-1"))
    body.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        body.extend(f"{off:010d} 00000 n \n".encode("latin-1"))

    body.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "latin-1"
        )
    )
    return bytes(body)
