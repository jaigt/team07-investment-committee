"""Create the SQLite database. Run from the repo root: python db/init_db.py"""
import os, sqlite3
from dotenv import load_dotenv

load_dotenv()
DB_PATH = os.getenv("DB_PATH", "db/committee.db")
SCHEMA = os.path.join(os.path.dirname(__file__), "schema.sql")


def init_db(db_path: str = DB_PATH) -> None:
    with sqlite3.connect(db_path) as conn, open(SCHEMA) as f:
        conn.executescript(f.read())


if __name__ == "__main__":
    init_db()
    print(f"Database ready at {DB_PATH}")
