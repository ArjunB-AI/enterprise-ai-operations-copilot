
from sqlalchemy import create_engine, text
from backend.app.core.config import settings


def main():
    print("Testing PostgreSQL connection...")

    engine = create_engine(
        settings.database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5},
    )

    try:
        with engine.connect() as connection:
            result = connection.execute(
                text("SELECT version(), current_database(), current_user")
            )
            version, database, user = result.fetchone()

            print("\nSUCCESS: PostgreSQL connection established.")
            print(f"Database: {database}")
            print(f"User: {user}")
            print(f"Version: {version}")

    except Exception as exc:
        print("\nFAILED: PostgreSQL connection could not be established.")
        print(f"Error type: {type(exc).__name__}")
        print(f"Error: {exc}")

    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
