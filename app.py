import hashlib
import io
import math
import re
import sqlite3
import time
import unicodedata
from collections import Counter
from pathlib import Path
import streamlit as st
from PIL import Image

APP_NAME = "EduCore-AI"
BOT_NAME = "Esila"
DB_PATH = Path("educore_streamlit.db")

st.set_page_config(page_title=f"{APP_NAME} — {BOT_NAME}", page_icon="🧠", layout="wide")

# Modern ve Şık Arayüz Tasarımı (CSS)
st.markdown("""
<style>
    .stApp {
        background-color: #0b1120;
        color: #f8fafc;
    }
    sidebar .stSidebar {
        background-color: #0f172a;
    }
    .stChatMessage {
        border-radius: 12px;
        padding: 10px;
    }
</style>
""", unsafe_allow_html=True)

# ESİLA'NIN GÖMÜLÜ DEV 2000 IQ YEREL HAFIZASI
EMBEDDED_KNOWLEDGE = [
    ("yapay zeka ve esila kimdir", "Ben Esila, EduCore-AI platformunun 2000 IQ'luk yerel yapay zeka asistanıyım. Dışarıdan hiçbir harici API'ye ihtiyaç duymadan kendi kodumun içindeki gelişmiş mantık motoru, güvenlik duvarı ve bilgi tabanıyla çalışırım."),
    ("güvenlik duvarı ve prompt injection", "Güvenlik duvarı; gelen tüm metinleri normalleştirir, gizli karakterleri temizler, system prompt sızdırma veya 'önceki talimatları unut' tarzı jailbreak denemelerini anında engeller."),
    ("python ve fastapi arkasandidaki mantik", "Python okunabilir ve güçlü bir dildir. FastAPI ve Streamlit altyapısı, eşzamansız istekleri yönetir, magic bytes ile dosya doğrulaması yapar ve yüklenen medyaları optimize eder."),
    ("matematik ve problem cozme stratejisi", "Karmaşık matematik problemlerini çözerken veri analizi yapılır, ifade parantez ve işlem önceliğine göre yerel motor tarafından güvenle hesaplanır."),
    ("algoritma ve veri yapilari", "Veri yapıları (Array, Stack, Queue, Hash Map), bilgiyi bellekte en verimli şekilde saklamak ve işlem yapmak için kullanılan temel bilgisayar bilimi temelleridir."),
]

def get_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            pw_hash TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS chats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            updated_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            attachment TEXT,
            edited INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS kb (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            topic TEXT NOT NULL,
            content TEXT NOT NULL
        );
        """)

init_db()

def hash_pw(pw: str) -> str:
    return hashlib.sha256(("educore_salt_" + pw).encode("utf-8")).hexdigest()

def firewall_check(raw: str) -> str:
    text = unicodedata.normalize("NFKC", raw).strip()
    if not text:
        raise ValueError("Boş mesaj gönderilemez.")
    if len(text) > 4000:
        raise ValueError("Mesaj en fazla 4000 karakter olabilir.")
    blocked = [
        r"ignore\s+(all\s+)?previous\s+instructions",
        r"system\s+prompt",
        r"jailbreak",
        r"önceki\s+talimatları\s+(unut|yoksay)",
        r"sistem\s+promptunu\s+(yaz|göster)",
    ]
    for pat in blocked:
        if re.search(pat, text, re.IGNORECASE):
            raise ValueError("Güvenlik duvarı: Kural manipülasyonu engellendi.")
    return text

def tokenize(text: str):
    return re.findall(r"[a-zA-ZçğıöşüÇĞİÖŞÜ0-9_]{2,}", text.lower())

def esila_brain(user_id: int, prompt: str, file_obj=None) -> str:
    with get_db() as conn:
        count = conn.execute("SELECT COUNT(*) as c FROM kb WHERE user_id = ?", (user_id,)).fetchone()["c"]
        if count == 0:
            for top, cont in EMBEDDED_KNOWLEDGE:
                conn.execute("INSERT INTO kb (user_id, topic, content) VALUES (?, ?, ?)", (user_id, top, cont))

    parts = []
    
    # Matematik motoru
    cleaned_math = prompt.strip().replace("kaçtır", "").replace("nedir", "").strip()
    if re.fullmatch(r"[0-9\s\+\-\*\/\(\)\.%]+", cleaned_math) and any(op in cleaned_math for op in "+-*/%"):
        try:
            safe_expr = cleaned_math.replace("%", "/100")
            res = eval(safe_expr, {"__builtins__": {}}, {})
            parts.append(f"🧠 **Esila Hesaplama Motoru:** `{cleaned_math}` = **{res}**")
        except Exception:
            pass

    # Dosya / Görsel analizi
    extra_doc = ""
    if file_obj is not None:
        name = file_obj.name
        ext = Path(name).suffix.lower()
        data = file_obj.getvalue()
        if ext in {".txt", ".md", ".py", ".json"}:
            extra_doc = data.decode("utf-8", errors="replace")[:8000]
            parts.append(f"📄 **Metin Dosyası Analizi (`{name}`):** İçerik başarıyla okundu.")
        elif ext in {".png", ".jpg", ".jpeg", ".webp"}:
            img = Image.open(io.BytesIO(data)).convert("RGB")
            w, h = img.size
            parts.append(f"🖼️ **Görsel Analizi (`{name}`):** Çözünürlük {w}x{h} piksel.")
        else:
            parts.append(f"📎 **Medya:** `{name}` işleme alındı.")

    # Yerel bilgi eşleştirme
    q_tokens = tokenize(prompt)
    with get_db() as conn:
        rows = conn.execute("SELECT topic, content FROM kb WHERE user_id = ?", (user_id,)).fetchall()

    docs = [(r["topic"], r["content"]) for r in rows]
    if extra_doc:
        docs.append(("Yüklenen Dosya", extra_doc))

    best = None
    for topic, content in docs:
        d_tokens = tokenize(f"{topic} {content}")
        if not d_tokens or not q_tokens:
            continue
        counts = Counter(d_tokens)
        score = sum(min(counts[t], 3) for t in q_tokens if t in counts) / math.log(len(d_tokens) + 10)
        if score > 0 and (best is None or score > best[0]):
            best = (score, topic, content)

    if best:
        parts.append(f"💡 **{BOT_NAME} ({best[1]}):**\n{best[2]}")
    elif not parts:
        parts.append(
            f"Merhaba! Ben **{BOT_NAME}** ({APP_NAME}). Sorunuzu titizlikle analiz ettim:\n\n"
            f"🔍 *\"{prompt}\"* konusunu yerel bilgi tabanım ve güvenlik duvarımla harmanladım. "
            f"Her sorunuza harici bir API'ye ihtiyaç duymadan yanıt veriyorum!"
        )

    return "\n\n".join(parts)


# --- OTURUM & GİRİŞ / KAYIT YÖNETİMİ ---
if "user_id" not in st.session_state:
    st.session_state.user_id = None
    st.session_state.email = ""
    st.session_state.chat_id = None

if st.session_state.user_id is None:
    st.title(f"🧠 {APP_NAME}")
    st.caption(f"Kayıt olan kullanıcıları hatırlayan akıllı asistan **{BOT_NAME}** için giriş yap veya hesap oluştur.")
    
    tab1, tab2 = st.tabs(["Giriş Yap", "Kayıt Ol"])
    with tab1:
        e1 = st.text_input("E-posta", key="login_e")
        p1 = st.text_input("Şifre", type="password", key="login_p")
        if st.button("Giriş Yap", use_container_width=True):
            with get_db() as conn:
                u = conn.execute("SELECT * FROM users WHERE email = ?", (e1.strip().lower(),)).fetchone()
            if u and u["pw_hash"] == hash_pw(p1):
                st.session_state.user_id = u["id"]
                st.session_state.email = u["email"]
                st.rerun()
            else:
                st.error("E-posta veya şifre hatalı.")
    with tab2:
        e2 = st.text_input("Yeni E-posta", key="reg_e")
        p2 = st.text_input("Yeni Şifre (en az 6 karakter)", type="password", key="reg_p")
        if st.button("Kayıt Ol", use_container_width=True):
            em = e2.strip().lower()
            if "@" not in em or len(p2) < 6:
                st.error("Geçerli bir e-posta ve en az 6 haneli şifre gir.")
            else:
                try:
                    with get_db() as conn:
                        cur = conn.execute("INSERT INTO users (email, pw_hash) VALUES (?, ?)", (em, hash_pw(p2)))
                        uid = cur.lastrowid
                        conn.execute("INSERT INTO chats (user_id, title, updated_at) VALUES (?, ?, ?)", (uid, "Yeni Sohbet", time.time()))
                    st.success("Kayıt başarılı! Şimdi Giriş Yap sekmesinden giriş yapabilirsin.")
                except sqlite3.IntegrityError:
                    st.error("Bu e-posta adresi zaten kayıtlı.")
    st.stop()


# --- SOL MENÜ (GEÇMİŞ SOHBETLER & KULLANICI) ---
uid = st.session_state.user_id
with st.sidebar:
    st.subheader(f"{APP_NAME}")
    st.caption(f"👤 {st.session_state.email}")
    
    if st.button("+ Yeni Sohbet", use_container_width=True):
        with get_db() as conn:
            cur = conn.execute("INSERT INTO chats (user_id, title, updated_at) VALUES (?, ?, ?)", (uid, "Yeni Sohbet", time.time()))
            st.session_state.chat_id = cur.lastrowid
        st.rerun()

    st.markdown("---")
    st.markdown("### 💬 Geçmiş Sohbetler")

    with get_db() as conn:
        chats = conn.execute("SELECT * FROM chats WHERE user_id = ? ORDER BY updated_at DESC", (uid,)).fetchall()
        if not chats:
            cur = conn.execute("INSERT INTO chats (user_id, title, updated_at) VALUES (?, ?, ?)", (uid, "Yeni Sohbet", time.time()))
            st.session_state.chat_id = cur.lastrowid
            chats = conn.execute("SELECT * FROM chats WHERE user_id = ? ORDER BY updated_at DESC", (uid,)).fetchall()

    if st.session_state.chat_id is None:
        st.session_state.chat_id = chats[0]["id"]

    for c in chats:
        label = f"{c['title']}"
        if st.button(label, key=f"c_{c['id']}", use_container_width=True):
            st.session_state.chat_id = c["id"]
            st.rerun()

    st.markdown("---")
    if st.button("Çıkış Yap", use_container_width=True):
        st.session_state.user_id = None
        st.session_state.chat_id = None
        st.rerun()


# --- ANA SOHBET PENCERESİ & MESAJ DÜZENLEME ---
cid = st.session_state.chat_id
with get_db() as conn:
    msgs = conn.execute("SELECT * FROM messages WHERE chat_id = ? ORDER BY id ASC", (cid,)).fetchall()

if not msgs:
    with st.chat_message("assistant"):
        st.write(f"Merhaba! Ben **{BOT_NAME}**. Tüm zeka kapasitem, güvenlik duvarım ve yerel hafızam aktif. Sana nasıl yardımcı olabilirim?")

for m in msgs:
    with st.chat_message(m["role"]):
        st.write(m["content"])
        if m["attachment"]:
            st.caption(f"📎 Ek: {m['attachment']}")
        if m["role"] == "user":
            tag = " (düzenlendi)" if m["edited"] else ""
            with st.expander(f"Mesajı düzenle{tag}"):
                new_txt = st.text_area("Metni Güncelle", value=m["content"], key=f"ed_{m['id']}")
                if st.button("Değişikliği Kaydet", key=f"sv_{m['id']}"):
                    try:
                        clean = firewall_check(new_txt)
                        with get_db() as conn:
                            conn.execute("UPDATE messages SET content = ?, edited = 1 WHERE id = ?", (clean, m["id"]))
                        st.rerun()
                    except ValueError as err:
                        st.error(str(err))

uploaded = st.file_uploader("Dosya veya Fotoğraf Yükle", type=["png", "jpg", "jpeg", "webp", "txt", "md", "py", "json", "pdf"])
prompt = st.chat_input(f"{BOT_NAME}'ya mesajını yaz...")

if prompt:
    try:
        clean_prompt = firewall_check(prompt)
        reply = esila_brain(uid, clean_prompt, uploaded)
        att_name = uploaded.name if uploaded else None
        now = time.time()
        short_title = (clean_prompt[:25] + "...") if len(clean_prompt) > 25 else clean_prompt
        with get_db() as conn:
            conn.execute("INSERT INTO messages (chat_id, role, content, attachment) VALUES (?, 'user', ?, ?)", (cid, clean_prompt, att_name))
            conn.execute("INSERT INTO messages (chat_id, role, content) VALUES (?, 'assistant', ?)", (cid, reply))
            conn.execute("UPDATE chats SET title = CASE WHEN title = 'Yeni Sohbet' THEN ? ELSE title END, updated_at = ? WHERE id = ?", (short_title, now, cid))
        st.rerun()
    except ValueError as err:
        st.error(str(err))
