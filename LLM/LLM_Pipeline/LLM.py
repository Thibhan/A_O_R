import base64
import os
from typing import Optional

import ollama
from dotenv import load_dotenv
from groq import Groq

from Data_Ressource.ressource import logger

load_dotenv()  # doit précéder les os.getenv ci-dessous

# "ollama" (local, par défaut) ou "groq" (cloud)
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama").strip().lower()

MODEL_NAME = "qwen2.5:3b"
# We chose a model with 3 billion parameters because our machine only has 8 GB of RAM.

VISION_MODEL_NAME = "qwen2.5vl:3b"
# Used only when images are given (OCR fallback). It is a separate model:
# Ollama loads it on demand, so do not use it while the text model is busy.

MODEL_FROM_GROQ = os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b")  # texte et images
# "none" : réponse directe ; "low" / "medium" / "high" : avec raisonnement
GROQ_REASONING = os.getenv("GROQ_REASONING_EFFORT", "none")


def generate(prompt: str, as_json: bool = True, temperature: float = 0.1,
             images: list[bytes] | None = None) -> str:
    """Point d'entrée unique : le fournisseur est choisi par LLM_PROVIDER."""
    if LLM_PROVIDER == "groq":
        return generate_groq(prompt, as_json, temperature, images)
    if LLM_PROVIDER == "ollama":
        return generate_ollama(prompt, as_json, temperature, images)
    raise ValueError(f"LLM_PROVIDER inconnu : {LLM_PROVIDER!r}")


def generate_ollama(prompt: str, as_json: bool = True, temperature: float = 0.1,
                    images: list[bytes] | None = None) -> str:
    """Modèle local. Sans image : qwen2.5:3b ; avec images : modèle vision."""
    message = {"role": "user", "content": prompt}
    if images:
        message["images"] = images
    response = ollama.chat(
        model=VISION_MODEL_NAME if images else MODEL_NAME,
        messages=[message],
        options={"temperature": temperature},
        format="json" if as_json else "",
    )
    return response["message"]["content"]


def _image_part(data: bytes) -> dict:
    """Octets PNG/JPEG -> bloc image au format attendu par Groq."""
    mime = "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"
    encoded = base64.b64encode(data).decode("ascii")
    return {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}}


class GroqClient:
    """Interface pour l'API Groq."""

    def __init__(self, api_key: Optional[str] = None,
                 model: str = MODEL_FROM_GROQ, timeout: int = 60):
        api_key = api_key or os.getenv("GROQ_API_KEY")
        if not api_key:
            raise ValueError("GROQ_API_KEY absente : vérifiez votre fichier .env")
        self.model = model
        self.client = Groq(api_key=api_key, timeout=timeout, max_retries=3)

    def complete(self, prompt: str, system: Optional[str] = None, as_json: bool = False,
                 temperature: float = 0.1, max_tokens: int = 2048,
                 images: list[bytes] | None = None) -> str:
        """Envoie la requête. Toute erreur est journalisée puis relancée."""
        if as_json:  # le mode JSON exige que le mot « JSON » figure dans les messages
            system = f"{system or ''}\nRespond with a valid JSON object.".strip()

        content = prompt
        if images:
            content = [{"type": "text", "text": prompt}] + [_image_part(i) for i in images]

        messages = [{"role": "system", "content": system}] if system else []
        messages.append({"role": "user", "content": content})

        params = {"model": self.model, "messages": messages,
                  "temperature": temperature, "max_completion_tokens": max_tokens}
        if as_json:
            params["response_format"] = {"type": "json_object"}
        if self.model.startswith("qwen/"):
            params["reasoning_effort"] = GROQ_REASONING
            if GROQ_REASONING != "none":
                params["reasoning_format"] = "hidden"

        try:
            choice = self.client.chat.completions.create(**params).choices[0]
        except Exception as e:
            logger.error(f"Erreur lors de la requête Groq : {e}")
            raise
        if choice.finish_reason == "length":
            logger.warning("Réponse Groq tronquée : augmentez max_tokens.")
        return choice.message.content

    def get_available_models(self) -> list[str]:
        """Modèles réellement disponibles pour votre clé."""
        return [m.id for m in self.client.models.list().data]


_groq: Optional[GroqClient] = None


def generate_groq(prompt: str, as_json: bool = True, temperature: float = 0.1,
                  images: list[bytes] | None = None) -> str:
    """Même signature et même type de retour que generate_ollama."""
    global _groq
    if _groq is None:  # un seul client pour tout le programme
        _groq = GroqClient()
    return _groq.complete(prompt, as_json=as_json, temperature=temperature, images=images)


if __name__ == "__main__":
    print(f"Fournisseur : {LLM_PROVIDER}")
    print(generate('Réponds en JSON : {"statut": "ok"}'))