"""Excel and PDF files for reports, written with the standard library only."""
import io
import re
import zipfile
from xml.sax.saxutils import escape

from .reports import fmt

BOLD_STYLES = ("head", "group", "sub", "total")

# ---------------------------------------------------------------- Excel (.xlsx)

_STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<numFmts count="2"><numFmt numFmtId="164" formatCode="#,##0.00"/><numFmt numFmtId="165" formatCode="#,##0.00&quot; Dr&quot;;#,##0.00&quot; Cr&quot;;&quot;-&quot;"/></numFmts>
<fonts count="3"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="14"/><name val="Calibri"/></font></fonts>
<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>
<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="7">
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>
<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="164" fontId="1" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyFont="1"/>
<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>
<xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="165" fontId="1" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyFont="1"/>
</cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>"""
_NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml"


def _column(i):
    name = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        name = chr(65 + r) + name
    return name


def _sheet(rep):
    rows = []

    def text(ref, value, style=0):
        return f'<c r="{ref}" t="inlineStr" s="{style}"><is><t xml:space="preserve">{escape(value)}</t></is></c>'

    def number(ref, value, style):
        return f'<c r="{ref}" s="{style}"><v>{float(value)!r}</v></c>'

    rows.append(f'<row r="1">{text("A1", rep.title, 4)}</row>')
    rows.append(f'<row r="2">{text("A2", rep.subtitle)}</row>')
    rows.append('<row r="4">' + "".join(text(f"{_column(i)}4", c, 1) for i, c in enumerate(rep.columns)) + "</row>")
    r = 4
    for row in rep.rows:
        r += 1
        bold = row.style in BOLD_STYLES
        cells = []
        for i, (value, kind) in enumerate(zip(row.cells, rep.kinds)):
            ref = f"{_column(i)}{r}"
            if value is None or value == "":
                continue
            if isinstance(value, (int, float)) and kind != "qty":
                cells.append(number(ref, value, (6 if bold else 5) if kind == "drcr" else (3 if bold else 2)))
            elif isinstance(value, (int, float)):
                cells.append(number(ref, value, 1 if bold else 0))
            else:
                cells.append(text(ref, ("    " * row.level if i == 0 else "") + value, 1 if bold else 0))
        rows.append(f'<row r="{r}">{"".join(cells)}</row>')
    if rep.note:
        rows.append(f'<row r="{r + 2}">{text(f"A{r + 2}", rep.note)}</row>')
    widths = [42 if i in (0, rep.grow) else 16 if kind != "text" else 14 for i, kind in enumerate(rep.kinds)]
    cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths))
    return f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<worksheet {_NS}><cols>{cols}</cols><sheetData>{"".join(rows)}</sheetData></worksheet>'


def xlsx(reports):
    """An Excel workbook with one sheet per report."""
    names = []
    for rep in reports:
        base = re.sub(r"[\[\]:*?/\\]", "", rep.title)[:28] or "Sheet"
        name, n = base, 2
        while name.lower() in (x.lower() for x in names):
            name, n = f"{base[:26]} {n}", n + 1
        names.append(name)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        overrides = "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="{_CT}.worksheet+xml"/>'
                            for i in range(1, len(reports) + 1))
        z.writestr("[Content_Types].xml", f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="{_CT}.sheet.main+xml"/>
<Override PartName="/xl/styles.xml" ContentType="{_CT}.styles+xml"/>{overrides}</Types>""")
        z.writestr("_rels/.rels", f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="{_PKG}"><Relationship Id="rId1" Type="{_REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>""")
        sheets = "".join(f'<sheet name="{escape(n, {chr(34): "&quot;"})}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(names, 1))
        z.writestr("xl/workbook.xml", f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook {_NS} xmlns:r="{_REL}"><sheets>{sheets}</sheets></workbook>""")
        rels = "".join(f'<Relationship Id="rId{i}" Type="{_REL}/worksheet" Target="worksheets/sheet{i}.xml"/>'
                       for i in range(1, len(reports) + 1))
        z.writestr("xl/_rels/workbook.xml.rels", f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="{_PKG}">{rels}<Relationship Id="rIdStyles" Type="{_REL}/styles" Target="styles.xml"/></Relationships>""")
        z.writestr("xl/styles.xml", _STYLES)
        for i, rep in enumerate(reports, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", _sheet(rep))
    return out.getvalue()


# ---------------------------------------------------------------- PDF

# Helvetica character widths (1/1000 em) for ASCII 32-126, from the standard font metrics.
_WIDTHS = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, *[556] * 10, 278, 278, 584, 584, 584,
           556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722,
           667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833,
           556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584]
PAGE_W, PAGE_H, MARGIN = 595, 842, 40


def _width(text, size, bold=False):
    w = sum(_WIDTHS[ord(c) - 32] if 32 <= ord(c) <= 126 else 556 for c in text)
    return w * size / 1000 * (1.06 if bold else 1)


def _fit(text, width, size, bold):
    if _width(text, size, bold) <= width:
        return text
    while text and _width(text + "...", size, bold) > width:
        text = text[:-1]
    return text + "..."


def _escape(text):
    text = text.encode("latin-1", "replace").decode("latin-1")
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


class _Pages:
    def __init__(self):
        self.pages, self.ops, self.y = [], None, 0

    def new(self):
        self.ops = []
        self.pages.append(self.ops)
        self.y = PAGE_H - MARGIN

    def text(self, x, y, text, size=9, bold=False, right=False, gray=False):
        if right:
            x -= _width(text, size, bold)
        color = "0.45 g " if gray else ""
        self.ops.append(f"BT {color}/{'F2' if bold else 'F1'} {size} Tf {x:.2f} {y:.2f} Td ({_escape(text)}) Tj ET{' 0 g' if gray else ''}")

    def line(self, y, x1=MARGIN, x2=PAGE_W - MARGIN, weight=0.5):
        self.ops.append(f"0.7 G {weight} w {x1} {y:.2f} m {x2} {y:.2f} l S 0 G")


def _layout(rep):
    """Column (left, width, right-aligned) positions across the printable width; unsized columns share what is left."""
    widths = rep.widths or [None] + [80 if kind == "text" else 78 for kind in rep.kinds[1:]]
    free = PAGE_W - 2 * MARGIN - sum(w for w in widths if w)
    share = free / (sum(1 for w in widths if not w) or 1)
    x, out = MARGIN, []
    for w, kind in zip(widths, rep.kinds):
        out.append((x, w or share, kind != "text"))
        x += w or share
    return out


def pdf(reports, heading="Khata"):
    """A PDF with each report starting on a new page, headed and numbered."""
    doc = _Pages()
    for rep in reports:
        cols = _layout(rep)
        doc.new()

        def column_heads():
            for (x, w, right), name in zip(cols, rep.columns):
                doc.text(x + w - 4 if right else x, doc.y, _fit(name, w - 6, 8, True), 8, True, right)
            doc.line(doc.y - 5)
            doc.y -= 18

        doc.text(MARGIN, doc.y, rep.title, 15, True)
        doc.y -= 16
        doc.text(MARGIN, doc.y, rep.subtitle, 9, gray=True)
        doc.y -= 22
        column_heads()
        for n, row in enumerate(rep.rows):
            if doc.y < MARGIN + 30:
                doc.new()
                doc.text(MARGIN, doc.y, f"{rep.title} (continued)", 10, True)
                doc.y -= 20
                column_heads()
            bold = row.style in BOLD_STYLES
            if row.style in ("sub", "total") and n:
                doc.line(doc.y + 10, weight=0.8 if row.style == "total" else 0.4)
            if row.style == "head":
                doc.y -= 4
            for i, ((x, w, right), value, kind) in enumerate(zip(cols, row.cells, rep.kinds)):
                text = fmt(value, kind)
                if not text:
                    continue
                indent = 10 * row.level if i == 0 else 0
                text = _fit(text, w - 6 - indent, 9, bold)
                doc.text(x + w - 4 if right else x + indent, doc.y, text, 9, bold, right)
            doc.y -= 15
        if rep.note:
            doc.text(MARGIN, doc.y - 6, rep.note, 8, gray=True)
    for n, ops in enumerate(doc.pages, 1):
        doc.ops = ops
        doc.text(MARGIN, MARGIN - 18, heading, 8, gray=True)
        doc.text(PAGE_W - MARGIN, MARGIN - 18, f"Page {n} of {len(doc.pages)}", 8, right=True, gray=True)
    return _assemble(doc.pages)


def _assemble(pages):
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None,
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
    kids = []
    for ops in pages:
        stream = "\n".join(ops).encode("latin-1")
        kids.append(len(objects) + 1)
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] "
                       f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {len(objects) + 2} 0 R >>")
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>"
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        body = obj if isinstance(obj, bytes) else obj.encode("latin-1")
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)
