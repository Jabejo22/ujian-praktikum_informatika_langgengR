from flask import Flask, render_template, request, redirect, url_for, flash, Response
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
import csv
import os
import io
from datetime import datetime
import sqlalchemy

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your_secret_key_here'

# Konfigurasi Database Dinamis (Local vs Production)
db_user = os.environ.get('DB_USER', 'root')
db_password = os.environ.get('DB_PASSWORD', '')
db_host = os.environ.get('DB_HOST', 'localhost')
db_name = os.environ.get('DB_NAME', 'gudang_baru')

# Gabungkan menjadi Connection String
app.config['SQLALCHEMY_DATABASE_URI'] = f'mysql+pymysql://{db_user}:{db_password}@{db_host}/{db_name}'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(150), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='staff') # admin atau staff

class Kategori(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nama = db.Column(db.String(100), nullable=False, unique=True)
    barang_rel = db.relationship('Barang', backref='kategori_ref', lazy=True)

class Barang(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nama_barang = db.Column(db.String(150), nullable=False)
    stok = db.Column(db.Integer, nullable=False)
    harga = db.Column(db.Float, nullable=True, default=0)
    kategori_id = db.Column(db.Integer, db.ForeignKey('kategori.id'), nullable=True)

class Transaksi(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    jenis = db.Column(db.String(10), nullable=False) # 'masuk' atau 'keluar'
    barang_id = db.Column(db.Integer, db.ForeignKey('barang.id'), nullable=False)
    jumlah = db.Column(db.Integer, nullable=False)
    tanggal = db.Column(db.DateTime, nullable=False, default=db.func.current_timestamp())
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    user = db.relationship('User', backref='transaksi')
    barang = db.relationship('Barang', backref=db.backref('riwayat_transaksi', cascade="all, delete-orphan"))

class Backorder(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    pelanggan = db.Column(db.String(150), nullable=False)
    barang_id = db.Column(db.Integer, db.ForeignKey('barang.id'), nullable=False)
    jumlah = db.Column(db.Integer, nullable=False)
    tanggal = db.Column(db.DateTime, nullable=False, default=datetime.now)
    status = db.Column(db.String(20), default='pending') # pending, selesai
    barang = db.relationship('Barang', backref=db.backref('backorders', cascade="all, delete-orphan"))

class PurchaseOrder(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    supplier = db.Column(db.String(150), nullable=False)
    tanggal = db.Column(db.DateTime, nullable=False)
    items_summary = db.Column(db.Text, nullable=False) # Menyimpan ringkasan barang
    status = db.Column(db.String(20), default='ordered')

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# Decorator untuk hak akses Admin
def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role != 'admin':
            flash('Akses ditolak. Anda bukan Admin.', 'danger')
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated_function

@app.route('/')
def index():
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password'].strip()
        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password, password):
            login_user(user)
            return redirect(url_for('dashboard'))
        flash('Username atau password salah', 'danger')
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
        
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password'].strip()
        confirm_password = request.form['confirm_password'].strip()
        
        if password != confirm_password:
            flash('Konfirmasi password tidak cocok', 'danger')
        elif User.query.filter_by(username=username).first():
            flash('Username sudah digunakan', 'danger')
        else:
            new_user = User(username=username, password=generate_password_hash(password), role='staff')
            db.session.add(new_user)
            db.session.commit()
            flash('Registrasi berhasil! Silakan login.', 'success')
            return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    page = request.args.get('page', 1, type=int)
    per_page = 5 # Menampilkan 5 barang per halaman
    q = request.args.get('q')
    kategori_filter = request.args.get('kategori')
    filter_stock = request.args.get('filter_stock')
    
    query = Barang.query
    
    if kategori_filter:
        query = query.filter(Barang.kategori_id == kategori_filter)
        
    if q:
        query = query.filter(Barang.nama_barang.ilike(f'%{q}%'))
        
    if filter_stock == 'low':
        query = query.filter(Barang.stok < 5)
    
    semua_barang = query.paginate(page=page, per_page=per_page, error_out=False)
    riwayat_transaksi = Transaksi.query.order_by(Transaksi.tanggal.desc()).limit(10).all()
    
    # Hitung statistik jumlah barang per kategori
    stats_kategori = db.session.query(Kategori.nama, db.func.count(Barang.id))\
        .outerjoin(Barang, Kategori.id == Barang.kategori_id)\
        .group_by(Kategori.nama).all()
        
    # Hitung statistik ringkasan untuk dashboard
    total_items = Barang.query.count()
    low_stock_count = Barang.query.filter(Barang.stok < 5).count()
    total_asset_value = db.session.query(db.func.sum(Barang.stok * Barang.harga)).scalar() or 0

    # Data untuk Chart.js
    chart_labels = [s[0] for s in stats_kategori]
    chart_data = [s[1] for s in stats_kategori]

    # Ambil semua kategori untuk dropdown filter
    all_kategori = Kategori.query.all()

    return render_template('dashboard.html', 
                           barang=semua_barang, transaksi=riwayat_transaksi, 
                           stats_kategori=stats_kategori, total_items=total_items, 
                           low_stock_count=low_stock_count, total_asset_value=total_asset_value,
                           chart_labels=chart_labels, chart_data=chart_data, all_kategori=all_kategori)

# --- CRUD BARANG ---
@app.route('/tambah', methods=['GET', 'POST'])
@login_required
def tambah():
    kategori_list = Kategori.query.all()
    if request.method == 'POST':
        nama = request.form['nama']
        stok = int(request.form['stok'])
        harga = float(request.form.get('harga', 0))
        kategori_id = request.form.get('kategori_id')

        if not kategori_id:
            kategori_id = None
        
        barang_baru = Barang(
            nama_barang=nama, 
            stok=stok, 
            harga=harga, 
            kategori_id=kategori_id
        )
        db.session.add(barang_baru)
        db.session.commit()
        flash('Barang berhasil ditambahkan', 'success')
        return redirect(url_for('dashboard'))
    return render_template('tambah.html', kategori_list=kategori_list)

@app.route('/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit(id):
    barang = Barang.query.get_or_404(id)
    if request.method == 'POST':
        barang.nama_barang = request.form['nama']
        barang.stok = int(request.form['stok'])
        barang.harga = float(request.form.get('harga', 0))
        barang.kategori_id = request.form.get('kategori_id')
        db.session.commit()
        flash('Barang berhasil diupdate', 'success')
        return redirect(url_for('dashboard'))
    return render_template('edit.html', barang=barang, kategori_list=Kategori.query.all())

@app.route('/transaksi/<string:jenis>/<int:id>', methods=['GET', 'POST'])
@login_required
def transaksi_barang(jenis, id):
    barang = Barang.query.get_or_404(id)
    if request.method == 'POST':
        jumlah = int(request.form['jumlah'])
        
        if jenis == 'keluar':
            if jumlah > barang.stok:
                flash('Stok tidak mencukupi!', 'danger')
                return redirect(url_for('transaksi_barang', jenis='keluar', id=id))
            barang.stok -= jumlah
        elif jenis == 'masuk':
            barang.stok += jumlah
            
        transaksi_baru = Transaksi(jenis=jenis, barang_id=id, jumlah=jumlah, user_id=current_user.id)
        db.session.add(transaksi_baru)
        db.session.commit()
        
        flash(f'Barang berhasil {jenis}', 'success')
        return redirect(url_for('dashboard'))
    return render_template('keluar.html', barang=barang, jenis=jenis) # Kita gunakan template yang sama

@app.route('/hapus/<int:id>', methods=['POST'])
@admin_required
def hapus(id):
    barang = Barang.query.get_or_404(id)
    db.session.delete(barang)
    db.session.commit()
    flash('Barang berhasil dihapus', 'success')
    return redirect(url_for('dashboard'))

# --- TRANSAKSI LAINNYA ---
@app.route('/pesanan_pembelian', methods=['GET', 'POST'])
@login_required
def pesanan_pembelian():
    if request.method == 'POST':
        supplier = request.form.get('supplier')
        tanggal_str = request.form.get('tanggal')
        barang_ids = request.form.getlist('barang_id[]')
        jumlahs = request.form.getlist('jumlah[]')
        
        try:
            tgl = datetime.strptime(tanggal_str, '%Y-%m-%d')
        except:
            tgl = datetime.now()

        # Buat ringkasan items untuk disimpan (sederhana)
        items_summary = []
        for b_id, qty in zip(barang_ids, jumlahs):
            barang = Barang.query.get(b_id)
            if barang:
                items_summary.append(f"{barang.nama_barang} ({qty})")
        
        if items_summary:
            po = PurchaseOrder(supplier=supplier, tanggal=tgl, items_summary=", ".join(items_summary))
            db.session.add(po)
            db.session.commit()
            flash(f'Pesanan Pembelian ke {supplier} berhasil dibuat.', 'success')
        
        return redirect(url_for('pesanan_pembelian'))
    
    riwayat_po = PurchaseOrder.query.order_by(PurchaseOrder.tanggal.desc()).limit(10).all()
    barang_list = Barang.query.all()
    return render_template('pesanan_pembelian.html', barang_list=barang_list, riwayat_po=riwayat_po)

@app.route('/penerimaan', methods=['GET', 'POST'])
@login_required
def penerimaan():
    if request.method == 'POST':
        tanggal_str = request.form.get('tanggal')
        barang_ids = request.form.getlist('barang_id[]')
        jumlahs = request.form.getlist('jumlah[]')
        
        try:
            tgl = datetime.strptime(tanggal_str, '%Y-%m-%d')
        except:
            tgl = datetime.now()

        for b_id, qty in zip(barang_ids, jumlahs):
            if b_id and qty:
                barang = Barang.query.get(b_id)
                if barang:
                    jumlah_masuk = int(qty)
                    barang.stok += jumlah_masuk
                    transaksi = Transaksi(jenis='masuk', barang_id=barang.id, jumlah=jumlah_masuk, user_id=current_user.id, tanggal=tgl)
                    db.session.add(transaksi)
        
        db.session.commit()
        flash('Penerimaan barang berhasil dicatat dan stok bertambah', 'success')
        return redirect(url_for('dashboard'))
    
    barang_list = Barang.query.all()
    return render_template('penerimaan.html', barang_list=barang_list)

@app.route('/pesanan_kembali', methods=['GET', 'POST'])
@login_required
def pesanan_kembali():
    if request.method == 'POST':
        pelanggan = request.form.get('pelanggan')
        tanggal_str = request.form.get('tanggal')
        barang_ids = request.form.getlist('barang_id[]')
        jumlahs = request.form.getlist('jumlah[]')
        
        try:
            tgl = datetime.strptime(tanggal_str, '%Y-%m-%d')
        except:
            tgl = datetime.now()

        for b_id, qty in zip(barang_ids, jumlahs):
            if b_id and qty:
                bo = Backorder(pelanggan=pelanggan, barang_id=b_id, jumlah=int(qty), tanggal=tgl, status='pending')
                db.session.add(bo)
        
        db.session.commit()
        flash(f'Pesanan Kembali (Backorder) untuk pelanggan {pelanggan} berhasil dicatat.', 'success')
        return redirect(url_for('pesanan_kembali'))
    
    # Tampilkan daftar backorder yang statusnya pending
    backorders = Backorder.query.filter_by(status='pending').order_by(Backorder.tanggal.asc()).all()
    barang_list = Barang.query.all()
    return render_template('pesanan_kembali.html', barang_list=barang_list, backorders=backorders)

@app.route('/proses_backorder/<int:id>', methods=['POST'])
@login_required
def proses_backorder(id):
    bo = Backorder.query.get_or_404(id)
    barang = Barang.query.get(bo.barang_id)
    
    if barang.stok >= bo.jumlah:
        # Kurangi stok
        barang.stok -= bo.jumlah
        # Catat transaksi keluar
        transaksi = Transaksi(jenis='keluar', barang_id=barang.id, jumlah=bo.jumlah, user_id=current_user.id, tanggal=datetime.now())
        db.session.add(transaksi)
        # Update status backorder
        bo.status = 'selesai'
        db.session.commit()
        flash('Backorder berhasil diproses. Stok dikurangi dan transaksi tercatat.', 'success')
    else:
        flash(f'Stok tidak cukup! Butuh {bo.jumlah}, tersedia {barang.stok}.', 'danger')
        
    return redirect(url_for('pesanan_kembali'))

@app.route('/daftar_penjualan')
@login_required
def daftar_penjualan():
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    
    # Filter transaksi jenis 'keluar' (Penjualan)
    query = Transaksi.query.filter_by(jenis='keluar')
    
    if start_date:
        query = query.filter(Transaksi.tanggal >= start_date)
    if end_date:
        query = query.filter(Transaksi.tanggal <= end_date + ' 23:59:59')
        
    penjualan = query.order_by(Transaksi.tanggal.desc()).all()
    return render_template('daftar_penjualan.html', penjualan=penjualan)

@app.route('/daftar_return', methods=['GET', 'POST'])
@login_required
def daftar_return():
    if request.method == 'POST':
        barang_id = request.form.get('barang_id')
        jumlah = int(request.form.get('jumlah'))
        
        barang = Barang.query.get(barang_id)
        if barang:
            barang.stok += jumlah # Return menambah stok kembali
            transaksi_baru = Transaksi(jenis='return', barang_id=barang_id, jumlah=jumlah, user_id=current_user.id)
            db.session.add(transaksi_baru)
            db.session.commit()
            flash('Pengembalian barang berhasil dicatat', 'success')
        return redirect(url_for('daftar_return'))
    
    returns = Transaksi.query.filter_by(jenis='return').order_by(Transaksi.tanggal.desc()).all()
    barang_list = Barang.query.all()
    return render_template('daftar_return.html', returns=returns, barang_list=barang_list)

# --- CRUD KATEGORI (Admin Only) ---
@app.route('/kategori', methods=['GET', 'POST'])
@admin_required
def kelola_kategori():
    if request.method == 'POST':
        nama = request.form['nama']
        if Kategori.query.filter_by(nama=nama).first():
            flash('Kategori sudah ada', 'danger')
        else:
            db.session.add(Kategori(nama=nama))
            db.session.commit()
            flash('Kategori ditambahkan', 'success')
        return redirect(url_for('kelola_kategori'))
    kategori_list = Kategori.query.all()
    return render_template('kategori.html', kategori_list=kategori_list)

@app.route('/hapus_kategori/<int:id>', methods=['POST'])
@admin_required
def hapus_kategori(id):
    kat = Kategori.query.get_or_404(id)
    db.session.delete(kat)
    db.session.commit()
    flash('Kategori dihapus', 'success')
    return redirect(url_for('kelola_kategori'))

# --- CRUD USER (Admin Only) ---
@app.route('/users', methods=['GET', 'POST'])
@admin_required
def kelola_users():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        role = request.form['role']
        
        if User.query.filter_by(username=username).first():
            flash('Username sudah digunakan', 'danger')
        else:
            new_user = User(username=username, password=generate_password_hash(password), role=role)
            db.session.add(new_user)
            db.session.commit()
            flash('User berhasil dibuat', 'success')
        return redirect(url_for('kelola_users'))
    users = User.query.all()
    return render_template('users.html', users=users)

@app.route('/hapus_user/<int:id>', methods=['POST'])
@admin_required
def hapus_user(id):
    if id == current_user.id:
        flash('Tidak bisa menghapus diri sendiri', 'danger')
        return redirect(url_for('kelola_users'))
    user = User.query.get_or_404(id)
    db.session.delete(user)
    db.session.commit()
    flash('User dihapus', 'success')
    return redirect(url_for('kelola_users'))

@app.route('/export_csv')
@admin_required
def export_csv():
    si = io.StringIO()
    cw = csv.writer(si)
    cw.writerow(['ID', 'Nama Barang', 'Kategori', 'Stok', 'Harga', 'Total Aset'])
    
    barang_list = Barang.query.all()
    for b in barang_list:
        kategori = b.kategori_ref.nama if b.kategori_ref else '-'
        cw.writerow([b.id, b.nama_barang, kategori, b.stok, b.harga, b.stok * b.harga])
        
    output = Response(si.getvalue())
    output.headers["Content-Disposition"] = "attachment; filename=laporan_stok.csv"
    output.headers["Content-type"] = "text/csv"
    return output

with app.app_context():
    # Cek dan buat database MySQL secara otomatis jika belum ada
    if 'mysql' in app.config['SQLALCHEMY_DATABASE_URI']:
        try:
            uri = app.config['SQLALCHEMY_DATABASE_URI']
            # Pisahkan nama database dari URI untuk koneksi ke server utama
            server_uri = uri.rsplit('/', 1)[0]
            db_name = uri.rsplit('/', 1)[-1].split('?')[0]
            
            engine = sqlalchemy.create_engine(server_uri, isolation_level="AUTOCOMMIT")
            with engine.connect() as conn:
                conn.execute(sqlalchemy.text(f"CREATE DATABASE IF NOT EXISTS {db_name}"))
            engine.dispose()
        except Exception as e:
            print(f"Info: Gagal pengecekan otomatis database: {e}")

    db.create_all()
    
    # 1. Buat Kategori Default
    for nama in ['Elektronik', 'Perabotan']:
        if not Kategori.query.filter_by(nama=nama).first():
            db.session.add(Kategori(nama=nama))
    db.session.commit()

    # 2. Buat User Admin
    if not User.query.filter_by(username='admin').first():
        admin = User(username='admin', password=generate_password_hash('1234'), role='admin')
        db.session.add(admin)

    # 3. Buat User Staff
    if not User.query.filter_by(username='staff').first():
        staff = User(username='staff', password=generate_password_hash('1234'), role='staff')
        db.session.add(staff)
        
    db.session.commit()

if __name__ == '__main__':
    app.run(debug=True)
