"""
YouTube Video Summarizer — Streamlit + Gemini.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import google.generativeai as genai
import streamlit as st
from google.api_core import exceptions as google_exceptions
from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import (
    NoTranscriptFound,
    TranscriptsDisabled,
    VideoUnavailable,
)

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
APP_DIR = Path(__file__).parent
HISTORY_FILE = APP_DIR / "history.json"
CACHE_FILE = APP_DIR / "summary_cache.json"
LOG_FILE = APP_DIR / "usage.log.jsonl"


@dataclass
class TranscriptLine:
    start: int
    timestamp: str
    text: str


# ---------------------------------------------------------------------------
# UI config
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="YouTube Summarizer",
    page_icon="🎬",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Sans:ital,opsz,wght@0,9..40,400;0,9..40,500;0,9..40,600;0,9..40,700;1,9..40,400&display=swap');
    html, body, [class*="css"]  { font-family: 'DM Sans', system-ui, sans-serif; }
    .block-container {
      padding-top: 1.25rem;
      padding-bottom: 3rem;
      max-width: 920px;
    }
    .hero {
      background: linear-gradient(135deg, rgba(79,139,249,0.14) 0%, rgba(120,120,180,0.08) 50%, rgba(14,17,23,0) 100%);
      border: 1px solid rgba(120,140,200,0.2);
      border-radius: 16px;
      padding: 1.25rem 1.5rem 1.35rem;
      margin-bottom: 1.25rem;
    }
    .hero h1 { margin: 0 0 0.35rem 0; font-size: 1.85rem; font-weight: 700; letter-spacing: -0.02em; }
    .hero p { margin: 0; opacity: 0.88; font-size: 1.02rem; line-height: 1.45; }
    .card {
      border: 1px solid rgba(120,120,120,0.22);
      border-radius: 14px;
      padding: 0.85rem 1.1rem;
      margin: 0.65rem 0;
      background: rgba(120,120,120,0.06);
      backdrop-filter: blur(6px);
    }
    .durum-idle { border-color: rgba(120,120,120,0.32); }
    .durum-run { border-color: rgba(79,139,249,0.5); background: rgba(79,139,249,0.1); }
    .durum-ok { border-color: rgba(72,199,116,0.5); background: rgba(72,199,116,0.1); }
    .durum-warn { border-color: rgba(255,193,7,0.45); background: rgba(255,193,7,0.1); }
    .durum-err { border-color: rgba(255,99,99,0.4); background: rgba(255,99,99,0.1); }
    .small-muted { opacity: 0.82; font-size: 0.9rem; }
    div[data-testid="stSidebarContent"] {
      background: linear-gradient(180deg, rgba(26,31,43,0.98) 0%, rgba(14,17,23,0.99) 100%);
    }
    div[data-testid="stImage"] img {
      border-radius: 14px !important;
      box-shadow: 0 12px 40px rgba(0,0,0,0.35);
    }
    div[data-testid="column"] .stButton button {
      border-radius: 12px;
      font-weight: 600;
      min-height: 2.75rem;
      width: 100%;
      transition: transform 0.12s ease, box-shadow 0.12s ease;
    }
    div[data-testid="column"] .stButton button:hover {
      box-shadow: 0 4px 20px rgba(79,139,249,0.35);
    }
    h2, h3 { letter-spacing: -0.01em; margin-top: 1.25rem; }
    div[data-testid="stExpander"] {
      border: 1px solid rgba(120,120,120,0.18);
      border-radius: 12px;
      overflow: hidden;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def read_json_file(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json_file(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def append_usage_log(event: str, payload: dict) -> None:
    record = {
        "ts": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "event": event,
        "payload": payload,
    }
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def extract_video_id(url: str) -> str | None:
    if not url or not url.strip():
        return None
    url = url.strip()
    short_match = re.match(
        r"^https?://(?:www\.)?youtu\.be/([a-zA-Z0-9_-]{11})(?:\?.*)?$", url
    )
    if short_match:
        return short_match.group(1)

    parsed = urlparse(url)
    host = (parsed.netloc or "").lower()
    if "youtube.com" in host or "youtube-nocookie.com" in host:
        path = parsed.path or ""
        if path.startswith("/watch") or path in ("/watch", ""):
            v = parse_qs(parsed.query).get("v", [None])[0]
            if v and re.match(r"^[a-zA-Z0-9_-]{11}$", v):
                return v
        for prefix in ("/embed/", "/shorts/", "/live/", "/v/"):
            if path.startswith(prefix):
                vid = path[len(prefix) :].split("/")[0].split("?")[0]
                if vid and re.match(r"^[a-zA-Z0-9_-]{11}$", vid):
                    return vid
    return None


def seconds_to_bracket_timestamp(seconds: float) -> str:
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"[{h:02d}:{m:02d}:{s:02d}]"
    return f"[{m:02d}:{s:02d}]"


def _normalize_line_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("\n", " ").strip())


def fetch_transcript_with_timestamps(video_id: str) -> list[TranscriptLine]:
    # 0.6.x / 1.x uyumluluk
    if hasattr(YouTubeTranscriptApi, "get_transcript"):
        raw = YouTubeTranscriptApi.get_transcript(  # type: ignore[attr-defined]
            video_id, languages=["tr", "en"]
        )
    else:
        raw = (
            YouTubeTranscriptApi()
            .fetch(video_id, languages=("tr", "en"))
            .to_raw_data()
        )

    lines: list[TranscriptLine] = []
    prev = ""
    for entry in raw:
        start = float(entry["start"])
        text = _normalize_line_text(entry.get("text", ""))
        if not text or len(text) < 2:
            continue
        if text.lower() == prev.lower():
            continue
        prev = text
        lines.append(
            TranscriptLine(
                start=int(round(start)),
                timestamp=seconds_to_bracket_timestamp(start),
                text=text,
            )
        )
    return lines


def transcript_lines_to_text(lines: list[TranscriptLine]) -> str:
    return "\n".join(f"{l.timestamp} {l.text}" for l in lines)


def split_transcript_chunks(lines: list[TranscriptLine], max_chars: int = 7000) -> list[str]:
    chunks: list[str] = []
    cur: list[str] = []
    cur_len = 0
    for line in lines:
        row = f"{line.timestamp} {line.text}"
        row_len = len(row) + 1
        if cur and cur_len + row_len > max_chars:
            chunks.append("\n".join(cur))
            cur = [row]
            cur_len = row_len
        else:
            cur.append(row)
            cur_len += row_len
    if cur:
        chunks.append("\n".join(cur))
    return chunks


def pick_candidate_gemini_models() -> list[str]:
    preferred = (
        "models/gemini-2.5-flash",
        "models/gemini-2.5-flash-lite",
        "models/gemini-1.5-flash",
        "models/gemini-1.5-flash-latest",
        "models/gemini-2.0-flash",
    )
    all_models = list(genai.list_models())
    supported = [
        m.name
        for m in all_models
        if "generateContent" in getattr(m, "supported_generation_methods", [])
        and "gemini" in m.name.lower()
    ]
    ordered: list[str] = []
    for name in preferred:
        if name in supported and name not in ordered:
            ordered.append(name)
    for name in supported:
        if name not in ordered:
            ordered.append(name)
    return ordered


def get_cached_gemini_model_lists(api_key: str) -> tuple[list[str], list[str], str | None]:
    """
    API anahtarina gore (bir kez) list_models cagirir; cache'ler session_state'te.
    Donus: (tum_gemini_generate_content_idleri, auto_deneme_sirasi, hata_mesaji)
    """
    key = (api_key or "").strip()
    if not key:
        return [], [], None
    h = hashlib.sha256(key.encode("utf-8")).hexdigest()
    if st.session_state.get("_gemini_models_loaded_for_hash") == h:
        return (
            list(st.session_state.get("_gemini_models_all", [])),
            list(st.session_state.get("_gemini_models_auto", [])),
            st.session_state.get("_gemini_models_err"),
        )
    try:
        genai.configure(api_key=key)
        all_models = list(genai.list_models())
        supported = sorted(
            m.name
            for m in all_models
            if "generateContent" in getattr(m, "supported_generation_methods", [])
            and "gemini" in m.name.lower()
        )
        auto_order = pick_candidate_gemini_models()
        st.session_state["_gemini_models_loaded_for_hash"] = h
        st.session_state["_gemini_models_all"] = supported
        st.session_state["_gemini_models_auto"] = auto_order
        st.session_state["_gemini_models_err"] = None
        return supported, auto_order, None
    except Exception as e:  # noqa: BLE001
        st.session_state["_gemini_models_loaded_for_hash"] = h
        st.session_state["_gemini_models_all"] = []
        st.session_state["_gemini_models_auto"] = []
        err = str(e)
        st.session_state["_gemini_models_err"] = err
        return [], [], err


def _turkce_bolum_basliklari() -> str:
    """Cikti dili TR iken modelin kullanacagi sabit Turkce basliklar."""
    return (
        "Aşağıdaki bölümleri BU SIRAYLA ve TAM BU BAŞLIKLARLA yaz (İngilizce başlık kullanma):\n\n"
        "1) Kısa Özet (TL;DR)\n"
        "2) Anahtar Noktalar\n"
        "3) Yapılacaklar\n"
        "4) Kısa Quiz (3 soru ve cevap)\n"
        "5) Bu Videodan Öğrenilecek 5 Şey\n"
        "6) Kim Ne Dedi? (Konuşmacı adları net değilse açıkça belirt; tahmini dikkatli yap.)\n"
    )


def build_gemini_prompt(
    transcript_text: str, output_language: str, summary_length: str, output_format: str
) -> str:
    if output_language == "TR":
        uzunluk = {
            "Short": "çok kısa (3–5 cümle)",
            "Medium": "dengeli (1–2 paragraf)",
            "Detailed": "ayrıntılı ama tekrarsız",
        }.get(summary_length, "dengeli (1–2 paragraf)")
        format_satir = ""
        if output_format != "Default":
            stil = {
                "Bullets": "Uygun yerlerde madde işaretleri kullan.",
                "Paragraphs": "Akıcı paragraflar halinde yaz.",
                "Study notes": "Ders notu tarzında alt başlıklar ve öz açıklamalar kullan.",
            }.get(output_format, "")
            format_satir = f"Sunum: {stil}\n\n"
        return (
            "Transkripti analiz et.\n\n"
            "KURALLAR (Türkçe çıktı):\n"
            "- Yanıtın tamamı Türkçe olacak.\n"
            "- Türkçe karakterleri doğru kullan: ı, ş, ğ, ü, ö, ç, İ, Ğ, Ş, Ü, Ö, Ç.\n"
            "- Transkript İngilizce veya başka dilde olsa bile özet, listeler ve açıklamalar Türkçe olsun.\n"
            "- Bölüm başlıklarını aşağıdaki Türkçe adlarla ver; İngilizce başlık (Key Points vb.) kullanma.\n\n"
            f"Özet uzunluğu hedefi: {uzunluk}.\n"
            f"{format_satir}"
            f"{_turkce_bolum_basliklari()}\n"
            "--- TRANSKRİPT ---\n"
            f"{transcript_text}"
        )

    length_text = {
        "Short": "very concise (3-5 sentences)",
        "Medium": "balanced (1-2 paragraphs)",
        "Detailed": "detailed but non-repetitive",
    }.get(summary_length, "balanced (1-2 paragraphs)")
    format_text = {
        "Bullets": "Use bullets where useful.",
        "Paragraphs": "Use smooth paragraphs.",
        "Study notes": "Use study-note style headings and concise explanations.",
    }
    format_line = ""
    if output_format != "Default":
        format_line = (
            "Output style: "
            f"{format_text.get(output_format, 'Use bullets where useful.')}\n\n"
        )

    return (
        "Analyze the transcript and respond fully in English.\n"
        f"Summary length target: {length_text}.\n"
        f"{format_line}"
        "Required sections in this exact order:\n"
        "1) TL;DR\n"
        "2) Key Points\n"
        "3) Action Items\n"
        "4) Quiz (3 short Q&A)\n"
        "5) Five things to learn from this video\n"
        "6) Who said what? (If speaker names are unclear, say that clearly and infer roles cautiously)\n\n"
        "--- TRANSCRIPT ---\n"
        f"{transcript_text}"
    )


def build_merge_prompt(
    output_language: str, summary_length: str, output_format: str, partials: list[str]
) -> str:
    joined = "\n\n---\n\n".join(partials)
    if output_language == "TR":
        uzun_etiket = {
            "Short": "kısa",
            "Medium": "orta",
            "Detailed": "ayrıntılı",
        }.get(summary_length, summary_length)
        format_hint = ""
        if output_format != "Default":
            fm = {
                "Bullets": "Sunum: madde işaretli, net listeler.",
                "Paragraphs": "Sunum: akıcı paragraflar.",
                "Study notes": "Sunum: ders notu tarzı başlıklar ve öz metin.",
            }
            format_hint = fm.get(output_format, "") + "\n"
        return (
            "Aşağıda aynı videonun transkript parçalarından üretilmiş özetler var. "
            "Bunları tek bir tutarlı metinde birleştir.\n\n"
            "KURALLAR:\n"
            "- Birleşik çıktının tamamı Türkçe olacak.\n"
            "- Türkçe karakterleri doğru kullan.\n"
            "- Tekrarları azalt; çelişki varsa en tutarlı anlatımı seç.\n\n"
            f"Hedef özet uzunluğu: {uzun_etiket}.\n"
            f"{format_hint}"
            f"{_turkce_bolum_basliklari()}\n"
            "--- PARÇA ÖZETLERİ ---\n"
            f"{joined}"
        )

    format_hint = (
        ""
        if output_format == "Default"
        else f"Apply output format: {output_format}.\n"
    )
    return (
        f"Combine the following partial summaries into one coherent response in English.\n"
        f"Target length: {summary_length}.\n"
        f"{format_hint}"
        "Preserve required sections exactly: TL;DR, Key Points, Action Items, "
        "Quiz, Five things to learn from this video, Who said what?.\n\n"
        f"{joined}"
    )


def estimate_tokens_and_cost(text: str) -> tuple[int, float]:
    # Basit tahmin: ~4 karakter = 1 token
    est_tokens = max(1, len(text) // 4)
    # Yaklasik girdi maliyeti (USD), varsayimsal flash birimiyla
    cost = (est_tokens / 1_000_000) * 0.35
    return est_tokens, cost


def generate_with_retry(
    model_name: str,
    prompt: str,
    retries: int = 3,
    *,
    system_instruction: str | None = None,
):
    if system_instruction:
        try:
            model = genai.GenerativeModel(
                model_name, system_instruction=system_instruction
            )
        except TypeError:
            model = genai.GenerativeModel(model_name)
    else:
        model = genai.GenerativeModel(model_name)
    last_error = None
    for attempt in range(retries):
        try:
            return model.generate_content(prompt)
        except (
            google_exceptions.ResourceExhausted,
            google_exceptions.ServiceUnavailable,
            google_exceptions.DeadlineExceeded,
        ) as e:
            last_error = e
            time.sleep(1.5 * (2**attempt))
        except google_exceptions.NotFound:
            raise
    if last_error:
        raise last_error
    raise ValueError("Model returned no response.")


def summarize_with_gemini(
    api_key: str,
    transcript_lines: list[TranscriptLine],
    output_language: str,
    summary_length: str,
    output_format: str,
    progress_cb,
    gemini_model: str = "auto",
) -> tuple[str, str]:
    genai.configure(api_key=api_key)
    chunks = split_transcript_chunks(transcript_lines)
    auto_candidates = pick_candidate_gemini_models()
    if not auto_candidates:
        raise ValueError("No suitable Gemini model found for this API key.")

    if (gemini_model or "auto").strip() == "auto":
        candidates = auto_candidates
    else:
        chosen = (gemini_model or "").strip()
        if not chosen.startswith("models/") and not chosen.startswith("tunedModels/"):
            chosen = f"models/{chosen}"
        seen: set[str] = set()
        candidates = []
        for name in (chosen, *auto_candidates):
            if name not in seen:
                candidates.append(name)
                seen.add(name)

    system_tr = (
        "Yanıtların tamamı Türkçe olacak. Türkçe harfleri doğru kullan. "
        "İngilizce bölüm başlığı kullanma; kullanıcı tarafından verilen Türkçe başlıkları aynen kullan."
        if output_language == "TR"
        else None
    )

    last_not_found = None
    for model_name in candidates:
        try:
            if len(chunks) == 1:
                progress_cb(0.7, f"Trying model: {model_name}")
                prompt = build_gemini_prompt(
                    chunks[0], output_language, summary_length, output_format
                )
                response = generate_with_retry(
                    model_name, prompt, system_instruction=system_tr
                )
                return (response.text or "").strip(), model_name

            progress_cb(
                0.65,
                f"Long transcript ({len(chunks)} chunks); summarizing in parts…",
            )
            partials: list[str] = []
            for i, chunk in enumerate(chunks, start=1):
                progress_cb(0.65 + (0.2 * i / len(chunks)), f"Chunk {i}/{len(chunks)}")
                p = build_gemini_prompt(chunk, output_language, "Medium", output_format)
                part_res = generate_with_retry(
                    model_name, p, system_instruction=system_tr
                )
                partials.append((part_res.text or "").strip())

            merge_prompt = build_merge_prompt(
                output_language, summary_length, output_format, partials
            )
            final_res = generate_with_retry(
                model_name, merge_prompt, system_instruction=system_tr
            )
            return (final_res.text or "").strip(), model_name
        except google_exceptions.NotFound as e:
            last_not_found = e
            continue

    if last_not_found:
        raise last_not_found
    raise ValueError("Could not select a working Gemini model.")


def short_title_from_text(text: str, max_words: int = 8) -> str:
    words = text.split()
    return " ".join(words[:max_words]) or "Highlight"


def build_important_moments(lines: list[TranscriptLine], max_items: int = 10) -> list[TranscriptLine]:
    """
    Transkriptten onemli anlar: uzun zaman boslugu veya konu benzerligi dususu.
    """
    if not lines:
        return []

    def toks(text: str) -> set[str]:
        return set(re.findall(r"[a-zA-Z0-9ğüşöçıİĞÜŞÖÇ]+", text.lower()))

    moments = [lines[0]]
    prev = lines[0]
    prev_t = toks(prev.text)
    for line in lines[1:]:
        gap = line.start - prev.start
        cur_t = toks(line.text)
        overlap = len(prev_t & cur_t) / max(1, len(prev_t | cur_t))
        topic_change = overlap < 0.12 and len(cur_t) >= 4
        if gap >= 45 or topic_change:
            moments.append(line)
        prev = line
        prev_t = cur_t

    if len(moments) > max_items:
        step = max(1, len(moments) // max_items)
        moments = moments[::step][:max_items]
    return moments


def youtube_moment_url(video_id: str, start_seconds: int) -> str:
    """Videoda verilen saniyeye atlayan izleme baglantisi."""
    return f"https://www.youtube.com/watch?v={video_id}&t={int(start_seconds)}s"


def summary_key(
    video_id: str,
    output_language: str,
    summary_length: str,
    output_format: str,
    gemini_model: str,
) -> str:
    raw = f"{video_id}|{output_language}|{summary_length}|{output_format}|{gemini_model}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def load_history() -> list[dict]:
    data = read_json_file(HISTORY_FILE, [])
    return data if isinstance(data, list) else []


def save_history_item(item: dict) -> None:
    history = load_history()
    history = [h for h in history if h.get("cache_key") != item.get("cache_key")]
    history.insert(0, item)
    write_json_file(HISTORY_FILE, history[:10])


def load_cache() -> dict:
    data = read_json_file(CACHE_FILE, {})
    return data if isinstance(data, dict) else {}


def save_cache(cache: dict) -> None:
    write_json_file(CACHE_FILE, cache)


def set_progress(
    progress_bar,
    durum_panel,
    value: float,
    text: str,
    *,
    severity: str = "normal",
) -> None:
    """Progress bar + status card (percentage + detail)."""
    value = min(1.0, max(0.0, value))
    progress_bar.progress(value)
    pct = int(round(value * 100))
    safe = html.escape(text)

    if severity == "warn":
        baslik = "Status: Warning"
        css = "durum-warn"
    elif severity == "error":
        baslik = "Status: Error"
        css = "durum-err"
    elif value >= 1.0:
        baslik = "Status: Done"
        css = "durum-ok"
    elif value > 0:
        baslik = "Status: Working"
        css = "durum-run"
    else:
        baslik = "Status: Ready"
        css = "durum-idle"

    durum_panel.markdown(
        f'<div class="card {css}">'
        f"<div><strong>{baslik}</strong> "
        f'<span class="small-muted">— {pct}%</span></div>'
        f'<div class="small-muted">{safe}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------
st.markdown(
    """
    <div class="hero">
      <h1>YouTube summarizer</h1>
      <p>Turn any captioned video into a structured summary with Gemini — key moments, quiz, and action items.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

if "prefill_url" not in st.session_state:
    st.session_state.prefill_url = ""
if "summary_payload" not in st.session_state:
    st.session_state.summary_payload = None

with st.sidebar:
    st.markdown("### Settings")
    st.caption("Model & output")
    api_key = st.text_input(
        "Google AI (Gemini) API key",
        value=st.session_state.get("api_key", ""),
        type="password",
        placeholder="API key",
        help="https://aistudio.google.com/apikey",
    )
    st.session_state["api_key"] = api_key
    st.caption("The API key is kept in this browser session only (not saved to disk).")

    _all_ids, _auto_order, _list_err = get_cached_gemini_model_lists(api_key or "")

    with st.expander("Available Gemini models (this key)", expanded=False):
        if not (api_key or "").strip():
            st.caption("Enter your API key above to see which Gemini models support text generation.")
        else:
            if _list_err:
                st.error(f"Could not list models: {_list_err}")
            elif not _all_ids:
                st.warning("No Gemini models with generateContent were returned for this key.")
            else:
                st.caption(
                    f"**{len(_all_ids)}** model(s) your project can call for `generateContent` "
                    "(Gemini family). Short names omit the `models/` prefix."
                )
                display = "\n".join(
                    f"- `{m.replace('models/', '', 1)}`" for m in _all_ids[:60]
                )
                st.markdown(display)
                if len(_all_ids) > 60:
                    st.caption(
                        f"… and {len(_all_ids) - 60} more (scroll the API list in AI Studio for the full catalog)."
                    )
                if _auto_order:
                    short_auto = [m.replace("models/", "", 1) for m in _auto_order[:12]]
                    st.markdown(
                        "**Auto mode** tries these first (first that accepts the request wins):  \n"
                        + " → ".join(f"`{x}`" for x in short_auto)
                    )
                    if len(_auto_order) > 12:
                        st.caption("Additional fallbacks exist if the first models return an error.")

    _model_labels: list[str] = ["Auto (recommended)"]
    _model_label_to_id: dict[str, str] = {"Auto (recommended)": "auto"}
    for mid in _all_ids:
        short = mid.replace("models/", "", 1)
        lbl = short
        if lbl in _model_label_to_id:
            lbl = mid
        _model_labels.append(lbl)
        _model_label_to_id[lbl] = mid

    _model_help = (
        "Auto picks the first working model (see expander above). "
        "Or pin a specific model; if it fails, the app falls back to the auto order."
    )
    _default_model_idx = 0
    _last_lbl = st.session_state.get("_last_gemini_model_label")
    if _last_lbl in _model_labels:
        _default_model_idx = _model_labels.index(_last_lbl)
    _default_model_idx = max(0, min(_default_model_idx, len(_model_labels) - 1))
    _picked_label = st.selectbox(
        "Gemini model",
        options=_model_labels,
        index=_default_model_idx,
        help=_model_help,
    )
    st.session_state["_last_gemini_model_label"] = _picked_label
    gemini_model_choice = _model_label_to_id[_picked_label]

    output_language = st.selectbox(
        "Summary output language",
        ["TR", "EN"],
        index=0,
        help="Language of the generated summary text (UI stays English).",
    )
    summary_length = st.selectbox(
        "Summary length",
        ["Short", "Medium", "Detailed"],
        index=1,
    )
    output_format = st.selectbox(
        "Format",
        ["Default", "Bullets", "Paragraphs", "Study notes"],
        index=0,
        help="Default: no forced layout; the model chooses structure.",
    )
    onemli_an_sayisi = st.slider(
        "Key moments to show",
        min_value=4,
        max_value=14,
        value=8,
        help="Number of timestamp links derived from the transcript.",
    )

st.markdown("##### Video")
c1, c2 = st.columns([5, 2], gap="medium")
with c1:
    url = st.text_input(
        "YouTube URL",
        value=st.session_state.prefill_url,
        placeholder="https://www.youtube.com/watch?v=…",
        label_visibility="collapsed",
    )
with c2:
    st.markdown("<div style='height:0.35rem'></div>", unsafe_allow_html=True)
    summarize_clicked = st.button("Summarize", type="primary", use_container_width=True)

if not url:
    url = st.session_state.prefill_url or ""
video_id = extract_video_id(url) if url else None

# Rerun (e.g. after a widget interaction): drop stored summary if URL/settings no longer match
_pl = st.session_state.summary_payload
if _pl:
    if not url or not str(url).strip() or not video_id:
        st.session_state.summary_payload = None
    elif video_id != _pl.get("video_id"):
        st.session_state.summary_payload = None
    else:
        ck = summary_key(
            video_id,
            output_language,
            summary_length,
            output_format,
            gemini_model_choice,
        )
        if ck != _pl.get("cache_key"):
            st.session_state.summary_payload = None

if video_id:
    st.image(
        f"https://img.youtube.com/vi/{video_id}/hqdefault.jpg",
        caption="Thumbnail preview",
        use_container_width=True,
    )

progress_bar = st.progress(0.0)
durum_panel = st.empty()

history = load_history()
if history:
    with st.expander("Recent summaries", expanded=False):
        st.caption("Load a previous video URL with one click.")
        for idx, item in enumerate(history[:10], start=1):
            label = f"{idx}. {item.get('title', item.get('url', 'Entry'))[:68]}"
            if st.button(f"Reuse · {label}", key=f"hist_{idx}", use_container_width=True):
                st.session_state.prefill_url = item.get("url", "")
                st.rerun()


def render_ozet_sonucu(payload: dict, onemli_an_sayisi: int) -> None:
    """Show summary + key moments; persists across reruns via session_state."""
    video_id = payload["video_id"]
    model_used = payload["model_used"]
    summary = payload["summary"]
    moments_all = payload.get("onemli_anlar_full") or []
    moments = moments_all[:onemli_an_sayisi]

    st.divider()
    st.success(f"Done — {model_used}")
    with st.container(border=True):
        st.markdown("### Summary")
        st.markdown(summary)

    with st.container(border=True):
        st.markdown("### Key moments")
        st.caption("Click a timestamp to open the video at that point.")
        if not moments:
            st.caption("No key moments could be derived from this transcript.")
        else:
            lines = []
            for m in moments:
                baslik = short_title_from_text(m["text"])
                href = youtube_moment_url(video_id, int(m["start"]))
                lines.append(f"- [{m['timestamp']} **{baslik}**]({href})")
            st.markdown("\n".join(lines))


def run_summarization(length_choice: str):
    if not api_key or not api_key.strip():
        set_progress(
            progress_bar,
            durum_panel,
            0.0,
            "Enter your Gemini API key in the sidebar.",
            severity="warn",
        )
        st.warning("Please enter your API key in the sidebar.")
        return
    if not url or not url.strip():
        set_progress(
            progress_bar,
            durum_panel,
            0.0,
            "Enter a YouTube video URL.",
            severity="warn",
        )
        st.warning("Please enter a YouTube URL.")
        return
    if not video_id:
        set_progress(
            progress_bar,
            durum_panel,
            0.0,
            "Use a valid YouTube link (watch, shorts, youtu.be, embed).",
            severity="warn",
        )
        st.error("Could not read a video ID from this URL. Check the link.")
        return

    set_progress(progress_bar, durum_panel, 0.1, "Video ID resolved.")
    est_tokens = 0
    est_cost = 0.0

    try:
        set_progress(progress_bar, durum_panel, 0.2, "Fetching transcript…")
        transcript_lines = fetch_transcript_with_timestamps(video_id)
    except TranscriptsDisabled:
        set_progress(
            progress_bar,
            durum_panel,
            0.2,
            "Captions/transcript are disabled for this video. Try another one.",
            severity="error",
        )
        st.info("This video may have captions turned off. Try another video.")
        return
    except NoTranscriptFound:
        set_progress(
            progress_bar,
            durum_panel,
            0.2,
            "No transcript in a supported language. Try a video with auto-captions.",
            severity="error",
        )
        st.info("No transcript found. The video may have no captions or restricted captions.")
        return
    except VideoUnavailable:
        set_progress(
            progress_bar,
            durum_panel,
            0.2,
            "Video unavailable or removed.",
            severity="error",
        )
        st.error("This video is unavailable or may have been removed.")
        return
    except Exception as e:  # noqa: BLE001
        set_progress(
            progress_bar,
            durum_panel,
            0.2,
            f"Transcript error: {e}",
            severity="error",
        )
        st.error(f"Transcript error: {e}. Check the URL and that the video is accessible.")
        append_usage_log("transcript_error", {"video_id": video_id, "error": str(e)})
        return

    if not transcript_lines:
        set_progress(
            progress_bar,
            durum_panel,
            0.35,
            "Transcript is empty; nothing to summarize.",
            severity="warn",
        )
        st.info("The transcript was empty; no summary was generated.")
        return

    transcript_text = transcript_lines_to_text(transcript_lines)
    est_tokens, est_cost = estimate_tokens_and_cost(transcript_text)
    st.caption(
        f"Estimated input tokens: ~{est_tokens:,} · Approx. cost: ~${est_cost:.4f}"
    )

    cache_key = summary_key(
        video_id,
        output_language,
        length_choice,
        output_format,
        gemini_model_choice,
    )
    cache = load_cache()
    if cache_key in cache:
        set_progress(
            progress_bar,
            durum_panel,
            0.95,
            "Loaded cached summary (no new API call).",
        )
        summary = cache[cache_key]["summary"]
        model_used = cache[cache_key].get("model", "cached")
    else:
        set_progress(progress_bar, durum_panel, 0.5, "Generating summary with Gemini…")
        try:
            summary, model_used = summarize_with_gemini(
                api_key.strip(),
                transcript_lines,
                output_language,
                length_choice,
                output_format,
                lambda p, t: set_progress(progress_bar, durum_panel, p, t),
                gemini_model_choice,
            )
        except google_exceptions.GoogleAPIError as e:
            set_progress(
                progress_bar,
                durum_panel,
                0.55,
                f"Google API: {e}",
                severity="error",
            )
            st.error(f"Google API error: {e}")
            append_usage_log("gemini_error", {"video_id": video_id, "error": str(e)})
            return
        except Exception as e:  # noqa: BLE001
            set_progress(
                progress_bar,
                durum_panel,
                0.55,
                f"Summary error: {e}",
                severity="error",
            )
            st.error(f"Error while generating the summary: {e}")
            append_usage_log("summary_error", {"video_id": video_id, "error": str(e)})
            return

        cache[cache_key] = {
            "summary": summary,
            "model": model_used,
            "video_id": video_id,
            "url": url,
            "saved_at": datetime.utcnow().isoformat(),
        }
        save_cache(cache)

    durum_text = f"Summary ready. Model: {model_used}"
    set_progress(progress_bar, durum_panel, 1.0, durum_text)

    # Store up to 14 moments; slider slices without re-running the model
    full_moments = build_important_moments(transcript_lines, max_items=14)
    st.session_state.summary_payload = {
        "cache_key": cache_key,
        "video_id": video_id,
        "url": url,
        "model_used": model_used,
        "summary": summary,
        "onemli_anlar_full": [
            {"start": x.start, "timestamp": x.timestamp, "text": x.text}
            for x in full_moments
        ],
        "durum_text": durum_text,
    }
    render_ozet_sonucu(st.session_state.summary_payload, onemli_an_sayisi)

    save_history_item(
        {
            "cache_key": cache_key,
            "url": url,
            "video_id": video_id,
            "title": short_title_from_text(transcript_lines[0].text, max_words=12),
            "summary_length": length_choice,
            "output_language": output_language,
            "output_format": output_format,
            "gemini_model": gemini_model_choice,
            "saved_at": datetime.utcnow().isoformat(timespec="seconds"),
        }
    )
    append_usage_log(
        "summary_ok",
        {
            "video_id": video_id,
            "cache_hit": cache_key in load_cache(),
            "tokens_est": est_tokens,
            "cost_est": est_cost,
            "length": length_choice,
        },
    )


if summarize_clicked:
    run_summarization(summary_length)
elif st.session_state.summary_payload:
    pl = st.session_state.summary_payload
    set_progress(
        progress_bar,
        durum_panel,
        1.0,
        pl.get("durum_text", "Summary ready."),
    )
    render_ozet_sonucu(pl, onemli_an_sayisi)
else:
    set_progress(
        progress_bar,
        durum_panel,
        0.0,
        "Enter a URL and API key, then click Summarize.",
    )
