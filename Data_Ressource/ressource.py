"""

Source	Outil
Type réel du fichier (l'extension peut mentir)	filetype ou python-magic (lit les premiers octets)
PDF	pypdf, pdfplumber ou PyMuPDF
Word	python-docx
CSV / Excel	pandas
XML	lxml
Page web	requests + trafilatura ou BeautifulSoup
PDF scanné ou image	OCR avec pytesseract
Audio / vidéo 	ffmpeg + faster-whisper
Base de données	SQLAlchemy
owl directelly

"""
import shutil

from docx.table import Table
from docx.text.paragraph import Paragraph
import os
import sys

# Tesseract looks for language packs in TESSDATA_PREFIX.
# If it is already set (shell, .env, CI), keep that value.
# Otherwise use the pack shipped with the active env (conda or venv):
#   <env>/share/tessdata
# That stays the same on every machine, so no personal path goes into git.
if not os.environ.get("TESSDATA_PREFIX"):
    _tessdata = os.path.join(sys.prefix, "share", "tessdata")
    if os.path.isdir(_tessdata):
        os.environ["TESSDATA_PREFIX"] = _tessdata

if shutil.which("ffmpeg") is None:
    for _bin in (
        os.path.join(sys.prefix, "Library", "bin"),   # conda on Windows
        os.path.join(sys.prefix, "bin"),               # conda / venv on Linux and macOS
    ):
        if os.path.isdir(_bin):
            os.environ["PATH"] = _bin + os.pathsep + os.environ["PATH"]


# Goal: transform diverse sources into an ontology.


# There are two kinds of data:
#   - structured data (CSV, Excel, JSON, XML, databases): mapped to the ontology
#     with rules (tables -> classes, columns -> properties)
#   - unstructured data (audio, video, web pages, PDF, Word documents): converted
#     to text, then an LLM extracts the concepts and relations
"""
Goal: prepare diverse sources for an ontology (built in another file).

- Structured data (CSV, Excel, JSON, XML, databases): read as records
- Unstructured data (audio, video, images, web pages, PDF, Word documents):
  converted to text; an LLM extracts concepts and relations in a later step
- OWL files: loaded directly
"""
from pathlib import Path
# Standard library
import io
import tempfile


import unicodedata
import base64
from datetime import datetime, date
from decimal import Decimal
import numpy as np

import json                      # read_json, save_jsonl
import logging                   # messages and errors
import re                        # clean_text
import subprocess                # call ffmpeg (video_to_text)
from pathlib import Path

# File type detection
import filetype

# Structured data
import pandas as pd              # CSV and Excel
from lxml import etree           # XML
from sqlalchemy import MetaData, create_engine, select, make_url

# Documents and images
import pymupdf                   # PDF, and page images for OCR
import pytesseract               # OCR
from PIL import Image
from docx import Document        # Word

# Web
import requests
import trafilatura
from bs4 import BeautifulSoup
import LLM.LLM_Pipeline.LLM as llm

# Audio and video
from faster_whisper import WhisperModel

# Ontology
from rdflib import Graph, Literal  # read_owl

# create format dictionnaire for varient off source

# intern methods

def _jsonable(value):
    """
    Convert a value into a JSON-serializable type.

    :param value: a value coming from a CSV, a database, a JSON file...
    :return: the converted value (str, int, float, bool, None, list or dict)
    """
    # Containers: clean every element inside them (recursion)
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}  # JSON keys must be strings
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    if isinstance(value, np.ndarray):
        return [_jsonable(v) for v in value.tolist()]

    # Simple values
    if pd.isna(value):  # None, NaN, NaT, pd.NA -> None
        return None
    if isinstance(value, (datetime, date)):  # also covers pd.Timestamp
        return value.isoformat()  # date -> ISO text
    if isinstance(value, Decimal):
        return float(value)  # Decimal -> float
    if isinstance(value, bytes):  # binary data
        try:
            return value.decode("utf-8")  # valid UTF-8 text
        except UnicodeDecodeError:
            return base64.b64encode(value).decode("ascii")  # otherwise base64, nothing is lost
    if isinstance(value, np.generic):  # numpy number (int64, float64...)
        return value.item()  # -> plain Python type
    return value  # str, int, float, bool: unchanged

def _df_to_records(df: pd.DataFrame) -> list[dict]:
    """
    DataFrame --> list[dict]
    DataFrame -> list of JSON-safe dicts (one dict per row)."""
    # astype(object): keep plain Python values instead of numpy types
    records = df.astype(object).to_dict(orient="records")
    # _jsonable walks the whole list: rows (dicts) and cells (values)
    return _jsonable(records)

# methid to convert xml to dict because other source for structered data  doest need the conversation like the exel file by _df_to_records , jscon doesn need , data base doesn need also

def _xml_to_dict(element):
    """
    Convert one XML element into a dict (or a plain string for a leaf).

    - attributes -> keys prefixed with '@'   ({"@id": "1"})
    - child tags -> keys named after the tag (repeated tags become a list)
    - text       -> '#text' if the tag also has attributes or children
    """

    result = {f"@{k}": v for k, v in element.attrib.items()}


    for child in element:
        if not isinstance(child.tag, str):  # skip comments and processing instructions
            continue
        name = etree.QName(child).localname  # tag name without namespace
        value = _xml_to_dict(child)  # recursive call

        if name in result:  # repeated tag -> list
            if not isinstance(result[name], list):
                result[name] = [result[name]]
            result[name].append(value)
        else:
            result[name] = value


    text = (element.text or "").strip()
    if not result:  # leaf: no attribute, no child
        return text or None
    if text:  # mixed: keep the text under a reserved key
        result["#text"] = text
    return result
class StructuredReader:
    """Read structured data: load the raw content, then convert it to dicts."""

    # ---------------- CSV ----------------
    def load_csv(self, path: Path) -> pd.DataFrame:
        """Read the file -> raw DataFrame."""
        path = Path(path)
        for encoding in ("utf-8-sig", "latin-1"):
            try:
                return pd.read_csv(path, sep=None, engine="python", encoding=encoding)
            except UnicodeDecodeError:
                logger.warning("Encoding %s failed for %s", encoding, path.name)
        raise ValueError(f"Cannot decode {path}")

    def csv_to_records(self, df: pd.DataFrame) -> list[dict]:
        """DataFrame -> list of dicts."""
        return _df_to_records(df)

    def read_csv(self, path: Path) -> list[dict]:
        return self.csv_to_records(self.load_csv(path))

    # ---------------- Excel ----------------
    def load_excel(self, path: Path) -> dict[str, pd.DataFrame]:
        """Read all sheets -> {sheet name: DataFrame}."""
        return pd.read_excel(Path(path), sheet_name=None)

    def excel_to_records(self, sheets: dict[str, pd.DataFrame]) -> list[dict]:
        """Sheets -> list of dicts (the sheet name is kept)."""
        records = []
        for sheet_name, df in sheets.items():
            for record in _df_to_records(df):
                record["_sheet"] = sheet_name
                records.append(record)
        return records

    def read_excel(self, path: Path) -> list[dict]:
        return self.excel_to_records(self.load_excel(path))

    # ---------------- JSON ----------------
    def load_json(self, path: Path):
        """Read the file -> raw Python object (dict or list)."""
        text = Path(path).read_text(encoding="utf-8-sig")
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            # JSON Lines: one JSON object per line
            return [json.loads(line) for line in text.splitlines() if line.strip()]

    def json_to_records(self, data) -> list[dict]:
        """Raw object -> list of dicts (nested structure kept)."""
        if isinstance(data, dict):
            # {"clients": [ {...}, {...} ]} -> take the list of objects
            lists = [v for v in data.values()
                     if isinstance(v, list) and v and all(isinstance(i, dict) for i in v)]
            data = lists[0] if len(lists) == 1 else [data]
        elif not isinstance(data, list):
            raise ValueError("Unsupported JSON structure")
        records = [item if isinstance(item, dict) else {"value": item} for item in data]
        return _jsonable(records)

    def read_json(self, path: Path) -> list[dict]:
        return self.json_to_records(self.load_json(path))

    # ---------------- XML ----------------
    def load_xml(self, path: Path):
        """Parse the file -> root element (a tree of objects)."""
        parser = etree.XMLParser(resolve_entities=False, no_network=True,
                                 remove_comments=True)  # safe parser
        return etree.parse(str(path), parser).getroot()

    def xml_to_records(self, root) -> list[dict]:
        """Tree -> list of dicts (one per child of the root)."""
        records = []
        for child in root:
            if not isinstance(child.tag, str):
                continue
            d = _xml_to_dict(child)
            record = d if isinstance(d, dict) else {"#text": d}
            record["_tag"] = etree.QName(child).localname
            records.append(record)
        return _jsonable(records)

    def read_xml(self, path: Path) -> list[dict]:
        return self.xml_to_records(self.load_xml(path))



    # ---------------- Database ----------------
    def load_database(self, url: str, row_limit: int | None = None):
        """Read schema + rows -> (metadata, {table name: raw rows})."""
        engine = create_engine(url)
        try:
            metadata = MetaData()
            metadata.reflect(bind=engine)
            rows = {}
            with engine.connect() as conn:
                for table in metadata.sorted_tables:
                    query = select(table)
                    if row_limit is not None:
                        query = query.limit(row_limit)
                    rows[table.name] = [dict(r) for r in conn.execute(query).mappings()]
        finally:
            engine.dispose()
        return metadata, rows

    def database_to_records(self, metadata, rows) -> list[dict]:
        """Schema + rows -> list of dicts ("table" then its "row" items)."""
        items = []
        for table in metadata.sorted_tables:
            items.append({
                "_kind": "table",
                "name": table.name,
                "columns": [{"name": c.name, "type": str(c.type), "nullable": c.nullable}
                            for c in table.columns],
                "primary_key": [c.name for c in table.primary_key.columns],
                "foreign_keys": [{"column": fk.parent.name,
                                  "ref_table": fk.column.table.name,
                                  "ref_column": fk.column.name}
                                 for fk in table.foreign_keys],
            })
            for row in rows[table.name]:
                items.append({"_kind": "row", "table": table.name,
                              "data": _jsonable(row)})
        return items

    def read_database(self, url: str, row_limit: int | None = None) -> list[dict]:
        metadata, rows = self.load_database(url, row_limit)
        return self.database_to_records(metadata, rows)

logger = logging.getLogger(__name__)

# Cut points for split_text, from the strongest boundary to the weakest
SPLIT_SEPARATORS = ("\n\n", "\n", ". ", "。", "！", "？", "? ", "! ", "؟", "।", " ")


class TextConverter:
    """Convert unstructured data to text."""

    def __init__(
        self,
        ocr_lang: str | None = None,        # e.g. "fra+ara+chi_sim"; None = every installed pack
        use_llm_fallback: bool = False,     # opt-in: hard images go to llm.generate(images=...)
        whisper_size: str = "small",        # tiny, base, small, medium, large-v3
        min_chars: int = 20,                # below this, a text is considered "empty"
    ):
        self.ocr_lang = ocr_lang
        self.use_llm_fallback = use_llm_fallback
        self.whisper_size = whisper_size
        self.min_chars = min_chars
        self._installed_langs: str | None = None  # cache for _ocr_languages
        self.last_language: str | None = None  # language detected by the last audio_to_text
        self._whisper = None  # loaded on first use (loading is slow)


    # PDF

    def pdf_to_text(self, path: Path) -> str:
        """PyMuPDF; pages without a text layer (scans) go through OCR."""
        pages = []
        with pymupdf.open(str(path)) as doc:
            for number, page in enumerate(doc, start=1):
                text = page.get_text("text")
                if len(text.strip()) < self.min_chars:
                    logger.info("%s page %d: no text layer, using OCR",
                                Path(path).name, number)
                    pixmap = page.get_pixmap(dpi=300)
                    image = Image.open(io.BytesIO(pixmap.tobytes("png")))
                    text = self._ocr(image)
                pages.append(text)
        return "\n\n".join(pages)

    # Image (OCR)

    def image_to_text(self, path: Path) -> str:
        """pytesseract: OCR for images and scanned PDFs (LLM as optional fallback)."""
        with Image.open(path) as image:
            return self._ocr(image)

    def _ocr(self, image: Image.Image) -> str:
        """Tesseract first; the LLM only if enabled and the result looks bad."""
        text = pytesseract.image_to_string(image, lang=self._ocr_languages()).strip()
        if self.use_llm_fallback and not self._is_blank(image) and self._looks_bad(text):
            logger.info("Tesseract result looks bad: trying the vision LLM")
            try:
                return self._llm_ocr(image)
            except Exception as error:  # model not installed, out of memory, quota...
                logger.warning("LLM fallback failed (%s): keeping Tesseract text", error)
        return text

    def _ocr_languages(self) -> str:
        """Language string for Tesseract: the configured one, or every installed pack."""
        if self.ocr_lang:
            return self.ocr_lang
        if self._installed_langs is None:
            langs = [lang for lang in pytesseract.get_languages(config="") if lang != "osd"]
            self._installed_langs = "+".join(langs) or "eng"
        return self._installed_langs

    def _looks_bad(self, text: str) -> bool:
        """Too little text, or mostly symbols (typical OCR gibberish)."""
        chars = [c for c in text if not c.isspace()]
        if len(chars) < self.min_chars:
            return True
        alnum = sum(c.isalnum() for c in chars)
        return alnum / len(chars) < 0.6

    @staticmethod
    def _is_blank(image: Image.Image) -> bool:
        """True for an empty page: never worth sending to an LLM."""
        low, high = image.convert("L").getextrema()
        return high - low < 10

    def _llm_ocr(self, image: Image.Image) -> str:
        """Ask the vision model behind llm.py to transcribe the image."""
       # the project's own LLM module, imported only when needed

        buffer = io.BytesIO()
        image.convert("RGB").save(buffer, format="PNG")
        prompt = ("Transcribe all the text in this image exactly as written, "
                  "in its original language. Do not translate, summarize or add anything.")
        return llm.generate(prompt, as_json=False, temperature=0.0,
                            images=[buffer.getvalue()]).strip()


    # Word
    # ------------------------------------------------------------------
    def word_to_text(self, path: Path) -> str:
        """python-docx: paragraphs and tables, in document order."""
        doc = Document(str(path))
        parts = []
        for child in doc.element.body.iterchildren():
            if child.tag.endswith("}p"):  # paragraph
                parts.append(Paragraph(child, doc).text)
            elif child.tag.endswith("}tbl"):  # table: one line per row
                for row in Table(child, doc).rows:
                    parts.append(" | ".join(cell.text.strip() for cell in row.cells))
        return "\n".join(parts)

    # Web

    def web_to_text(self, url: str) -> str:
        """requests + trafilatura, BeautifulSoup as fallback."""
        response = requests.get(
            url, timeout=30,
            headers={"User-Agent": "Mozilla/5.0 (compatible; OntologyBot/1.0)"},
        )
        response.raise_for_status()
        html = response.content  # bytes: the parsers detect the encoding themselves

        text = trafilatura.extract(html, include_tables=True, include_comments=False)
        if text:
            return text

        logger.info("trafilatura found nothing in %s: using BeautifulSoup", url)
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        return soup.get_text("\n")

    # Audio and video

    def audio_to_text(self, path: Path) -> str:
        """faster-whisper, local. The detected language is kept in self.last_language."""
        if self._whisper is None:
            from faster_whisper import WhisperModel  # heavy import, done once

            self._whisper = WhisperModel(self.whisper_size, device="auto",
                                         compute_type="int8")
        # language=None: Whisper detects the language by itself
        segments, info = self._whisper.transcribe(str(path), language=None,
                                                  vad_filter=True)
        self.last_language = info.language
        return " ".join(segment.text.strip() for segment in segments)

    def video_to_text(self, path: Path) -> str:
        """ffmpeg extracts the audio, then audio_to_text does the work."""
        if shutil.which("ffmpeg") is None:
            raise RuntimeError("ffmpeg is not installed or not in PATH")
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "audio.wav"
            command = ["ffmpeg", "-y", "-i", str(path),
                       "-vn", "-ac", "1", "-ar", "16000", str(wav)]  # mono, 16 kHz
            try:
                subprocess.run(command, check=True, capture_output=True)
            except subprocess.CalledProcessError as error:
                details = error.stderr.decode(errors="replace")[-500:]
                raise RuntimeError(f"ffmpeg failed: {details}") from error
            return self.audio_to_text(wav)


    # Text cleaning and chunking

    def clean_text(self, text: str) -> str:
        """Remove extra spaces and useless lines (content is never rewritten)."""
        # One canonical form for accents ("é" can be coded in two ways)
        text = unicodedata.normalize("NFC", text)
        text = text.replace("\r\n", "\n").replace("\r", "\n")

        # Drop control characters (except newline and tab), BOM and soft hyphens.
        # Zero-width joiners are kept: they matter in Arabic, Persian, Indic scripts.
        text = "".join(
            c for c in text
            if c in "\n\t" or (unicodedata.category(c) != "Cc" and c not in "\ufeff\u00ad")
        )

        # Words split by a hyphen at the end of a line: "informa-\ntion" -> "information"
        # (only when the next part is lowercase, to keep "porte-\nMonnaie" style cases)
        text = re.sub(
            r"(\w)-\n(\w)",
            lambda m: m.group(1) + m.group(2) if m.group(2).islower() else m.group(0),
            text,
        )

        text = re.sub(r"[ \t\u00a0]+", " ", text)   # repeated spaces, tabs, non-breaking spaces
        text = re.sub(r" ?\n ?", "\n", text)         # spaces around line breaks
        text = re.sub(r"\n{3,}", "\n\n", text)       # many blank lines -> one
        return text.strip()

    def split_text(self, text: str, size: int = 4000, overlap: int = 400) -> list[str]:
        """Cut a long text into chunks, preferably at paragraph or sentence ends."""
        if overlap >= size:
            raise ValueError("overlap must be smaller than size")

        chunks = []
        start = 0
        while start < len(text):
            end = min(start + size, len(text))
            cut = end
            if end < len(text):
                # Look for the strongest boundary in the second half of the window
                limit = start + size // 2
                for separator in SPLIT_SEPARATORS:
                    index = text.rfind(separator, limit, end)
                    if index != -1:
                        cut = index + len(separator)
                        break

            chunk = text[start:cut].strip()
            if chunk:
                chunks.append(chunk)
            if cut >= len(text):
                break

            # Next chunk starts `overlap` characters back, without cutting a word
            next_start = cut - overlap
            if next_start <= start:
                next_start = cut
            elif not text[next_start - 1].isspace():
                for i in range(next_start, cut):
                    if text[i].isspace():
                        next_start = i + 1
                        break
            start = next_start
        return chunks


class DocumentExtractor:
    """Ingestion step: prepare the data. It does not build OWL itself.

    Every source becomes a list of items in ONE common format:
        {
          "source":      "data/clients.csv",   # path or URL (password masked)
          "source_type": "csv",                # see detect_type
          "kind":        "record" | "text_chunk" | "triple",
          "index":       0,                    # position inside the source
          "content":     dict (record, triple) or str (text chunk),
          "metadata":    {...}                 # sheet, language, n_chunks...
        }
    """

    STRUCTURED = {"csv", "excel", "json", "xml", "database"}
    UNSTRUCTURED = {"pdf", "word", "image", "audio", "video", "web", "text"}

    # Real type, read from the first bytes (the extension is not trusted)
    MIME_TYPES = {
        "application/pdf": "pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "word",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "excel",
        "application/vnd.ms-excel": "excel",
        "application/x-sqlite3": "database",

    }
    OWL_EXTENSIONS = {".owl", ".rdf", ".ttl", ".n3", ".nt"}

    def __init__(self, chunk_size: int = 4000, chunk_overlap: int = 400, **converter_options):
        self.reader = StructuredReader()
        self.converter = TextConverter(**converter_options)
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    # ------------------------------------------------------------------
    # Type detection
    # ------------------------------------------------------------------
    def detect_type(self, source: str) -> str:
        """filetype (first bytes) first, then content sniffing, then extension.

        Returns: 'web', 'database', 'pdf', 'word', 'excel', 'image', 'audio',
                 'video', 'csv', 'json', 'xml', 'owl' or 'text'.
        """
        source = str(source).strip()

        if re.match(r"^https?://", source, re.IGNORECASE):
            return "web"
        if re.match(r"^[a-z][a-z0-9+.\-]*://", source, re.IGNORECASE):
            return "database"  # SQLAlchemy URL: postgresql://, mysql+pymysql://, sqlite:///

        path = Path(source)
        if not path.is_file():
            raise FileNotFoundError(f"Source not found: {source}")

        # 1. Binary formats: the signature decides, whatever the extension says
        kind = filetype.guess(str(path))
        if kind is not None:
            if kind.mime in self.MIME_TYPES:
                return self.MIME_TYPES[kind.mime]
            major = kind.mime.split("/")[0]
            if major in ("image", "audio", "video"):
                return major
            raise ValueError(f"Unsupported file type: {kind.mime} ({path.name})")

        with path.open("rb") as f:
            head = f.read(4096)

        # 2. SQLite file
        if head.startswith(b"SQLite format 3\x00"):
            return "database"

        # 3. Text formats: look at the content, then at the extension
        return self._detect_text_type(path, head)

    def _detect_text_type(self, path: Path, head: bytes) -> str:
        try:
            text = head.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = head.decode("latin-1")
        stripped = text.lstrip()
        lowered = stripped.lower()
        ext = path.suffix.lower()

        if stripped.startswith("<"):
            if "<rdf:rdf" in lowered or "xmlns:owl" in lowered:
                return "owl"
            return "xml"
        if stripped.startswith(("{", "[")):
            return "json"  # also JSON Lines
        if ext in self.OWL_EXTENSIONS or "@prefix" in lowered:
            return "owl"  # Turtle, N3, N-Triples
        if ext in (".csv", ".tsv"):
            return "csv"
        return "text"

    # ------------------------------------------------------------------
    # OWL
    # ------------------------------------------------------------------
    def read_owl(self, path: Path) -> Graph:
        """rdflib: load the ontology directly (format guessed, then tried one by one)."""
        path = Path(path)
        try:
            graph = Graph()
            graph.parse(str(path))  # rdflib guesses the format from the extension
            return graph
        except Exception:
            logger.info("rdflib could not guess the format of %s: trying others", path.name)

        for fmt in ("xml", "turtle", "n3", "nt", "json-ld"):
            graph = Graph()
            try:
                graph.parse(str(path), format=fmt)
                return graph
            except Exception:
                continue
        raise ValueError(f"Cannot parse OWL/RDF file: {path}")

    def _owl_to_items(self, graph: Graph, label: str) -> list[dict]:
        items = []
        for i, (s, p, o) in enumerate(graph):
            items.append(self._item(label, "owl", "triple", {
                "subject": str(s),
                "predicate": str(p),
                "object": str(o),
                "object_is_literal": isinstance(o, Literal),
            }, i))
        return items

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------
    def prepare(self, source: str) -> list[dict]:
        """Call the right method and return items in a common format."""
        source = str(source).strip()
        source_type = self.detect_type(source)
        label = self._label(source, source_type)
        logger.info("%s detected as '%s'", label, source_type)

        # Structured data -> one item per record
        if source_type in self.STRUCTURED:
            records = self._read_structured(source, source_type)
            return [self._item(label, source_type, "record", rec, i)
                    for i, rec in enumerate(records)]

        # OWL -> one item per triple
        if source_type == "owl":
            return self._owl_to_items(self.read_owl(Path(source)), label)

        # Unstructured data -> text -> cleaned -> chunks
        self.converter.last_language = None
        text = self.converter.clean_text(self._to_text(source, source_type))
        if len(text) < self.converter.min_chars:
            logger.warning("%s: no usable text extracted", label)
            return []

        chunks = self.converter.split_text(text, self.chunk_size, self.chunk_overlap)
        extra = {}
        if self.converter.last_language:  # audio and video only
            extra["language"] = self.converter.last_language
        return [self._item(label, source_type, "text_chunk", chunk, i,
                           n_chunks=len(chunks), **extra)
                for i, chunk in enumerate(chunks)]

    def prepare_many(self, sources: list[str]) -> list[dict]:
        """prepare() on several sources; a failing source is logged, not fatal."""
        items = []
        for source in sources:
            try:
                items.extend(self.prepare(source))
            except Exception as error:
                logger.error("Failed on %s: %s", self._safe_label(source), error)
        return items

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _read_structured(self, source: str, source_type: str) -> list[dict]:
        if source_type == "database":
            return self.reader.read_database(self._database_url(source))
        reader = {
            "csv": self.reader.read_csv,
            "excel": self.reader.read_excel,
            "json": self.reader.read_json,
            "xml": self.reader.read_xml,
        }[source_type]
        return reader(Path(source))

    def _to_text(self, source: str, source_type: str) -> str:
        if source_type == "web":
            return self.converter.web_to_text(source)
        path = Path(source)
        if source_type == "text":
            return self._read_text_file(path)
        convert = {
            "pdf": self.converter.pdf_to_text,
            "word": self.converter.word_to_text,
            "image": self.converter.image_to_text,
            "audio": self.converter.audio_to_text,
            "video": self.converter.video_to_text,
        }[source_type]
        return convert(path)

    @staticmethod
    def _read_text_file(path: Path) -> str:
        for encoding in ("utf-8-sig", "latin-1"):
            try:
                return path.read_text(encoding=encoding)
            except UnicodeDecodeError:
                continue
        raise ValueError(f"Cannot decode {path}")

    @staticmethod
    def _database_url(source: str) -> str:
        """A SQLAlchemy URL stays as is; a SQLite file path becomes a URL."""
        if "://" in source:
            return source
        return "sqlite:///" + Path(source).resolve().as_posix()

    def _label(self, source: str, source_type: str) -> str:
        """Name stored in each item (never keep a database password)."""
        if source_type == "database" and "://" in source:
            return make_url(source).render_as_string(hide_password=True)
        return source

    def _safe_label(self, source: str) -> str:
        try:
            return self._label(str(source), "database" if "://" in str(source) else "")
        except Exception:
            return "<source>"

    @staticmethod
    def _item(source: str, source_type: str, kind: str, content, index: int, **metadata) -> dict:
        return {
            "source": source,
            "source_type": source_type,
            "kind": kind,
            "index": index,
            "content": content,
            "metadata": metadata,
        }

    def save_jsonl(self, items: list[dict], path: Path) -> None:
        """Write one JSON object per line."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as f:
            for item in items:
                f.write(json.dumps(_jsonable(item), ensure_ascii=False) + "\n")
