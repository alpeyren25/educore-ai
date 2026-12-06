
from __future__ import annotations

import os
import re
import json
import time
import base64
import sqlite3
import hashlib
import hmac
import secrets
import urllib.request
import urllib.error
from pathlib import Path
from contextlib import contextmanager

import streamlit as st


# ============================================================
# EDUCORE-AI | ESILA
# VERSION 3.0.0
# OPENAI API EDITION
# ============================================================

APP_NAME = "EduCore-AI"
BOT_NAME = "Esila"
VERSION = "3.0.0"

DB_PATH = Path("educore_ai.db")

OLLAMA_URL = os.getenv(
    "OLLAMA_URL",
    "http://127.0.0.1:11434"
).rstrip("/")

DEFAULT_MODEL = "gpt-6-luna"
OPENAI_MODEL = os.getenv("OPENAI_MODEL", DEFAULT_MODEL)

MAX_PROMPT = 4000
MAX_FILE_SIZE = 8 * 1024 * 1024
MAX_HISTORY = 12
MAX_FILE_TEXT = 12000
PBKDF2_ITERATIONS = 240000


# ============================================================
# PAGE CONFIG
# ============================================================

st.set_page_config(
    page_title=f"{APP_NAME} | {BOT_NAME}",
    page_icon="🧠",
    layout="wide",
    initial_sidebar_state="expanded"
)


# ============================================================
# DESIGN
# ============================================================

st.markdown("""
<style>
.stApp{background:radial-gradient(circle at 12% 0%,rgba(79,70,229,.18),transparent 32%),radial-gradient(circle at 90% 12%,rgba(14,165,233,.10),transparent 28%),#080d19;color:#edf2ff}
header[data-testid="stHeader"]{background:rgba(8,13,25,.72)}
.block-container{max-width:1180px;padding-top:2rem;padding-bottom:4rem}
[data-testid="stSidebar"]{background:linear-gradient(180deg,#111a2d,#0b1222);border-right:1px solid rgba(148,163,184,.14)}
.hero{padding:28px 30px;border:1px solid rgba(129,140,248,.25);border-radius:22px;background:linear-gradient(120deg,rgba(49,46,129,.48),rgba(15,23,42,.88));box-shadow:0 18px 60px rgba(0,0,0,.22);margin-bottom:22px}
.hero h1{letter-spacing:-.04em;font-size:clamp(2rem,4vw,2.8rem)}
.muted{color:#a5b4cf}
.stButton button,.stFormSubmitButton button{border-radius:12px;min-height:43px;border:1px solid rgba(129,140,248,.25);transition:.18s ease}
.stButton button:hover,.stFormSubmitButton button:hover{border-color:#818cf8;transform:translateY(-1px)}
.stTextInput input,.stTextArea textarea,[data-baseweb="select"]>div{border-radius:12px!important}
.stChatMessage{background:rgba(15,23,42,.56);border:1px solid rgba(148,163,184,.14);border-radius:18px;padding:14px 16px}
[data-testid="stMetric"]{background:rgba(30,41,59,.55);padding:16px;border-radius:16px;border:1px solid rgba(148,163,184,.13)}
hr{border-color:rgba(148,163,184,.16)}
</style>
""", unsafe_allow_html=True)


# ============================================================
# DATABASE
# ============================================================

@contextmanager
def get_db():

    conn = sqlite3.connect(
        DB_PATH,
        timeout=20
    )

    conn.row_factory = sqlite3.Row

    conn.execute("PRAGMA foreign_keys = ON")

    try:
        yield conn
        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def init_db():

    with get_db() as conn:

        conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS chats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL,
            FOREIGN KEY(user_id)
                REFERENCES users(id)
                ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            attachment TEXT,
            created_at REAL NOT NULL,
            FOREIGN KEY(chat_id)
                REFERENCES chats(id)
                ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            topic TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at REAL NOT NULL,
            FOREIGN KEY(user_id)
                REFERENCES users(id)
                ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS login_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            logged_in_at REAL NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS user_preferences (
            user_id INTEGER PRIMARY KEY,
            welcome_info_seen INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_login_events_user_time
        ON login_events(user_id, logged_in_at);

        CREATE INDEX IF NOT EXISTS idx_chats_user
        ON chats(user_id);

        CREATE INDEX IF NOT EXISTS idx_messages_chat
        ON messages(chat_id);

        CREATE INDEX IF NOT EXISTS idx_memories_user
        ON memories(user_id);
        """)


init_db()


# ============================================================
# USER PREFERENCES / INFORMATION NOTICE
# ============================================================

def has_seen_welcome_info(user_id: int) -> bool:
    with get_db() as conn:
        row = conn.execute(
            "SELECT welcome_info_seen FROM user_preferences WHERE user_id = ?",
            (user_id,)
        ).fetchone()
    return bool(row and row["welcome_info_seen"])


def mark_welcome_info_seen(user_id: int) -> None:
    with get_db() as conn:
        conn.execute(
            """INSERT INTO user_preferences (user_id, welcome_info_seen)
               VALUES (?, 1)
               ON CONFLICT(user_id) DO UPDATE SET welcome_info_seen = 1""",
            (user_id,)
        )


def render_information_content():
    st.markdown("### EduCore-AI hakkında")
    st.write(
        "EduCore-AI, Alperen tarafından geliştirilen ve Esila adlı yapay zekâ "
        "destekli eğitim asistanını sunan bir uygulamadır. Esila; ders çalışma, "
        "konu açıklama, kod inceleme ve genel öğrenme süreçlerinde yardımcı "
        "olmak için tasarlanmıştır."
    )
    st.markdown("**Geliştirici ve hizmet bilgisi**")
    st.markdown(
        "- **Uygulamanın geliştiricisi: Alperen.**\n"
        "- Esila'nın yanıt üretme altyapısında OpenAI tarafından sunulan bir yapay zekâ hizmeti kullanılabilir. Bu, EduCore-AI'nin OpenAI tarafından geliştirildiği anlamına gelmez.\n"
        "- Bazı özellikler internet bağlantısı gerektirebilir.\n"
        "- Bazı özellikler internet bağlantısı gerektirebilir.\n"
        "- Yapay zekâ yanıtları hatalı veya eksik olabilir; önemli bilgileri ders kaynaklarınla ve güvenilir kaynaklarla doğrula.\n"
        "- Sohbetlerin ve hesap bilgilerinin işlenmesi, uygulamanın kullandığı veritabanı ve barındırma ayarlarına bağlıdır."
    )
    st.caption(
        "Bu açıklama genel bilgilendirmedir; uygulamanın gizlilik politikasının "
        "yerine geçmez."
    )


@st.dialog("EduCore-AI'ye Hoş Geldin")
def welcome_information_dialog(user_id: int):
    st.write("Esila'yı kullanmaya başlamadan önce kısa bilgilendirmeyi okuyabilirsin.")
    render_information_content()
    if st.button("Anladım, devam et", type="primary", use_container_width=True):
        mark_welcome_info_seen(user_id)
        st.rerun()


def information_settings_page():
    st.markdown("<div class='hero'><h1>⚙️ Uygulama Ayarları</h1><p class='muted'>Bilgilendirme ve gizlilik</p></div>", unsafe_allow_html=True)
    if st.button("← Sohbete dön"):
        st.session_state.page = "chat"
        st.rerun()
    with st.container(border=True):
        render_information_content()


# ============================================================
# PASSWORD SECURITY
# ============================================================

def hash_password(password: str) -> str:

    salt = secrets.token_bytes(16)

    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PBKDF2_ITERATIONS
    )

    return f"{salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:

    try:

        salt_hex, digest_hex = stored.split("$")

        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)

        actual = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt,
            PBKDF2_ITERATIONS
        )

        return hmac.compare_digest(
            actual,
            expected
        )

    except (ValueError, TypeError):

        return False


# ============================================================
# INPUT VALIDATION
# ============================================================

def validate_prompt(prompt: str) -> str:

    if not isinstance(prompt, str):
        raise ValueError("Geçersiz mesaj.")

    prompt = prompt.strip()

    if not prompt:
        raise ValueError("Boş mesaj gönderilemez.")

    if len(prompt) > MAX_PROMPT:
        raise ValueError(
            f"Mesaj en fazla {MAX_PROMPT} karakter olabilir."
        )

    if "\x00" in prompt:
        raise ValueError("Geçersiz karakter.")

    return prompt


def validate_email(email: str) -> bool:

    return bool(
        re.fullmatch(
            r"[^@\s]+@[^@\s]+\.[^@\s]+",
            email
        )
    )


# ============================================================
# USER MANAGEMENT
# ============================================================

def register_user(email: str, password: str):

    email = email.strip().lower()

    if not validate_email(email):
        return False, "Geçerli bir e-posta gir."

    if len(password) < 8:
        return False, "Şifre en az 8 karakter olmalı."

    password_hash = hash_password(password)

    try:

        with get_db() as conn:

            cursor = conn.execute("""
                INSERT INTO users (
                    email,
                    password_hash,
                    created_at
                )
                VALUES (?, ?, ?)
            """, (
                email,
                password_hash,
                time.time()
            ))

            user_id = cursor.lastrowid

            now = time.time()

            conn.execute("""
                INSERT INTO chats (
                    user_id,
                    title,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?)
            """, (
                user_id,
                "Yeni Sohbet",
                now,
                now
            ))

        return True, "Hesap başarıyla oluşturuldu."

    except sqlite3.IntegrityError:

        return False, "Bu e-posta zaten kayıtlı."


def authenticate_user(email: str, password: str):
    email = email.strip().lower()
    with get_db() as conn:
        user = conn.execute(
            "SELECT id, password_hash FROM users WHERE email = ?", (email,)
        ).fetchone()
        if user and verify_password(password, user["password_hash"]):
            conn.execute(
                "INSERT INTO login_events (user_id, logged_in_at) VALUES (?, ?)",
                (user["id"], time.time())
            )
            return user["id"]
    return None

# ============================================================
# CHAT MANAGEMENT
# ============================================================

def create_chat(user_id: int):

    now = time.time()

    with get_db() as conn:

        cursor = conn.execute("""
            INSERT INTO chats (
                user_id,
                title,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?)
        """, (
            user_id,
            "Yeni Sohbet",
            now,
            now
        ))

        return cursor.lastrowid


def get_user_chats(user_id: int):

    with get_db() as conn:

        return conn.execute("""
            SELECT *
            FROM chats
            WHERE user_id = ?
            ORDER BY updated_at DESC
        """, (user_id,)).fetchall()


def owns_chat(user_id: int, chat_id: int):

    with get_db() as conn:

        result = conn.execute("""
            SELECT id
            FROM chats
            WHERE id = ?
            AND user_id = ?
        """, (
            chat_id,
            user_id
        )).fetchone()

    return result is not None


def delete_chat(user_id: int, chat_id: int):

    with get_db() as conn:

        conn.execute("""
            DELETE FROM chats
            WHERE id = ?
            AND user_id = ?
        """, (
            chat_id,
            user_id
        ))


def save_message(
    chat_id: int,
    role: str,
    content: str,
    attachment=None
):

    if role not in ("user", "assistant"):
        raise ValueError("Geçersiz mesaj rolü.")

    with get_db() as conn:

        conn.execute("""
            INSERT INTO messages (
                chat_id,
                role,
                content,
                attachment,
                created_at
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            chat_id,
            role,
            content,
            attachment,
            time.time()
        ))

        conn.execute("""
            UPDATE chats
            SET updated_at = ?
            WHERE id = ?
        """, (
            time.time(),
            chat_id
        ))


def get_messages(chat_id: int):

    with get_db() as conn:

        return conn.execute("""
            SELECT *
            FROM messages
            WHERE chat_id = ?
            ORDER BY id ASC
        """, (chat_id,)).fetchall()


def get_recent_messages(chat_id: int):

    with get_db() as conn:

        rows = conn.execute("""
            SELECT role, content
            FROM messages
            WHERE chat_id = ?
            ORDER BY id DESC
            LIMIT ?
        """, (
            chat_id,
            MAX_HISTORY
        )).fetchall()

    return list(reversed(rows))


def update_chat_title(chat_id: int, title: str):

    title = title.strip()[:55] or "Yeni Sohbet"

    with get_db() as conn:

        conn.execute("""
            UPDATE chats
            SET title = ?,
                updated_at = ?
            WHERE id = ?
        """, (
            title,
            time.time(),
            chat_id
        ))


# ============================================================
# ESILA MEMORY
# ============================================================

def save_memory(user_id: int, topic: str, content: str):

    topic = topic.strip()[:100]
    content = content.strip()[:3000]

    if not topic or not content:
        return False

    with get_db() as conn:

        conn.execute("""
            INSERT INTO memories (
                user_id,
                topic,
                content,
                created_at
            )
            VALUES (?, ?, ?, ?)
        """, (
            user_id,
            topic,
            content,
            time.time()
        ))

    return True


def get_memories(user_id: int):

    with get_db() as conn:

        return conn.execute("""
            SELECT topic, content
            FROM memories
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT 20
        """, (user_id,)).fetchall()


def delete_memories(user_id: int):

    with get_db() as conn:

        conn.execute("""
            DELETE FROM memories
            WHERE user_id = ?
        """, (user_id,))


def handle_memory_command(user_id: int, prompt: str):

    if not prompt.lower().startswith("öğren:"):
        return None

    content = prompt[6:].strip()

    if "|" not in content:

        return (
            "Hafızaya bilgi eklemek için şu biçimi kullan:\n\n"
            "`Öğren: Konu | Açıklama`"
        )

    topic, explanation = content.split("|", 1)

    if save_memory(user_id, topic, explanation):

        return (
            "🧠 **Bilgi hafızaya eklendi.**\n\n"
            f"**Konu:** {topic.strip()}"
        )

    return "Bilgi kaydedilemedi."


# ============================================================
# OPENAI API CONNECTION
# ============================================================

def openai_client():
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError("openai paketi kurulu değil. requirements.txt dosyasını kontrol et.") from exc
    try:
        api_key = st.secrets.get("OPENAI_API_KEY", "")
    except Exception:
        api_key = os.getenv("OPENAI_API_KEY", "")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY bulunamadı. Streamlit Secrets bölümüne eklemelisin.")
    return OpenAI(api_key=api_key)

def ai_provider_status():
    try:
        openai_client()
        return True
    except Exception:
        return False


# ============================================================
# FILE PROCESSING
# ============================================================

def process_uploaded_file(uploaded_file):

    if uploaded_file is None:
        return "", None

    raw = uploaded_file.getvalue()

    if len(raw) > MAX_FILE_SIZE:
        raise ValueError("Dosya en fazla 8 MB olabilir.")

    name = Path(uploaded_file.name).name

    extension = Path(name).suffix.lower()

    allowed = {
        ".txt",
        ".md",
        ".py",
        ".json",
        ".pdf",
        ".png",
        ".jpg",
        ".jpeg",
        ".webp"
    }

    if extension not in allowed:
        raise ValueError("Desteklenmeyen dosya türü.")

    if extension in {".txt", ".md", ".py", ".json"}:

        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as error:
            raise ValueError(
                "Metin dosyası UTF-8 biçiminde olmalı."
            ) from error

        return text[:MAX_FILE_TEXT], None

    if extension == ".pdf":

        try:

            from pypdf import PdfReader
            import io

            reader = PdfReader(io.BytesIO(raw))

            if reader.is_encrypted:
                raise ValueError("Şifreli PDF desteklenmiyor.")

            pages = []

            for page in reader.pages[:30]:
                pages.append(page.extract_text() or "")

            text = "\n".join(pages)

            if not text.strip():
                raise ValueError(
                    "PDF içerisinde okunabilir metin bulunamadı."
                )

            return text[:MAX_FILE_TEXT], None

        except ImportError as error:

            raise ValueError(
                "PDF için pypdf kurulmalı: pip install pypdf"
            ) from error

    # Basic file signature checks

    signatures = {
        ".png": raw.startswith(b"\x89PNG\r\n\x1a\n"),
        ".jpg": raw.startswith(b"\xff\xd8\xff"),
        ".jpeg": raw.startswith(b"\xff\xd8\xff"),
        ".webp": (
            len(raw) >= 12
            and raw[:4] == b"RIFF"
            and raw[8:12] == b"WEBP"
        )
    }

    if not signatures.get(extension, False):
        raise ValueError("Görsel dosyasının biçimi doğrulanamadı.")

    image_data = base64.b64encode(raw).decode("ascii")

    return "", image_data


# ============================================================
# ESILA AI ENGINE | OPENAI RESPONSES API
# ============================================================

ESILA_SYSTEM_PROMPT = (
    ESILA_SYSTEM_PROMPT = "Sen EduCore-AI platformunun yapay zekâ asistanı Esila'sın. EduCore-AI uygulamasının geliştiricisi Alperen'dir. Geliştiricisi sorulursa Alperen olduğunu belirt. OpenAI'yi uygulamanın geliştiricisi olarak tanıtma. OpenAI yalnızca kullanılan yapay zekâ hizmetinin sağlayıcısıdır. Türkçe, anlaşılır ve öğretici cevaplar ver. Bilmediğin bilgileri uydurma. Güvenli olmayan işlemlere yardımcı olma.")