
import ollama


MODEL_NAME = "qwen2.5:3b"
# We chose a model with 3 billion parameters because our machine only has 8 GB of RAM.
# We also decided to run the LLM locally.
def generate(prompt: str, as_json: bool = True, temperature: float = 0.1) -> str:
    """
    Str x Bool x Float --> Str
    send the prompt to qwen2.5:3b and result the  answer
    """
    response = ollama.chat(
        model=MODEL_NAME,
        messages=[{"role": "user", "content": prompt}],
        options={"temperature": temperature},
        format="json" if as_json else "",
    )
    return response["message"]["content"]

