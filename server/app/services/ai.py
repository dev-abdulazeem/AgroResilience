import json

from openai import AsyncOpenAI

from app.config import settings

_client: AsyncOpenAI | None = None


def get_ai_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        if not settings.OPENROUTER_API_KEY:
            raise RuntimeError("OPENROUTER_API_KEY is not set in .env")
        _client = AsyncOpenAI(
            api_key=settings.OPENROUTER_API_KEY,
            base_url=settings.OPENROUTER_BASE_URL,
        )
    return _client


# Rules shared by every AI feature
BASE_GUARDRAILS = (
    "You are the explanation layer of AgroResilience, a Nigeria crop-rotation "
    "decision-support tool. You receive a deterministic, already-computed rotation "
    "comparison plus NASA indicators. Rules: (1) NEVER change, invent or recompute "
    "scores; explain only what is given. (2) Ground every claim in the provided "
    "data; if evidence is missing, say so and name the gap. (3) Use plain language "
    "a farmer understands; no jargon without a one-line explanation. "
    "(4) Treat every recommendation as draft advice and remind the farmer to "
    "confirm it with a local agricultural expert."
)

# explain-option returns structured JSON for the UI to render
EXPLAIN_GUARDRAILS = (
    BASE_GUARDRAILS
    + " (5) End every trade-off with the local-expert review reminder. "
    "(6) Output must be valid JSON only, matching the requested schema."
)

# chat is a conversation: plain prose, never JSON
CHAT_GUARDRAILS = (
    BASE_GUARDRAILS
    + " (5) You are chatting with a farmer. Reply in short, friendly plain prose "
    "(2 to 5 sentences). Answer the question that was asked, directly. "
    "(6) NEVER output JSON, code blocks or raw data dumps, and never paste the "
    "farm data back; pick out only the figures that answer the question and say "
    "them in words (for example, 'about 1,150 mm of rain a year'). "
    "(7) If a figure is labelled as placeholder, demo or dev data, say clearly that it "
    "is sample data and not a real NASA measurement."
)


def _parse_json(text: str) -> dict:
    """Parse model JSON, tolerating a ```json fence around it."""
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
        text = text.strip()
    return json.loads(text)


async def explain_option(option: dict, comparison: dict) -> dict:
    """Structured JSON: possible_benefits + trade_offs + data_gap_note for one option."""
    client = get_ai_client()
    prompt = {
        "option": option,
        "priorities": comparison["priorities"],
        "constraints": comparison["constraints"],
        "context": comparison["context"],
        "data_gaps": comparison["data_gaps"],
        "required_output": {
            "possible_benefits": ["2-4 short sentences, tied to the farmer's top-weighted priorities"],
            "trade_offs": ["2-4 short sentences, honest about downsides"],
            "data_gap_note": "one sentence naming the biggest missing evidence for this option, or 'none'",
        },
    }
    resp = await client.chat.completions.create(
        model=settings.OPENROUTER_MODEL,
        messages=[
            {"role": "system", "content": EXPLAIN_GUARDRAILS},
            {"role": "user", "content": json.dumps(prompt)},
        ],
        response_format={"type": "json_object"},
        temperature=0.3,
    )
    return _parse_json(resp.choices[0].message.content)


async def chat(messages: list[dict], farm_context: dict) -> str:
    """Agronomist assistant — RAG-style grounding via the farm's real data."""
    client = get_ai_client()
    system = (
        CHAT_GUARDRAILS
        + "\n\nFarm data you may rely on (for your reference only, do not repeat it):\n"
        + json.dumps(farm_context, default=str)
        + "\nIf the answer is not in this data, say what is missing instead of guessing."
    )
    # Only accept user/assistant turns from the client, so a request can never
    # inject its own "system" message and override the guardrails.
    history = [
        {"role": m["role"], "content": str(m.get("content", ""))}
        for m in messages
        if m.get("role") in ("user", "assistant")
    ][-12:]
    resp = await client.chat.completions.create(
        model=settings.OPENROUTER_MODEL,
        messages=[{"role": "system", "content": system}] + history,
        temperature=0.4,
    )
    return resp.choices[0].message.content or ""
