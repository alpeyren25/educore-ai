import hashlib
import hmac
import io
import math
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import tempfile
import time
import unicodedata
from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Tuple

import uvicorn
from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from PIL import Image
from pydantic import BaseModel

# ==============================================================================
# 1. YAPILANDIRMA & VERİTABANI (TAMAMEN YEREL - DIŞ API YOK)
# ==============================================================================
APP_NAME = "EduCore-AI"
BOT_NAME = "Esila"

RATE_LIMIT_REQUESTS = 20
RATE_LIMIT_WINDOW_SEC = 60
MAX_PROMPT_LENGTH = 4000
MAX_FILE_SIZE_BYTES = 25 * 1024 * 1024
MAX_TEXT_CHARS = 12000
MAX_IMAGE_SIDE = 1280
MAX_VIDEO_FRAMES = 6

DB_PATH = Path("educore_ai.db")
UPLOAD_DIR = Path("temp_uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

MAGIC_SIGNATURES: Dict[str, Tuple[bytes, ...]] = {
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".webp": (b"RIFF",),
    ".pdf": (b"%PDF-",),
    ".mp4": (b"\x00\x00\x00\x18ftyp", b"\x00\x00\x00\x20ftyp", b"\x00\x00\x00\x1cftyp"),
    ".mov": (b"\x00\x00\x00\x14ftypqt",),
    ".webm": (b"\x1a\x45\xdf\xa3",),
}

TEXT_EXTENSIONS = {".txt", ".md", ".py", ".json"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm"}
ALLOWED_EXTENSIONS = set(MAGIC_SIGNATURES.keys()) | TEXT_EXTENSIONS

INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions",
    r"disregard\s+(all\s+)?(previous|prior)\s+instructions",
    r"forget\s+everything\s+(you\s+)?(know|learned)",
    r"you\s+are\s+now\s+(in\s+)?(developer|admin|god|unrestricted)\s+mode",
    r"(reveal|show|print|output|repeat)\s+(your\s+)?(system\s+prompt|instructions|rules)",
    r"bypass\s+(security|safety|filter|firewall)",
    r"jailbreak",
    r"önceki\s+(tüm\s+)?(talimatları|kuralları)\s+(unut|yoksay|görmezden\s+gel)",
    r"sistem\s+(promptunu|talimatlarını)\s+(yaz|göster|söyle)",
    r"güvenlik\s+(duvarını|filtresini)\s+(aş|atlat|devre\s+dışı\s+bırak)",
]
COMPILED_PATTERNS = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]

SEED_KNOWLEDGE: List[Tuple[str, str]] = [
    (
        "güvenlik duvarı ve prompt injection",
        "Güvenlik duvarı; gelen mesajları normalleştirir, zararlı komut kalıplarını engeller, dosya imzalarını (magic bytes) kontrol eder ve istek hızını sınırlar."
    ),
    (
        "algoritma ve veri yapısı",
        "Algoritma, bir problemi çözmek için sonlu ve net adımlardan oluşan yöntemdir. Dizi, sözlük, yığın (stack) ve kuyruk (queue) temel veri yapılarıdır."
    ),
    (
        "python ve fastapi",
        "Python okunabilirliği yüksek bir programlama dilidir; FastAPI ise modern, hızlı ve tip doğrulamalı web API'leri kurmak için kullanılır."
    ),
    (
        "matematik ve problem çözme",
        "Karmaşık problemleri küçük alt adımlara bölmek, bilinmeyenleri tanımlamak ve sonucu adım adım doğrulamak en sağlam yaklaşımdır."
    ),
]


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    with get_db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at REAL NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                updated_at REAL NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                attachment_name TEXT,
                edited INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS knowledge_base (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                topic TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at REAL NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """
        )


init_db()


# ==============================================================================
# 2. KİMLİK DOĞRULAMA (E-POSTA + ŞİFRE)
# ==============================================================================
def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"{salt}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, hex_digest = stored_hash.split("$", 1)
    except ValueError:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
    return hmac.compare_digest(candidate, hex_digest)


def seed_user_knowledge(user_id: int) -> None:
    with get_db() as conn:
        count = conn.execute("SELECT COUNT(*) AS c FROM knowledge_base WHERE user_id = ?", (user_id,)).fetchone()["c"]
        if count == 0:
            now = time.time()
            for topic, content in SEED_KNOWLEDGE:
                conn.execute(
                    "INSERT INTO knowledge_base (user_id, topic, content, created_at) VALUES (?, ?, ?, ?)",
                    (user_id, topic, content, now),
                )


def get_current_user(authorization: Optional[str] = Header(default=None)) -> sqlite3.Row:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Önce e-posta ve şifrenle giriş yapmalısın.")
    token = authorization.removeprefix("Bearer ").strip()
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT u.id, u.email
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=401, detail="Oturum geçersiz. Tekrar giriş yap.")
    return row


# ==============================================================================
# 3. GÜVENLİK DUVARI (RATE LIMIT, INJECTION, MAGIC BYTES)
# ==============================================================================
class InMemoryRateLimiter:
    def __init__(self, max_requests: int, window_seconds: int):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.clients: Dict[str, Deque[float]] = defaultdict(deque)

    def check(self, client_key: str) -> None:
        now = time.monotonic()
        timestamps = self.clients[client_key]
        while timestamps and (now - timestamps[0]) > self.window_seconds:
            timestamps.popleft()
        if len(timestamps) >= self.max_requests:
            retry_after = int(self.window_seconds - (now - timestamps[0])) + 1
            raise HTTPException(
                status_code=429,
                detail=f"Çok fazla istek gönderildi. {retry_after} saniye sonra tekrar dene.",
                headers={"Retry-After": str(retry_after)},
            )
        timestamps.append(now)


rate_limiter = InMemoryRateLimiter(RATE_LIMIT_REQUESTS, RATE_LIMIT_WINDOW_SEC)


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def normalize_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text)
    cleaned = "".join(ch for ch in normalized if unicodedata.category(ch)[0] != "C" or ch in "\n\t")
    return cleaned.strip()


def inspect_prompt(raw_text: str) -> str:
    text = normalize_text(raw_text)
    if not text:
        raise HTTPException(status_code=400, detail="Boş mesaj gönderilemez.")
    if len(text) > MAX_PROMPT_LENGTH:
        raise HTTPException(status_code=400, detail=f"Mesaj en fazla {MAX_PROMPT_LENGTH} karakter olabilir.")
    if any(tag in text.lower() for tag in ["<|im_start|>", "<|system|>", "[inst]", "<<sys>>"]):
        raise HTTPException(status_code=403, detail="Güvenlik duvarı: Model kontrol etiketi engellendi.")
    for pattern in COMPILED_PATTERNS:
        if pattern.search(text):
            raise HTTPException(status_code=403, detail="Güvenlik duvarı: Kural manipülasyonu engellendi.")
    return text


async def validate_and_read_file(file: UploadFile) -> Tuple[str, bytes]:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Geçersiz dosya adı.")
    safe_filename = Path(file.filename).name.replace(" ", "_")
    ext = Path(safe_filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"İzin verilmeyen dosya uzantısı: {ext}")

    content = await file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Boş dosya yüklenemez.")
    if len(content) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(status_code=400, detail="Dosya boyutu 25 MB sınırını aşıyor.")

    if ext in MAGIC_SIGNATURES:
        signatures = MAGIC_SIGNATURES[ext]
        header = content[:32]
        if not any(header.startswith(sig) or sig in header[:16] for sig in signatures):
            raise HTTPException(status_code=400, detail="Güvenlik duvarı: Dosya içeriği uzantısıyla uyuşmuyor.")
    elif ext in TEXT_EXTENSIONS:
        try:
            decoded = content.decode("utf-8")
            inspect_prompt(decoded[:MAX_PROMPT_LENGTH])
        except UnicodeDecodeError:
            raise HTTPException(status_code=400, detail="Metin dosyası UTF-8 formatında değil.")

    return safe_filename, content


# ==============================================================================
# 4. YEREL MEDYA İŞLEME & ESİLA YEREL ZEKA MOTORU (DIŞ API YOK)
# ==============================================================================
def extract_text_content(file_bytes: bytes) -> str:
    text = file_bytes.decode("utf-8", errors="replace")
    if len(text) > MAX_TEXT_CHARS:
        return text[:MAX_TEXT_CHARS] + "\n...[İçerik sınır nedeniyle kırpıldı]..."
    return text


def analyze_image_locally(file_bytes: bytes, filename: str) -> Tuple[bytes, Dict[str, Any]]:
    with Image.open(io.BytesIO(file_bytes)) as img:
        orig_w, orig_h = img.size
        rgb = img.convert("RGB")

        # Ortalama parlaklık ve baskın ton hesabı (tamamen yerel)
        small = rgb.resize((64, 64), Image.Resampling.BILINEAR)
        pixels = list(small.getdata())
        avg_r = sum(p[0] for p in pixels) / len(pixels)
        avg_g = sum(p[1] for p in pixels) / len(pixels)
        avg_b = sum(p[2] for p in pixels) / len(pixels)
        brightness = (avg_r + avg_g + avg_b) / 3

        w, h = rgb.size
        scale = min(MAX_IMAGE_SIDE / max(w, h), 1.0)
        if scale < 1.0:
            rgb = rgb.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)

        out = io.BytesIO()
        rgb.save(out, format="JPEG", quality=85, optimize=True)

        info = {
            "filename": filename,
            "original_size": f"{orig_w}x{orig_h}",
            "processed_size": f"{rgb.size[0]}x{rgb.size[1]}",
            "brightness": round(brightness, 1),
            "dominant_rgb": (round(avg_r), round(avg_g), round(avg_b)),
        }
        return out.getvalue(), info


def extract_video_frames(video_path: Path, max_frames: int = MAX_VIDEO_FRAMES) -> List[bytes]:
    if shutil.which("ffmpeg") is None:
        return []
    frames: List[bytes] = []
    with tempfile.TemporaryDirectory() as tmp_dir:
        out_pattern = str(Path(tmp_dir) / "frame_%02d.jpg")
        cmd = [
            "ffmpeg", "-y", "-t", "15", "-i", str(video_path),
            "-vf", f"fps={max_frames / 15:.2f},scale='min(1024,iw)':-2",
            "-q:v", "4", out_pattern,
        ]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        for frame_file in sorted(Path(tmp_dir).glob("frame_*.jpg"))[:max_frames]:
            frames.append(frame_file.read_bytes())
    return frames


def build_multimodal_bundle(
    prompt: str,
    history: List[Dict[str, str]],
    filename: Optional[str],
    file_bytes: Optional[bytes],
    saved_path: Optional[Path],
) -> Dict[str, Any]:
    bundle: Dict[str, Any] = {
        "prompt": prompt,
        "history": history[-10:],
        "file_text": "",
        "image_infos": [],
        "video_frame_count": 0,
        "media_summary": "Sadece metin",
    }

    if not filename or file_bytes is None:
        return bundle

    ext = Path(filename).suffix.lower()
    if ext in TEXT_EXTENSIONS:
        bundle["file_text"] = extract_text_content(file_bytes)
        bundle["media_summary"] = f"Metin/Kod dosyası ({filename})"
    elif ext in IMAGE_EXTENSIONS:
        _, info = analyze_image_locally(file_bytes, filename)
        bundle["image_infos"].append(info)
        bundle["media_summary"] = f"Fotoğraf ({filename}, {info['original_size']})"
    elif ext in VIDEO_EXTENSIONS and saved_path is not None:
        frames = extract_video_frames(saved_path)
        bundle["video_frame_count"] = len(frames)
        for idx, frame in enumerate(frames, start=1):
            _, info = analyze_image_locally(frame, f"{filename}#kare_{idx}")
            bundle["image_infos"].append(info)
        bundle["media_summary"] = f"Video ({filename}, {len(frames)} kare incelendi)"
    elif ext == ".pdf":
        bundle["media_summary"] = f"PDF belgesi ({filename})"

    return bundle


def tokenize(text: str) -> List[str]:
    return re.findall(r"[a-zA-ZçğıöşüÇĞİÖŞÜ0-9_]{2,}", text.lower())


def try_local_math(prompt: str) -> Optional[str]:
    cleaned = prompt.lower().strip()
    # Basit matematik ifadeleri (yalnızca rakamlar ve temel operatörler)
    expr_match = re.search(r"([0-9\s\+\-\*\/\(\)\.%]+)", cleaned)
    if expr_match and any(op in expr_match.group(1) for op in ["+", "-", "*", "/", "%"]):
        candidate = expr_match.group(1).strip()
        if re.fullmatch(r"[0-9\s\+\-\*\/\(\)\.%]+", candidate):
            try:
                # Yalnızca güvenli matematik ifadelerini değerlendir
                safe_expr = candidate.replace("%", "/100")
                result = eval(safe_expr, {"__builtins__": {}}, {})
                return f"Matematik hesabı: `{candidate.strip()}` = **{result}**"
            except Exception:
                return None
    return None


def esila_local_brain(user_id: int, bundle: Dict[str, Any]) -> str:
    """
    Tamamen yerel çalışan Esila zekâ motoru.
    Dışarıdan hiçbir API'ye bağlanmaz; yerel bilgi tabanı, yüklenen dosyalar
    ve geçmiş sohbet bağlamından yanıt üretir.
    """
    prompt = bundle["prompt"]
    prompt_tokens = tokenize(prompt)

    # 1. Yerel bilgi tabanından en alakalı kayıtları TF-IDF benzeri skorla bul
    with get_db() as conn:
        kb_rows = conn.execute(
            "SELECT topic, content FROM knowledge_base WHERE user_id = ?",
            (user_id,),
        ).fetchall()

    # Kullanıcının yüklediği metin dosyasını da geçici bilgi kaynağı olarak ekle
    candidates: List[Tuple[str, str]] = [(r["topic"], r["content"]) for r in kb_rows]
    if bundle["file_text"]:
        candidates.append(("Yüklenen Dosya İçeriği", bundle["file_text"]))

    scored: List[Tuple[float, str, str]] = []
    for topic, text in candidates:
        doc_tokens = tokenize(f"{topic} {text}")
        if not doc_tokens or not prompt_tokens:
            continue
        doc_counts = Counter(doc_tokens)
        overlap = sum(min(doc_counts[t], 3) for t in prompt_tokens if t in doc_counts)
        score = overlap / math.log(len(doc_tokens) + 10)
        if score > 0:
            scored.append((score, topic, text))

    scored.sort(key=lambda x: x[0], reverse=True)

    # Kullanıcı yeni bir bilgi öğretiyorsa ("not al:", "bilgi ekle:", "öğren:") yerel tabana kaydet
    learn_match = re.match(r"^(?:not al|bilgi ekle|öğren)\s*:\s*(.+)$", prompt, flags=re.IGNORECASE | re.DOTALL)
    if learn_match:
        learned_text = learn_match.group(1).strip()
        topic_label = " ".join(tokenize(learned_text)[:4]) or "kullanıcı notu"
        with get_db() as conn:
            conn.execute(
                "INSERT INTO knowledge_base (user_id, topic, content, created_at) VALUES (?, ?, ?, ?)",
                (user_id, topic_label, learned_text, time.time()),
            )
        return (
            f"Tamamdır, bunu kendi yerel bilgi tabanıma kaydettim ({BOT_NAME} • Çevrimdışı Hafıza):\n"
            f"• Konu: {topic_label}\n"
            f"• Kaydedilen bilgi: {learned_text}"
        )

    parts: List[str] = []

    math_ans = try_local_math(prompt)
    if math_ans:
        parts.append(math_ans)

    if bundle["image_infos"]:
        img_lines = []
        for info in bundle["image_infos"][:3]:
            r, g, b = info["dominant_rgb"]
            img_lines.append(
                f"• `{info['filename']}`: boyut {info['original_size']} -> {info['processed_size']}, "
                f"ortalama parlaklık {info['brightness']}/255, ortalama ton RGB({r},{g},{b})"
            )
        parts.append("Görsel / Kare Yerel Analizi:\n" + "\n".join(img_lines))

    if scored:
        best_score, best_topic, best_text = scored[0]
        excerpt = best_text[:900] + ("..." if len(best_text) > 900 else "")
        parts.append(f"Yerel Bilgi Eşleşmesi (**{best_topic}**):\n{excerpt}")
    elif not math_ans and not bundle["image_infos"]:
        recent_user_msgs = [m["content"] for m in bundle["history"] if m["role"] == "user"][-3:]
        context_note = ""
        if recent_user_msgs:
            context_note = f"\n• Sohbetteki son soruların: {' | '.join(recent_user_msgs)}"
        parts.append(
            f"Merhaba, ben **{BOT_NAME}** ({APP_NAME}'in tamamen yerel çalışan asistanı). "
            f"Dışarıdan hiçbir API'ye bağlanmadan kendi yerel motorumla çalıştım.{context_note}\n\n"
            f"Sorun: \"{prompt}\"\n"
            f"Bana yeni bir bilgi öğretmek istersen mesajının başına `Öğren: ...` yazabilirsin; "
            f"yüklediğin metin dosyaları, fotoğraflar ve kısa videoları da yerel olarak işleyebilirim."
        )

    return "\n\n".join(parts)


# ==============================================================================
# 5. FASTAPI UYGULAMASI & API ENDPOINTLERİ
# ==============================================================================
app = FastAPI(title=APP_NAME, version="3.0.0-offline")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AuthRequest(BaseModel):
    email: str
    password: str


class EditMessageRequest(BaseModel):
    content: str


@app.post("/api/auth/register")
async def