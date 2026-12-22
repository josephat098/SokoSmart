# scripts/init_db.py
from app.db.base import Base, engine
from app.db import models  # noqa: F401  (register models)

def main():
    Base.metadata.create_all(engine)
    print("✅ Schema created at", engine.url)

if __name__ == "__main__":
    main()