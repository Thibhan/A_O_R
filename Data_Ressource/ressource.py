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
import numpy as np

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
from sqlalchemy import MetaData, create_engine, select

# Documents and images
import pymupdf                   # PDF, and page images for OCR
import pytesseract               # OCR
from PIL import Image
from docx import Document        # Word

# Web
import requests
import trafilatura
from bs4 import BeautifulSoup

# Audio and video
from faster_whisper import WhisperModel

# Ontology
from rdflib import Graph         # read_owl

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
    # 1. Attributes of the tag
    result = {f"@{k}": v for k, v in element.attrib.items()}

    # 2. Child tags (recursion)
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

    # 3. Text of the tag itself
    text = (element.text or "").strip()
    if not result:  # leaf: no attribute, no child
        return text or None
    if text:  # mixed: keep the text under a reserved key
        result["#text"] = text
    return result

class StructuredReader:
    """Read structured data."""

    def read_csv(self, path: Path) -> list[dict]:
        """pandas: one dict per row."""
        raise NotImplementedError

    def read_excel(self, path: Path) -> list[dict]:
        """pandas: read all the sheets."""
        raise NotImplementedError

    def read_json(self, path: Path) -> list[dict]:
        """json: flatten nested objects."""
        raise NotImplementedError

    def read_xml(self, path: Path) -> list[dict]:
        """lxml: one dict per element."""
        raise NotImplementedError

    def read_database(self, url: str) -> list[dict]:
        """SQLAlchemy: tables, primary keys and foreign keys."""
        raise NotImplementedError


class TextConverter:
    """Convert unstructured data to text."""

    def pdf_to_text(self, path: Path) -> str:
        """pypdf, pdfplumber or PyMuPDF."""
        raise NotImplementedError

    def image_to_text(self, path: Path) -> str:
        """pytesseract: OCR for images and scanned PDFs."""
        raise NotImplementedError

    def word_to_text(self, path: Path) -> str:
        """python-docx."""
        raise NotImplementedError

    def web_to_text(self, url: str) -> str:
        """requests + trafilatura or BeautifulSoup."""
        raise NotImplementedError

    def audio_to_text(self, path: Path) -> str:
        """faster-whisper."""
        raise NotImplementedError

    def video_to_text(self, path: Path) -> str:
        """ffmpeg + faster-whisper."""
        raise NotImplementedError

    def clean_text(self, text: str) -> str:
        """Remove extra spaces and useless lines."""
        raise NotImplementedError

    def split_text(self, text: str, size: int = 4000, overlap: int = 400) -> list[str]:
        """Cut a long text into chunks."""
        raise NotImplementedError


class DocumentExtractor:
    """Ingestion step: prepare the data. It does not build OWL itself."""

    def __init__(self):
        self.reader = StructuredReader()
        self.converter = TextConverter()

    def detect_type(self, source: str) -> str:
        """filetype or python-magic; return 'csv', 'pdf', 'web', 'owl', etc."""
        raise NotImplementedError

    def read_owl(self, path: Path):
        """rdflib or owlready2: load the ontology directly."""
        raise NotImplementedError

    def prepare(self, source: str) -> list[dict]:
        """Call the right method and return items in a common format."""
        raise NotImplementedError

    def save_jsonl(self, items: list[dict], path: Path) -> None:
        """Write one JSON object per line."""
        raise NotImplementedError