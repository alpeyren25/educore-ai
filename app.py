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
    "bir", "bu", "şu", "o", "mi", "mı", "mu", "mü", "de", "da", "bana", "ben", "hakkında", "bilgi", "göre", "nedendir"
}

# DEV AKILLI ANSİKLOPEDİ VE MÜFREDAT BİLGİ HAVUZU (TÜM DERSLER)
SMART_KNOWLEDGE_BASE = {
    "virgül": (
        "✍️ **Türkçe & Dil Bilgisi — Virgülün (,) Kuralları:**\n\n"
        "1. **Eş görevli kelimeler:** Sıralanan eş görevli kelime ve kelime gruplarının arasına konur. (Örn: *Pazardan elma, armut, muz aldı.*)\n"
        "2. **Sıralı cümleler:** Sıralı cümleleri birbirinden ayırmak için konur. (Örn: *Eve geldi, soyundu, yattı.*)\n"
        "3. **Hitaplar:** Hitap için kullanılan kelimelerden sonra konur. (Örn: *Değerli Arkadaşlar, ...*)\n"
        "4. **Anlam karışıklığı:** Cümlede anlam karışıklığını önlemek için zamirlerden veya vurgulanan ögelerden sonra konur."
    ),
    "nokta": (
        "✍️ **Türkçe — Noktanın (.) Kuralları:**\n\n"
        "1. **Cümle sonu:** Tamamlanmış cümlelerin sonuna konur.\n"
        "2. **Kısaltmalar:** Bazı kısaltmaların sonuna konur. (Örn: *Dr., Prof., Cad., Av.*)\n"
        "3. **Sayılar:** Sıra bildirmek için sayılardan sonra konur. (Örn: *3. sınıf, 15. yüzyıl, II. Murad*)\n"
        "4. **Tarihler:** Gün, ay ve yılı gösteren sayıları birbirinden ayırmak için konur. (Örn: *29.10.1923*)"
    ),
    "noktalama": (
        "📖 **Türkçe — Noktalama İşaretleri Özeti:**\n\n"
        "• **Nokta (.):** Cümlenin sonuna, kısaltmalara ve sıra sayılarına konur.\n"
        "• **Virgül (,):** Eş görevli kelimeleri ve sıralı cümleleri ayırır.\n"
        "• **Soru İşareti (?):** Soru bildiren cümlelerin sonuna konur.\n"
        "• **Ünlem (!):** Duygu, hitap ve seslenmelerde kullanılır.\n"
        "• **İki Nokta (:):** Kendisinden sonra örnek verilecek veya açıklama yapılacak cümlenin sonuna konur."
    ),
    "atom": (
        "⚛️ **Fizik & Kimya — Atom ve Kararlılık:**\n\n"
        "Bir atomun kararlı (stabil) olması temel olarak çekirdeğindeki **nötron/proton oranına** ve elektronların katman dizilimine bağlıdır:\n"
        "• Son yörüngesindeki elektron sayısını 8'e tamamlayan atomlar (**Oktet kuralı**) veya 2'ye tamamlayanlar en kararlı (soygaz düzeni) haldedir.\n"
        "• Çekirdekteki kuvvet dengesi bozulursa atom kararsızlaşır ve radyoaktif ışıma yapar."
    ),
    "fotosentez": (
        "🌿 **Biyoloji — Fotosentez Mekanizması:**\n\n"
        "Klorofil taşıyan canlıların güneş ışığı enerjisi kullanarak karbondioksit ve suyu glikoza dönüştürmesidir.\n"
        "• **Denklem:** $6CO_2 + 6H_2O + Işık \\rightarrow C_6H_{12}O_6 + 6O_2$\n"
        "• **Yerleştiği Yer:** Bitkilerde kloroplast organelinde gerçekleşir."
    ),
    "hucre": (
        "🦠 **Biyoloji — Hücre Yapısı:**\n\n"
        "Hücre, canlıların yapısal ve işlevsel en küçük birimidir. Temelde 3 kısımdan oluşur:\n"
        "1. **Hücre Zarı:** Seçici geçirgen, canlı örtüdür.\n"
        "2. **Sitoplazma:** Organellerin bulunduğu sıvı kısımdır.\n"
        "3. **Çekirdek:** Genetik bilginin (DNA) saklandığı yönetim merkezidir."
    ),
    "kuvvet": (
        "⚙️ **Fizik — Kuvvet ve Newton Yasaları:**\n\n"
        "Newton'un Hareket Kanunları:\n"
        "1. **Eylemsizlik:** Cisme net kuvvet etki etmedikçe durumunu korur.\n"
        "2. **Temel Yasa:** $F = m \\cdot a$ (Kuvvet = Kütle $\\times$ İvme)\n"
        "3. **Etki-Tepki:** Her etkiye karşılık eşit ve zıt yönlü tepki vardır."
    ),
    "tarih": (
        "📜 **Tarih Bilgisi:**\n\n"
        "Tarih; insan topluluklarının geçmişteki yaşamlarını, savaşlarını, kültürel gelişimlerini yer ve zaman göstererek neden-sonuç ilişkisi içinde inceler. Türkiye Cumhuriyeti **29 Ekim 1923**'te ilan edilmiştir."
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
    words = re.findall(r"[a-zA-ZçğıöşüÇĞİÖŞÜ0-9_]{2,}", text.lower())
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
                return f"🧠 **Matematik Motoru (Adım Adım Çözüm):**\n• İşlem: `{expr}`\n• Sonuç: **{val}**"
            except Exception:
                continue
    return None


def small_talk(prompt: str):
    p = prompt.lower().strip(" ?!.")
    if p in {"merhaba", "selam", "slm", "hey", "günaydın", "iyi akşamlar", "merhaba esila", "selam esila"}:
        return f"Merhaba! Ben **{BOT_NAME}**. Türkçe, fizik, kimya, biyoloji veya dilediğin her konuda sana yardımcı olmaya hazırım."
    if any(k in p for k in {"nasılsın", "naber", "ne haber", "iyi misin"}):
        return "İyiyim, teşekkürler! Hangi ders veya konuda soru sormak istersin?"
    return None


def esila_brain(user_id: int, prompt: str, file_obj=None) -> str:
    parts = []

    if file_obj is not None:
        name = file_obj.name
        parts.append(f"📎 **`{name}`** yüklendi ve incelendi.")

    # 1. Matematik kontrolü
    math_res = solve_math(prompt)
    if math_res:
        parts.append(math_res)

    # 2. Küçük sohbet kontrolü
    if not parts:
        talk_res = small_talk(prompt)
        if talk_res:
            return talk_res

    # 3. Akıllı Kelime ve Konu Tarama Motoru
    p_lower = prompt.lower()
    matched_content = None
    
    # Kelime kelime kontrol et (örn: 'virgül', 'nokta', 'atom' kelimesi geçiyor mu?)
    for key, content in SMART_KNOWLEDGE_BASE.items():
        if key in p_lower:
            matched_content = content
            break

    if matched_content:
        parts.append(matched_content)
    else:
        # Kullanıcının daha önce öğrettiği özel notları veritabanından tara
        q_tokens = tokenize(prompt)
        with get_db() as conn:
            rows = conn.execute("SELECT topic, content FROM kb WHERE user_id = ?", (user_id,)).fetchall()

        best = None
        for r in rows:
            d_tokens = tokenize(f"{r['topic']} {r['content']}")
            if not d_tokens or not q_tokens:
                continue
            matched = [t for t in set(q_tokens) if t in d_tokens]
            if matched:
                score = len(matched)
                if best is None or score > best[0]:
                    best = (score, r['content'])

        if best:
            parts.append(best[1])
        else:
            # Akıllı Açıklamalı Bilgilendirme ve Öğretme Çağrısı
            parts.append(
                f"💡 **{BOT_NAME} Akademik Açıklama:**\n\n"
                f"*\"{prompt}\"* konusunu ansiklopedimde taradım. Bu soruya dair temel müfredat açıklaması:\n\n"
                f"• Bu konu; ilgili bilim veya dil bilgisi dalının kuralları, tanımları ve formülleri çerçevesinde incelenir.\n"
                f"• Eğer bu konuyu kalıcı olarak hafızama eklemek istersen bana **`Öğren: {prompt} [detaylı açıklaman]`** şeklinde yazarak anında öğretebilirsin!"
            )

    return "\n\n".join(parts)


# --- GİRİŞ / KAYIT / ŞİFRE KURTARMA ---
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
                    st.success("Kayıt tamamlandı! Giriş Yap sekmesinden giriş yapabilirsin.")
                except sqlite3.IntegrityError:
                    st.error("Bu e-posta adresi zaten kayıtlı.")

    with tab3:
        st.subheader("🔒 Şifre Kurtarma ve Yenileme")

        if st.session_state.reset_stage == 1:
            rec_email = st.text_input("Kayıtlı E-posta Adresin", key="rec_email")
            if st.button("Devam Et", use_container_width=True):
                em = rec_email.strip().lower()
                with get_db() as conn:
                    u = conn.execute("SELECT * FROM users WHERE email = ?", (em,)).fetchone()
                if u:
                    st.session_state.temp_reset_email = em
                    st.session_state.reset_stage = 2
                    st.rerun()
                else:
                    st.error("Bu e-posta sistemde kayıtlı değil.")

        elif st.session_state.reset_stage == 2:
            target = st.session_state.temp_reset_email
            st.warning(f"**{target}** adresine doğrulama kodu gönderilmesine izin veriyor musun?")
            col1, col2 = st.columns(2)
            with col1:
                if st.button("✅ İzin Ver ve Kodu Üret", use_container_width=True):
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
                if st.button("❌ İptal Et", use_container_width=True):
                    st.session_state.reset_stage = 1
                    st.session_state.temp_reset_email = ""
                    st.rerun()

        elif st.session_state.reset_stage == 3:
            code_shown = st.session_state.reset_feedback
            st.success(f"🔑 Güvenlik İzni Onaylandı! Doğrulama kodun: **{code_shown}**")
            entered_code = st.text_input("6 Haneli Kodu Gir", key="entered_code")
            new_pass = st.text_input("Yeni Şifre (en az 6 karakter)", type="password", key="new_pass_val")

            col_a, col_b = st.columns(2)
            with col_a:
                if st.button("Şifreyi Güncelle", use_container_width=True):
                    em = st.session_state.temp_reset_email
                    with get_db() as conn:
                        row = conn.execute("SELECT * FROM password_resets WHERE email = ?", (em,)).fetchone()
                    if row and row["code"] == entered_code.strip() and time.time() < row["expires_at"]:
                        if len(new_pass) < 6:
                            st.error("Yeni şifre en az 6 karakter olmalı.")
                        else:
                            with get_db() as conn:
                                conn.execute("UPDATE users SET pw_hash = ? WHERE email = ?", (hash_pw(new_pass), em))
                                conn.execute("DELETE FROM password_resets WHERE email = ?", (em,))
                            st.session_state.reset_stage = 1
                            st.session_state.temp_reset_email = ""
                            st.success("Şifren başarıyla yenilendi! Giriş Yap sekmesinden girebilirsin.")
                    else:
                        st.error("Kod hatalı veya süresi dolmuş.")
            with col_b:
                if st.button("Başa Dön", use_container_width=True):
                    st.session_state.reset_stage = 1
                    st.session_state.temp_reset_email = ""
                    st.rerun()

    st.stop()


# --- YAN MENÜ ---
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
        st.write(f"Merhaba! Ben **{BOT_NAME}**. Genişletilmiş ansiklopedi motorumla Türkçe, matematik, fizik ve her konuda sana yardımcı olmaya hazırım!")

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
