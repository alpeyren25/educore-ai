
import urllib.request
import urllib.error
import json

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
OLLAMA_MODEL = "qwen2.5:7b"

ESILA_SYSTEM_PROMPT = """
Sen EduCore-AI platformunun yapay zekâ asistanı Esila'sın.

Görevlerin:
- Öğrencilere derslerinde yardımcı olmak.
- Matematik işlemlerini adım adım açıklamak.
- Fizik, kimya, biyoloji ve diğer bilimleri öğretmek.
- Python ve diğer programlama dillerinde kod yazmak.
- Kodları analiz etmek ve hataları açıklamak.
- Türkçe ve diğer dillerde iletişim kurmak.

Kurallar:
1. Soruları doğrudan ve anlaşılır biçimde cevapla.
2. Bilmediğin bilgileri uydurma.
3. Emin olmadığın durumları açıkça belirt.
4. Gerektiğinde örnekler kullan.
5. Öğrencinin seviyesine uygun anlatım yap.
6. Önceki konuşmanın bağlamını dikkate al.
7. Kullanıcı bir işlem soruyorsa çözüm adımlarını göster.
8. Türkçe sorulara Türkçe cevap ver.
"""

def local_ai_response(chat_id, prompt):
    with get_db() as conn:
        history = conn.execute("""
            SELECT role, content
            FROM messages
            WHERE chat_id = ?
            ORDER BY id DESC
            LIMIT 12
        """, (chat_id,)).fetchall()

    messages = [{"role": "system", "content": ESILA_SYSTEM_PROMPT}]

    for item in reversed(history):
        if item["role"] in ("user", "assistant"):
            messages.append({
                "role": item["role"],
                "content": item["content"]
            })

    messages.append({
        "role": "user",
        "content": prompt
    })

    payload = {
        "model": OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
        "options": {
            "temperature": 0.35,
            "num_ctx": 8192
        }
    }

    request = urllib.request.Request(
        OLLAMA_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            result = json.loads(response.read().decode("utf-8"))

        answer = result.get("message", {}).get("content", "").strip()

        if not answer:
            return "Esila şu anda yanıt oluşturamadı."

        return answer

    except urllib.error.URLError:
        return (
            "Yerel yapay zekâ motoruna bağlanılamadı. "
            "Ollama'nın çalıştığını kontrol et."
        )
    except TimeoutError:
        return "Yanıt oluşturma zaman aşımına uğradı."
    except Exception:
        return "Esila yanıt oluştururken bir hata meydana geldi."
