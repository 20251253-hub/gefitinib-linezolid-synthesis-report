"""Export supplied Markdown to DOCX and optionally a page-checked Word PDF."""

import argparse
import hashlib
from io import BytesIO
import json
from pathlib import Path, PureWindowsPath
import re
from statistics import median
import subprocess
import tempfile
from urllib.parse import urlsplit

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.image.exceptions import InvalidImageStreamError, UnexpectedEndOfFileError, UnrecognizedImageError
from docx.image.image import Image
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Emu, Mm, Pt, RGBColor, Twips
from pypdf import PdfReader
from pypdf.errors import PdfReadError


SOLAR_MODELS = {
    prefix + name
    for prefix in ("", "upstage/")
    for name in ("solar-pro-4", "solar-pro4", "solar-pro-4-260806", "solar-pro4-260806")
}
FONT = "Malgun Gothic"
MAX_PAGES = 20
FIGURE_WIDTH_FRACTION = 0.8
FIGURE_MAX_HEIGHT = Mm(52)
DESTINATION = r"<[^<>\r\n]+>|(?:[^()\s<>]|\([^()\s<>]*\))+"
LINK = rf"\[(?P<label>[^\[\]]+)\]\((?P<destination>{DESTINATION})\)"
IMAGE = re.compile(r"!\[(?P<alt>[^\[\]]*)\]\((?P<path>" + DESTINATION + r")\)")
WRITER_GENERATION_SCHEMA = "solar-writer-generation-v1"
PI_GENERATION_SCHEMA = "pi-writer-generation-v1"
CODE_SPAN = r"(?<!`)`(?P<literal>[^`\r\n]+)`(?!`)"
INLINE = re.compile(
    r"""(?P<escape>\\[!"#$%&'()*+,\-./:;<=>?@\[\]\\^_|~`])"""
    rf"|{CODE_SPAN}"
    r"|(?P<bold>\*\*)"
    rf"|(?P<link>{LINK})"
    r"|(?P<unsupported>!\[|\]\(|\]\[|\*|__|(?<!\w)_[^\s_][^_]*_(?!\w)"
    r"|`|\[\^[^\]\r\n]+\]|~~|\$[^$]+\$|</?[A-Za-z][^>]*>|<!--)"
)
LIST_ITEM = re.compile(r"(?P<marker>[-+*]|\d+[.)])(?P<gap>[ \t]+)(?P<body>\S.*)")
TABLE_TOKEN = re.compile(rf"\\.|{CODE_SPAN}|[^\\|`]+|[\\|`]")
ASSESSMENT_HEADERS = ("보조 항목", "추가한 이유", "근거와 판단의 한계", "합성 전 확인사항")
UNSUPPORTED_BLOCK = re.compile(r"^(?:>|#{1,6}(?:$|[^ ])|#{7,}"
                               r"|~{3,}|```|:{3,}|\[[^]]+\]:|\|? *:?-{3,}:? *$"
                               r"|(?:[-*_] *){3,}$|=+$|<!)")


class ExportError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise ExportError(message)


def local_path(value, base, label):
    require(isinstance(value, str) and value.strip() and not any(ord(c) < 32 for c in value),
            f"{label} must be a local file path")
    windows = PureWindowsPath(value)
    require(not re.match(r"[a-z][a-z0-9+.-]*://", value, re.I)
            and not value.startswith(("//", "\\\\"))
            and (not windows.drive or windows.is_absolute()) and ":" not in windows.name,
            f"{label} must be a local file path")
    path = (base / value).resolve(strict=True)
    require(path.is_file() and not str(path).startswith(("//", "\\\\")),
            f"{label} must be a local file")
    return path


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def unique_fields(pairs):
    fields = {}
    for key, value in pairs:
        require(key not in fields, f"Duplicate generation manifest field {key!r}")
        fields[key] = value
    return fields


def verify_pi_generation(record, root, markdown):
    require(record["model"] == "solar-pro4" and record.get("harness") == "pi"
            and record.get("provider") == "upstage-direct" and record.get("api") == "openai-completions"
            and record.get("thinking") in ("off", "high"),
            "Invalid Pi generation model, harness, provider, API, or thinking level")
    require(markdown == root / "job/report.md", "Pi generation requires the run's job/report.md")
    name = record.get("transcript_path")
    require(isinstance(name, str) and re.fullmatch(r"sessions/[A-Za-z0-9_.-]+\.jsonl", name),
            "Pi generation transcript must be a session JSONL in the run")
    transcript = local_path(name, root, "Generation transcript")
    require(transcript == root / name,
            "Pi generation transcript must be a session JSONL in the run")
    for field, name, label in (
        ("events_sha256", "evidence/events.jsonl", "Pi event log"),
        ("job_manifest_sha256", "job/job-manifest.json", "Pi job manifest"),
    ):
        digest = record.get(field)
        require(isinstance(digest, str) and re.fullmatch(r"[0-9a-fA-F]{64}", digest),
                f"Generation manifest {field} must be a SHA-256 digest")
        artifact = local_path(name, root, label)
        require(artifact == root / name and not artifact.samefile(markdown) and not artifact.samefile(transcript),
                f"{label} must be a separate file within the run")
        data = artifact.read_bytes()
        require(data.strip() and sha256(data) == digest.lower(), f"{label} is empty or has a SHA-256 mismatch")
    return transcript


def verify_manifest(path, markdown, markdown_bytes):
    record = json.loads(path.read_bytes(), object_pairs_hook=unique_fields)
    require(isinstance(record, dict), "Generation manifest must be a JSON object")
    model = record.get("model")
    require(isinstance(model, str) and model in SOLAR_MODELS,
            "Generation manifest model must be an accepted Solar Pro 4 identifier")
    for field in ("markdown_sha256", "transcript_sha256"):
        digest = record.get(field)
        require(isinstance(digest, str) and re.fullmatch(r"[0-9a-fA-F]{64}", digest),
                f"Generation manifest {field} must be a SHA-256 digest")
    require(sha256(markdown_bytes) == record["markdown_sha256"].lower(), "Markdown SHA-256 mismatch")
    schema = record.get("schema")
    if schema == PI_GENERATION_SCHEMA or record.get("harness") == "pi":
        require(schema == PI_GENERATION_SCHEMA, "Pi generation requires its dedicated manifest schema")
        transcript = verify_pi_generation(record, path.parent, markdown)
    else:
        transcript = local_path(record.get("transcript_path"), path.parent, "Generation transcript")
    require(not transcript.samefile(markdown) and not transcript.samefile(path),
            "Generation transcript must be a separate file")
    data = transcript.read_bytes()
    require(data.strip() and sha256(data) == record["transcript_sha256"].lower(),
            "Generation transcript is empty or has a SHA-256 mismatch")
    if "image_sha256" not in record and schema not in (WRITER_GENERATION_SCHEMA, PI_GENERATION_SCHEMA):
        return None
    images = record.get("image_sha256")
    require(isinstance(images, dict) and all(isinstance(value, str) and re.fullmatch(r"[0-9a-fA-F]{64}", value)
                                             for value in images.values()),
            "Generation manifest image_sha256 must map image paths to SHA-256 digests")
    require(images.keys() == set(report_image_paths(markdown_bytes.decode("utf-8-sig"))),
            "Generation manifest image paths do not match the Markdown")
    return {name: value.lower() for name, value in images.items()}


def configure_document(document, draft):
    section = document.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.top_margin = section.bottom_margin = Mm(20)
    section.left_margin = section.right_margin = Mm(18)
    section.header_distance = section.footer_distance = Mm(9)
    styles = document.styles
    for name in ["Normal", "Header", "Footer", *(f"Heading {i}" for i in range(1, 7))]:
        style = styles[name]
        style.font.name = FONT
        # Word's built-in Heading 4 and lower are italic, which made the
        # fourth-level titles in the properties section lean while every
        # other heading stood upright.
        if name.startswith("Heading"):
            style.font.italic = False
        properties = style.element.get_or_add_rPr()
        fonts = properties.rFonts
        for attr in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
            fonts.attrib.pop(qn(f"w:{attr}"), None)
        for attr in ("ascii", "hAnsi", "eastAsia", "cs"):
            fonts.set(qn(f"w:{attr}"), FONT)
        language = properties.find(qn("w:lang"))
        if language is None:
            language = OxmlElement("w:lang")
            properties.append(language)
        language.set(qn("w:eastAsia"), "ko-KR")
    styles["Normal"].font.size = Pt(10.5)
    styles["Normal"].paragraph_format.space_after = Pt(6)
    document.core_properties.author = ""
    if draft:
        header = section.header.paragraphs[0]
        header.alignment = WD_ALIGN_PARAGRAPH.CENTER
        label = header.add_run("DRAFT · 초안 / Solar 최종본 아님")
        label.bold = True
        label.font.size = Pt(10)
        label.font.color.rgb = RGBColor.from_string("8B2525")
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), " PAGE ")
    field.append(footer.add_run("1")._r)
    footer._p.append(field)
    return section


def destination(token):
    return token[1:-1] if token.startswith("<") else token


# The skill has the writer address every figure by its public raw URL, so the
# report renders on the repository page where there are no local files. The
# same bytes sit in the job folder the export reads, so resolve that address
# back to its file instead of refusing it. Only the job prefix is accepted,
# and the file still has to exist under the report's own folder.
RAW_IMAGE = re.compile(r"https://raw\.githubusercontent\.com/[^/]+/[^/]+/[^/]+/job/(?P<path>.+)")


def image_target(token):
    """The report-relative file an image address names."""
    name = destination(token)
    match = RAW_IMAGE.fullmatch(name)
    return match["path"] if match else name


def report_image_paths(text):
    return tuple(dict.fromkeys(image_target(match["path"]) for line in text.splitlines()
                               if (match := IMAGE.fullmatch(line.strip()))))


def hyperlink(paragraph, target):
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), paragraph.part.relate_to(target, RELATIONSHIP_TYPE.HYPERLINK, is_external=True))
    paragraph._p.append(link)
    return link


def asterisk_hint(text, match):
    before = text[:match.start()].rsplit("\n", 1)[-1]
    after = text[match.end():].split("\n", 1)[0]
    if after and not after[0].isspace() and not re.search(r"\w$", before):
        closing = next((token for token in INLINE.finditer(after) if token["unsupported"] == "*"), None)
        if (closing and closing.start() > 0 and not after[closing.start() - 1].isspace()
                and not re.match(r"\w", after[closing.end():])):
            return "Single-asterisk emphasis is unsupported. Use a plain caption or **bold**."
    if (re.search(r"[\w)][ \t]*$", before) and re.match(r"[ \t]*[\w(]", after)
            and before[-1].isspace() == after[0].isspace()):
        return "Use the Unicode multiplication sign × or wrap the entire formula in single backticks."
    return "For a literal asterisk, use single backticks."


def write_inline(paragraph, text, location, *, default_bold=False, link=None):
    def add(value, bold, *, literal=False):
        if value:
            run = paragraph.add_run(value if literal else value.replace("\n", " "))
            if literal:
                run.font.name = "Consolas"
            if bold or default_bold:
                run.bold = True
            if link is not None:
                run.font.color.rgb = RGBColor.from_string("245A81")
                run.underline = True
                link.append(run._r)

    cursor = 0
    bold = False
    for match in INLINE.finditer(text):
        add(text[cursor:match.start()], bold)
        cursor = match.end()
        if match["escape"]:
            add(match[0][1:], bold)
        elif match["literal"] is not None:
            add(match["literal"], bold, literal=True)
        elif match["bold"]:
            bold = not bold
        elif match["link"]:
            target = destination(match["destination"])
            try:
                url = urlsplit(target)
                valid_target = (link is None and url.scheme in ("https", "http") and url.hostname
                                and url.username is None and (url.port is None or url.port > 0)
                                and not any(c.isspace() or ord(c) < 32 or c == "\\" for c in target))
            except ValueError:
                valid_target = False
            require(valid_target,
                    f"{location}: expected an HTTP(S) link without credentials or nested links")
            write_inline(paragraph, match["label"], location, default_bold=bold or default_bold,
                         link=hyperlink(paragraph, target))
        elif match["unsupported"] == "`":
            raise ExportError(f"{location}: unsupported inline Markdown. "
                              "Use single backticks around a nonempty span on one line.")
        elif match["unsupported"] == "*":
            raise ExportError(f"{location}: unsupported inline Markdown near '*'. {asterisk_hint(text, match)}")
        else:
            raise ExportError(f"{location}: unsupported inline Markdown near {match[0]!r}")
    require(not bold, f"{location}: unclosed bold span")
    add(text[cursor:], bold)


def table_cells(line):
    cells = [""]
    for match in TABLE_TOKEN.finditer(line):
        if match[0] == "|":
            cells.append("")
        else:
            cells[-1] += match[0]
    if len(cells) == 1:
        return []
    if line.startswith("|"):
        cells = cells[1:]
    if cells and not cells[-1]:
        cells = cells[:-1]
    return [cell.strip() for cell in cells]


def separator(line):
    cells = table_cells(line)
    return cells if cells and all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells) else []


def display_span(text):
    """Roughly how wide a cell prints. CJK glyphs take about two Latin widths."""
    return sum(2 if ord(character) > 0x2E7F else 1 for character in text.strip())


def content_weights(rows, columns):
    """Width weights from what each column actually holds.

    Equal columns put a one-word step label beside a paragraph and waste the
    page. Long cells wrap, so widen with the square root of their span rather
    than in proportion to it, and keep a floor so short columns stay readable.
    """
    seen = [[] for _ in range(columns)]
    for _, values in rows:
        for index, value in enumerate(values[:columns]):
            seen[index].append(display_span(value))
    # Weigh the median against the longest cell. The median alone kept a label
    # column wide while the column beside it, holding "64.8" in most rows and a
    # full sentence in two, was squeezed into a ribbon. The longest alone lets
    # one outlier swallow the page. Damp the result with a fractional power so a
    # paragraph column stays in bounds, and keep a floor so a one-word column
    # still fits its header.
    spans = [
        max((median(column) + max(column)) / 2 if column else 1, 1.0)
        for column in seen
    ]
    weights = [span ** 0.65 for span in spans]
    floor = max(weights) * 0.18
    return [max(weight, floor) for weight in weights]


def add_table(document, section, rows, alignments):
    columns = len(alignments)
    table = document.add_table(rows=len(rows), cols=columns)
    previous = table._tbl.getprevious()
    if previous is not None and previous.tag == qn("w:tbl"):
        # Word merges adjacent table nodes, including their repeating headers.
        gap = document.add_paragraph()
        gap.paragraph_format.space_before = Pt(0)
        gap.paragraph_format.space_after = Pt(4)
        gap.paragraph_format.line_spacing = Pt(1)
        gap.paragraph_format.keep_with_next = True
        table._tbl.addprevious(gap._p)
    table.style = "Table Grid"
    table.autofit = False
    available = section.page_width.twips - section.left_margin.twips - section.right_margin.twips
    table_width = table._tbl.tblPr.find(qn("w:tblW"))
    table_width.set(qn("w:type"), "dxa")
    table_width.set(qn("w:w"), str(available))
    headers = tuple(cell.strip("`* ").casefold() for cell in rows[0][1])
    split_body_rows = headers == ASSESSMENT_HEADERS
    profiles = {
        ("단계", "점수", "용매", "촉매·시약 슬롯", "출처"): [7, 13, 25, 35, 20],
        ("단계", "점수", "역할 미확정 성분", "온도 °c/k", "출처"): [7, 13, 35, 25, 20],
        ("단계", "원문·위치", "기질 관계", "조건", "결과·측정 범위"): [7, 23, 23, 23, 24],
    }
    weights = profiles.get(headers) or content_weights(rows, columns)
    widths = [int(available * weight // sum(weights)) for weight in weights]
    widths[-1] += available - sum(widths)
    for index, column in enumerate(table.columns):
        column.width = Twips(widths[index])
    for i, (row, (source_line, values)) in enumerate(zip(table.rows, rows)):
        properties = row._tr.get_or_add_trPr()
        if i == 0 or not split_body_rows:
            properties.append(OxmlElement("w:cantSplit"))
        if i == 0:
            properties.append(OxmlElement("w:tblHeader"))
        for j, (cell, value) in enumerate(zip(row.cells, values)):
            cell.width = table.columns[j].width
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.space_after = Pt(3)
            if i == 0:
                paragraph.paragraph_format.keep_with_next = True
            align = alignments[j]
            if align.endswith(":"):
                paragraph.alignment = (WD_ALIGN_PARAGRAPH.CENTER if align.startswith(":")
                                       else WD_ALIGN_PARAGRAPH.RIGHT)
            write_inline(paragraph, value, f"line {source_line}, column {j + 1}", default_bold=(i == 0))


def add_image(document, section, match, base, location, image_hashes=None):
    name = image_target(match["path"])
    try:
        path = local_path(name, base, "Image")
    except FileNotFoundError as error:
        raise ExportError(f"{location}: image does not exist: {match['path']}") from error
    require(path.suffix.lower() in (".png", ".jpg", ".jpeg"),
            f"{location}: only local PNG and JPEG images are supported")
    if image_hashes is not None:
        require(not PureWindowsPath(name).drive and not Path(name).is_absolute()
                and path.is_relative_to(base), f"{location}: bound image must be report-relative")
    blob = path.read_bytes()
    if image_hashes is not None:
        require(sha256(blob) == image_hashes.get(name), f"{location}: image SHA-256 mismatch: {name}")
    try:
        image = Image.from_blob(blob)
    except (InvalidImageStreamError, UnexpectedEndOfFileError, UnrecognizedImageError) as error:
        raise ExportError(f"{location}: cannot read image {match['path']}") from error
    require(image.content_type in ("image/png", "image/jpeg") and image.width > 0 and image.height > 0,
            f"{location}: expected a PNG or JPEG with positive dimensions")
    # A structure figure at full text width crowds out the page it explains.
    # Reaction schemes are wide and short, target structures nearly square, so
    # cap both dimensions: width keeps schemes legible, height keeps a single
    # molecule from taking half a page.
    text_width = section.page_width - section.left_margin - section.right_margin
    body_height = section.page_height - section.top_margin - section.bottom_margin - Mm(15)
    scale = min(1, text_width * FIGURE_WIDTH_FRACTION / image.width,
                min(FIGURE_MAX_HEIGHT, body_height) / image.height)
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.keep_with_next = True
    previous = paragraph._p.getprevious()
    if previous is not None and previous.tag == qn("w:tbl"):
        paragraph.paragraph_format.space_before = Pt(4)
    shape = paragraph.add_run().add_picture(BytesIO(blob), width=Emu(round(image.width * scale)),
                                            height=Emu(round(image.height * scale)))
    shape._inline.docPr.set("descr", match["alt"])


def markdown_document(text, source, draft, *, image_hashes=None):
    document = Document()
    section = configure_document(document, draft)
    body = []

    def flush():
        if body:
            start, _ = body[0]
            write_inline(document.add_paragraph(), "\n".join(line for _, line in body), f"line {start}")
            body.clear()

    lines = text.splitlines()
    i = 0
    in_list = False
    while i < len(lines):
        raw = lines[i]
        line = raw.strip()
        location = f"line {i + 1}"
        if not line:
            flush()
            in_list = False
            i += 1
            continue
        require(not line.startswith(("```", "~~~")),
                f"{location}: unsupported Markdown block. Fenced code is unsupported.")
        heading = re.fullmatch(r"(#{1,6}) +(.+?)(?: +#+)?", line)
        image = IMAGE.fullmatch(line)
        alignments = separator(lines[i + 1].strip()) if i + 1 < len(lines) else []
        cells = table_cells(line) if alignments else []
        item = LIST_ITEM.fullmatch(line)
        if item and not cells:
            require(raw == raw.lstrip() and not LIST_ITEM.fullmatch(item["body"]),
                    f"{location}: nested or indented lists are unsupported")
        require(not raw.startswith(("    ", "\t")) and not raw.endswith(("  ", "\\")),
                f"{location}: unsupported indentation or Markdown hard line break")
        if heading:
            flush()
            in_list = False
            write_inline(document.add_heading(level=len(heading[1])), heading[2], location)
        elif image:
            flush()
            in_list = False
            add_image(document, section, image, source.parent, location, image_hashes)
        elif cells:
            flush()
            in_list = False
            rows = [(i + 1, cells)]
            i += 2
            while i < len(lines) and lines[i].strip():
                row = table_cells(lines[i].strip())
                require(len(row) == len(alignments) and not separator(lines[i].strip()),
                        f"line {i + 1}: malformed table row or missing blank line after table")
                rows.append((i + 1, row))
                i += 1
            require(len(cells) == len(alignments), f"{location}: table header and separator differ")
            require(len(rows) > 1, f"{location}: empty table has no data rows")
            add_table(document, section, rows, alignments)
            continue
        elif item:
            flush()
            paragraph = document.add_paragraph(style="List Paragraph")
            paragraph.paragraph_format.left_indent = Mm(8)
            paragraph.paragraph_format.first_line_indent = Mm(-4)
            # Keep the authored marker instead of allowing Word to renumber the items.
            paragraph.add_run(item["marker"] + item["gap"])
            write_inline(paragraph, item["body"], location)
            in_list = True
        else:
            require(not line.startswith("|") and not separator(line) and not UNSUPPORTED_BLOCK.match(line),
                    f"{location}: unsupported Markdown block or malformed table")
            require(not in_list, f"{location}: list items must each fit on one source line")
            body.append((i + 1, line))
        i += 1
    flush()
    require(len(document.element.body) > 1, "Markdown has no report content")
    return document


def check_pdf_pages(path):
    with path.open("rb") as stream:
        pages = len(PdfReader(stream).pages)
    require(1 <= pages <= MAX_PAGES, f"PDF has {pages} pages. The limit is {MAX_PAGES}.")
    return pages


def export_pdf(docx_path, pdf_path, *, expected_docx_sha256=None):
    docx_bytes = docx_path.read_bytes()
    docx_hash = sha256(docx_bytes)
    require(expected_docx_sha256 is None or docx_hash == expected_docx_sha256,
            "DOCX changed before PDF conversion")
    with tempfile.TemporaryDirectory(dir=pdf_path.parent) as directory:
        staged_docx = Path(directory) / "report.docx"
        staged_pdf = Path(directory) / "report.pdf"
        staged_docx.write_bytes(docx_bytes)
        script = Path(__file__).with_name("export_pdf.ps1")
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-STA", "-File", str(script),
             "-Docx", str(staged_docx), "-Pdf", str(staged_pdf)], check=False,
        )
        require(result.returncode == 0, "Word PDF export failed")
        pages = check_pdf_pages(staged_pdf)
        require(sha256(staged_docx.read_bytes()) == docx_hash and sha256(docx_path.read_bytes()) == docx_hash,
                "DOCX changed during PDF conversion")
        with pdf_path.open("xb") as output:
            output.write(staged_pdf.read_bytes())
    return pages


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--markdown", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="new DOCX path")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generation-manifest", type=Path)
    mode.add_argument("--draft", action="store_true")
    parser.add_argument("--pdf", type=Path, help="new PDF path to export and check")
    args = parser.parse_args(argv)
    try:
        source = args.markdown.resolve(strict=True)
        output = args.output.resolve()
        pdf = args.pdf.resolve() if args.pdf else None
        require(output.suffix.lower() == ".docx" and not output.exists(), "Provide a new .docx output path")
        if pdf is not None:
            require(pdf.suffix.lower() == ".pdf" and not pdf.exists(), "Provide a new .pdf output path")
        raw = source.read_bytes()
        image_hashes = (verify_manifest(args.generation_manifest.resolve(strict=True), source, raw)
                        if args.generation_manifest else None)
        document = markdown_document(raw.decode("utf-8-sig"), source, args.draft, image_hashes=image_hashes)
        buffer = BytesIO()
        document.save(buffer)
        docx_bytes = buffer.getvalue()
        with output.open("xb") as stream:
            stream.write(docx_bytes)
        if pdf is not None:
            pages = export_pdf(output, pdf, expected_docx_sha256=sha256(docx_bytes))
            print(f"PDF page count verified: {pages}/{MAX_PAGES}")
    except (OSError, ValueError, PdfReadError) as error:
        parser.exit(1, f"Report export failed: {error}\n")
    mode_label = "Draft" if args.draft else "Manifest hashes and recorded model identifier checked"
    print(f"{mode_label}. DOCX written.")


if __name__ == "__main__":
    main()
