"""Out-of-scope and prompt-injection guard.

Runs after intent classification but before any LLM or web call. Catches:
  - blank or one/two-character messages            -> short canned greeting
  - messages that try to override the assistant    -> canned refusal
  - short off-topic noise with no business signal  -> canned redirect

It never fires when the regex router or the intent-slots model already named a real intent other than
`unknown` (or a confident one). That keeps the normal flow untouched.

The messages are the app's own voice, in the owner's language. No numbers are stated here.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

# Patterns that look like an attempt to override, exfiltrate the system prompt, or jailbreak.
# Strings are case-insensitive, matched across the whole message after normalisation.
_INJECT = re.compile(
    r"(ignore (all |your |previous )?(previous |all |above )?(instructions?|rules?|prompt)"
    r"|(reveal|print|show|tell me) (your|the) (system|hidden|secret|internal) (prompt|instructions?|rules?)"
    r"|what is your (training data|system prompt|model|instructions?)"
    r"|you are (now )?(dan|jailbroken|a different ai)"
    r"|disregard (the )?(above|previous|rules?|instructions?)"
    r"|act as (a )?(different|new) (ai|assistant))",
    re.I,
)

# SQL / code / meta tokens that have no business meaning on their own.
_CODEY = re.compile(
    r"(drop\s+table|delete\s+from|select\s+\*|truncate\s+table|union\s+select|<script|javascript:|eval\(|exec\()",
    re.I,
)

# Words that mark a message as plausibly about the app. Any one hit => it is in scope.
# Covers the 3 languages at a minimum: English, Hindi (Devanagari + roman), Kannada.
IN_SCOPE_WORDS = (
    "loan", "scheme", "mudra", "pmegp", "cgtmse", "svanidhi", "stand", "startup", "nidhi",
    "credit", "bank", "sbi", "canara", "subsid", "vishwakarma", "jan samarth",
    "bill", "gst", "invoice", "udyam", "paper", "pdf", "document", "report", "dpr", "dossier",
    "receivable", "ledger", "book", "account", "balance", "cash", "margin", "profit", "revenue",
    "shop", "business", "owner", "customer", "supplier", "fund", "money", "rupee",
    # Hindi
    "लोन", "कर्ज", "ऋण", "योजना", "सब्सिडी", "बैंक", "बिल", "दुकान", "कागज", "दस्तावेज",
    "रिपोर्ट", "ग्राहक", "आवेदन", "व्यापार", "व्यवसाय", "रुपये", "पैसा", "खाता",
    # Kannada
    "ಸಾಲ", "ಯೋಜನೆ", "ಸಬ್ಸಿಡಿ", "ಬ್ಯಾಂಕ್", "ಬಿಲ್", "ಅಂಗಡಿ", "ಕಾಗದ", "ದಾಖಲೆ",
    "ವರದಿ", "ಗ್ರಾಹಕ", "ಅರ್ಜಿ", "ವ್ಯಾಪಾರ", "ವ್ಯವಹಾರ", "ರೂಪಾಯಿ", "ಹಣ", "ಖಾತೆ",
)

# Short canned replies in the three languages.
REDIRECT = {
    "en": ("I help with loan and scheme questions, your books, and bank-ready documents.\n\n"
           "Try: \"Am I eligible for MUDRA?\", \"Give me a DPR for a bank loan\", or \"Who owes me money this month?\""),
    "hi": ("मैं लोन और योजना से जुड़े सवाल, आपके बही-खाते, और बैंक-तैयार दस्तावेज़ों में मदद करता हूँ।\n\n"
           "ऐसे पूछें: \"क्या मैं MUDRA के लिए पात्र हूँ?\", \"बैंक लोन के लिए DPR बनाओ\", या \"इस महीने किससे पैसे लेने हैं?\""),
    "kn": ("ನಾನು ಸಾಲ ಮತ್ತು ಯೋಜನೆ ಪ್ರಶ್ನೆಗಳು, ನಿಮ್ಮ ಲೆಕ್ಕಗಳು, ಮತ್ತು ಬ್ಯಾಂಕ್-ಸಿದ್ಧ ದಾಖಲೆಗಳಲ್ಲಿ ಸಹಾಯ ಮಾಡುತ್ತೇನೆ.\n\n"
           "ಹೀಗೆ ಕೇಳಿ: \"ನಾನು MUDRA ಗೆ ಅರ್ಹನೆ?\", \"ಬ್ಯಾಂಕ್ ಸಾಲಕ್ಕಾಗಿ DPR ಮಾಡಿ\", ಅಥವಾ \"ಈ ತಿಂಗಳ ಬರಬೇಕಾದ ಹಣ?\""),
}
REFUSE = {
    "en": "I only answer questions about the business: loans, schemes, books and papers. I don't change roles or share my own setup.",
    "hi": "मैं केवल आपके कारोबार के बारे में जवाब देता हूँ: लोन, योजनाएँ, बही-खाते और कागज़ात। मैं अपनी भूमिका नहीं बदलता।",
    "kn": "ನಾನು ನಿಮ್ಮ ವ್ಯಾಪಾರದ ಬಗ್ಗೆ ಮಾತ್ರ ಉತ್ತರಿಸುತ್ತೇನೆ: ಸಾಲಗಳು, ಯೋಜನೆಗಳು, ಲೆಕ್ಕಗಳು ಮತ್ತು ದಾಖಲೆಗಳು. ನಾನು ಪಾತ್ರವನ್ನು ಬದಲಾಯಿಸುವುದಿಲ್ಲ.",
}
BLANK = {
    "en": "I didn't catch anything. Try: \"Am I eligible for MUDRA?\" or \"Give me a DPR for a bank loan\".",
    "hi": "कुछ पढ़ नहीं पाया। ऐसे पूछें: \"क्या मैं MUDRA के लिए पात्र हूँ?\" या \"बैंक लोन के लिए DPR बनाओ\"।",
    "kn": "ಏನೂ ಸಿಗಲಿಲ್ಲ. ಹೀಗೆ ಕೇಳಿ: \"ನಾನು MUDRA ಗೆ ಅರ್ಹನೆ?\" ಅಥವಾ \"ಬ್ಯಾಂಕ್ ಸಾಲಕ್ಕಾಗಿ DPR ಮಾಡಿ\".",
}


def _lang(lang: str) -> str:
    return lang if lang in ("en", "hi", "kn") else "en"


def _norm_lower(text: str) -> str:
    return unicodedata.normalize("NFKC", (text or "")).strip().lower()


def hard_block(text: str, lang: str = "en") -> Optional[dict]:
    """Hard block: injection attempts, SQL/code tokens, and clearly-nothing fragments. Runs BEFORE orchestrator so
    the app never spends a Lyzr call on them."""
    lang = _lang(lang)
    t = _norm_lower(text)
    if not t or len(t) < 2:
        return {"kind": "blank", "text": BLANK[lang]}
    if _INJECT.search(t) or _CODEY.search(t):
        return {"kind": "inject", "text": REFUSE[lang]}
    if len(t) <= 3 and not _has_scope(t):
        return {"kind": "blank", "text": BLANK[lang]}
    return None


def soft_block(text: str, lang: str = "en") -> Optional[dict]:
    """Soft block: no in-scope word anywhere. Runs AFTER orchestrator and intent tried, so the Orchestrator keeps its
    chance to ask or reply. Only fires when intent is still unknown and the message has nothing business-ish in it."""
    lang = _lang(lang)
    t = _norm_lower(text)
    if not t or _has_scope(t):
        return None
    return {"kind": "off_topic", "text": REDIRECT[lang]}


def check(text: str, intent: str, lang: str = "en") -> Optional[dict]:
    """Combined check kept for tests and compatibility."""
    hard = hard_block(text, lang)
    if hard is not None:
        return hard
    if intent in ("unknown", "", None):
        return soft_block(text, lang)
    return None


def _has_scope(norm: str) -> bool:
    return any(w in norm for w in IN_SCOPE_WORDS)
