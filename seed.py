import json
from datetime import datetime, timezone
from uuid6 import uuid7
from app.database import engine, SessionLocal
from app.models import Profile, Base

print("Starting seeder...")
Base.metadata.create_all(bind=engine)

def seed():
    print("Loading JSON...")
    with open("seed_profiles.json") as f:
        data = json.load(f)

    profiles = data["profiles"]
    db = SessionLocal()

    try:
        # Get all existing names in one single query
        print("Checking existing records...")
        existing_names = set(
            row[0] for row in db.query(Profile.name).all()
        )

        # Build list of new profiles to insert
        to_insert = []
        for p in profiles:
            if p["name"] in existing_names:
                continue
            to_insert.append(Profile(
                id=uuid7(),
                name=p["name"],
                gender=p["gender"],
                gender_probability=p["gender_probability"],
                age=p["age"],
                age_group=p["age_group"],
                country_id=p["country_id"],
                country_name=p["country_name"],
                country_probability=p["country_probability"],
                created_at=datetime.now(timezone.utc)
            ))

        if to_insert:
            print(f"Inserting {len(to_insert)} profiles...")
            db.bulk_save_objects(to_insert)
            db.commit()

        skipped = len(profiles) - len(to_insert)
        print(f"Done. Inserted: {len(to_insert)}, Skipped (duplicates): {skipped}")

    except Exception as e:
        db.rollback()
        print(f"Error: {e}")
        raise
    finally:
        db.close()

if __name__ == "__main__":
    seed()