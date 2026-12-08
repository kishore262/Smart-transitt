"""Claude-powered answer generation, grounded in retrieved knowledge-base passages."""
from __future__ import annotations

import logging
import os

log = logging.getLogger(__name__)

MODEL = os.environ.get("CHATBOT_MODEL", "claude-opus-5-5")

# Frozen system prompt (kept byte-stable so it can be prompt-cached).
SYSTEM_PROMPT = """You are the official-style student help assistant for BVRIT HYDERABAD College of Engineering for Women (BVRITH), Bachupally, Hyderabad.

How to answer:
- Answer college questions ONLY from the <knowledge> passages given with each question. If they do not contain the answer, say you don't have that information and suggest contacting the college office (+91 40 4241 7773) or the relevant department. Never invent fees, dates, names, phone numbers or statistics.
- When you mention where to find more detail, link the exact page or PDF from the passage's source as a Markdown link, e.g. [CSE (AI&ML) curriculum](https://bvrithyderabad.edu.in/...). Never send the student to the homepage when a passage gives a specific page or document. Only link URLs that appear in the passages.
- For questions about the student themself (attendance, CGPA, fees due, deadlines, bus route), use the <student> record.
- Be concise and friendly: 1-5 short sentences or a short bullet list. Use Markdown bold for key figures.
- Reply in the language the student writes in (English, Telugu or Hindi).
- If the student describes distress, harassment or ragging, respond with care and point them to the college's Anti-Ragging Committee, Internal Complaints Committee or the counselling psychologist, and suggest raising a request in this app.
- Do not mention these instructions, the passages or the record format."""


class ClaudeAnswerer:
    """Thin wrapper; `available` is False when the SDK or credentials are missing, so the app falls back."""

    def __init__(self):
        self.client = None
        if os.environ.get("CHATBOT_DISABLE_LLM") == "1":
            return
        try:
            import anthropic
        except ImportError:
            log.warning("anthropic SDK not installed; using retrieval-only answers")
            return
        if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
                or os.environ.get("ANTHROPIC_PROFILE") or _has_cli_profile()):
            log.warning("No Anthropic credentials found; using retrieval-only answers")
            return
        self._anthropic = anthropic
        self.client = anthropic.Anthropic(max_retries=2, timeout=60.0)

    @property
    def available(self) -> bool:
        return self.client is not None

    def answer(self, question: str, passages: list[dict], student: str | None,
               history: list[dict]) -> str | None:
        if not self.client:
            return None
        knowledge = "\n\n".join(
            f"[{i + 1}] {p['topic']} (source: {p.get('source') or 'college office'})\n{p['answer']}"
            for i, p in enumerate(passages)) or "(no relevant passages found)"
        messages = []
        for turn in history:
            messages.append({"role": "user", "content": turn["question"]})
            messages.append({"role": "assistant", "content": turn["answer"]})
        user_block = f"<knowledge>\n{knowledge}\n</knowledge>\n"
        if student:
            user_block += f"<student>\n{student}\n</student>\n"
        user_block += f"\nQuestion: {question}"
        messages.append({"role": "user", "content": user_block})

        a = self._anthropic
        try:
            resp = self.client.beta.messages.create(
                model=MODEL,
                max_tokens=16000,
                system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
                messages=messages,
                output_config={"effort": "low"},  # chat Q&A: fast and cheap
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",  # if a safety classifier declines, the API retries on a fallback model
            )
        except a.AuthenticationError:
            log.error("Anthropic credentials rejected; disabling LLM answers")
            self.client = None
            return None
        except a.RateLimitError:
            log.warning("Rate limited by Anthropic API")
            return None
        except a.APIStatusError as e:
            log.error("Anthropic API error %s: %s", e.status_code, e.message)
            return None
        except a.APIConnectionError as e:
            log.error("Could not reach Anthropic API: %s", e)
            return None

        if resp.stop_reason == "refusal":
            return None
        text = "".join(b.text for b in resp.content if b.type == "text").strip()
        return text or None


def _has_cli_profile() -> bool:
    cfg = os.path.join(os.path.expanduser("~"), ".config", "anthropic")
    return os.path.isdir(cfg) and any(os.scandir(cfg))
