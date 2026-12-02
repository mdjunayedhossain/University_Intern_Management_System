"""
File exporters written with the standard library only (D-015 replaces D-010's openpyxl/reportlab).

``SimplePDF``: A4 PDF 1.4 with Helvetica text, lines, filled rectangles and simple tables.
``build_xlsx``: minimal Office Open XML workbook (one sheet, inline strings, numbers, bold header).
Both open in standard readers (Adobe/Edge/Chrome PDF viewers, Excel/LibreOffice).
"""

import io
import zipfile
from decimal import Decimal
from xml.sax.saxutils import escape

A4 = (595.28, 841.89)


def _pdf_text(value):
    """Encode text for a PDF literal string (WinAnsi subset; unsupported characters become '?')."""
    text = str(value).replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
    return text.encode('cp1252', errors='replace').decode('latin-1')


def _hex_to_rgb(hex_color):
    h = hex_color.lstrip('#')
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


# Approximate Helvetica widths (per 1000 units) for wrapping and centring.
_NARROW = set('iljtfrI.,;:!|\' ')
_WIDE = set('mwMW@%')


def text_width(text, size):
    units = 0
    for ch in str(text):
        units += 280 if ch in _NARROW else 830 if ch in _WIDE else 720 if ch.isupper() else 520
    return units * size / 1000


def wrap(text, size, max_width):
    lines = []
    for paragraph in str(text).split('\n'):
        words, line = paragraph.split(' '), ''
        for word in words:
            candidate = f'{line} {word}'.strip()
            if text_width(candidate, size) <= max_width or not line:
                line = candidate
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


class SimplePDF:
    """Tiny page-description helper. Coordinates are points from the bottom-left corner."""

    def __init__(self, title='UIMS document', landscape=False):
        self.width, self.height = (A4[1], A4[0]) if landscape else A4
        self.title = title
        self.pages = []
        self.ops = None
        self.new_page()

    def new_page(self):
        self.ops = []
        self.pages.append(self.ops)

    def text(self, x, y, value, size=11, bold=False, color='#1B2430', align='left'):
        if align == 'center':
            x -= text_width(value, size) / 2
        elif align == 'right':
            x -= text_width(value, size)
        r, g, b = _hex_to_rgb(color)
        font = 'F2' if bold else 'F1'
        self.ops.append(f'BT {r:.3f} {g:.3f} {b:.3f} rg /{font} {size} Tf {x:.2f} {y:.2f} Td ({_pdf_text(value)}) Tj ET')

    def paragraph(self, x, y, value, size=11, max_width=400, leading=None, **kwargs):
        leading = leading or size * 1.45
        for line in wrap(value, size, max_width):
            self.text(x, y, line, size=size, **kwargs)
            y -= leading
        return y

    def rect(self, x, y, w, h, fill=None, stroke=None, line_width=1):
        parts = [f'{line_width} w']
        if fill:
            parts.append('%.3f %.3f %.3f rg' % _hex_to_rgb(fill))
        if stroke:
            parts.append('%.3f %.3f %.3f RG' % _hex_to_rgb(stroke))
        op = 'B' if fill and stroke else 'f' if fill else 'S'
        parts.append(f'{x:.2f} {y:.2f} {w:.2f} {h:.2f} re {op}')
        self.ops.append(' '.join(parts))

    def line(self, x1, y1, x2, y2, color='#E2E7EE', width=1):
        r, g, b = _hex_to_rgb(color)
        self.ops.append(f'{width} w {r:.3f} {g:.3f} {b:.3f} RG {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S')

    def table(self, x, y, headers, rows, col_widths, size=9, bottom=50, header_fill='#1F3A5F'):
        """Draw a table, adding pages when needed. Returns the y below the table."""
        row_h = size * 2

        def draw_header(top):
            self.rect(x, top - row_h, sum(col_widths), row_h, fill=header_fill)
            cx = x
            for h, w in zip(headers, col_widths):
                self.text(cx + 4, top - row_h + size * 0.65, str(h)[:60], size=size, bold=True, color='#FFFFFF')
                cx += w
            return top - row_h

        y = draw_header(y)
        for i, row in enumerate(rows):
            if y - row_h < bottom:
                self.new_page()
                y = draw_header(self.height - 50)
            if i % 2:
                self.rect(x, y - row_h, sum(col_widths), row_h, fill='#F4F6F9')
            cx = x
            for value, w in zip(row, col_widths):
                text = '' if value is None else str(value)
                max_chars = max(int(w / (size * 0.52)), 3)
                if len(text) > max_chars:
                    text = text[:max_chars - 1] + '…'
                self.text(cx + 4, y - row_h + size * 0.65, text, size=size)
                cx += w
            y -= row_h
        return y

    def render(self):
        objects = []

        def add(body):
            objects.append(body)
            return len(objects)

        catalog = add(None)
        pages_obj = add(None)
        font_regular = add(b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>')
        font_bold = add(b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>')
        page_ids = []
        for ops in self.pages:
            stream = '\n'.join(ops).encode('latin-1')
            content = add(b'<< /Length %d >>\nstream\n' % len(stream) + stream + b'\nendstream')
            page_ids.append(add((
                f'<< /Type /Page /Parent {pages_obj} 0 R /MediaBox [0 0 {self.width:.2f} {self.height:.2f}] '
                f'/Resources << /Font << /F1 {font_regular} 0 R /F2 {font_bold} 0 R >> >> /Contents {content} 0 R >>'
            ).encode('latin-1')))
        objects[catalog - 1] = f'<< /Type /Catalog /Pages {pages_obj} 0 R >>'.encode()
        kids = ' '.join(f'{pid} 0 R' for pid in page_ids)
        objects[pages_obj - 1] = f'<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>'.encode()
        info = add(f'<< /Title ({_pdf_text(self.title)}) /Producer (UIMS) >>'.encode('latin-1'))

        out = io.BytesIO()
        out.write(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
        offsets = []
        for number, body in enumerate(objects, start=1):
            offsets.append(out.tell())
            out.write(f'{number} 0 obj\n'.encode() + body + b'\nendobj\n')
        xref = out.tell()
        out.write(f'xref\n0 {len(objects) + 1}\n0000000000 65535 f \n'.encode())
        for off in offsets:
            out.write(f'{off:010d} 00000 n \n'.encode())
        out.write(f'trailer\n<< /Size {len(objects) + 1} /Root {catalog} 0 R /Info {info} 0 R >>\n'
                  f'startxref\n{xref}\n%%EOF\n'.encode())
        return out.getvalue()


# --- XLSX --------------------------------------------------------------------------------------------------------

def _col_letter(index):
    letters = ''
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def _cell(ref, value, style=0):
    if value is None or value == '':
        return f'<c r="{ref}" s="{style}"/>'
    if isinstance(value, bool):
        value = 'Yes' if value else 'No'
    if isinstance(value, (int, float, Decimal)):
        return f'<c r="{ref}" s="{style}"><v>{value}</v></c>'
    text = escape(str(value))
    return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'


def build_xlsx(headers, rows, sheet_name='Report', title=None):
    """Return bytes of a one-sheet .xlsx workbook. Optional title row above the header."""
    sheet_rows = []
    r = 1
    if title:
        sheet_rows.append(f'<row r="{r}">{_cell("A1", title, 2)}</row>')
        r += 2
    sheet_rows.append(f'<row r="{r}">' + ''.join(_cell(f'{_col_letter(i)}{r}', h, 1) for i, h in enumerate(headers)) + '</row>')
    for row in rows:
        r += 1
        sheet_rows.append(f'<row r="{r}">' + ''.join(_cell(f'{_col_letter(i)}{r}', v) for i, v in enumerate(row)) + '</row>')
    widths = []
    for i, h in enumerate(headers):
        longest = max([len(str(h))] + [len(str(row[i])) for row in rows if i < len(row) and row[i] is not None])
        widths.append(min(max(longest + 2, 10), 60))
    cols = ''.join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths))
    sheet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             f'<cols>{cols}</cols><sheetData>{"".join(sheet_rows)}</sheetData></worksheet>')
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              '<fonts count="3"><font><sz val="11"/><name val="Calibri"/></font>'
              '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>'
              '<font><b/><sz val="14"/><name val="Calibri"/></font></fonts>'
              '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
              '<fill><patternFill patternType="solid"><fgColor rgb="FF1F3A5F"/></patternFill></fill></fills>'
              '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>'
              '<cellXfs count="3"><xf/><xf fontId="1" fillId="2" applyFont="1" applyFill="1"/>'
              '<xf fontId="2" applyFont="1"/></cellXfs></styleSheet>')
    safe_name = escape(sheet_name[:31])
    workbook = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                f'<sheets><sheet name="{safe_name}" sheetId="1" r:id="rId1"/></sheets></workbook>')
    content_types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                     '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                     '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                     '</Types>')
    root_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                 '</Relationships>')
    wb_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
               '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
               '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
               '</Relationships>')
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', content_types)
        z.writestr('_rels/.rels', root_rels)
        z.writestr('xl/workbook.xml', workbook)
        z.writestr('xl/_rels/workbook.xml.rels', wb_rels)
        z.writestr('xl/styles.xml', styles)
        z.writestr('xl/worksheets/sheet1.xml', sheet)
    return out.getvalue()
