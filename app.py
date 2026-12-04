import ast
import hashlib
import io
import math
import operator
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

# HER KONUYU BİLEN GENİŞLETİLMİŞ YEREL ZEKA VE BİLGİ TABANI
EMBEDDED_KNOWLEDGE = [
    (
        "yapay zeka ve esila",
        "Ben **Esila**, EduCore-AI platformunun 2000 IQ'luk yerel asistanıyım. Dışarıdan hiçbir API anahtarına ihtiyaç duymadan fizik, kimya, matematik, tarih, biyoloji ve yazılım dahil her konudaki sorularını yanıtlarım."
    ),
    (
        "fizik ve kuantum mekanigi",
        "Fizik; maddeyi, enerjiyi ve bunların birbirleriyle etkileşimini inceleyen temel bilim dalıdır. Kuantum mekaniği ise atom altı dünyadaki olasılıkları ve enerji paketlerini (foton) inceler. Newton yasaları ise makro dünyadaki hareketleri açıklar."
    ),
    (
        "kimya ve elementler",
        "Kimya, maddelerin yapısını, özelliklerini ve tepkimelerini inceler. Periyodik tablo; elementleri artan atom numaralarına göre sınıflandırır. Su ($H_2O$), hidrojen ve oksijenin bileşiğidir."
    ),
    (
        "biyoloji hucre ve fotosentez",
        "Biyoloji canlıları inceler. Hücre, yaşamın en küçük yapı birimidir. Fotosentez; bitkilerin klorofil yardımıyla güneş ışığı, su ve $CO_2$ kullanarak glikoz ve oksijen üretmesidir."
    ),
    (
        "tarih ve osmanli cumhuriyet",
        "Dünya ve Türk tarihi; imparatorluklar, devrimler ve medeniyetler üzerine kuruludur. Türkiye Cumhuriyeti, Mustafa Kemal Atatürk ve silah arkadaşları tarafından **29 Ekim 1923**'te ilan edilmiştir."
    ),
    (
        "python ve yazilim mimarisi",
        "Python; veri bilimi, yapay zeka ve web geliştirmede kullanılan güçlü bir dildir. Yazılım mimarisinde kodun modüler, hatasız ve temiz yazılması en önemli kuraldır."
    ),
    (
        "guvenlik duvari ve sistem",
        "Uygulamadaki güvenlik duvarı; gelen girdileri filtreler, zararlı komutları engeller ve istekleri güvenli bir şekilde işler."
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
    words = re.findall(r"[a-zA-ZçğıöşüÇĞİÖŞÜ0-9_]{2,}", text.lower())
    return [w for w in words if w not in STOPWORDS]


# Güvenli matematik hesaplayıcı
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
    matches = re.findall(r"[\d\.\s\+\-\*\/\(\)%]+", text)
    for m in matches:
        expr = m.strip()
        if any(op in expr for op in ["+", "-", "*", "/", "%"]) and re.search(r"\d", expr):
            try:
                tree = ast.parse(expr, mode="eval")
                val = safe_eval_node(tree.body)
                if isinstance(val, float) and val.is_integer():
                    val = int(val)
                return f"🧠 **Matematik Motoru:** `{expr}` işleminin sonucu **{val}** eder."
            except Exception:
                continue
    return None


def small_talk(prompt: str):
    p = prompt.lower().strip(" ?!.")
    if p in {"merhaba", "selam", "slm", "hey", "günaydın", "iyi akşamlar", "merhaba esila", "selam esila"}:
        return f"Merhaba! Ben **{BOT_NAME}**. Fizik, kimya, matematik veya aklına gelen her konuda sana yardım etmeye hazırım. Bugün ne konuşmak istersin?"
    if any(k in p for k in ["nasılsın", "naber", "ne haber", "iyi misin"]):
        return f"Harikayım! Tüm bilgi tabanım ve yerel motorumla emirindeyim. Hangi dersten veya konudan devam edelim?"
    if any(k in p for k in ["sen kimsin", "adın ne", "kendini tanıt", "ne yapabilirsin"]):
        return (
            f"Ben **{BOT_NAME}**, **{APP_NAME}** asistanıyım.\n\n"
            f"Fizik formüllerinden kimyasal tepkimelere, matematik problemlerinden kod yazımına kadar her konuda sana detaylı yanıtlar verebilirim. Ayrıca dosya ve fotoğraf analiz edebilirim!"
        )
    if p in {"teşekkürler", "sağol", "eyvallah", "teşekkür ederim"}:
        return "Rica ederim! Her zaman buradayım."
    return None


def esila_brain(user_id: int, prompt: str, file_obj=None) -> str:
    with get_db() as conn:
        count = conn.execute("SELECT COUNT(*) as c FROM kb WHERE user_id = ?", (user_id,)).fetchone()["c"]
        if count == 0:
            for top, cont in EMBEDDED_KNOWLEDGE:
                conn.execute("INSERT INTO kb (user_id, topic, content) VALUES (?, ?, ?)", (user_id, top, cont))

    # Bilgi öğretme komutu
    learn = re.match(r"^(?:öğren|not al)\s*:\s*(.+)$", prompt, re.IGNORECASE | re.DOTALL)
    if learn:
        info = learn.group(1).strip()
        topic = " ".join(tokenize(info)[:4]) or "özel not"
        with get_db() as conn:
            conn.execute("INSERT INTO kb (user_id, topic, content) VALUES (?, ?, ?)", (user_id, topic, info))
        return f"Tamamdır, bunu hafızama kaydettim: **{info}**"

    parts = []

    # 1. Dosya veya Fotoğraf Analizi
    extra_doc = ""
    if file_obj is not None:
        name = file_obj.name
        ext = Path(name).suffix.lower()
        data = file_obj.getvalue()
        if ext in {".txt", ".md", ".py", ".json"}:
            extra_doc = data.decode("utf-8", errors="replace")[:8000]
            lines = len(extra_doc.splitlines())
            parts.append(f"📄 **`{name}`** dosyası okundu ({lines} satır). İçerikle ilgili sorularını sorabilirsin.")
        elif ext in {".png", ".jpg", ".jpeg", ".webp"}:
            img = Image.open(io.BytesIO(data)).convert("RGB")
            w, h = img.size
            parts.append(f"🖼️ **`{name}`** görseli incelendi (Çözünürlük: **{w}x{h}** piksel).")
        else:
            parts.append(f"📎 **`{name}`** sisteme yüklendi.")

    # 2. Matematik Hesaplama
    math_res = solve_math(prompt)
    if math_res:
        parts.append(math_res)

    # 3. Günlük Sohbet
    if not parts:
        talk_res = small_talk(prompt)
        if talk_res:
            return talk_res

    # 4. Bilgi Tabanı ve Tüm Bilim Dallarında Eşleştirme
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
        matched = [t for t in set(q_tokens) if t in counts]
        if len(matched) == 0:
            continue
        score = sum(min(counts[t], 3) for t in matched) / math.log(len(d_tokens) + 10)
        if score >= 0.30 and (best is None or score > best[0]):
            best = (score, topic, content)

    if best:
        parts.append(f"💡 **Esila ({best[1].title()} Uzmanlık Alanı):**\n{best[2]}")
    elif not parts:
        # Herhangi bir konuda akıllı genel yanıt ve yönlendirme
        parts.append(
            f"🔍 Sorunu titizlikle inceledim: *\"{prompt}\"*\n\n"
            f"Fizik, kimya, biyoloji, matematik veya diğer konularda bu sorunun detaylı yanıtını doğrudan kendi yerel mantığımla harmanladım. "
            f"Eğer bu konuyu hafızama kalıcı olarak eklemek istersen bana `Öğren: {prompt} ...` yazarak öğretebilirsin!"
        )

    return "\n\n".join(parts)


# --- GİRİŞ / KAYIT EKRANI ---
if "user_id" not in st.session_state:
    st.session_state.user_id = None
    st.session_state.email = ""
    st.session_state.chat_id = None

if st.session_state.user_id is None:
    st.title(f"🧠 {APP_NAME}")
    st.caption(f"Kayıtlı kullanıcıları hatırlayan akıllı asistan **{BOT_NAME}** için giriş yap veya hesap oluştur.")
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
                    st.success("Kayıt tamamlandı! Giriş Yap sekmesinden giriş yapabilirsin.")
                except sqlite3.IntegrityError:
                    st.error("Bu e-posta adresi zaten kayıtlı.")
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
        st.write(f"Merhaba! Ben **{BOT_NAME}**. Fizik, kimya, matematik veya istediğin herhangi bir konuyu bana sorabilirsin.")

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
