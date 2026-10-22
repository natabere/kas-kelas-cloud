import os
from dotenv import load_dotenv

load_dotenv()


from functools import wraps
from flask import (
    Flask, render_template, request,
    redirect, url_for, session, flash
)
from werkzeug.security import check_password_hash
from database import get_db_connection

from decimal import Decimal, InvalidOperation
from datetime import date

from werkzeug.security import generate_password_hash

app = Flask(__name__)

app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")

if not app.config["SECRET_KEY"]:
    raise RuntimeError("SECRET_KEY belum diatur di file .env")


def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if "id_user" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped_view


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped_view(*args, **kwargs):
            if session.get("role") not in roles:
                return "Kamu tidak memiliki izin untuk membuka halaman ini.", 403
            return view(*args, **kwargs)
        return wrapped_view
    return decorator


@app.route("/login", methods=["GET", "POST"])
def login():
    if "id_user" in session:
        return redirect(url_for("index"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        connection = get_db_connection()

        if connection is None:
            flash("Database tidak dapat dihubungi.", "danger")
            return render_template("login.html")

        cursor = None

        try:
            cursor = connection.cursor(dictionary=True)
            cursor.execute(
                """
                SELECT id_user, nama_lengkap, username, password, role
                FROM users
                WHERE username = %s
                """,
                (username,)
            )
            user = cursor.fetchone()

            if user and check_password_hash(user["password"], password):
                session.clear()
                session["id_user"] = user["id_user"]
                session["nama_lengkap"] = user["nama_lengkap"]
                session["username"] = user["username"]
                session["role"] = user["role"]

                return redirect(url_for("index"))

            flash("Username atau password salah.", "danger")

        except Exception:
            app.logger.exception("Terjadi kesalahan saat login.")
            flash("Terjadi kesalahan saat login.", "danger")

        finally:
            if cursor is not None:
                cursor.close()
            connection.close()

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))



@app.route("/")
@login_required
def index():
    connection = get_db_connection()

    if connection is None:
        flash("Database tidak dapat dihubungi.", "danger")
        return render_template(
            "dashboard.html",
            saldo=Decimal("0"),
            total_pemasukan=Decimal("0"),
            total_pengeluaran=Decimal("0"),
            transaksi_terbaru=[]
        )

    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                COALESCE(SUM(
                    CASE WHEN jenis = 'pemasukan'
                    THEN jumlah ELSE 0 END
                ), 0) AS total_pemasukan,
                COALESCE(SUM(
                    CASE WHEN jenis = 'pengeluaran'
                    THEN jumlah ELSE 0 END
                ), 0) AS total_pengeluaran
            FROM transaksi
        """)

        ringkasan = cursor.fetchone()
        total_pemasukan = ringkasan["total_pemasukan"]
        total_pengeluaran = ringkasan["total_pengeluaran"]
        saldo = total_pemasukan - total_pengeluaran

        cursor.execute("""
            SELECT tanggal, jenis, kategori, keterangan, jumlah
            FROM transaksi
            ORDER BY id_transaksi DESC
            LIMIT 5
        """)

        transaksi_terbaru = cursor.fetchall()

        return render_template(
            "dashboard.html",
            saldo=saldo,
            total_pemasukan=total_pemasukan,
            total_pengeluaran=total_pengeluaran,
            transaksi_terbaru=transaksi_terbaru
        )

    except Exception:
        app.logger.exception("Gagal memuat ringkasan dashboard.")
        flash("Ringkasan kas gagal dimuat.", "danger")
        return render_template(
            "dashboard.html",
            saldo=Decimal("0"),
            total_pemasukan=Decimal("0"),
            total_pengeluaran=Decimal("0"),
            transaksi_terbaru=[]
        )

    finally:
        if cursor is not None:
            cursor.close()
        connection.close()



def simpan_transaksi(jenis):
    if request.method == "POST":
        tanggal = request.form.get("tanggal", "").strip()
        kategori = request.form.get("kategori", "").strip()
        keterangan = request.form.get("keterangan", "").strip()
        jumlah_input = request.form.get("jumlah", "").strip()

        try:
            tanggal_transaksi = date.fromisoformat(tanggal)
            jumlah = Decimal(jumlah_input)

            if jumlah <= 0 or not jumlah.is_finite():
                raise ValueError("Jumlah harus lebih dari nol.")

        except (ValueError, InvalidOperation):
            flash("Tanggal atau jumlah uang tidak valid.", "danger")
            return redirect(
                url_for("pemasukan" if jenis == "pemasukan"
                        else "pengeluaran")
            )

        if not kategori:
            flash("Kategori wajib diisi.", "danger")
            return redirect(
                url_for("pemasukan" if jenis == "pemasukan"
                        else "pengeluaran")
            )

        connection = get_db_connection()

        if connection is None:
            flash("Database tidak dapat dihubungi.", "danger")
            return redirect(
                url_for("pemasukan" if jenis == "pemasukan"
                        else "pengeluaran")
            )

        cursor = None

        try:
            cursor = connection.cursor()

            cursor.execute("""
                INSERT INTO transaksi
                    (id_user, tanggal, jenis, kategori, keterangan, jumlah)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (
                session["id_user"],
                tanggal_transaksi,
                jenis,
                kategori,
                keterangan or None,
                jumlah
            ))

            connection.commit()
            flash("Transaksi berhasil disimpan.", "success")
            return redirect(url_for("index"))

        except Exception:
            connection.rollback()
            app.logger.exception("Gagal menyimpan transaksi.")
            flash("Transaksi gagal disimpan.", "danger")

        finally:
            if cursor is not None:
                cursor.close()
            connection.close()

        return redirect(
            url_for("pemasukan" if jenis == "pemasukan"
                    else "pengeluaran")
        )

    return render_template(
        "transaksi_form.html",
        jenis=jenis,
        hari_ini=date.today().isoformat()
    )


@app.route("/pemasukan", methods=["GET", "POST"])
@role_required("bendahara")
def pemasukan():
    return simpan_transaksi("pemasukan")


@app.route("/pengeluaran", methods=["GET", "POST"])
@role_required("bendahara")
def pengeluaran():
    return simpan_transaksi("pengeluaran")



# TAHAP 4: DATA ANGGOTA KELAS

@app.route("/anggota", methods=["GET", "POST"])
@role_required("bendahara")
def anggota():
    connection = get_db_connection()

    if connection is None:
        flash("Database tidak dapat dihubungi.", "danger")
        return render_template("anggota.html", anggota_list=[])

    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)

        # Tambah anggota
        if request.method == "POST":
            nis = request.form.get("nis", "").strip() or None
            nama = request.form.get("nama_anggota", "").strip()
            jenis_kelamin = request.form.get("jenis_kelamin") or None
            no_hp = request.form.get("no_hp", "").strip() or None
            alamat = request.form.get("alamat", "").strip() or None

            if not nama:
                flash("Nama anggota wajib diisi.", "danger")
                return redirect(url_for("anggota"))

            if jenis_kelamin not in ("L", "P", None):
                flash("Jenis kelamin tidak valid.", "danger")
                return redirect(url_for("anggota"))

            cursor.execute(
                """
                INSERT INTO anggota
                    (nis, nama_anggota, jenis_kelamin, no_hp, alamat)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (nis, nama, jenis_kelamin, no_hp, alamat)
            )

            connection.commit()
            flash("Anggota berhasil ditambahkan.", "success")
            return redirect(url_for("anggota"))

        # Tampilkan seluruh anggota
        cursor.execute("""
            SELECT id_anggota, nis, nama_anggota,
                   jenis_kelamin, no_hp, alamat, status
            FROM anggota
            ORDER BY id_anggota DESC
        """)

        anggota_list = cursor.fetchall()

        return render_template(
            "anggota.html",
            anggota_list=anggota_list
        )

    except Exception:
        connection.rollback()
        app.logger.exception("Gagal memproses data anggota.")
        flash(
            "Data anggota gagal diproses. Periksa data yang dimasukkan.",
            "danger"
        )
        return redirect(url_for("anggota"))

    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


# Edit anggota
@app.route("/anggota/edit/<int:id_anggota>", methods=["GET", "POST"])
@role_required("bendahara")
def edit_anggota(id_anggota):
    connection = get_db_connection()

    if connection is None:
        flash("Database tidak dapat dihubungi.", "danger")
        return redirect(url_for("anggota"))

    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)

        if request.method == "POST":
            nis = request.form.get("nis", "").strip() or None
            nama = request.form.get("nama_anggota", "").strip()
            jenis_kelamin = request.form.get("jenis_kelamin") or None
            no_hp = request.form.get("no_hp", "").strip() or None
            alamat = request.form.get("alamat", "").strip() or None

            if not nama:
                flash("Nama anggota wajib diisi.", "danger")
                return redirect(
                    url_for("edit_anggota", id_anggota=id_anggota)
                )

            if jenis_kelamin not in ("L", "P", None):
                flash("Jenis kelamin tidak valid.", "danger")
                return redirect(
                    url_for("edit_anggota", id_anggota=id_anggota)
                )

            cursor.execute(
                """
                UPDATE anggota
                SET nis=%s, nama_anggota=%s, jenis_kelamin=%s,
                    no_hp=%s, alamat=%s
                WHERE id_anggota=%s
                """,
                (nis, nama, jenis_kelamin, no_hp, alamat, id_anggota)
            )

            if cursor.rowcount == 0:
                cursor.execute(
                    "SELECT id_anggota FROM anggota WHERE id_anggota=%s",
                    (id_anggota,)
                )
                if cursor.fetchone() is None:
                    flash("Anggota tidak ditemukan.", "danger")
                    return redirect(url_for("anggota"))

            connection.commit()
            flash("Data anggota berhasil diperbarui.", "success")
            return redirect(url_for("anggota"))

        cursor.execute(
            "SELECT * FROM anggota WHERE id_anggota=%s",
            (id_anggota,)
        )
        data = cursor.fetchone()

        if data is None:
            flash("Anggota tidak ditemukan.", "danger")
            return redirect(url_for("anggota"))

        return render_template("edit_anggota.html", data=data)

    except Exception:
        connection.rollback()
        app.logger.exception("Gagal memperbarui anggota.")
        flash(
            "Data gagal diperbarui. Periksa apakah NIS sudah digunakan.",
            "danger"
        )
        return redirect(url_for("anggota"))

    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


# Hapus anggota
@app.route("/anggota/hapus/<int:id_anggota>", methods=["POST"])
@role_required("bendahara")
def hapus_anggota(id_anggota):
    connection = get_db_connection()

    if connection is None:
        flash("Database tidak dapat dihubungi.", "danger")
        return redirect(url_for("anggota"))

    cursor = None

    try:
        cursor = connection.cursor()
        cursor.execute(
            "DELETE FROM anggota WHERE id_anggota=%s",
            (id_anggota,)
        )

        if cursor.rowcount == 0:
            flash("Anggota tidak ditemukan.", "warning")
        else:
            connection.commit()
            flash("Anggota berhasil dihapus.", "success")

    except Exception:
        connection.rollback()
        app.logger.exception("Gagal menghapus anggota.")
        flash(
            "Anggota gagal dihapus. Periksa hubungan data terkait.",
            "danger"
        )

    finally:
        if cursor is not None:
            cursor.close()
        connection.close()

    return redirect(url_for("anggota"))




# TAHAP 6: RIWAYAT TRANSAKSI DAN LAPORAN KAS

def ambil_data_transaksi():
    tanggal_awal = request.args.get("tanggal_awal", "").strip()
    tanggal_akhir = request.args.get("tanggal_akhir", "").strip()
    jenis = request.args.get("jenis", "").strip()

    # Validasi filter tanggal
    try:
        if tanggal_awal:
            date.fromisoformat(tanggal_awal)
        if tanggal_akhir:
            date.fromisoformat(tanggal_akhir)

        if tanggal_awal and tanggal_akhir:
            if tanggal_awal > tanggal_akhir:
                raise ValueError("Tanggal awal melebihi tanggal akhir.")

    except ValueError:
        return None, "Rentang tanggal tidak valid."

    if jenis not in ("", "pemasukan", "pengeluaran"):
        return None, "Jenis transaksi tidak valid."

    connection = get_db_connection()

    if connection is None:
        return None, "Database tidak dapat dihubungi."

    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)

        kondisi = []
        parameter = []

        if tanggal_awal:
            kondisi.append("tanggal >= %s")
            parameter.append(tanggal_awal)

        if tanggal_akhir:
            kondisi.append("tanggal <= %s")
            parameter.append(tanggal_akhir)

        if jenis:
            kondisi.append("jenis = %s")
            parameter.append(jenis)

        where_sql = ""
        if kondisi:
            where_sql = "WHERE " + " AND ".join(kondisi)

        cursor.execute(f"""
            SELECT id_transaksi, tanggal, jenis, kategori,
                   keterangan, jumlah
            FROM transaksi
            {where_sql}
            ORDER BY tanggal DESC, id_transaksi DESC
        """, tuple(parameter))

        daftar = cursor.fetchall()

        cursor.execute(f"""
            SELECT
                COALESCE(SUM(
                    CASE WHEN jenis = 'pemasukan'
                    THEN jumlah ELSE 0 END
                ), 0) AS total_pemasukan,
                COALESCE(SUM(
                    CASE WHEN jenis = 'pengeluaran'
                    THEN jumlah ELSE 0 END
                ), 0) AS total_pengeluaran,
                COUNT(*) AS jumlah_transaksi
            FROM transaksi
            {where_sql}
        """, tuple(parameter))

        ringkasan = cursor.fetchone()
        ringkasan["saldo_periode"] = (
            ringkasan["total_pemasukan"]
            - ringkasan["total_pengeluaran"]
        )

        return {
            "daftar": daftar,
            "ringkasan": ringkasan,
            "tanggal_awal": tanggal_awal,
            "tanggal_akhir": tanggal_akhir,
            "jenis": jenis
        }, None

    except Exception:
        app.logger.exception("Gagal mengambil data transaksi.")
        return None, "Terjadi kesalahan saat mengambil data transaksi."

    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


@app.route("/transaksi")
@login_required
def transaksi():
    data, error = ambil_data_transaksi()

    if error:
        flash(error, "danger")
        data = {
            "daftar": [],
            "ringkasan": {
                "total_pemasukan": 0,
                "total_pengeluaran": 0,
                "saldo_periode": 0,
                "jumlah_transaksi": 0
            },
            "tanggal_awal": "",
            "tanggal_akhir": "",
            "jenis": ""
        }

    return render_template("transaksi.html", data=data)


@app.route("/laporan")
@login_required
def laporan():
    data, error = ambil_data_transaksi()

    if error:
        flash(error, "danger")
        data = {
            "daftar": [],
            "ringkasan": {
                "total_pemasukan": 0,
                "total_pengeluaran": 0,
                "saldo_periode": 0,
                "jumlah_transaksi": 0
            },
            "tanggal_awal": "",
            "tanggal_akhir": "",
            "jenis": ""
        }

    return render_template("laporan.html", data=data)



@app.route("/pengguna", methods=["GET", "POST"])
@role_required("bendahara")
def pengguna():
    connection = get_db_connection()

    if connection is None:
        flash("Database tidak dapat dihubungi.", "danger")
        return redirect(url_for("index"))

    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)

        if request.method == "POST":
            nama = request.form.get("nama_lengkap", "").strip()
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            role = request.form.get("role", "").strip()

            if not nama or not username or not password:
                flash("Nama, username, dan password wajib diisi.", "danger")

            elif role not in ("bendahara", "ketua", "anggota"):
                flash("Peran pengguna tidak valid.", "danger")

            elif len(password) < 8:
                flash("Password minimal 8 karakter.", "danger")

            else:
                cursor.execute(
                    """
                    SELECT id_user
                    FROM users
                    WHERE username = %s
                    """,
                    (username,)
                )

                if cursor.fetchone():
                    flash("Username sudah digunakan.", "danger")
                else:
                    cursor.execute(
                        """
                        INSERT INTO users
                            (nama_lengkap, username, password, role)
                        VALUES (%s, %s, %s, %s)
                        """,
                        (
                            nama,
                            username,
                            generate_password_hash(password),
                            role
                        )
                    )

                    connection.commit()
                    flash("Pengguna berhasil ditambahkan.", "success")
                    return redirect(url_for("pengguna"))

        cursor.execute(
            """
            SELECT id_user, nama_lengkap, username, role, created_at
            FROM users
            ORDER BY id_user DESC
            """
        )

        daftar_pengguna = cursor.fetchall()

        return render_template(
            "pengguna.html",
            daftar_pengguna=daftar_pengguna
        )

    except Exception:
        connection.rollback()
        app.logger.exception("Gagal mengelola pengguna.")
        flash("Terjadi kesalahan saat mengelola pengguna.", "danger")
        return redirect(url_for("index"))

    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


if __name__ == "__main__":
    app.run(debug=True)
