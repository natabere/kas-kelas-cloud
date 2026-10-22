
from getpass import getpass
from werkzeug.security import generate_password_hash
from database import get_db_connection


nama = input("Nama bendahara: ").strip()
username = input("Username: ").strip()
password = getpass("Password: ")
konfirmasi = getpass("Ulangi password: ")

if not nama or not username or not password:
    print("Semua data wajib diisi.")
    raise SystemExit

if password != konfirmasi:
    print("Password tidak sama.")
    raise SystemExit

if len(password) < 8:
    print("Password minimal 8 karakter.")
    raise SystemExit

connection = get_db_connection()

if connection is None:
    print("Koneksi database gagal.")
    raise SystemExit

cursor = None

try:
    cursor = connection.cursor()
    password_hash = generate_password_hash(password)

    cursor.execute(
        """
        INSERT INTO users (nama_lengkap, username, password, role)
        VALUES (%s, %s, %s, %s)
        """,
        (nama, username, password_hash, "bendahara")
    )

    connection.commit()
    print("Akun bendahara berhasil dibuat.")

except Exception as e:
    connection.rollback()
    print("Akun gagal dibuat:", e)

finally:
    if cursor is not None:
        cursor.close()
    connection.close()
