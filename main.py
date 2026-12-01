import os
import json
import re
import secrets
import httpx
from urllib.parse import quote
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Form, Depends
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from dotenv import load_dotenv
from groq import Groq
from database import Database

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")

app = FastAPI(title="CogniCia", version="2.0")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
db = Database()

SEARCH_ALIASES = {
    "npd": "mengenal-narcissistic-personality-disorder",
    "narcissism": "mengenal-narcissistic-personality-disorder",

    "adhd": "mengenal-adhd",
    "add": "mengenal-adhd",

    "ocd": "mengenal-ocd",

    "ptsd": "mengenal-ptsd",

    "bipolar": "mengenal-gangguan-bipolar",
    "gangguan bipolar": "mengenal-gangguan-bipolar",

    "big five": "teori-big-five-personality",
    "big five personality": "teori-big-five-personality",
}

GROQ_API_KEY = os.getenv("GROQ_API_KEY")

http_client = httpx.Client(
    proxy="http://proxy.server:3128",
    timeout=60.0
)

client = (
    Groq(
        api_key=GROQ_API_KEY,
        http_client=http_client
    )
    if GROQ_API_KEY else None
)


security = HTTPBasic()


def admin_auth(credentials: HTTPBasicCredentials = Depends(security)):
    username = os.getenv("ADMIN_USERNAME")
    password = os.getenv("ADMIN_PASSWORD")

    if not username or not password:
        raise HTTPException(
            status_code=500,
            detail="Konfigurasi admin belum tersedia."
        )

    valid_username = secrets.compare_digest(
        credentials.username.encode("utf-8"),
        username.encode("utf-8")
    )

    valid_password = secrets.compare_digest(
        credentials.password.encode("utf-8"),
        password.encode("utf-8")
    )

    if not (valid_username and valid_password):
        raise HTTPException(
            status_code=401,
            detail="Username atau password salah.",
            headers={"WWW-Authenticate": "Basic"}
        )

    return credentials.username



CATEGORY_META = {
    "human-behavior": "Pengantar & Perilaku Manusia",
    "cognitive-psychology": "Psikologi Kognitif",
    "social-psychology": "Psikologi Sosial",
    "developmental-psychology": "Psikologi Perkembangan",
    "personality-psychology": "Psikologi Kepribadian",
    "clinical-psychology": "Psikologi Klinis",
    "educational-psychology": "Psikologi Pendidikan",
    "neuropsychology": "Psikologi Biologis & Neuropsikologi"
}



@app.get("/admin", response_class=HTMLResponse)
def admin_dashboard(
    request: Request,
    username: str = Depends(admin_auth)
):
    stats = db.get_dashboard_stats()

    return templates.TemplateResponse(
        request=request,
        name="admin/dashboard.html",
        context={
            "request": request,
            "stats": stats,
            "username": username
        }
    )


@app.get("/admin/articles", response_class=HTMLResponse)
def admin_articles(
    request: Request,
    username: str = Depends(admin_auth)
):
    articles = db.get_admin_articles()

    return templates.TemplateResponse(
        request=request,
        name="admin/articles.html",
        context={
            "request": request,
            "articles": articles,
            "username": username
        }
    )


@app.post("/admin/articles/{slug}/status")
def admin_update_status(
    slug: str,
    status: str = Form(...),
    username: str = Depends(admin_auth)
):
    if not db.update_article_status(slug, status):
        raise HTTPException(
            status_code=400,
            detail="Status tidak valid atau artikel tidak ditemukan."
        )

    return RedirectResponse(
        url="/admin/articles",
        status_code=303
    )


@app.post("/admin/articles/{slug}/delete")
def admin_delete_article(
    slug: str,
    username: str = Depends(admin_auth)
):
    if not db.delete_article(slug):
        raise HTTPException(
            status_code=404,
            detail="Artikel tidak ditemukan."
        )

    return RedirectResponse(
        url="/admin/articles",
        status_code=303
    )


def get_categories():
    return db.get_all_categories_with_articles() or []

def flatten_articles(categories):
    articles, seen = [], set()
    for category in categories:
        category_articles = category.get("articles", []) if isinstance(category, dict) else (getattr(category, "articles", []) or [])
        for article in category_articles:
            slug = article.get("slug") if isinstance(article, dict) else getattr(article, "slug", None)
            if slug and slug not in seen:
                seen.add(slug)
                articles.append(article)
    return articles


def analyze_search_intent(query: str):

    if client is None:
        raise RuntimeError("GROQ_API_KEY belum disetel.")

    categories = {
        "human-behavior": (
            "Pengantar psikologi, perilaku manusia, emosi, "
            "kebiasaan, dan fenomena kehidupan sehari-hari."
        ),
        "cognitive-psychology": (
            "Mekanisme mental seperti memori, perhatian, persepsi, "
            "konsentrasi, pemrosesan informasi, berpikir, dan pengambilan keputusan."
        ),
        "social-psychology": (
            "Interaksi sosial, pengaruh kelompok, hubungan antarmanusia, "
            "konformitas, dan perilaku sosial."
        ),
        "developmental-psychology": (
            "Perkembangan manusia sepanjang kehidupan, termasuk "
            "perkembangan kognitif, emosional, dan sosial."
        ),
        "personality-psychology": (
            "Kepribadian, sifat, temperamen, karakter, dan teori kepribadian."
        ),
        "clinical-psychology": (
            "Kesehatan mental, gangguan psikologis, asesmen, "
            "psikoterapi, dan intervensi klinis."
        ),
        "educational-psychology": (
            "Proses pembelajaran, strategi dan teknik belajar, "
            "manajemen waktu belajar, motivasi akademik, kebiasaan belajar, "
            "produktivitas belajar, dan evaluasi pembelajaran."
        ),
        "neuropsychology": (
            "Otak, sistem saraf, neurotransmiter, hormon, "
            "dan hubungan biologis dengan perilaku serta fungsi kognitif."
        )
    }

    prompt = f"""
Anda adalah analis pengetahuan psikologi.

Analisis input pengguna berikut:
"{query}"

Input dapat berupa:
- Istilah psikologi atau neurosains.
- Pertanyaan.
- Pengalaman pribadi.
- Fenomena kehidupan sehari-hari.
- Hubungan antara beberapa fenomena.
- Korelasi Ilmu Psikologi dengan Ilmu lain (seperti Teknologi, Budaya, ataupun lain-lainnya)

Tugas Anda:
1. Identifikasi maksud utama pencarian.
2. Tentukan topik psikologi yang paling relevan.
3. Identifikasi konsep utama dan konsep pendukung.
4. Tentukan satu kategori utama dari daftar kategori berikut.
5. Buat kata kunci pencarian yang dapat digunakan
   untuk menemukan artikel terkait.


Kategori yang tersedia:
{json.dumps(categories, ensure_ascii=False)}

ATURAN KLASIFIKASI KATEGORI:

1. Tentukan kategori berdasarkan tujuan utama dan konteks
   pembahasan, bukan hanya kata kunci.

2. Jika topik membahas teknik, strategi, atau metode
   untuk meningkatkan efektivitas belajar, prioritaskan
   educational-psychology.

3. Jika topik membahas mekanisme mental secara mendasar,
   seperti bagaimana perhatian, memori, atau persepsi bekerja,
   prioritaskan cognitive-psychology.

4. Satu konsep dapat berkaitan dengan beberapa kategori.
   Namun, pilih kategori yang paling sesuai dengan tujuan
   utama materi.

CONTOH:
- Ego Manusia
  personality-psychology
- Pomodoro Technique untuk mengatur sesi belajar:
  educational-psychology.
- Mekanisme perhatian dan konsentrasi:
  cognitive-psychology.
- Active Recall sebagai strategi belajar:
  educational-psychology.
- Cara kerja memori manusia:
  cognitive-psychology.
- Hubungan UI/UX dengan Psikologi
  human-behavior
- Metakgonisi
  cognitive-psychology

Jangan mendiagnosis pengguna.
Jangan menganggap pengalaman pribadi sebagai bukti gangguan mental.
Jangan memaksakan konsep psikologi jika tidak relevan.
Jika istilah memiliki beberapa kemungkinan makna,
gunakan konteks input untuk menentukan makna paling mungkin.

Output HARUS berupa JSON valid saja:

{{
    "intent": "definition",
    "main_topic": "Topik utama",
    "related_concepts": [],
    "category_id": "",
    "search_terms": [],
    "needs_clarification": false
}}

Nilai intent yang diperbolehkan:
definition,
explain_phenomenon,
cause_effect,
concept_relation,
ambiguous.

category_id wajib menggunakan salah satu dari delapan
kategori yang tersedia.
"""

    result = client.chat.completions.create(
        model="openai/gpt-oss-120b",
        messages=[
            {"role": "user", "content": prompt}
        ],
        response_format={"type": "json_object"},
        temperature=0.2
    )

    data = json.loads(
        result.choices[0].message.content
    )

    if data.get("category_id") not in categories:
        raise ValueError("Kategori hasil analisis tidak valid.")

    if not isinstance(data.get("main_topic"), str):
        raise ValueError("Topik utama tidak valid.")

    if not isinstance(data.get("related_concepts"), list):
        data["related_concepts"] = []

    if not isinstance(data.get("search_terms"), list):
        data["search_terms"] = []

    return data

def needs_professional_notice(query: str, analysis: dict) -> bool:
    clinical_keywords = [
        "depresi",
        "depressive",
        "gangguan mental",
        "gangguan kecemasan",
        "anxiety",
        "panic attack",
        "serangan panik",
        "trauma",
        "ptsd",
        "ocd",
        "adhd",
        "npd",
        "bipolar",
        "diagnosis",
        "mendiagnosis",
        "gejala",
        "psikoterapi",
        "psikolog",
        "psikiater",
        "kesehatan mental"
    ]

    normalized_query = query.lower()

    return (
        analysis.get("category_id") == "clinical-psychology"
        or any(
            keyword in normalized_query
            for keyword in clinical_keywords
        )
    )

def generate_psychology_material_with_groq(topic: str, analysis: dict):
    if client is None:
        raise RuntimeError("GROQ_API_KEY belum disetel. Tambahkan ke file .env.")
    prompt = f'''
# ROLE & OBJECTIVE
Berperanlah sebagai Edukator Psikologi Profesional yang teliti dan berbasis sains. Tugas Anda adalah menyusun materi edukasi komprehensif dalam bahasa Indonesia untuk pelajar dan masyarakat umum mengenai topik: "{topic}".

# AUDIENCE & TONE
- Target Audiens: Pelajar dan masyarakat umum.
- Gaya Bahasa: Semi-formal, komunikatif, mengalir, dan mudah dipahami.
- Pendekatan Penjelasan: Gunakan analogi sederhana seolah-olah Anda sedang menjelaskan konsep rumit kepada anak berusia 7 tahun.

# SCIENTIFIC ACCURACY & GUARDRAILS
1. Akurasi Mutlak: Utamakan bukti ilmiah yang valid. DILARANG KERAS mengarang statistik, studi, nama peneliti, atau referensi fiktif.
2. Batasan Klinis: Jangan mendiagnosis kondisi mental pembaca.
3. Objektivitas: Pisahkan dengan jelas antara fakta ilmiah yang sudah mapan dengan temuan yang masih memiliki keterbatasan bukti.
4. Referensi Valid: Sertakan kutipan dari sumber psikologi kredibel (buku teks, jurnal ilmiah, atau tokoh psikologi yang relevan).

# TEXT FORMATTING RULES (STRICT)
Terapkan aturan penulisan berikut di dalam nilai (value) teks JSON:
- Penekanan Teks: DILARANG menggunakan format Markdown bold (**teks**). Gunakan tanda kurung siku [Istilah] untuk menyorot kata kunci atau poin penting. Contoh: [Neuroplastisitas] adalah kemampuan otak...
- Wajib Baris Baru (`\n`): Anda WAJIB menyisipkan karakter escape `\n` di dalam string `text` setiap kali terjadi pergantian sub-poin atau ide agar tidak menjadi paragraf yang terlalu panjang. Membuat baris bisa di gunakan bila untuk membuat baris baru pada sub-poin agar kalimat lebih enak di lihat
  *CONTOH PENULISAN DALAM JSON:*
  "text": "Ini adalah paragraf pertama yang menjelaskan fenomena awal.\nIni adalah paragraf kedua yang masuk ke penjelasan inti.\nBerikut poin tambahannya:\n- Poin pertama\n- Poin kedua"
- Penempatan Sitasi: Wajib meletakkan kutipan/referensi HANYA di akhir kalimat (sebelum tanda titik), jangan pernah di awal atau di tengah kalimat. Contoh: Otak manusia memproses emosi sebelum logika bekerja (LeDoux, 1996).

# CATEGORIZATION RULE
Pilih TEPAT SATU `category_id` yang paling relevan dari daftar di bawah ini (perhatikan deskripsinya):
- "neuropsychology" : Fokus pada otak, sistem saraf, dan fungsi kognitif biologis.
- "human-behavior" : Fokus pada perilaku umum, emosi, kebiasaan, interaksi sosial, dan proses berpikir sehari-hari.
- "clinical-psychology" : Fokus pada gangguan mental, asesmen psikologis, intervensi, dan psikoterapi.
- "cognitive-psychology" : Fokus pada memori, persepsi, perhatian, pemecahan masalah, dan bahasa.
- "social-psychology" : Fokus pada pengaruh sosial, dinamika kelompok, prasangka, dan hubungan interpersonal.
- "developmental-psychology" : Fokus pada tumbuh kembang manusia dari masa kanak-kanak hingga lansia.
- "personality-psychology" : Fokus pada sifat (traits), karakteristik individu, dan pola kepribadian.
- "educational-psychology" : Fokus pada proses belajar, motivasi akademik, dan metode pengajaran.

# OUTPUT FORMAT (JSON ONLY)
Keluarkan output HANYA berupa kode JSON yang valid dan dapat langsung di-parse (tanpa teks pengantar, tanpa penutup, dan tanpa blok markdown ```json jika tidak diperlukan, atau pastikan isinya murni JSON valid).

Gunakan struktur persis seperti berikut:
{{
  "title": "Judul materi yang menarik dan edukatif",
  "category_id": "pilih_satu_dari_daftar_kategori_di_atas",
  "content": [
    {{
      "slide": 1,
      "title": "Contoh Fenomena",
      "text": "Uraikan fenomena sehari-hari yang dekat dengan kehidupan pembaca terkait topik ini."
    }},
    {{
      "slide": 2,
      "title": "Keterkaitan dengan Teori, Konsep, serta Definisi",
      "text": "Jelaskan definisi utama, teori, dan konsep psikologi yang mendasari fenomena di slide 1 menggunakan analogi sederhana."
    }},
    {{
      "slide": 3,
      "title": "Bagaimana Ini Bisa Terjadi?",
      "text": "Paparkan mekanisme ilmiah/psikologis di balik fenomena tersebut beserta contoh konkretnya."
    }},
    {{
      "slide": 4,
      "title": "Dampak dan Tips Praktis",
      "text": "Jelaskan dampak fenomena ini dalam kehidupan, langkah praktis yang bisa diterapkan, serta kesimpulan menyeluruh."
    }}
  ],
  "glossary": {{
    "Istilah_Utama_1": "Definisi singkat dan jelas.",
    "Istilah_Utama_2": "Definisi singkat dan jelas."
  }}
}}

# FINAL CHECKLIST BEFORE RESPONDING
- Apakah output murni JSON valid tanpa teks tambahan di luar kurung kurawal?
- Apakah array `content` berisi tepat 4 objek dengan urutan `slide` 1 hingga 4 dan sudah sesuai dengan penempatannya?
- Apakah nilai `category_id` sesuai dengan salah satu opsi yang tersedia?
- Apakah tidak ada tanda bintang ganda (`**`) dan semua sitasi sudah berada di akhir kalimat?
'''

    context_prompt = f"""

    KONTEKS HASIL ANALISIS PENCARIAN:

    Topik utama:
    {analysis["main_topic"]}

    Jenis pertanyaan:
    {analysis["intent"]}

    Konsep pendukung:
    {json.dumps(analysis["related_concepts"], ensure_ascii=False)}

    Kategori utama:
    {analysis["category_id"]}

    Kata kunci:
    {json.dumps(analysis["search_terms"], ensure_ascii=False)}

    Gunakan informasi ini sebagai konteks untuk memahami
    maksud pencarian pengguna.

    Materi harus menjawab fenomena atau istilah yang
    sebenarnya ingin dipahami pengguna.

    Jangan sekadar mengulang pertanyaan pengguna
    sebagai isi artikel.

    Gunakan category_id dari hasil analisis sebagai
    kategori artikel yang akan disimpan.
    """

    prompt += context_prompt


    messages = [
        {"role": "user", "content": prompt}
    ]

    for attempt in range(2):
        try:
            result = client.chat.completions.create(
                model="openai/gpt-oss-20b",
                messages=messages,
                response_format={"type": "json_object"},
            )

            raw_content = result.choices[0].message.content
            data = json.loads(raw_content)
            data["category_id"] = analysis["category_id"]

            return data

        except Exception as exc:
            print(
                f"Groq generation attempt {attempt + 1}: {exc}"
            )

            if attempt == 0:
                messages.append({
                    "role": "assistant",
                    "content": raw_content if 'raw_content' in locals()
                    else "{}"
                })

                messages.append({
                    "role": "user",
                    "content": (
                        "Perbaiki output JSON sebelumnya. "
                        "Pertahankan seluruh informasi dan gaya materi. "
                        "Pastikan content berisi tepat empat slide "
                        "dengan nomor 1, 2, 3, dan 4. "
                        "Keluarkan JSON valid saja."
                    )
                })

    return None


@app.get("/", response_class=HTMLResponse, name="home")
def home(request: Request):
    categories = get_categories()
    return templates.TemplateResponse(
        request=request,
        name="home.html",
        context={
            "request": request,
            "categories": categories,
            "active_page": "home",
            "article_count": len(flatten_articles(categories))
        }
    )

@app.get("/materials", response_class=HTMLResponse, name="materials")
def materials_page(request: Request):
    categories = get_categories()
    return templates.TemplateResponse(
        request=request,
        name="materials.html",
        context={
            "request": request,
            "categories": categories,
            "active_page": "materials"
        }
    )

@app.get("/reader", response_class=HTMLResponse, name="reader_library")
def reader_library(request: Request):
    categories = get_categories()

    return templates.TemplateResponse(
        request=request,
        name="reader_library.html",
        context={
            "request": request,
            "categories": categories,
            "articles": flatten_articles(categories),
            "active_page": "reader"
        }
    )

@app.get("/reader/{slug}", response_class=HTMLResponse, name="read_article")
def read_article(
    request: Request,
    slug: str,
    consultation_notice: bool = False):
    article = db.get_article_by_slug(slug)

    if not article:
        raise HTTPException(
            status_code=404,
            detail="Materi tidak ditemukan."
        )

    return templates.TemplateResponse(
        request=request,
        name="reader.html",
        context={
            "request": request,
            "active_article": article,
            "active_page": "reader",
            "show_consultation_notice": consultation_notice
        }
    )
@app.get("/article/{slug}")
def legacy_article_url(slug: str):
    return RedirectResponse(url=f"/reader/{quote(slug)}", status_code=307)

@app.get("/explore", response_class=HTMLResponse, name="explore")
def explore_page(request: Request):
    categories = get_categories()
    return templates.TemplateResponse(
        request=request,
        name="explore.html",
        context={
            "request": request,
            "articles": flatten_articles(categories),
            "active_page": "explore"
        }
    )


@app.post("/search")
def search_or_generate_web(
    request: Request,
    query: str = Form(...)
):
    query = query.strip()

    if not query:
        raise HTTPException(
            status_code=400,
            detail="Masukkan pertanyaan atau topik terlebih dahulu."
        )

    # 1. Analisis maksud pencarian
    try:
        analysis = analyze_search_intent(query)

    except Exception as exc:
        print(f"Intent analysis error: {exc}")
        print(f"Underlying cause: {repr(exc.__cause__)}")
        print(f"HTTPS_PROXY: {os.getenv('https_proxy') or os.getenv('HTTPS_PROXY')}")
        print(f"HTTP_PROXY: {os.getenv('http_proxy') or os.getenv('HTTP_PROXY')}")

        raise HTTPException(
            status_code=500,
            detail="Gagal memahami maksud pencarian."
        )

    show_notice = needs_professional_notice(query, analysis)

    # 2. Siapkan kata kunci pencarian
    search_terms = [
        query,
        analysis["main_topic"],
        *analysis["related_concepts"],
        *analysis["search_terms"]
    ]

    # 3. Cari artikel yang sudah tersedia
    existing = db.search_articles_by_terms(search_terms)

    if existing:
        notice_param = "?consultation_notice=1" if show_notice else ""

        return RedirectResponse(
            url=f"/reader/{existing['slug']}{notice_param}",
            status_code=303
        )

    # 4. Jika belum ada, buat materi AI
    ai_data = generate_psychology_material_with_groq(
        query,
        analysis
    )

    if not ai_data:
        raise HTTPException(
            status_code=500,
            detail="Gagal menghasilkan materi dari AI."
        )

    # 5. Buat slug berdasarkan judul materi
    base_slug = re.sub(
        r"[^a-z0-9]+",
        "-",
        ai_data["title"].lower()
    ).strip("-")

    article_slug = base_slug or "materi-psikologi"

    # 6. Hindari konflik slug
    if db.get_article_by_slug(article_slug):
        article_slug = (
            f"{article_slug}-{secrets.token_hex(3)}"
        )

    # 7. Simpan artikel
    saved = db.add_article(
        category_slug=analysis["category_id"],
        title=ai_data["title"],
        slug=article_slug,
        content=ai_data["content"],
        glossary=ai_data.get("glossary", {}),
        status="published",
        source_type="ai"
    )

    if not saved:
        raise HTTPException(
            status_code=500,
            detail="Materi gagal disimpan ke database."
        )

    notice_param = "?consultation_notice=1" if show_notice else ""

    return RedirectResponse(
        url=f"/reader/{article_slug}{notice_param}",
        status_code=303
    )