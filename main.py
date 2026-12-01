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
Anda adalah edukator psikologi yang teliti. Buat materi edukasi LENGKAP berbahasa Indonesia
untuk pelajar dan masyarakat umum tentang: "{topic}".

Utamakan akurasi ilmiah. Jangan mengarang statistik, penelitian, atau referensi.
Jangan mendiagnosis pembaca. Bedakan fakta dan keterbatasan bukti. Gunakan bahasa
semi-formal, komunikatif, dan mudah dipahami. Serta pakai analogi simpel seperti menjelaskan ke anak berusia 5 tahun. Sertakan juga kutipan referensi sumber yang valid mengenai topik psikologi tersebut (misal dari suatu buku, jurnal, dll)

Pilih tepat satu category_id:
- neuropsychology: otak, sistem saraf, fungsi kognitif.
- human-behavior: perilaku, emosi, kebiasaan, interaksi sosial, proses berpikir.
- clinical-psychology: gangguan mental, asesmen, intervensi, psikoterapi.
- cognitive-psychology
- social-psychology
- developmental-psychology
- personality-psychology
- educational-psychology
- neuropsychology

Dan, diprioritaskan memakai \n (new line) untuk pindah ke baris baru bila diperlukan

Keluarkan JSON valid saja dengan struktur:
{{
  "title": "Judul materi",
  "category_id": "human-behavior",
  "content": [
    {{"slide": 1, "title": "Fenomena", "text": "Fenomena sehari-hari yang relevan."}},
    {{"slide": 2, "title": "Definisi dan Konsep Dasar", "text": "Definisi dan konsep dasar."}},
    {{"slide": 3, "title": "Bagaimana Ini Bisa Terjadi?", "text": "Mekanisme ilmiah dan contoh."}},
    {{"slide": 4, "title": "Tips Praktis", "text": "Langkah praktis dan kesimpulan."}}
  ],
  "glossary": {{"istilah_utama": "Definisi singkat."}}
}}
Pastikan content berisi tepat empat objek dengan nomor 1 sampai 4. category_id
harus salah satu dari tiga kategori di atas. JSON harus dapat di-parse.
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
