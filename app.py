import sqlite3
import os
from datetime import datetime, date, timedelta
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, g
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'bar-wine-storage-secret-key-change-this')

DATABASE = 'wine_storage.db'

VENUES = ["B ööm", "Space", "Upper House", "Halo", "33", "Aoao", "Faye", "Versus", "其他"]

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def init_db():
    with app.app_context():
        db = get_db()
        # Only create tables if they don't exist (safer for redeploys)
        db.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                display_name TEXT NOT NULL,
                is_admin INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        db.execute('''
            CREATE TABLE IF NOT EXISTS wine_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guest_name TEXT NOT NULL,
                guest_phone TEXT,
                venue TEXT NOT NULL,
                wine_type TEXT NOT NULL,
                quantity TEXT NOT NULL,
                storage_date DATE NOT NULL,
                notes TEXT,
                pr_id INTEGER NOT NULL,
                consumption_count INTEGER DEFAULT 0,
                first_consumption_date DATE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (pr_id) REFERENCES users (id)
            )
        ''')
      # Force set Pan as the only admin
        db.execute('DELETE FROM users WHERE username IN (?, ?)', ('admin', 'pan'))
        db.execute(
            'INSERT INTO users (username, password_hash, display_name, is_admin) VALUES (?, ?, ?, ?)',
            ('pan', generate_password_hash('pan032134'), 'Pan', 1)
        )
        db.commit()

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session or not session.get('is_admin'):
            flash('需要管理員權限', 'danger')
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated_function

def get_record_status(record):
    """Return status dict for a record: expiry, warning, consumption status"""
    today = date.today()
    storage = datetime.strptime(record['storage_date'], '%Y-%m-%d').date()
    expiry = storage + timedelta(days=90)
    days_left = (expiry - today).days
    days_stored = (today - storage).days
    
    status = {
        'expiry_date': expiry.isoformat(),
        'days_left': days_left,
        'is_expired': today > expiry,
        'is_warning': False,
        'warning_text': '',
        'row_class': '',
        'badge': '',
        'badge_class': 'bg-secondary'
    }
    
    if status['is_expired']:
        status['row_class'] = 'table-danger'
        status['badge'] = '已過期'
        status['badge_class'] = 'bg-danger'
        status['warning_text'] = '已過期'
    elif days_stored >= 60 or days_left <= 7:
        status['is_warning'] = True
        status['row_class'] = 'table-warning'
        if days_left <= 7 and days_left > 0:
            status['badge'] = f'最後 {days_left} 日'
            status['badge_class'] = 'bg-danger'
            status['warning_text'] = f'最後 {days_left} 日到期'
        elif days_stored >= 60:
            status['badge'] = '已存2個月'
            status['badge_class'] = 'bg-warning text-dark'
            status['warning_text'] = '已存超過2個月，請提醒客人'
        else:
            status['badge'] = '即將到期'
            status['badge_class'] = 'bg-warning text-dark'
    
    # Consumption status
    cc = record['consumption_count'] or 0
    if cc == 0:
        status['consumption_text'] = '未開始消費'
        status['consumption_class'] = 'text-muted'
    elif cc <= 3:
        remaining_visits = 3 - cc
        status['consumption_text'] = f'第 {cc} 次消費（尚可 {remaining_visits} 次）'
        status['consumption_class'] = 'text-primary' if remaining_visits > 0 else 'text-success'
    else:
        status['consumption_text'] = f'已消費 {cc} 次（超過3次限制）'
        status['consumption_class'] = 'text-danger'
    
    return status

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']
        db = get_db()
        user = db.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()
        if user and check_password_hash(user['password_hash'], password):
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['display_name'] = user['display_name']
            session['is_admin'] = bool(user['is_admin'])
            flash('登入成功！', 'success')
            return redirect(url_for('dashboard'))
        else:
            flash('用戶名或密碼錯誤', 'danger')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('已登出', 'info')
    return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    db = get_db()
    search = request.args.get('search', '').strip()
    venue_filter = request.args.get('venue', '').strip()
    is_admin = session.get('is_admin', False)
    
    query = '''
        SELECT wr.*, u.display_name as pr_name
        FROM wine_records wr
        JOIN users u ON wr.pr_id = u.id
        WHERE 1=1
    '''
    params = []
    
    # 普通公關只睇自己的紀錄，管理員睇全部
    if not is_admin:
        query += ' AND wr.pr_id = ?'
        params.append(session['user_id'])
    
    if search:
        query += ' AND (wr.guest_name LIKE ? OR wr.guest_phone LIKE ?)'
        params.extend([f'%{search}%', f'%{search}%'])
    if venue_filter:
        query += ' AND wr.venue = ?'
        params.append(venue_filter)
    
    query += ' ORDER BY wr.storage_date DESC, wr.created_at DESC'
    records = db.execute(query, params).fetchall()
    
    # Enrich with status
    enriched = []
    alerts = []
    for r in records:
        s = get_record_status(r)
        item = dict(r)
        item.update(s)
        enriched.append(item)
        if s['is_expired'] or s['is_warning']:
            alerts.append(item)
    
    return render_template('dashboard.html', 
                           records=enriched, 
                           alerts=alerts,
                           search=search, 
                           venue_filter=venue_filter,
                           venues=VENUES,
                           is_admin=is_admin)

@app.route('/add', methods=['GET', 'POST'])
@login_required
def add_record():
    if request.method == 'POST':
        guest_name = request.form['guest_name'].strip()
        guest_phone = request.form.get('guest_phone', '').strip()
        venue = request.form['venue'].strip()
        wine_type = request.form['wine_type'].strip()
        quantity = request.form['quantity'].strip()
        storage_date = request.form['storage_date']
        notes = request.form.get('notes', '').strip()
        
        if not guest_name or not venue or not wine_type or not quantity or not storage_date:
            flash('請填寫必填欄位', 'danger')
            return redirect(url_for('add_record'))
        
        db = get_db()
        db.execute('''
            INSERT INTO wine_records 
            (guest_name, guest_phone, venue, wine_type, quantity, storage_date, notes, pr_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (guest_name, guest_phone, venue, wine_type, quantity, storage_date, notes, session['user_id']))
        db.commit()
        flash('存酒紀錄已新增！', 'success')
        return redirect(url_for('dashboard'))
    
    today = datetime.now().strftime('%Y-%m-%d')
    return render_template('add_record.html', today=today, venues=VENUES)

@app.route('/edit/<int:record_id>', methods=['GET', 'POST'])
@login_required
def edit_record(record_id):
    db = get_db()
    record = db.execute('SELECT * FROM wine_records WHERE id = ?', (record_id,)).fetchone()
    if not record:
        flash('找不到紀錄', 'danger')
        return redirect(url_for('dashboard'))
    
    # 普通公關只能改自己的
    if not session.get('is_admin') and record['pr_id'] != session['user_id']:
        flash('你只能編輯自己的紀錄', 'danger')
        return redirect(url_for('dashboard'))
    
    if request.method == 'POST':
        guest_name = request.form['guest_name'].strip()
        guest_phone = request.form.get('guest_phone', '').strip()
        venue = request.form['venue'].strip()
        wine_type = request.form['wine_type'].strip()
        quantity = request.form['quantity'].strip()
        storage_date = request.form['storage_date']
        notes = request.form.get('notes', '').strip()
        consumption_count = int(request.form.get('consumption_count', 0) or 0)
        first_consumption_date = request.form.get('first_consumption_date') or None
        
        db.execute('''
            UPDATE wine_records
            SET guest_name=?, guest_phone=?, venue=?, wine_type=?, quantity=?, 
                storage_date=?, notes=?, consumption_count=?, first_consumption_date=?,
                updated_at=CURRENT_TIMESTAMP
            WHERE id=?
        ''', (guest_name, guest_phone, venue, wine_type, quantity, storage_date, notes,
              consumption_count, first_consumption_date, record_id))
        db.commit()
        flash('紀錄已更新', 'success')
        return redirect(url_for('dashboard'))
    
    return render_template('edit_record.html', record=record, venues=VENUES)

@app.route('/consume/<int:record_id>', methods=['POST'])
@login_required
def consume(record_id):
    """Quick action: guest came to drink, increment count and optionally update quantity"""
    db = get_db()
    record = db.execute('SELECT * FROM wine_records WHERE id = ?', (record_id,)).fetchone()
    if not record:
        flash('找不到紀錄', 'danger')
        return redirect(url_for('dashboard'))
    
    # 普通公關只能操作自己的
    if not session.get('is_admin') and record['pr_id'] != session['user_id']:
        flash('你只能操作自己的紀錄', 'danger')
        return redirect(url_for('dashboard'))
    
    new_qty = request.form.get('new_quantity', '').strip()
    if not new_qty:
        new_qty = record['quantity']
    
    cc = (record['consumption_count'] or 0) + 1
    first_date = record['first_consumption_date']
    if not first_date:
        first_date = date.today().isoformat()
    
    db.execute('''
        UPDATE wine_records
        SET quantity=?, consumption_count=?, first_consumption_date=?, updated_at=CURRENT_TIMESTAMP
        WHERE id=?
    ''', (new_qty, cc, first_date, record_id))
    db.commit()
    flash(f'已記錄第 {cc} 次消費', 'success')
    return redirect(url_for('dashboard'))

@app.route('/delete/<int:record_id>', methods=['POST'])
@login_required
def delete_record(record_id):
    db = get_db()
    record = db.execute('SELECT * FROM wine_records WHERE id = ?', (record_id,)).fetchone()
    if not record:
        flash('找不到紀錄', 'danger')
        return redirect(url_for('dashboard'))
    
    # 普通公關只能刪自己的
    if not session.get('is_admin') and record['pr_id'] != session['user_id']:
        flash('你只能刪除自己的紀錄', 'danger')
        return redirect(url_for('dashboard'))
    
    db.execute('DELETE FROM wine_records WHERE id = ?', (record_id,))
    db.commit()
    flash('紀錄已刪除', 'info')
    return redirect(url_for('dashboard'))

# ===== Admin: User Management =====
@app.route('/admin/users')
@admin_required
def admin_users():
    db = get_db()
    users = db.execute('SELECT id, username, display_name, is_admin, created_at FROM users ORDER BY id').fetchall()
    return render_template('admin_users.html', users=users)

@app.route('/admin/users/add', methods=['GET', 'POST'])
@admin_required
def admin_add_user():
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']
        display_name = request.form['display_name'].strip()
        if not username or not password or not display_name:
            flash('請填寫所有欄位', 'danger')
            return redirect(url_for('admin_add_user'))
        db = get_db()
        try:
            db.execute(
                'INSERT INTO users (username, password_hash, display_name, is_admin) VALUES (?, ?, ?, 0)',
                (username, generate_password_hash(password), display_name)
            )
            db.commit()
            flash(f'已新增公關帳號：{display_name}', 'success')
            return redirect(url_for('admin_users'))
        except sqlite3.IntegrityError:
            flash('用戶名已被使用', 'danger')
    return render_template('admin_add_user.html')

@app.route('/admin/users/delete/<int:user_id>', methods=['POST'])
@admin_required
def admin_delete_user(user_id):
    if user_id == session['user_id']:
        flash('不能刪除自己', 'danger')
        return redirect(url_for('admin_users'))
    db = get_db()
    db.execute('DELETE FROM users WHERE id = ? AND is_admin = 0', (user_id,))
    db.commit()
    flash('已刪除帳號', 'info')
    return redirect(url_for('admin_users'))

@app.route('/change-password', methods=['GET', 'POST'])
@login_required
def change_password():
    if request.method == 'POST':
        old_password = request.form['old_password']
        new_password = request.form['new_password']
        confirm = request.form['confirm']
        
        if new_password != confirm:
            flash('新密碼不一致', 'danger')
            return redirect(url_for('change_password'))
        
        db = get_db()
        user = db.execute('SELECT * FROM users WHERE id = ?', (session['user_id'],)).fetchone()
        if not check_password_hash(user['password_hash'], old_password):
            flash('舊密碼錯誤', 'danger')
            return redirect(url_for('change_password'))
        
        db.execute('UPDATE users SET password_hash = ? WHERE id = ?',
                   (generate_password_hash(new_password), session['user_id']))
        db.commit()
        flash('密碼已更新', 'success')
        return redirect(url_for('dashboard'))
    
    return render_template('change_password.html')
    import csv
from io import StringIO
from flask import Response

@app.route('/admin/export')
@admin_required
def export_records():
    db = get_db()
    records = db.execute('''
        SELECT wr.id, wr.guest_name, wr.guest_phone, wr.venue, wr.wine_type, 
               wr.quantity, wr.storage_date, wr.notes, wr.consumption_count,
               wr.first_consumption_date, u.display_name as pr_name, wr.created_at
        FROM wine_records wr
        JOIN users u ON wr.pr_id = u.id
        ORDER BY wr.storage_date DESC
    ''').fetchall()
    
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(['ID', '客人姓名', '電話', '夜店', '酒類', '數量', '存入日期', '備註', '消費次數', '第一次消費日期', '紀錄人', '建立時間'])
    
    for r in records:
        writer.writerow([
            r['id'], r['guest_name'], r['guest_phone'] or '', r['venue'],
            r['wine_type'], r['quantity'], r['storage_date'], r['notes'] or '',
            r['consumption_count'] or 0, r['first_consumption_date'] or '',
            r['pr_name'], r['created_at']
        ])
    
    output.seek(0)
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename=wine_records.csv'}
    )
if __name__ == '__main__':
    init_db()
    port = int(os.environ.get('PORT', 5000))
    debug = os.environ.get('FLASK_DEBUG', 'False').lower() == 'true'
    app.run(host='0.0.0.0', port=port, debug=debug)
