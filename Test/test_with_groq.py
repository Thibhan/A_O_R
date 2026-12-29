"""Full test of DocumentExtractor with Groq: structured, OWL, text, image, PDF, video.

Usage: in PyCharm, Run this file (working directory: Data_Ressource).
Before: GROQ_API_KEY must be set in .env.
Output: a short on-screen summary + bilan_groq.txt with ALL the details.

WARNING: images sent to the LLM leave your machine. Use synthetic files only.

Put your files in mes_fichiers/, with these exact names:
    clients.csv, data.json, data.xml, data.xlsx, test.db,
    menteur.csv   (JSON saved under a .csv name),
    onto.ttl, note.txt, long.txt, cv.docx,
    texte.png, image_menteuse.txt (a real image renamed to .txt),
    texte.pdf, scan.pdf, video.mp4

No sample file is generated: a missing file is skipped.
"""
import os

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")   # hides the Windows warning
os.environ["LLM_PROVIDER"] = "groq"       # set before the import: wins over .env

import importlib
import json
import logging
import shutil
import subprocess
import sys
import tempfile
import warnings
from datetime import datetime
from pathlib import Path


warnings.filterwarnings("ignore", category=UserWarning, module="huggingface_hub")

MODULE_NAME = "ressource"                 # name of your .py file (without extension)
WHISPER_SIZE = "tiny"                     # "tiny" = fast; "small" = better quality
TESSERACT_CMD = None                      # e.g. r"C:\Program Files\Tesseract-OCR\tesseract.exe"

MON_DOSSIER = Path("../Data_Ressource/mes_fichiers")        # folder with YOUR files
BILAN_PATH = Path("../Data_Ressource/bilan_groq.txt")       # output file
MAX_CHARS = 5000                          # extracted text shown per source in the report
MAX_RECORDS = 5                           # records shown per structured source

# Words that must be found in YOUR files. Leave empty to skip the text check.
# Example: MOTS = {"video.mp4": ["bonjour"], "clients.csv": ["dupont"]}
MOTS = {}

# Find ressource.py anywhere in the project and make it importable
ROOT = Path(__file__).resolve().parent.parent           # A_O_R
found = next(ROOT.rglob(f"{MODULE_NAME}.py"), None)
if found is None:
    sys.exit(f"{MODULE_NAME}.py not found in {ROOT}")
print(f"Module used: {found}")
sys.path[:0] = [str(found.parent), str(ROOT)]

module = importlib.import_module(MODULE_NAME)
DocumentExtractor = module.DocumentExtractor
if TESSERACT_CMD:
    module.pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD

logging.basicConfig(level=logging.ERROR, format="%(levelname)s %(message)s")

MON_DOSSIER.mkdir(parents=True, exist_ok=True)

# ----------------------------------------------------------------------
# Trace every LLM call made through LLM.py
# ----------------------------------------------------------------------
llm_calls = []      # one entry per call: number of images sent
_generate = module.llm.generate


def generate_trace(*args, **kwargs):
    images = kwargs.get("images") or (args[3] if len(args) > 3 else None) or []
    llm_calls.append(len(images))
    print(f"       [LLM appelé : {module.llm.LLM_PROVIDER}, images={len(images)}]")
    return _generate(*args, **kwargs)


module.llm.generate = generate_trace
print(f"Fournisseur : {module.llm.LLM_PROVIDER}   modèle : {module.llm.MODEL_FROM_GROQ}\n")

# ----------------------------------------------------------------------
# Test engine
# ----------------------------------------------------------------------
extractor = DocumentExtractor(whisper_size=WHISPER_SIZE)
report = []   # one entry per test: used for the screen AND the report file


def format_extract(items) -> str:
    """Extracted content: full text (up to MAX_CHARS), sample for records."""
    if not items:
        return "(rien d'extrait)"

    if items[0]["kind"] == "text_chunk":
        total = sum(len(i["content"]) for i in items)
        lines = [f"({total} caractères, {len(items)} morceau(x))"]
        used = 0
        for number, item in enumerate(items, start=1):
            text = item["content"]
            if len(items) > 1:
                lines.append(f"[morceau {number}/{len(items)}]")
            if used + len(text) > MAX_CHARS:
                lines.append(text[:max(0, MAX_CHARS - used)])
                lines.append(f"[... tronqué: {total - used} caractères non montrés ...]")
                break
            lines.append(text)
            used += len(text)
        return "\n".join(lines)

    lines = [f"({len(items)} élément(s) de type '{items[0]['kind']}')"]
    for item in items[:MAX_RECORDS]:
        lines.append(json.dumps(item["content"], ensure_ascii=False, default=str))
    if len(items) > MAX_RECORDS:
        lines.append(f"[... + {len(items) - MAX_RECORDS} autres ...]")
    return "\n".join(lines)


def print_line(entry):
    extra = f" langue={entry['language']}" if entry["language"] else ""
    kind = entry["type"] or "?"
    print(f"{entry['status']:4} {entry['name']:30} type={kind:8} items={entry['n_items']}{extra}")
    for problem in entry["problems"]:
        print(f"       -> {problem}")


def run(name, path, expected_type, expected_count=None, keywords=None,
        check=None, expect_language=False):
    """Process a file, check the result and record everything in the report."""
    entry = {"name": name, "path": str(path), "status": "ERR", "type": None,
             "n_items": 0, "language": None, "problems": [], "notes": [], "extract": ""}
    report.append(entry)
    calls_before = len(llm_calls)
    try:
        detected = extractor.detect_type(str(path))
        items = extractor.prepare(str(path))
        text = " ".join(str(item["content"]) for item in items).lower()
        entry.update(type=detected, n_items=len(items), extract=format_extract(items),
                     language=items[0]["metadata"].get("language") if items else None)

        problems = entry["problems"]
        if detected != expected_type:
            problems.append(f"type={detected} (attendu {expected_type})")
        if expected_count is not None and len(items) != expected_count:
            problems.append(f"{len(items)} items (attendu {expected_count})")
        if not items:
            problems.append("aucun item (aucun texte extrait)")
        for word in keywords or []:
            if word.lower() not in text:
                problems.append(f"mot absent: '{word}'")
        if expect_language and not entry["language"]:
            problems.append("langue non détectée")
        if check and items:
            error = check(items)
            if error:
                problems.append(error)
        entry["status"] = "OK" if not problems else "FAIL"
    except Exception as error:
        entry["problems"].append(f"{type(error).__name__}: {error}")
    entry["notes"].append(f"appels LLM : {len(llm_calls) - calls_before}")
    print_line(entry)
    return entry


def lancer(titre, fichier, expected_type, check=None, expect_language=False):
    """Test your file as is; skip it if it is missing."""
    path = MON_DOSSIER / fichier
    if not path.is_file():
        print(f"SKIP {titre:30} missing: {fichier}")
        return None
    return run(titre, path, expected_type, keywords=MOTS.get(fichier),
               check=check, expect_language=expect_language)


def simple(name, ok, detail):
    """Test without a file (robustness)."""
    entry = {"name": name, "path": "", "status": "OK" if ok else "FAIL", "type": None,
             "n_items": 0, "language": None, "problems": [] if ok else [detail],
             "notes": [detail] if ok else [], "extract": ""}
    report.append(entry)
    print(f"{entry['status']:4} {name:30} {detail}")


def has_audio(path):
    """True/False if ffprobe answers, None if it cannot be found."""
    if shutil.which("ffprobe") is None:
        return None
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a",
         "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True)
    return "audio" in result.stdout


def check_chunks(items):
    if items[0]["metadata"].get("n_chunks") != len(items):
        return "chunks: n_chunks incohérent"
    if any(len(i["content"]) > 4000 for i in items):
        return "chunks: un morceau dépasse 4000 caractères"


print("=== Groq (appels directs) ===")
try:
    answer = module.llm.generate('Réponds en JSON : {"statut": "ok"}', as_json=True)
    simple("Groq texte JSON", "statut" in json.loads(answer), answer.strip()[:80])
except Exception as error:
    simple("Groq texte JSON", False, f"{type(error).__name__}: {error}")

image_path = MON_DOSSIER / "texte.png"
if image_path.is_file():
    try:
        answer = module.llm.generate("Transcribe all the text in this image.",
                                     as_json=False, images=[image_path.read_bytes()])
        simple("Groq image", bool(answer.strip()), answer.strip()[:80])
    except Exception as error:
        simple("Groq image", False, f"{type(error).__name__}: {error}")
else:
    print(f"SKIP {'Groq image':30} missing: texte.png")

print("\n=== Données structurées ===")
lancer("CSV", "clients.csv", "csv")
lancer("JSON", "data.json", "json")
lancer("XML", "data.xml", "xml")
lancer("Excel", "data.xlsx", "excel")
lancer("Base SQLite", "test.db", "database")
lancer("CSV menteur (JSON)", "menteur.csv", "json")

print("\n=== OWL ===")
lancer("OWL (turtle)", "onto.ttl", "owl")

print("\n=== Texte et Word ===")
lancer("Texte court", "note.txt", "text")
lancer("Texte long (chunks)", "long.txt", "text", check=check_chunks)
lancer("Word", "cv.docx", "word")

print("\n=== Image et PDF (OCR) ===")
lancer("Image (OCR)", "texte.png", "image")
lancer("Image menteuse", "image_menteuse.txt", "image")
lancer("PDF texte", "texte.pdf", "pdf")
lancer("PDF scanné (OCR)", "scan.pdf", "pdf")

print("\n=== Vidéo ===")
entry = lancer("Vidéo (Whisper)", "video.mp4", "video", expect_language=True)
if entry:
    audio = has_audio(MON_DOSSIER / "video.mp4")
    entry["notes"].append({True: "piste audio: oui", False: "piste audio: NON (la vidéo n'a pas de son)",
                           None: "piste audio: inconnu (ffprobe introuvable)"}[audio])
    entry["notes"].append("Seule la PAROLE est transcrite (musique, bruits et images sont ignorés).")

print("\n=== Robustesse et sauvegarde ===")
missing = str(MON_DOSSIER / "n_existe_pas.csv")
try:
    extractor.prepare(missing)
    simple("Fichier inexistant", False, "aucune erreur levée")
except FileNotFoundError:
    simple("Fichier inexistant", True, "FileNotFoundError levée")

sources = [str(MON_DOSSIER / n) for n in ("clients.csv", "data.json") if (MON_DOSSIER / n).is_file()]
if sources:
    many = extractor.prepare_many(sources + [missing])
    simple("prepare_many", len(many) > 0, f"{len(many)} items")

    with tempfile.TemporaryDirectory() as folder:       # deleted automatically
        out = Path(folder) / "items.jsonl"
        extractor.save_jsonl(many, out)
        with out.open(encoding="utf-8") as fh:
            lines = [json.loads(line) for line in fh]
    ok = len(lines) == len(many) and all("source_type" in line for line in lines)
    simple("save_jsonl", ok, f"{len(lines)} lignes relues")

# ----------------------------------------------------------------------
# Report: on-screen summary + detailed file
# ----------------------------------------------------------------------
total = len(report)
passed = sum(1 for e in report if e["status"] == "OK")

with BILAN_PATH.open("w", encoding="utf-8") as f:
    f.write(f"BILAN DES TESTS (Groq) - {datetime.now():%d/%m/%Y %H:%M}\n")
    f.write(f"Modèle : {module.llm.MODEL_FROM_GROQ}\n")
    f.write(f"Appels LLM : {len(llm_calls)} (dont {sum(1 for n in llm_calls if n)} avec image)\n")
    f.write(f"Résultat : {passed}/{total} tests OK\n\n")

    f.write("RÉSUMÉ\n" + "-" * 60 + "\n")
    for e in report:
        f.write(f"{e['status']:4} {e['name']:30} type={e['type'] or '-':8} items={e['n_items']}\n")

    f.write("\n\nDÉTAILS\n" + "=" * 60 + "\n")
    for e in report:
        f.write(f"\n### {e['name']}  [{e['status']}]\n")
        if e["path"]:
            f.write(f"fichier : {e['path']}\n")
        if e["type"]:
            f.write(f"type détecté : {e['type']}   items : {e['n_items']}\n")
        if e["language"]:
            f.write(f"langue détectée : {e['language']}\n")
        for note in e["notes"]:
            f.write(f"note : {note}\n")
        for problem in e["problems"]:
            f.write(f"PROBLÈME : {problem}\n")
        if e["extract"]:
            f.write("contenu extrait :\n" + e["extract"] + "\n")

print(f"\n{'=' * 40}\nBILAN : {passed}/{total} tests OK")
print(f"Appels LLM : {len(llm_calls)}")
for e in report:
    if e["status"] != "OK":
        print(f"  {e['status']:4} {e['name']}")
print(f"Détails complets (contenu extrait de chaque source) : {BILAN_PATH.resolve()}")
sys.exit(0 if passed == total else 1)