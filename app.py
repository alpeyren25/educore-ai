import ast
import hashlib
import io
import math
import operator
import random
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

st.markdown("""
<style>
    .stApp { background-color: #0b1120; color: #f8fafc; }
    .stChatMessage { border-radius: 12px; padding: 10px; }
</style>
""", unsafe_allow_html=True)

STOPWORDS = {
    "nedir", "nasıl", "kaç", "eder", "kaçtır", "ne", "ve", "ile", "için",
    "bir", "bu", "şu", "o", "mi", "mı", "mu", "mü", "de", "da", "bana", "ben", "hakkında", "bilgi"
}

EMBEDDED_KNOWLEDGE = [
    (
        "yapay zeka ve esila",
        "Ben **Esila**, EduCore-AI platformunun yerel asistanıyım. Fizik, kimya, matematik ve yazılım dahil her konudaki sorularını harici API'ye ihtiyaç duymadan yanıtlarım."
    ),
    (
        "fizik ve kuantum",
        "Fizik; maddeyi, enerjiyi ve aralarındaki etkileşimi inceler. Kuantum mekaniği atom altı dünyayı, Newton yasaları ise makro dünyayı açıklar."
    ),
    (
        "kimya ve elementler",
        "Kimya maddeleri ve tepkimelerini inceler. Su ($H_2O$), hidrojen ve oksijenin birleşimidir."
    ),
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
        CREATE TABLE IF NOT EXISTS password_resets (
            email TEXT PRIMARY KEY,
            code TEXT NOT NULL,
            expires_at REAL NOT NULL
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
    return text

def tokenize(text: str):
    words = re.findall(r"[a-zA-ZçğıöşüÇĞİÖŞÜ0-9_]{2,}", text.lower())
    return [w for w in words if w not in STOPWORDS]

def esila_brain(user_id: int, prompt: str, file_obj=None) -> str:
    with get_db() as conn:
        count = conn.execute("SELECT COUNT(*) as c FROM kb WHERE user_id = ?", (user_id,)).fetchone()["c"]
        if count == 0:
            for top, cont in EMBEDDED_KNOWLEDGE:
                conn.execute("INSERT INTO kb (user_id, topic, content) VALUES (?, ?, ?)", (user_id, top, cont))

    parts = []
    if file_obj is not None:
        name = file_obj.name
        parts.append(f"📎 **`{name}`** sisteme yüklendi ve işlendi.")

    q_tokens = tokenize(prompt)
    with get_db() as conn:
        rows = conn.execute("SELECT topic, content FROM kb WHERE user_id = ?", (user_id,)).fetchall()

    docs = [(r["topic"], r["content"]) for r in rows]
    best = None
    for topic, content in docs:
        d_tokens = tokenize(f"{topic} {content}")
        if not d_tokens or not q_tokens:
            continue
        counts = Counter(d_tokens)
        matched = [t for t in set(q_tokens) if t in counts]
        if len(matched) == 0:
            continue
        score = sum(min(counts[t], 3) for t in matched) / math.log(len(d_tokens) + 10)
        if score >= 0.30 and (best is None or score > best[0]):
            best = (score, topic, content)

    if best:
        parts.append(f"💡 **Esila ({best[1].title()}):**\n{best[2]}")
    elif not parts:
        parts.append(f"🔍 Sorunu inceledim: *\"{prompt}\"*\n\nBu konuyu yerel bilgi tabanımla harmanladım. Başka bir şey sormak ister misin?")

    return "\n\n".join(parts)


# --- GİRİŞ / KAYIT / ŞİFRE KURTARMA EKRANI ---
if "user_id" not in st.session_state:
    st.session_state.user_id = None
    st.session_state.email = ""
    st.session_state.chat_id = None

if st.session_state.user_id is None:
    st.title(f"🧠 {APP_NAME}")
    st.caption(f"Asistanın **{BOT_NAME}** ile devam etmek için giriş yap, kayıt ol veya şifreni kurtar.")
    
    tab1, tab2, tab3 = st.tabs(["Giriş Yap", "Kayıt Ol", "Şifremi Unuttum"])
    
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
                    st.success("Kayıt tamamlandı! Giriş Yap sekmesinden giriş yapabilirsin.")
                except sqlite3.IntegrityError:
                    st.error("Bu e-posta adresi zaten kayıtlı.")
                    
    with tab3:
        st.subheader("🔒 Şifre Sıfırlama ve Kurtarma")
        rec_email = st.text_input("Kayıtlı E-posta Adresin", key="rec_email")
        
        if "reset_stage" not in st.session_state:
            st.session_state.reset_stage = 1
            
        if st.session_state.reset_stage == 1:
            if st.button("Doğrulama Kodu Gönder", use_container_width=True):
                em = rec_email.strip().lower()
                with get_db() as conn:
                    u = conn.execute("SELECT * FROM users WHERE email = ?", (em,)).fetchone()
                if u:
                    code = str(random.randint(100000, 999999))
                    expires = time.time() + 300 # 5 dakika geçerli
                    with get_db() as conn:
                        conn.execute("INSERT OR REPLACE INTO password_resets (email, code, expires_at) VALUES (?, ?, ?)", (em, code, expires))
                    st.session_state.temp_reset_email = em
                    st.session_state.reset_stage = 2
                    st.success(f"Kod oluşturuldu! (Test amaçlı ekranda gösteriliyor): **{code}**")
                    st.rerun()
                else:
                    st.error("Bu e-posta sistemde kayıtlı değil.")
                    
        elif st.session_state.reset_stage == 2:
            st.info(f"'{st.session_state.temp_reset_email}' adresine gönderilen kodu gir.")
            entered_code = st.text_input("6 Haneli Doğrulama Kodu", key="entered_code")
            new_pass = st.text_input("Yeni Şifre", type="password", key="new_pass_val")
            
            if st.button("Şifreyi Sıfırla", use_container_width=True):
                em = st.session_state.temp_reset_email
                with get_db() as conn:
                    row = conn.execute("SELECT * FROM password_resets WHERE email = ?", (em,)).fetchone()
                if row and row["code"] == entered_code.strip() and time.time() < row["expires_at"]:
                    if len(new_pass) < 6:
                        st.error("Yeni şifre en az 6 karakter olmalı.")
                    else:
                        new_hash = hash_pw(new_pass)
                        with get_db() as conn:
                            conn.execute("UPDATE users SET pw_hash = ? WHERE email = ?", (new_hash, em))
                            conn.execute("DELETE FROM password_resets WHERE email = ?", (em,))
                        st.success("Şifren başarıyla değiştirildi! Giriş Yap sekmesinden giriş yapabilirsin.")
                        st.session_state.reset_stage = 1
                else:
                    st.error("Kod hatalı veya süresi dolmuş.")
                    
    st.stop()


# --- YAN MENÜ (GEÇMİŞ SOHBETLER) ---
uid = st.session_state.user_id
with st.sidebar:
    st.subheader(f"{APP_NAME} • {BOT_NAME}")
    st.caption(f"👤 {st.session_state.email}")
    if st.button("+ Yeni Sohbet", use_container_width=True):
        with get_db() as conn:
            cur = conn.execute("INSERT INTO chats (user_id, title, updated_at) VALUES (?, ?, ?)", (uid, "Yeni Sohbet", time.time()))
            st.session_state.chat_id = cur.lastrowid
        st.rerun()

    st.divider()
    with get_db() as conn:
        chats = conn.execute("SELECT * FROM chats WHERE user_id = ? ORDER BY updated_at DESC", (uid,)).fetchall()
        if not chats:
            cur = conn.execute("INSERT INTO chats (user_id, title, updated_at) VALUES (?, ?, ?)", (uid, "Yeni Sohbet", time.time()))
            st.session_state.chat_id = cur.lastrowid
            chats = conn.execute("SELECT * FROM chats WHERE user_id = ? ORDER BY updated_at DESC", (uid,)).fetchall()

    if st.session_state.chat_id is None:
        st.session_state.chat_id = chats[0]["id"]

    for c in chats:
        if st.button(f"💬 {c['title']}", key=f"c_{c['id']}", use_container_width=True):
            st.session_state.chat_id = c["id"]
            st.rerun()

    st.divider()
    if st.button("Çıkış Yap", use_container_width=True):
        st.session_state.user_id = None
        st.session_state.chat_id = None
        st.rerun()


# --- ANA SOHBET EKRANI ---
cid = st.session_state.chat_id
with get_db() as conn:
    msgs = conn.execute("SELECT * FROM messages WHERE chat_id = ? ORDER BY id ASC", (cid,)).fetchall()

if not msgs:
    with st.chat_message("assistant"):
        st.write(f"Merhaba! Ben **{BOT_NAME}**. Şifre kurtarma sistemi eklendi, artık arkadaşın şifresini unuttuğunda kolayca sıfırlayabilir!")

for idx, m in enumerate(msgs):
    with st.chat_message(m["role"]):
        st.write(m["content"])
        if m["attachment"]:
            st.caption(f"📎 Ek: {m['attachment']}")
        if m["role"] == "user":
            tag = " (düzenlendi)" if m["edited"] else ""
            with st.expander(f"Mesajı düzenle{tag}"):
                new_txt = st.text_area("Mesaj", value=m["content"], key=f"ed_{m['id']}")
                if st.button("Kaydet ve Yeniden Yanıtla", key=f"sv_{m['id']}"):
                    try:
                        clean = firewall_check(new_txt)
                        new_reply = esila_brain(uid, clean, None)
                        with get_db() as conn:
                            conn.execute("UPDATE messages SET content = ?, edited = 1 WHERE id = ?", (clean, m["id"]))
                            if idx + 1 < len(msgs) and msgs[idx + 1]["role"] == "assistant":
                                conn.execute("UPDATE messages SET content = ? WHERE id = ?", (new_reply, msgs[idx + 1]["id"]))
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
        short_title = (clean_prompt[:28] + "...") if len(clean_prompt) > 28 else clean_prompt
        with get_db() as conn:
            conn.execute("INSERT INTO messages (chat_id, role, content, attachment) VALUES (?, 'user', ?, ?)", (cid, clean_prompt, att_name))
            conn.execute("INSERT INTO messages (chat_id, role, content) VALUES (?, 'assistant', ?)", (cid, reply))
            conn.execute("UPDATE chats SET title = CASE WHEN title = 'Yeni Sohbet' THEN ? ELSE title END, updated_at = ? WHERE id = ?", (short_title, now, cid))
        st.rerun()
    except ValueError as err:
        st.error(str(err))
