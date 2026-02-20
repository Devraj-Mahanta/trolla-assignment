"""Create all tables. Run once before starting the API."""
from app.db import Base, get_engine
import app.models

if __name__ == "__main__":
    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    print("Tables created.")
