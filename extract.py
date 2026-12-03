"""File validation + text extraction (PDF text layer, OCR for scans/photos).

Engines (all optional at import time, chosen at run time):
  PDF text / rendering : PyMuPDF ("fitz") preferred, pdfplumber fallback
  OCR                  : pytesseract + the Tesseract program (install separately)
"""
import io
import os
import shutil
import statistics
from functools import lru_cache

from PIL import Image, ImageFilter, ImageOps

from .parse import looks_like_soil_report, parse_report

MAX_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 15
MIN_TEXT_CHARS_PER_PAGE = 60
Image.MAX_IMAGE_PIXELS = 60_000_000   # guard against decompression bombs


class ReportError(Exception):
    """User-facing problem with the uploaded file (message is safe to show).
    code: invalid_file | invalid_document | layout | ocr_unavailable | unreadable"""

    def __init__(self, message, code="invalid_file"):
        super().__init__(message)
        self.code = code


def sniff(data):
    if data[:5] == b"%PDF-":
        return "pdf"
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    return None


def validate_file(filename, data):
    if not data:
        raise ReportError("The file is empty.")
    if len(data) > MAX_BYTES:
        raise ReportError(f"File is too large (limit {MAX_BYTES // (1024 * 1024)} MB). Please upload a smaller or compressed copy.")
    kind = sniff(data)
    if kind is None:
        raise ReportError("Unsupported file. Please upload a PDF, JPG, JPEG or PNG soil report.")
    ext = os.path.splitext(filename or "")[1].lower().lstrip(".")
    if ext and ext not in ("pdf", "jpg", "jpeg", "png"):
        raise ReportError("Unsupported file type. Allowed: PDF, JPG, JPEG, PNG.")
    if ext in ("jpg", "jpeg") and kind != "jpeg" or ext == "png" and kind != "png" or ext == "pdf" and kind != "pdf":
        raise ReportError("The file content does not match its extension. Please upload the original file.")
    return kind


# ------------------------------------------------------------------ OCR
@lru_cache(maxsize=1)
def ocr_status():
    """(available, reason)."""
    try:
        import pytesseract
    except Exception:
        return False, "pytesseract is not installed (pip install pytesseract)"
    cmd = os.environ.get("TESSERACT_CMD")
    if not cmd:
        cmd = shutil.which("tesseract")
    if not cmd:
        for c in (r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"):
            if os.path.exists(c):
                cmd = c
                break
    if not cmd:
        return False, "The Tesseract OCR program is not installed or not on PATH (set TESSERACT_CMD)"
    pytesseract.pytesseract.tesseract_cmd = cmd
    try:
        pytesseract.get_tesseract_version()
    except Exception as e:
        return False, f"Tesseract could not be started: {e}"
    return True, cmd


def _prep(img):
    img = ImageOps.exif_transpose(img).convert("L")
    if img.width < 1800:
        s = 1800 / img.width
        img = img.resize((int(img.width * s), int(img.height * s)), Image.LANCZOS)
    img = ImageOps.autocontrast(img, cutoff=1)
    return img.filter(ImageFilter.SHARPEN)


def ocr_image(img):
    ok, why = ocr_status()
    if not ok:
        raise ReportError("This looks like a scanned report/photo, but OCR is unavailable: " + why +
                          ". You can enter the values manually instead.", "ocr_unavailable")
    import pytesseract
    img = _prep(img)
    try:
        osd = pytesseract.image_to_osd(img, output_type=pytesseract.Output.DICT)
        rot = int(osd.get("rotate", 0))
        if rot in (90, 180, 270):
            img = img.rotate(-rot, expand=True)
    except Exception:
        pass
    best, best_n = "", -1
    for cfg in ("--psm 6", "--psm 4", "--psm 11"):
        try:
            txt = pytesseract.image_to_string(img, config=cfg)
        except Exception:
            continue
        n = len(parse_report(txt)["params"])
        if n > best_n or (n == best_n and len(txt) > len(best)):
            best, best_n = txt, n
    return best


# ------------------------------------------------------------------ word rows
def rows_from_words(words):
    """words: iterable of (x0, y0, x1, y1, text) -> text with one line per visual row (columns kept in order)."""
    words = [w for w in words if str(w[4]).strip()]
    if not words:
        return ""
    heights = [w[3] - w[1] for w in words if w[3] > w[1]]
    tol = 0.55 * (statistics.median(heights) if heights else 8)
    words.sort(key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    rows, cur, cur_y = [], [], None
    for w in words:
        yc = (w[1] + w[3]) / 2
        if cur_y is None or abs(yc - cur_y) <= tol:
            cur.append(w)
            cur_y = yc if cur_y is None else (cur_y * (len(cur) - 1) + yc) / len(cur)
        else:
            rows.append(cur); cur, cur_y = [w], yc
    rows.append(cur)
    lines = []
    for r in rows:
        r.sort(key=lambda w: w[0])
        out, prev = "", None
        for w in r:
            if prev is not None:
                out += "   " if w[0] - prev[2] > 14 else " "
            out += str(w[4])
            prev = w
        lines.append(out)
    return "\n".join(lines)


# ------------------------------------------------------------------ PDF
def _pdf_pymupdf(data):
    import fitz  # PyMuPDF
    doc = fitz.open(stream=data, filetype="pdf")
    if doc.needs_pass:
        raise ReportError("This PDF is password protected. Please upload an unlocked copy.")
    if doc.page_count > MAX_PDF_PAGES:
        raise ReportError(f"PDF has too many pages (limit {MAX_PDF_PAGES}). Upload only the soil test pages.")
    texts, scanned_pages = [], 0
    for page in doc:
        words = [(w[0], w[1], w[2], w[3], w[4]) for w in page.get_text("words")]
        txt = rows_from_words(words)
        if len(txt.strip()) < MIN_TEXT_CHARS_PER_PAGE:
            scanned_pages += 1
            pix = page.get_pixmap(matrix=fitz.Matrix(300 / 72, 300 / 72))
            txt = ocr_image(Image.open(io.BytesIO(pix.tobytes("png"))))
        texts.append(txt)
    return "\n".join(texts), doc.page_count, scanned_pages, "PyMuPDF"


def _pdf_pdfplumber(data):
    import pdfplumber
    texts, scanned_pages = [], 0
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        if len(pdf.pages) > MAX_PDF_PAGES:
            raise ReportError(f"PDF has too many pages (limit {MAX_PDF_PAGES}). Upload only the soil test pages.")
        for page in pdf.pages:
            words = [(w["x0"], w["top"], w["x1"], w["bottom"], w["text"]) for w in page.extract_words()]
            txt = rows_from_words(words)
            if len(txt.strip()) < MIN_TEXT_CHARS_PER_PAGE:
                scanned_pages += 1
                img = page.to_image(resolution=300).original
                txt = ocr_image(img)
            texts.append(txt)
        n = len(pdf.pages)
    return "\n".join(texts), n, scanned_pages, "pdfplumber"


def read_pdf(data):
    try:
        import fitz  # noqa: F401
        have_fitz = True
    except Exception:
        have_fitz = False
    try:
        return _pdf_pymupdf(data) if have_fitz else _pdf_pdfplumber(data)
    except ReportError:
        raise
    except Exception as e:
        if have_fitz:   # try the fallback engine before giving up
            try:
                return _pdf_pdfplumber(data)
            except ReportError:
                raise
            except Exception:
                pass
        raise ReportError("The PDF could not be read (it may be damaged). Please upload a clearer copy or enter values manually.", "unreadable") from e


def read_image(data):
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Image.DecompressionBombError:
        raise ReportError("The image is too large to process. Please upload a smaller photo.")
    except Exception:
        raise ReportError("The image could not be opened. Please upload a clear JPG or PNG.")
    if min(img.size) < 300:
        raise ReportError("The image resolution is too low to read. Please upload a clearer, larger photo (at least 1000 px wide).")
    return ocr_image(img), 1, 1, "Tesseract OCR"


# ------------------------------------------------------------------ main entry
def extract_report(filename, data):
    """Validate + read + parse. Returns dict; raises ReportError for problems the farmer can fix."""
    kind = validate_file(filename, data)
    text, pages, scanned, engine = read_pdf(data) if kind == "pdf" else read_image(data)
    parsed = parse_report(text)
    found = [k for k, e in parsed["params"].items() if e["status"] == "found"]
    if not looks_like_soil_report(parsed):
        if parsed["keywords"] >= 5:
            raise ReportError("This looks like a soil report, but its layout is unusual and the values could not be matched to their "
                              "parameters reliably. Please enter the values manually from your report, or upload a clearer/standard copy.", "layout")
        raise ReportError("This document does not look like a soil laboratory report (no soil test values such as pH, N, P, K or "
                          "organic carbon were found). Please upload the correct report, a clearer copy, or enter the values manually.", "invalid_document")
    parsed.update(kind=kind, pages=pages, scanned_pages=scanned, engine=engine, text_chars=len(text),
                  ocr_used=scanned > 0, found_count=len(found))
    return parsed
