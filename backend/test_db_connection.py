
import psycopg
from getpass import getpass

try:
    password = getpass("Enter utility_app password: ")

    connection = psycopg.connect(
        host="localhost",
        port=5432,
        dbname="utility_dashboard",
        user="utility_app",
        password=password
    )

    print("Successfully connected to PostgreSQL!")

    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT
                current_database(),
                current_user,
                version();
        """)

        result = cursor.fetchone()

        print("Database:", result[0])
        print("User:", result[1])
        print("PostgreSQL:", result[2])

    connection.close()
    print("Connection closed successfully.")

except Exception as error:
    print("Database connection failed!")
    print("Error:", error)
