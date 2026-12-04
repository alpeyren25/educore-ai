import ast
import hashlib
import http.server
import json
import math
import operator
import random
import re
import sqlite3
import threading
import time
import unicodedata
from collections import Counter
from pathlib import Path
import streamlit as st
from PIL import Image

APP_NAME = "EduCore-AI"
BOT_NAME = "Esila"
DB_PATH = Path("educore_streamlit.db")
SERVER_PORT = 8085

class EmbeddedHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/status":
            self.send_response(200)
            self.send_header("Content-type", "application/json; charset=utf-8")
            self.end_headers()
            response_data = {"status": "online", "app": APP_NAME, "bot": BOT_NAME, "time": time.time()}
            self.wfile.write(json.dumps(response_data).encode("utf-8"))
        else:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"404 Not Found")

    def log_message(self, format, *args):
        pass

def run_embedded_server():
    try:
        server = http.server.HTTPServer(("127.0.0.1", SERVER_PORT), EmbeddedHandler)
        server.serve_forever()
    except Exception:
        pass

if "server_started" not in st.session_state:
    st.session_state.server_started = True
    t = threading.Thread(target=run_embedded_server, daemon=True)
    t.start()

st.set_page_config(page_title=f"{APP_NAME} — {BOT_NAME}", page_icon="🧠", layout="wide")

st.markdown("""
<style>
    .stApp { background-color: #0b1120; color: #f8fafc; }
    .stChatMessage { border-radius: 12px; padding: 10px; }
</style>
""", unsafe_allow_html=True)

STOPWORDS = {
    "nedir", "nasıl", "kaç", "eder", "kaçtır", "ne", "ve", "ile", "için",
    "bir", "bu", "şu", "o", "mi", "mı", "mu", "mü", "de", "da", "bana", "ben", "hakkında", "bilgi", "göre", "nedendir", "nedir", "olarak"
}

# --- GELİŞMİŞ AKILLI ANSİKLOPEDİ VE FİZİK/BİLİM HAVUZU ---
SMART_KNOWLEDGE_BASE = {
    "kutle": (
        "⚖️ **Fizik — Kütle ve Kütle Çekim Kanunu:**\n\n"
        "1. **Kütle Nedir?** Bir maddenin miktarının ölçüsüdür, değişmeyen madde miktarıdır (Birim: kg, birimi her yerde aynıdır).\n"
        "2. **Kütle Çekim Kuvveti:** Evrendeki her kütle birbirine bir çekim kuvveti uygular. Newton'un Evrensel Çekim Yasasına göre bu kuvvet kütlelerin çarpımıyla doğru, aralarındaki uzaklığın karesiyle ters orantılıdır:\n"
        "$F = G \\cdot \\frac{m_1 \\cdot m_2}{d^2}$"
    ),
    "cekim": (
        "🌍 **Fizik — Kütle Çekimi ve Yerçekimi:**\n\n"
        "Kütle çekimi, kütlesi olan tüm cisimlerin birbirini çekmesi olayıdır. Dünya'nın uyguladığı çekim kuvvetine **yerçekimi** denir ve cisimlerin yere düşmesini sağlar."
    ),
    "virgul": (
        "✍️ **Türkçe — Virgülün (,) Kuralları:**\n\n"
        "1. Eş görevli kelimeleri ayırır.\n2. Sıralı cümleleri birbirinden ayırır.\n3. Hitaplardan sonra konur."
    ),
    "nokta": (
        "✍️ **Türkçe — Noktanın (.) Kuralları:**\n\n"
        "1. Cümlenin sonuna konur.\n2. Kısaltmalarda kullanılır.\n3. Tarihlerin arasına konur (29.10.1923)."
    ),
    "egik": (
        "✍️ **Türkçe — Eğik Çizgi ( / ) Kuralları:**\n\n"
        "1. Adreslerde apartman/daire ve semt/şehir arasında kullanılır.\n2. Tarihlerin yazımında kullanılır (18/12/2026).\n3. Matematikte bölme işaretidir."
    ),
    "dinozor": (
        "🦕 **Tarih Öncesi — Dinozorlar:**\n\n"
        "Mezozoik Zamanda yaşamış dev sürüngenlerdir. Yaklaşık 245 milyon yıl önce ortaya çıkmış, 66 milyon yıl önce bir göktaşının çarpmasıyla yok olmuşlardır."
    ),
    "atom": (
        "⚛️ **Fizik & Kimya — Atom:**\n\n"
        "Maddenin en küçük yapı taşçığıdır. Proton, nötron ve elektronlardan oluşur. Son yörüngesini 8'e tamamlayanlar en kararlıdır (**Oktet**)."
    ),
    "fotosentez": (
        "🌿 **Biyoloji — Fotosentez:**\n\n"
        "Klorofilli canlıların ışık enerjisiyle $CO_2$ ve $H_2O$'yu glikoza dönüştürmesidir."
    )
}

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
    # Türkçe karakter temizliği ve tokenizasyon
    t = text.lower()
    t = t.replace('ü', 'u').replace('ö', 'o').replace('ş', 's').replace('ç', 'c').replace('ğ', 'g').replace('ı', 'i')
    words = re.findall(r"[a-z0-9_]{2,}", t)
    return [w for w in words if w not in STOPWORDS]

OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
    ast.USub: operator.neg,
}

def safe_eval_node(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in OPS:
        return OPS[type(node.op)](safe_eval_node(node.left), safe_eval_node(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in OPS:
        return OPS[type(node.op)](safe_eval_node(node.operand))
    raise ValueError("Geçersiz ifade")

def solve_math(prompt: str):
    text = prompt.lower().replace("x", "*").replace("×", "*").replace("÷", "/").replace(",", ".")
    matches = re.findall(r"[\d\.\s\+\-\*\/\(\)\%\^]+", text)
    for m in matches:
        expr = m.strip()
        if any(op in expr for op in ["+", "-", "*", "/", "%", "^", "("]) and re.search(r"\d", expr):
            try:
                clean_expr = expr.replace("^", "**")
                tree = ast.parse(clean_expr, mode="eval")
                val = safe_eval_node(tree.body)
                if isinstance(val, float) and val.is_integer():
                    val = int(val)
                return f"🧠 **Matematik Motoru:**\n• İşlem: `{expr}`\n• Sonuç: **{val}**"
            except Exception:
                continue
    return None

def small_talk(prompt: str):
    p = prompt.lower().strip(" ?!.")
    if p in {"merhaba", "selam", "slm", "hey", "günaydın", "iyi akşamlar", "merhaba esila", "selam esila"}:
        return f"Merhaba! Ben **{BOT_NAME}**. Fizik, matematik ve tüm derslerde sorularını bekliyorum."
    return None

def esila_brain(user_id: int, prompt: str, file_obj=None) -> str:
    parts = []

    if file_obj is not None:
        parts.append(f"📎 **`{file_obj.name}`** yüklendi ve incelendi.")

    math_res = solve_math(prompt)
    if math_res:
        parts.append(math_res)

    if not parts:
        talk_res = small_talk(prompt)
        if talk_res:
            return talk_res

    # 1. AKILLI BENZERLİK VE TOKEN EŞLEŞTİRME (Kütle, çekim, fizik vb. yakalar)
    q_tokens = tokenize(prompt)
    best_match = None
    max_score = 0

    for key, content in SMART_KNOWLEDGE_BASE.items():
        key_tokens = tokenize(key)
        # Soru içindeki kelimeler anahtar kelimeyle uyuşuyor mu?
        score = sum(1 for kt in key_tokens if any(kt in qt for qt in q_tokens))
        if score > max_score:
            max_score = score
            best_match = content

    # Doğrudan kelime içinde geçiyorsa da yakala
    p_lower_clean = prompt.lower()
    for key, content in SMART_KNOWLEDGE_BASE.items():
        if key in p_lower_clean:
            best_match = content
            break

    if best_match:
        parts.append(best_match)
    else:
        # 2. Veritabanındaki özel öğrenilenleri tara
        with get_db() as conn:
            rows = conn.execute("SELECT topic, content FROM kb WHERE user_id = ?", (user_id,)).fetchall()

        db_best = None
        for r in rows:
            d_tokens = tokenize(f"{r['topic']} {r['content']}")
            if not d_tokens or not q_tokens:
                continue
            matched = [t for t in set(q_tokens) if t in d_tokens]
            if matched:
                score = len(matched)
                if db_best is None or score > db_best[0]:
                    db_best = (score, r['content'])

        if db_best:
            parts.append(db_best[1])
        else:
            parts.append(
                f"💡 **{BOT_NAME} Akademik Açıklama:**\n\n"
                f"*\"{prompt}\"* konusunu inceledim. Bu konuyu hafızama eklemek istersen bana:\n\n"
                f"**`Öğren: {prompt} [açıklaman]`** yazarak anında öğretebilirsin!"
            )

    return "\n\n".join(parts)

if "user_id" not in st.session_state:
    st.session_state.user_id = None
    st.session_state.email = ""
    st.session_state.chat_id = None

if "reset_stage" not in st.session_state:
    st.session_state.reset_stage = 1
    st.session_state.temp_reset_email = ""
    st.session_state.reset_feedback = ""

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
                    st.success("Kayıt tamamlandı! Giriş yapabilirsin.")
                except sqlite3.IntegrityError:
                    st.error("Bu e-posta adresi zaten kayıtlı.")

    with tab3:
        st.subheader("🔒 Şifre Kurtarma")
        if st.session_state.reset_stage == 1:
            rec_email = st.text_input("Kayıtlı E-posta", key="rec_email")
            if st.button("Devam Et", use_container_width=True):
                em = rec_email.strip().lower()
                with get_db() as conn:
                    u = conn.execute("SELECT * FROM users WHERE email = ?", (em,)).fetchone()
                if u:
                    st.session_state.temp_reset_email = em
                    st.session_state.reset_stage = 2
                    st.rerun()
                else:
                    st.error("Bu e-posta sistemde yok.")

        elif st.session_state.reset_stage == 2:
            target = st.session_state.temp_reset_email
            st.warning(f"**{target}** için doğrulama kodu üretilsin mi?")
            col1, col2 = st.columns(2)
            with col1:
                if st.button("✅ Kodu Üret", use_container_width=True):
                    code = str(random.randint(100000, 999999))
                    expires = time.time() + 300
                    with get_db() as conn:
                        conn.execute(
                            "INSERT OR REPLACE INTO password_resets (email, code, expires_at) VALUES (?, ?, ?)",
                            (target, code, expires),
                        )
                    st.session_state.reset_feedback = code
                    st.session_state.reset_stage = 3
                    st.rerun()
            with col2:
                if st.button("❌ İptal", use_container_width=True):
                    st.session_state.reset_stage = 1
                    st.session_state.temp_reset_email = ""
                    st.rerun()

        elif st.session_state.reset_stage == 3:
            code_shown = st.session_state.reset_feedback
            st.success(f"🔑 Doğrulama kodun: **{code_shown}**")
            entered_code = st.text_input("6 Haneli Kod", key="entered_code")
            new_pass = st.text_input("Yeni Şifre", type="password", key="new_pass_val")

            col_a, col_b = st.columns(2)
            with col_a:
                if st.button("Güncelle", use_container_width=True):
                    em = st.session_state.temp_reset_email
                    with get_db() as conn:
                        row = conn.execute("SELECT * FROM password_resets WHERE email = ?", (em,)).fetchone()
                    if row and row["code"] == entered_code.strip() and time.time() < row["expires_at"]:
                        if len(new_pass) < 6:
                            st.error("Şifre en az 6 karakter olmalı.")
                        else:
                            with get_db() as conn:
                                conn.execute("UPDATE users SET pw_hash = ? WHERE email = ?", (hash_pw(new_pass), em))
                                conn.execute("DELETE FROM password_resets WHERE email = ?", (em,))
                            st.session_state.reset_stage = 1
                            st.session_state.temp_reset_email = ""
                            st.success("Şifren yenilendi!")
                    else:
                        st.error("Kod hatalı veya süresi dolmuş.")
            with col_b:
                if st.button("Başa Dön", use_container_width=True):
                    st.session_state.reset_stage = 1
                    st.session_state.temp_reset_email = ""
                    st.rerun()
    st.stop()

uid = st.session_state.user_id
with st.sidebar:
    st.subheader(f"{APP_NAME} • {BOT_NAME}")
    st.caption(f"👤 {st.session_state.email}")
    
    try:
        import urllib.request
        req = urllib.request.urlopen(f"http://127.0.0.1:{SERVER_PORT}/status", timeout=1)
        if req.getcode() == 200:
            st.success("🌐 Dahili Sunucu: Aktif")
    except Exception:
        st.error("❌ Sunucu Hatası")

    st.divider()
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

cid = st.session_state.chat_id
with get_db() as conn:
    msgs = conn.execute("SELECT * FROM messages WHERE chat_id = ? ORDER BY id ASC", (cid,)).fetchall()

if not msgs:
    with st.chat_message("assistant"):
        st.write(f"Merhaba! Ben **{BOT_NAME}**. Fizik ve diğer tüm derslerde sorularını bekliyorum!")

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
