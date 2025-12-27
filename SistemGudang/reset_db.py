from app import app, db

# Script ini untuk mereset database agar sesuai dengan codingan terbaru
# PERINGATAN: Data lama akan hilang!

if __name__ == "__main__":
    with app.app_context():
        print("Sedang menghapus database lama...")
        db.drop_all()
        print("Membuat database baru dengan kolom lengkap (Kode, Lokasi, dll)...")
        db.create_all()
        print("Selesai! Silakan jalankan app.py kembali.")