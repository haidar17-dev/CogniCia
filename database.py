
import sqlite3
import json
from pathlib import Path


class Database:
    def __init__(self, db_name=None):
        base_dir = Path(__file__).resolve().parent

        if db_name is None:
            self.db_name = str(base_dir / "psychology.db")
        else:
            self.db_name = str(db_name)

        self.init_db()

    def get_connection(self):
        conn = sqlite3.connect(self.db_name)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def init_db(self):
        """Membuat tabel dan memperbarui struktur database."""

        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            # ==========================================
            # TABEL KATEGORI
            # ==========================================
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS categories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    slug TEXT UNIQUE NOT NULL,
                    description TEXT
                )
            """)

            # ==========================================
            # TABEL ARTIKEL
            # ==========================================
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS articles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category_id INTEGER,
                    title TEXT NOT NULL,
                    slug TEXT UNIQUE NOT NULL,
                    content_json TEXT NOT NULL,
                    glossary_json TEXT,
                    references_json TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'published',
                    source_type TEXT NOT NULL DEFAULT 'legacy',
                    FOREIGN KEY (category_id)
                        REFERENCES categories (id)
                )
            """)

            # ==========================================
            # MIGRASI DATABASE LAMA
            # Menambahkan kolom tanpa menghapus data lama.
            # ==========================================
            cursor.execute("PRAGMA table_info(articles)")
            existing_columns = {
                row["name"] for row in cursor.fetchall()
            }

            migrations = {
                "references_json":
                    "ALTER TABLE articles ADD COLUMN references_json TEXT NOT NULL DEFAULT '[]'",
                "status":
                    "ALTER TABLE articles ADD COLUMN status TEXT NOT NULL DEFAULT 'published'",
                "source_type":
                    "ALTER TABLE articles ADD COLUMN source_type TEXT NOT NULL DEFAULT 'legacy'"
            }

            for column, sql in migrations.items():
                if column not in existing_columns:
                    cursor.execute(sql)

            # ==========================================
            # 8 KATEGORI PSIKOLOGI
            # ==========================================
            default_categories = [
                (
                    "Pengantar & Perilaku Manusia",
                    "human-behavior",
                    "Pengantar ilmu psikologi, perilaku, emosi, kebiasaan, dan proses berpikir manusia."
                ),
                (
                    "Psikologi Kognitif",
                    "cognitive-psychology",
                    "Proses berpikir, memori, perhatian, persepsi, pembelajaran, dan pengambilan keputusan."
                ),
                (
                    "Psikologi Sosial",
                    "social-psychology",
                    "Pengaruh lingkungan sosial terhadap pikiran, perasaan, dan perilaku manusia."
                ),
                (
                    "Psikologi Perkembangan",
                    "developmental-psychology",
                    "Perubahan psikologis dan perilaku manusia sepanjang rentang kehidupan."
                ),
                (
                    "Psikologi Kepribadian",
                    "personality-psychology",
                    "Karakteristik, sifat, teori, dan perbedaan kepribadian manusia."
                ),
                (
                    "Psikologi Klinis",
                    "clinical-psychology",
                    "Kesehatan mental, asesmen psikologis, psikoterapi, dan gangguan psikologis."
                ),
                (
                    "Psikologi Pendidikan",
                    "educational-psychology",
                    "Proses belajar, motivasi, perkembangan peserta didik, dan lingkungan pendidikan."
                ),
                (
                    "Psikologi Biologis & Neuropsikologi",
                    "neuropsychology",
                    "Hubungan otak, sistem saraf, hormon, dan proses biologis dengan perilaku."
                )
            ]

            cursor.executemany("""
                INSERT INTO categories (name, slug, description)
                VALUES (?, ?, ?)
                ON CONFLICT(slug) DO UPDATE SET
                    name = excluded.name,
                    description = excluded.description
            """, default_categories)

            conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    # ==========================================
    # MENGAMBIL SEMUA KATEGORI DAN ARTIKEL
    # ==========================================
    
    
    def get_all_categories_with_articles(self):
        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute("""
                SELECT
                    c.id AS category_id,
                    c.name AS category_name,
                    c.slug AS category_slug,
                    c.description AS category_description,
                    a.id AS article_id,
                    a.title AS article_title,
                    a.slug AS article_slug,
                    a.status AS article_status,
                    a.source_type AS article_source_type
                FROM categories c
                LEFT JOIN articles a
                    ON c.id = a.category_id
                    AND a.status = 'published'
                ORDER BY c.id, a.title
            """)

            rows = cursor.fetchall()

            categories = {}

            for row in rows:
                category_id = row["category_id"]

                if category_id not in categories:
                    categories[category_id] = {
                        "id": category_id,
                        "name": row["category_name"],
                        "slug": row["category_slug"],
                        "description": row["category_description"],
                        "articles": []
                    }

                if row["article_id"] is not None:
                    categories[category_id]["articles"].append({
                        "id": row["article_id"],
                        "title": row["article_title"],
                        "slug": row["article_slug"],
                        "status": row["article_status"],
                        "source_type": row["article_source_type"]
                    })

            return list(categories.values())

        finally:
            conn.close()



    # ==========================================
    # MENGAMBIL SEMUA ARTIKEL
    # ==========================================
    def get_all_articles(self):
        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute("""
                SELECT
                    articles.*,
                    categories.name AS category_name,
                    categories.slug AS category_slug
                FROM articles
                LEFT JOIN categories
                    ON articles.category_id = categories.id
                ORDER BY articles.id DESC
            """)

            return [
                dict(row) for row in cursor.fetchall()
            ]

        finally:
            conn.close()

    # ==========================================
    # MENGAMBIL ARTIKEL BERDASARKAN SLUG
    # ==========================================
    def get_article_by_slug(self, slug):
        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute("""
                SELECT
                    articles.*,
                    categories.name AS category_name,
                    categories.slug AS category_slug
                FROM articles
                LEFT JOIN categories
                    ON articles.category_id = categories.id
                WHERE articles.slug = ?
            """, (slug,))

            row = cursor.fetchone()

            if not row:
                return None

            data = dict(row)

            data["content_json"] = json.loads(
                data["content_json"]
            )

            data["glossary_json"] = json.loads(
                data["glossary_json"]
            ) if data["glossary_json"] else {}

            data["references_json"] = json.loads(
                data["references_json"]
            ) if data["references_json"] else []

            return data

        finally:
            conn.close()

    # ==========================================
    # MENAMBAHKAN ARTIKEL HASIL GENERATE AI
    # Tetap kompatibel dengan main.py lama.
    # ==========================================
    def add_article(
        self,
        category_slug,
        title,
        slug,
        content,
        glossary,
        references=None,
        status="published",
        source_type="ai"
    ):
        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute("""
                SELECT id FROM categories
                WHERE slug = ?
            """, (category_slug,))

            category = cursor.fetchone()

            if not category:
                return False

            cursor.execute("""
                INSERT INTO articles (
                    category_id,
                    title,
                    slug,
                    content_json,
                    glossary_json,
                    references_json,
                    status,
                    source_type
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                category["id"],
                title,
                slug,
                json.dumps(content, ensure_ascii=False),
                json.dumps(glossary or {}, ensure_ascii=False),
                json.dumps(references or [], ensure_ascii=False),
                status,
                source_type
            ))

            conn.commit()
            return True

        except sqlite3.IntegrityError:
            return False

        finally:
            conn.close()

    # ==========================================
    # MENAMBAHKAN ATAU MEMPERBARUI ARTIKEL
    # Digunakan oleh seed.py.
    # ==========================================
    def upsert_article(
        self,
        category_slug,
        title,
        slug,
        content,
        glossary=None,
        references=None,
        status="published",
        source_type="curated"
    ):
        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute("""
                SELECT id FROM categories
                WHERE slug = ?
            """, (category_slug,))

            category = cursor.fetchone()

            if not category:
                raise ValueError(
                    f"Kategori tidak ditemukan: {category_slug}"
                )

            cursor.execute("""
                INSERT INTO articles (
                    category_id,
                    title,
                    slug,
                    content_json,
                    glossary_json,
                    references_json,
                    status,
                    source_type
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)

                ON CONFLICT(slug) DO UPDATE SET
                    category_id = excluded.category_id,
                    title = excluded.title,
                    content_json = excluded.content_json,
                    glossary_json = excluded.glossary_json,
                    references_json = excluded.references_json,
                    status = excluded.status,
                    source_type = excluded.source_type
            """, (
                category["id"],
                title,
                slug,
                json.dumps(content, ensure_ascii=False),
                json.dumps(glossary or {}, ensure_ascii=False),
                json.dumps(references or [], ensure_ascii=False),
                status,
                source_type
            ))

            conn.commit()
            return True

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    def get_admin_articles(self):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                a.id,
                a.title,
                a.slug,
                a.status,
                a.source_type,
                c.name AS category_name
            FROM articles a
            LEFT JOIN categories c ON a.category_id = c.id
            ORDER BY a.id DESC
        """)

        rows = cursor.fetchall()
        columns = [column[0] for column in cursor.description]
        result = [dict(zip(columns, row)) for row in rows]

        conn.close()
        return result


    def get_dashboard_stats(self):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN status = 'published' THEN 1 ELSE 0 END) AS published,
                SUM(CASE WHEN status = 'draft' THEN 1 ELSE 0 END) AS draft,
                SUM(CASE WHEN status = 'reviewed' THEN 1 ELSE 0 END) AS reviewed
            FROM articles
        """)

        row = cursor.fetchone()
        columns = [column[0] for column in cursor.description]
        result = dict(zip(columns, row))

        conn.close()
        return result


    def update_article_status(self, slug, status):
        if status not in ("draft", "reviewed", "published"):
            return False

        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute(
            "UPDATE articles SET status = ? WHERE slug = ?",
            (status, slug)
        )

        updated = cursor.rowcount > 0
        conn.commit()
        conn.close()

        return updated


    def delete_article(self, slug):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute(
            "DELETE FROM articles WHERE slug = ?",
            (slug,)
        )

        deleted = cursor.rowcount > 0
        conn.commit()
        conn.close()

        return deleted

    
    def search_articles_by_terms(self, terms):
        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            terms = [
                term.strip().lower()
                for term in terms
                if isinstance(term, str) and term.strip()
            ]

            terms = list(dict.fromkeys(terms))

            if not terms:
                return None

            conditions = []
            params = []

            for term in terms:
                conditions.append("""
                    (
                        LOWER(a.title) LIKE ?
                        OR LOWER(a.slug) LIKE ?
                    )
                """)

                keyword = f"%{term}%"
                params.extend([keyword, keyword])

            sql = f"""
                SELECT
                    a.*,
                    c.name AS category_name,
                    c.slug AS category_slug
                FROM articles a
                LEFT JOIN categories c
                    ON a.category_id = c.id
                WHERE a.status = 'published'
                AND ({' OR '.join(conditions)})
                ORDER BY a.id DESC
                LIMIT 1
            """

            cursor.execute(sql, params)
            row = cursor.fetchone()

            if not row:
                return None

            article = dict(row)

            article["content"] = json.loads(
                article["content_json"]
            )

            article["glossary"] = json.loads(
                article["glossary_json"] or "{}"
            )

            article["references"] = json.loads(
                article["references_json"] or "[]"
            )

            return article

        finally:
            conn.close()


    def search_existing_article(self, query):
        return self.search_articles_by_terms([query])
