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