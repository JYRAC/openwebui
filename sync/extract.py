"""Office と PDF から本文を取り出す(同期の Actions だけで使う)。"""
import io

OOXML = 'application/vnd.openxmlformats-officedocument.'


def _docx(f):
    import docx
    d = docx.Document(f)
    lines = [p.text for p in d.paragraphs]
    for table in d.tables:
        lines += ['\t'.join(c.text for c in row.cells) for row in table.rows]
    return lines


def _xlsx(f):
    import openpyxl
    book = openpyxl.load_workbook(f, read_only=True, data_only=True)
    for sheet in book.worksheets:
        yield sheet.title
        for row in sheet.iter_rows(values_only=True):
            if any(v is not None for v in row):
                yield '\t'.join('' if v is None else str(v) for v in row)


def _pptx(f):
    import pptx
    for slide in pptx.Presentation(f).slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                yield shape.text_frame.text
            elif shape.has_table:
                for row in shape.table.rows:
                    yield '\t'.join(c.text for c in row.cells)


def _pdf(f):
    import pypdf
    return [page.extract_text() or '' for page in pypdf.PdfReader(f).pages]


EXTRACTORS = {
    OOXML + 'wordprocessingml.document': _docx,
    OOXML + 'spreadsheetml.sheet': _xlsx,
    OOXML + 'presentationml.presentation': _pptx,
    'application/pdf': _pdf,
}


def extract(mime, data):
    return '\n'.join(EXTRACTORS[mime](io.BytesIO(data))).strip()
