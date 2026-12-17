
from getpass import getpass
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

# Ask for the database password securely
password = getpass("Enter utility_app password: ")

# Build the database connection URL
url = URL.create(
    "postgresql+psycopg",
    username="utility_app",
    password=password,
    host="localhost",
    port=5432,
    database="utility_dashboard",
)

# Create SQLAlchemy engine
engine = create_engine(url, pool_pre_ping=True)

try:
    with engine.connect() as connection:
        result = connection.execute(
            text("SELECT current_database(), current_user, version()")
        )

        print("\nSQLAlchemy connection successful!")
        print(result.fetchone())

except Exception as error:
    print("\nConnection failed:")
    print(error)

finally:
    engine.dispose()
