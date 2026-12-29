"""Test the LLM (Groq or Ollama) through your LLM.py module.

The provider is chosen by LLM_PROVIDER in .env ("groq" or "ollama").

Usage: in PyCharm, Run this file (working directory: Data_Ressource).
With Ollama: it must be installed (the script starts and stops the server itself)
and the models must be downloaded once:
    ollama pull qwen2.5:3b
    ollama pull qwen2.5vl:3b
With Groq: GROQ_API_KEY must be set in .env.

The test checks, in order:
  1. the provider answers
  2. both models (text and vision) are available
  3. generate() in free text
  4. generate() in JSON mode
  5. concept and relation extraction (what the ontology step will do)
  6. generate() with an image (vision model)
  7. the OCR fallback in ressource.py really calls the LLM
  8. raw answers WITHOUT any help (Ollama only, shown, not scored)

Output: an on-screen summary + bilan_llm_<provider>.txt.
"""
import atexit
import importlib
import io
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

# Allows `import LLM.LLM_Pipeline.LLM` even if the root folder is not in PYTHONPATH
HERE = Path(__file__).resolve().parent
for _path in (HERE, HERE.parent):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import ollama
from PIL import Image, ImageDraw, ImageFont

LLM_MODULE = "LLM.LLM_Pipeline.LLM"       # your module with generate()
RESSOURCE_MODULE = "ressource"            # for the OCR fallback test

# Find ressource.py anywhere in the project and make it importable
ROOT = Path(__file__).resolve().parent.parent
found = next(ROOT.rglob(f"{RESSOURCE_MODULE}.py"), None)
if found is None:
    print(f"{RESSOURCE_MODULE}.py not found in {ROOT}")
else:
    print(f"Module used: {found}")
    sys.path[:0] = [str(found.parent), str(ROOT)]

llm = importlib.import_module(LLM_MODULE)
PROVIDER = llm.LLM_PROVIDER
IS_GROQ = PROVIDER == "groq"
TEXT_MODEL = llm.MODEL_FROM_GROQ if IS_GROQ else llm.MODEL_NAME
VISION_MODEL = llm.MODEL_FROM_GROQ if IS_GROQ else llm.VISION_MODEL_NAME
BILAN_PATH = HERE / f"bilan_llm_{PROVIDER}.txt"   # one report per provider
UNLOAD_BETWEEN_MODELS = not IS_GROQ               # nothing to unload with Groq
_original_generate = llm.generate


def generate_and_show(*args, **kwargs):
    """Call the LLM, then print the question and the full answer."""
    prompt = args[0] if args else kwargs.get("prompt")
    print(f"\n--- QUESTION ---\n{prompt}", flush=True)
    answer = _original_generate(*args, **kwargs)
    print(f"--- RÉPONSE DU LLM ---\n{answer}\n", flush=True)
    return answer


llm.generate = generate_and_show

report = []   # one entry per test


def installed_models() -> list[str]:
    """Names of the available models (Groq API or local Ollama)."""
    if IS_GROQ:
        return llm.GroqClient().get_available_models()
    names = []
    for model in ollama.list()["models"]:
        name = getattr(model, "model", None) or getattr(model, "name", None)
        if name is None and isinstance(model, dict):
            name = model.get("model") or model.get("name")
        if name:
            names.append(name)
    return names


def is_installed(wanted: str, names: list[str]) -> bool:
    return wanted in names or f"{wanted}:latest" in names


def unload(model: str):
    """Unload a model from memory (keep_alive=0). No effect if it fails."""
    try:
        ollama.generate(model=model, prompt="", keep_alive=0)
    except Exception:
        pass


def load_font(size: int):
    for name in ("arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def make_image() -> Image.Image:
    """Sharp image containing text, for the vision tests."""
    image = Image.new("RGB", (1200, 420), "white")
    draw = ImageDraw.Draw(image)
    font = load_font(54)
    for i, line in enumerate(["Facture 2025-0187",
                              "Atelier du Port, Saint-Malo",
                              "Total a payer : 84 euros"]):
        draw.text((50, 50 + i * 110), line, fill="black", font=font)
    return image


def image_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def step(name, func, gate=True, gate_reason=""):
    """Run a test. func returns (ok, detail, prompt, answer); ok=None => SKIP."""
    entry = {"name": name, "status": "SKIP", "seconds": 0.0, "detail": gate_reason,
             "prompt": "", "answer": ""}
    report.append(entry)
    if gate:
        start = time.time()
        try:
            ok, detail, prompt, answer = func()
            entry.update(status="SKIP" if ok is None else ("OK" if ok else "FAIL"),
                         detail=detail, prompt=prompt, answer=answer)
        except Exception as error:
            entry.update(status="ERR", detail=f"{type(error).__name__}: {error}")
        entry["seconds"] = time.time() - start
    print(f"{entry['status']:4} {name:36} {entry['seconds']:6.1f}s  {entry['detail']}")
    return entry


# ----------------------------------------------------------------------
# Tests
# ----------------------------------------------------------------------
names = []


def test_server():
    global names
    names = installed_models()
    return True, f"{len(names)} modèle(s) disponible(s): {', '.join(names) or 'aucun'}", "", ""


def check_model(model: str):
    ok = is_installed(model, names)
    hint = "" if IS_GROQ else f" -> ollama pull {model}"
    return ok, (f"{model} disponible" if ok else f"{model} manquant{hint}"), "", ""


def test_text_model():
    return check_model(TEXT_MODEL)


def test_vision_model():
    return check_model(VISION_MODEL)


def test_free_text():
    prompt = "Quelle est la ville la plus touristique ?"
    answer = llm.generate(prompt, as_json=False, temperature=0.7)
    ok = bool(answer.strip())               # OK as soon as the model answers
    return ok, "réponse libre (affichée en entier)", prompt, answer


def test_json_mode():
    prompt = ('Réponds uniquement par un objet JSON avec une clé "capitale" '
              "qui contient la capitale de la France.")
    answer = llm.generate(prompt, as_json=True, temperature=0.0)
    data = json.loads(answer)                       # raises an error if this is not JSON
    ok = isinstance(data, dict) and "paris" in str(data.get("capitale", "")).lower()
    return ok, f"JSON valide: {json.dumps(data, ensure_ascii=False)[:70]}", prompt, answer


def test_extraction():
    text = "Alice travaille chez Acme à Paris. Acme est une entreprise de logiciels dirigée par Bob."
    prompt = ("Extrais les concepts et les relations du texte. Réponds uniquement en JSON, "
              'exactement dans ce format : {"concepts": ["..."], "relations": '
              '[{"source": "...", "relation": "...", "cible": "..."}]}\n\n'
              f"Texte : {text}")
    answer = llm.generate(prompt, as_json=True, temperature=0.0)
    data = json.loads(answer)
    concepts = data.get("concepts") if isinstance(data, dict) else None
    relations = data.get("relations") if isinstance(data, dict) else None
    structure_ok = (isinstance(concepts, list) and concepts
                    and isinstance(relations, list) and relations
                    and all(isinstance(r, dict) and {"source", "relation", "cible"} <= set(r)
                            for r in relations))
    content_ok = "alice" in answer.lower() and "acme" in answer.lower()
    detail = (f"{len(concepts or [])} concepts, {len(relations or [])} relations"
              + ("" if content_ok else " (Alice/Acme absents)")
              + ("" if structure_ok else " (format inattendu)"))
    return bool(structure_ok and content_ok), detail, prompt, answer


def test_vision():
    prompt = ("Transcribe all the text in this image exactly as written. "
              "Do not translate, summarize or add anything.")
    answer = llm.generate(prompt, as_json=False, temperature=0.0,
                          images=[image_bytes(make_image())])
    lowered = answer.lower()
    found = [word for word in ("facture", "atelier", "84") if word in lowered]
    ok = len(found) == 3
    return ok, f"mots retrouvés: {found}", prompt, answer


def test_ocr_fallback():
    try:
        ressource = importlib.import_module(RESSOURCE_MODULE)
    except ImportError as error:
        return None, f"module '{RESSOURCE_MODULE}' introuvable ({error})", "", ""

    outputs, errors = [], []
    original = ressource.llm.generate

    def spy(*args, **kwargs):                       # spies on the LLM call
        try:
            result = original(*args, **kwargs)
            outputs.append(result)
            return result
        except Exception as error:
            errors.append(error)
            raise

    ressource.llm.generate = spy
    try:
        # huge min_chars: Tesseract is always judged "bad" -> the LLM fallback is triggered
        converter = ressource.TextConverter(use_llm_fallback=True, ocr_lang="eng+fra",
                                            min_chars=10_000)
        text = converter._ocr(make_image())
    finally:
        ressource.llm.generate = original

    if errors:
        return False, f"le LLM a échoué: {errors[0]}", "", ""
    if not outputs:
        return False, "le fallback LLM n'a pas été appelé", "", ""
    ok = text == outputs[0].strip() and "facture" in text.lower()
    return ok, f"fallback appelé, texte du LLM utilisé: {text[:50]!r}", "(image: facture)", text


def server_answers() -> bool:
    try:
        ollama.list()
        return True
    except Exception:
        return False


def stop_ollama(process):
    """Stop the server started by this script, including its child processes."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)],
                       capture_output=True)
    else:
        process.terminate()
    print("Ollama stopped.")


def start_ollama(timeout=30):
    """Start the Ollama server if needed; it is stopped when the script ends."""
    if server_answers():
        print("Ollama was already running: it will be left running.")
        return

    exe = shutil.which("ollama")
    if exe is None:                             # default Windows install folder
        default = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
        exe = str(default) if default.is_file() else None
    if exe is None:
        print("Ollama is not installed: get it from ollama.com")
        return

    print("Starting Ollama...")
    process = subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
    atexit.register(stop_ollama, process)       # runs even if a test crashes
    for _ in range(timeout):
        time.sleep(1)
        if server_answers():
            return
    print("Ollama did not answer in time.")


print(f"Fournisseur : {PROVIDER}")
if not IS_GROQ:
    print("Le premier appel de chaque modèle le charge en mémoire : 30 à 90 s possibles.\n")
    start_ollama()

server = step(f"1. Accès au fournisseur ({PROVIDER})", test_server)
server_ok = server["status"] == "OK"
no_server = f"fournisseur {PROVIDER} injoignable"

text_ok = step("2a. Modèle texte disponible", test_text_model, server_ok, no_server)["status"] == "OK"
vision_ok = step("2b. Modèle vision disponible", test_vision_model, server_ok, no_server)["status"] == "OK"

why_text = f"modèle texte indisponible ({TEXT_MODEL})"
why_vision = f"modèle vision indisponible ({VISION_MODEL})"

step("3. Texte libre", test_free_text, text_ok, why_text)
step("4. Mode JSON", test_json_mode, text_ok, why_text)
step("5. Extraction concepts/relations", test_extraction, text_ok, why_text)

if UNLOAD_BETWEEN_MODELS and text_ok and vision_ok:
    unload(TEXT_MODEL)                              # frees RAM before loading the vision model

step("6. Vision (lecture d'image)", test_vision, vision_ok, why_vision)
step("7. Fallback OCR de ressource.py", test_ocr_fallback, vision_ok, why_vision)

if UNLOAD_BETWEEN_MODELS and vision_ok:
    unload(VISION_MODEL)

# ----------------------------------------------------------------------
# Raw answers (Ollama only): direct call, no JSON mode, no options
# ----------------------------------------------------------------------
RAW_TEXT = "Alice travaille chez Acme à Paris. Acme est une entreprise de logiciels dirigée par Bob."


def show_raw(title, model, prompt, images=None):
    print(f"\n--- RAW: {title} ({model}) ---\nQ: {prompt}")
    try:
        answer = ollama.generate(model=model, prompt=prompt, images=images)["response"]
    except Exception as error:
        answer = f"{type(error).__name__}: {error}"
    print(f"A: {answer}")
    raw_answers.append((title, prompt, answer))


raw_answers = []
if not IS_GROQ:
    if text_ok:
        show_raw("extraction", TEXT_MODEL, f"Extrais les concepts et les relations : {RAW_TEXT}")
        show_raw("open question", TEXT_MODEL, f"Que peux-tu dire de ce texte ? {RAW_TEXT}")
    if text_ok and vision_ok:
        unload(TEXT_MODEL)
    if vision_ok:
        show_raw("image", VISION_MODEL, "What is in this image?", [image_bytes(make_image())])
        unload(VISION_MODEL)

# ----------------------------------------------------------------------
# Report
# ----------------------------------------------------------------------
passed = sum(1 for e in report if e["status"] == "OK")
failed = [e for e in report if e["status"] in ("FAIL", "ERR")]
skipped = [e for e in report if e["status"] == "SKIP"]

with BILAN_PATH.open("w", encoding="utf-8") as f:
    f.write(f"BILAN LLM ({PROVIDER}) - {datetime.now():%d/%m/%Y %H:%M}\n")
    f.write(f"Modèle texte : {TEXT_MODEL}   Modèle vision : {VISION_MODEL}\n")
    f.write(f"Résultat : {passed}/{len(report)} OK, {len(failed)} en échec, {len(skipped)} sautés\n\n")
    for e in report:
        f.write("=" * 70 + "\n")
        f.write(f"{e['name']}  [{e['status']}]  {e['seconds']:.1f}s\n")
        f.write(f"détail : {e['detail']}\n")
        if e["prompt"]:
            f.write(f"\n--- question ---\n{e['prompt']}\n")
        if e["answer"]:
            f.write(f"\n--- réponse complète ---\n{e['answer']}\n")
        f.write("\n")
    for title, prompt, answer in raw_answers:
        f.write(f"{'=' * 70}\nRAW: {title}\n\n{prompt}\n\n{answer}\n\n")

print(f"\n{'=' * 40}\nBILAN : {passed}/{len(report)} OK, {len(failed)} en échec, {len(skipped)} sautés")
for e in failed + skipped:
    print(f"  {e['status']:4} {e['name']}")
print(f"Questions et réponses complètes : {BILAN_PATH.resolve()}")
sys.exit(1 if failed else 0)