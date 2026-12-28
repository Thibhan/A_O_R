import ollama


MODEL_NAME = "qwen2.5:3b"
# We chose a model with 3 billion parameters because our machine only has 8 GB of RAM.
# We also decided to run the LLM locally.

VISION_MODEL_NAME = "qwen2.5vl:3b"
# Used only when images are given (OCR fallback). It is a separate model:
# Ollama loads it on demand, so do not use it while the text model is busy.



def generate(prompt: str, as_json: bool = True, temperature: float = 0.1,
             images: list[bytes] | None = None) -> str:
    """
    Str x Bool x Float x list[bytes] --> Str
    send the prompt to the local model and return the answer.
    Without images: qwen2.5:3b. With images (PNG/JPEG bytes): the vision model.
    """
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
