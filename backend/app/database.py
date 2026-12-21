import sqlite3
from contextlib import contextmanager
from app.config import DB_PATH


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 10000")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def db_session():
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with db_session() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                openid TEXT PRIMARY KEY,
                nickname TEXT NOT NULL DEFAULT '微信用户',
                avatar_url TEXT NOT NULL DEFAULT '',
                gender TEXT NOT NULL DEFAULT 'unisex',
                height_cm INTEGER NOT NULL DEFAULT 170,
                body_type TEXT NOT NULL DEFAULT 'standard',
                is_owner INTEGER NOT NULL DEFAULT 0,
                is_registered INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                last_seen_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
            );

            CREATE TABLE IF NOT EXISTS garments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL DEFAULT 'legacy_owner',
                name TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'top',
                season TEXT NOT NULL DEFAULT '四季',
                color_name TEXT NOT NULL DEFAULT '象牙白',
                color_hex TEXT NOT NULL DEFAULT '#F3F1EC',
                brand TEXT DEFAULT '',
                tags TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                original_url TEXT NOT NULL,
                cutout_url TEXT NOT NULL,
                back_original_url TEXT DEFAULT '',
                back_cutout_url TEXT DEFAULT '',
                model_3d_url TEXT NOT NULL,
                model_3d_engine TEXT NOT NULL DEFAULT 'local-sculpt',
                model_3d_status TEXT NOT NULL DEFAULT 'ready',
                model_3d_progress INTEGER NOT NULL DEFAULT 100,
                model_3d_message TEXT DEFAULT '',
                model_3d_meta_json TEXT DEFAULT '{}',
                wear_count INTEGER NOT NULL DEFAULT 0,
                is_favorite INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
            );

            CREATE TABLE IF NOT EXISTS outfits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL DEFAULT 'legacy_owner',
                name TEXT NOT NULL,
                occasion TEXT NOT NULL DEFAULT '日常通勤',
                season TEXT NOT NULL DEFAULT '四季',
                bg_style TEXT NOT NULL DEFAULT 'studio-warm',
                items_json TEXT NOT NULL,
                avatar_json TEXT DEFAULT NULL,
                cover_url TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                wear_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
            );

            CREATE TABLE IF NOT EXISTS wear_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL DEFAULT 'legacy_owner',
                wear_date TEXT NOT NULL,
                outfit_id INTEGER NOT NULL,
                mood TEXT DEFAULT '开心',
                weather TEXT DEFAULT '',
                note TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                UNIQUE(user_id, wear_date),
                FOREIGN KEY (outfit_id) REFERENCES outfits(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS ai_providers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                api_base TEXT NOT NULL,
                api_key TEXT NOT NULL,
                model TEXT NOT NULL DEFAULT 'gpt-image-1.5',
                is_active INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
            );
            """
        )

        # 平滑迁移已有旧表字段（完全保留已有衣物与穿搭数据）
        u_cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
        if "is_registered" not in u_cols:
            conn.execute("ALTER TABLE users ADD COLUMN is_registered INTEGER NOT NULL DEFAULT 0")

        g_cols = {r["name"] for r in conn.execute("PRAGMA table_info(garments)").fetchall()}
        migrations = [
            ("user_id", "TEXT NOT NULL DEFAULT 'legacy_owner'"),
            ("back_original_url", "TEXT DEFAULT ''"),
            ("back_cutout_url", "TEXT DEFAULT ''"),
            ("model_3d_progress", "INTEGER NOT NULL DEFAULT 100"),
            ("model_3d_message", "TEXT DEFAULT ''"),
            ("model_3d_meta_json", "TEXT DEFAULT '{}'"),
        ]
        for col, ddl in migrations:
            if col not in g_cols:
                conn.execute(f"ALTER TABLE garments ADD COLUMN {col} {ddl}")

        o_cols = {r["name"] for r in conn.execute("PRAGMA table_info(outfits)").fetchall()}
        if "avatar_json" not in o_cols:
            conn.execute("ALTER TABLE outfits ADD COLUMN avatar_json TEXT DEFAULT NULL")
        if "user_id" not in o_cols:
            conn.execute("ALTER TABLE outfits ADD COLUMN user_id TEXT NOT NULL DEFAULT 'legacy_owner'")
        if "cover_url" not in o_cols:
            conn.execute("ALTER TABLE outfits ADD COLUMN cover_url TEXT DEFAULT ''")

        # wear_logs 迁移：将 UNIQUE(wear_date) 升级为 UNIQUE(user_id, wear_date)
        w_cols = {r["name"] for r in conn.execute("PRAGMA table_info(wear_logs)").fetchall()}
        if "user_id" not in w_cols:
            conn.executescript(
                """
                ALTER TABLE wear_logs RENAME TO wear_logs_old;
                CREATE TABLE wear_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL DEFAULT 'legacy_owner',
                    wear_date TEXT NOT NULL,
                    outfit_id INTEGER NOT NULL,
                    mood TEXT DEFAULT '开心',
                    weather TEXT DEFAULT '',
                    note TEXT DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                    UNIQUE(user_id, wear_date),
                    FOREIGN KEY (outfit_id) REFERENCES outfits(id) ON DELETE CASCADE
                );
                INSERT INTO wear_logs (id, user_id, wear_date, outfit_id, mood, weather, note, created_at)
                SELECT id, 'legacy_owner', wear_date, outfit_id, mood, weather, note, created_at FROM wear_logs_old;
                DROP TABLE wear_logs_old;
                """
            )

        conn.execute("CREATE INDEX IF NOT EXISTS idx_garments_user_id ON garments(user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_outfits_user_id ON outfits(user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_wear_logs_user_id ON wear_logs(user_id)")
