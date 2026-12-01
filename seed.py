import json
from pathlib import Path

from database import Database


# ==========================================
# KONFIGURASI
# ==========================================

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"

CATEGORIES_FILE = DATA_DIR / "categories.json"
ARTICLES_FILE = DATA_DIR / "articles.json"

db = Database()


# ==========================================
# MEMBACA FILE JSON
# ==========================================

def load_json(file_path):
    if not file_path.exists():
        raise FileNotFoundError(
            f"File tidak ditemukan: {file_path}"
        )

    with open(file_path, "r", encoding="utf-8") as file:
        return json.load(file)


# ==========================================
# VALIDASI KATEGORI
# ==========================================

def validate_categories(categories):
    if not isinstance(categories, list):
        raise ValueError("categories.json harus berupa list.")

    slugs = set()

    for category in categories:
        required = ["name", "slug", "description"]

        for field in required:
            if not category.get(field):
                raise ValueError(
                    f"Kategori tidak memiliki field: {field}"
                )

        if category["slug"] in slugs:
            raise ValueError(
                f"Slug kategori duplikat: {category['slug']}"
            )

        slugs.add(category["slug"])


# ==========================================
# VALIDASI ARTIKEL
# ==========================================

def validate_articles(articles, category_slugs):
    if not isinstance(articles, list):
        raise ValueError("articles.json harus berupa list.")

    slugs = set()

    for article in articles:
        required = [
            "title",
            "slug",
            "category_slug",
            "content",
            "glossary",
            "references",
            "status"
        ]

        for field in required:
            if field not in article:
                raise ValueError(
                    f"Artikel {article.get('title', 'Tanpa judul')} "
                    f"tidak memiliki field: {field}"
                )

        if article["slug"] in slugs:
            raise ValueError(
                f"Slug artikel duplikat: {article['slug']}"
            )

        slugs.add(article["slug"])

        if article["category_slug"] not in category_slugs:
            raise ValueError(
                f"Kategori tidak ditemukan untuk artikel: "
                f"{article['title']}"
            )

        if not isinstance(article["content"], list):
            raise ValueError(
                f"Content harus berupa list: {article['title']}"
            )

        if len(article["content"]) != 4:
            raise ValueError(
                f"Artikel harus memiliki tepat 4 slide: "
                f"{article['title']}"
            )

        for index, slide in enumerate(article["content"], start=1):
            if slide.get("slide") != index:
                raise ValueError(
                    f"Urutan slide tidak valid: {article['title']}"
                )

            if not slide.get("title") or not slide.get("text"):
                raise ValueError(
                    f"Slide {index} belum lengkap: {article['title']}"
                )

        if not isinstance(article["glossary"], dict):
            raise ValueError(
                f"Glossary harus berupa dictionary: {article['title']}"
            )

        if not isinstance(article["references"], list):
            raise ValueError(
                f"References harus berupa list: {article['title']}"
            )

        if article["status"] not in ["draft", "reviewed", "published"]:
            raise ValueError(
                f"Status tidak valid: {article['title']}"
            )


# ==========================================
# MEMASUKKAN KATEGORI
# ==========================================

def seed_categories(categories):
    conn = db.get_connection()
    cursor = conn.cursor()

    try:
        for category in categories:
            cursor.execute("""
                INSERT INTO categories (name, slug, description)
                VALUES (?, ?, ?)
                ON CONFLICT(slug) DO UPDATE SET
                    name = excluded.name,
                    description = excluded.description
            """, (
                category["name"],
                category["slug"],
                category["description"]
            ))

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================
# MEMASUKKAN ARTIKEL
# ==========================================

def seed_articles(articles):
    inserted = 0
    updated = 0
    skipped = 0

    for article in articles:
        existing = db.get_article_by_slug(article["slug"])

        db.upsert_article(
            category_slug=article["category_slug"],
            title=article["title"],
            slug=article["slug"],
            content=article["content"],
            glossary=article["glossary"],
            references=article["references"],
            status=article["status"],
            source_type="curated"
        )

        if existing:
            updated += 1
        else:
            inserted += 1

    return inserted, updated, skipped


# ==========================================
# MENJALANKAN SEEDING
# ==========================================

def main():
    print("\n=== PSYCHEWIKI DATABASE SEEDER ===\n")

    categories = load_json(CATEGORIES_FILE)
    articles = load_json(ARTICLES_FILE)

    validate_categories(categories)

    category_slugs = {
        category["slug"] for category in categories
    }

    validate_articles(articles, category_slugs)

    print(f"Kategori ditemukan : {len(categories)}")
    print(f"Artikel ditemukan  : {len(articles)}")

    seed_categories(categories)

    inserted, updated, skipped = seed_articles(articles)

    print("\n=== SEEDING BERHASIL ===")
    print(f"Artikel baru       : {inserted}")
    print(f"Artikel diperbarui : {updated}")
    print(f"Artikel dilewati   : {skipped}")

    print("\nDatabase siap digunakan.")


if __name__ == "__main__":
    main()
