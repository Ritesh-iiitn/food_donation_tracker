from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from flask_mysqldb import MySQL
import MySQLdb.cursors
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import os
from functools import wraps

app = Flask(__name__)
app.secret_key = os.environ.get('FLASK_SECRET', 'replace_with_a_secret')

# ---------- MySQL config - UPDATE these ----------
app.config['MYSQL_HOST'] = 'localhost'
app.config['MYSQL_USER'] = 'root'
app.config['MYSQL_PASSWORD'] = ''         # <-- set your MySQL root/password here
app.config['MYSQL_DB'] = 'food_donation_tracker'
# ------------------------------------------------

mysql = MySQL(app)

# ------------------ Public Routes ------------------
@app.route('/')
def index():
    return render_template('public/index.html')

@app.route('/about')
def about():
    return render_template('public/about.html')

@app.route('/partners')
def partners():
    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    try:
        cur.execute("SELECT id, name, address, phone, created_at FROM users WHERE user_type='ngo'")
        ngos = cur.fetchall()
    finally:
        cur.close()
    return render_template('public/partners.html', ngos=ngos)

@app.route('/contact')
def contact():
    return render_template('public/contact.html')

@app.route('/statistics')
def statistics():
    # Public statistics: total donations, top donors & top ngos
    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    try:
        cur.execute("SELECT status, COUNT(*) AS cnt FROM donations GROUP BY status")
        status_summary = cur.fetchall()

        cur.execute("""SELECT u.id, u.name, COUNT(d.id) AS donated_count
                       FROM users u LEFT JOIN donations d ON u.id = d.donor_id
                       WHERE u.user_type='donor'
                       GROUP BY u.id
                       ORDER BY donated_count DESC
                       LIMIT 10""")
        top_donors = cur.fetchall()

        cur.execute("""SELECT u.id, u.name, COUNT(r.id) AS received_count
                       FROM users u LEFT JOIN requests r ON u.id = r.ngo_id
                       WHERE u.user_type='ngo'
                       GROUP BY u.id
                       ORDER BY received_count DESC
                       LIMIT 10""")
        top_ngos = cur.fetchall()
    finally:
        cur.close()

    return render_template('public/statistics.html',
                           status_summary=status_summary,
                           top_donors=top_donors,
                           top_ngos=top_ngos)

# ------------------ Authentication ------------------
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        user_type = request.form.get('user_type', 'donor')
        address = request.form.get('address', '')
        phone = request.form.get('phone', '')

        if not name or not email or not password:
            flash('Please provide name, email and password.', 'warning')
            return redirect(url_for('register'))

        hashed = generate_password_hash(password, method='pbkdf2:sha256')

        cur = mysql.connection.cursor()
        try:
            cur.execute(
                "INSERT INTO users (name,email,password,user_type,address,phone) VALUES (%s,%s,%s,%s,%s,%s)",
                (name, email, hashed, user_type, address, phone)
            )
            mysql.connection.commit()
            flash('Registration successful. Please login.', 'success')
            return redirect(url_for('login'))
        except Exception as e:
            mysql.connection.rollback()
            flash('Error: ' + str(e), 'danger')
            return redirect(url_for('register'))
        finally:
            cur.close()
    return render_template('public/register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
        try:
            cur.execute("SELECT * FROM users WHERE email=%s", (email,))
            user = cur.fetchone()
        finally:
            cur.close()

        if user and check_password_hash(user['password'], password):
            session['user_id'] = user['id']
            session['name'] = user['name']
            session['user_type'] = user['user_type']
            flash('Logged in successfully', 'success')
            if user['user_type'] == 'donor':
                return redirect(url_for('donor_dashboard'))
            elif user['user_type'] == 'ngo':
                return redirect(url_for('ngo_dashboard'))
            else:
                return redirect(url_for('admin_dashboard'))
        else:
            flash('Invalid credentials', 'danger')
            return redirect(url_for('login'))
    return render_template('public/login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out', 'info')
    return redirect(url_for('index'))

# ------------------ Login required decorator ------------------
def login_required(role=None):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if 'user_id' not in session:
                flash('Please login first', 'warning')
                return redirect(url_for('login'))
            if role and session.get('user_type') != role:
                flash('Access denied', 'danger')
                return redirect(url_for('index'))
            return fn(*args, **kwargs)
        return wrapper
    return decorator

# ------------------ Donor Routes ------------------
@app.route('/donor/dashboard')
@login_required('donor')
def donor_dashboard():
    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    try:
        cur.execute("SELECT * FROM donations WHERE donor_id=%s ORDER BY created_at DESC", (session['user_id'],))
        donations = cur.fetchall()
    finally:
        cur.close()
    return render_template('donor/donor_dashboard.html', donations=donations)

@app.route('/donor/add', methods=['GET', 'POST'])
@login_required('donor')
def add_donation():
    if request.method == 'POST':
        food_name = request.form.get('food_name')
        food_quantity = int(request.form.get('food_quantity') or 1)
        quantity_unit = request.form.get('quantity_unit') or 'plates'
        location = request.form.get('location')
        expiry_time = request.form.get('expiry_time') or None
        if expiry_time:
            try:
                expiry_time = datetime.fromisoformat(expiry_time)
            except:
                expiry_time = None

        cur = mysql.connection.cursor()
        try:
            cur.execute("""INSERT INTO donations (donor_id, food_name, food_quantity, quantity_unit, location, expiry_time)
                           VALUES (%s,%s,%s,%s,%s,%s)""",
                        (session['user_id'], food_name, food_quantity, quantity_unit, location, expiry_time))
            mysql.connection.commit()
        finally:
            cur.close()
        flash('Donation posted successfully!', 'success')
        return redirect(url_for('donor_dashboard'))
    return render_template('donor/add_donation.html')

@app.route('/donor/mydonations')
@login_required('donor')
def my_donations():
    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    try:
        cur.execute("SELECT * FROM donations WHERE donor_id=%s ORDER BY created_at DESC", (session['user_id'],))
        donations = cur.fetchall()
    finally:
        cur.close()
    return render_template('donor/my_donations.html', donations=donations)

# ------------------ NGO Routes ------------------
@app.route('/ngo_dashboard', methods=['GET', 'POST'])
@login_required('ngo')
def ngo_dashboard():
    user_id = session['user_id']
    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    # 🧮 Fetch request statistics for this NGO
    cur.execute("""
        SELECT 
            SUM(CASE WHEN status='completed' THEN 1 ELSE 0 END) AS completed,
            SUM(CASE WHEN status='pending' THEN 1 ELSE 0 END) AS pending,
            COUNT(*) AS total
        FROM requests
        WHERE ngo_id = %s
    """, (user_id,))
    stats = cur.fetchone() or {'completed': 0, 'pending': 0, 'total': 0}

    # 📋 Fetch all requests for this NGO
    cur.execute("""
        SELECT r.id AS req_id, d.food_name, d.location,
               u.name AS donor_name, r.status AS req_status, r.request_time
        FROM requests r
        JOIN donations d ON r.donation_id = d.id
        JOIN users u ON d.donor_id = u.id
        WHERE r.ngo_id = %s
        ORDER BY r.request_time DESC
    """, (user_id,))
    requests = cur.fetchall()

    # 📝 Handle feedback submission
    if request.method == 'POST':
        message = request.form.get('message', '').strip()
        rating = request.form.get('rating', '').strip()

        if message and rating:
            try:
                cur.execute(
                    "INSERT INTO feedback (user_id, message, rating) VALUES (%s, %s, %s)",
                    (user_id, message, rating)
                )
                mysql.connection.commit()
                flash("✅ Thank you for your feedback!", "success")
            except Exception as e:
                mysql.connection.rollback()
                flash("⚠️ Error submitting feedback: " + str(e), "danger")
        else:
            flash("Please fill in all feedback fields.", "warning")

        cur.close()
        return redirect(url_for('ngo_dashboard'))

    cur.close()
    return render_template('ngo/ngo_dashboard.html', stats=stats, requests=requests)



# ---------- NGO Feedback Route ----------


@app.route('/ngo/available')
@login_required('ngo')
def available_donations():
    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    try:
        cur.execute("""SELECT d.*, u.name AS donor_name FROM donations d
                       JOIN users u ON d.donor_id = u.id
                       WHERE d.status='available' ORDER BY d.created_at DESC""")
        donations = cur.fetchall()
    finally:
        cur.close()
    return render_template('ngo/available_donations.html', donations=donations)

@app.route('/ngo/request/<int:donation_id>', methods=['POST','GET'])
@login_required('ngo')
def request_donation(donation_id):
    cur = mysql.connection.cursor()
    try:
        # Create request and update donation status to requested
        cur.execute("INSERT INTO requests (donation_id, ngo_id, status) VALUES (%s,%s,'pending')",
                    (donation_id, session['user_id']))
        cur.execute("UPDATE donations SET status='requested' WHERE id=%s", (donation_id,))
        mysql.connection.commit()
    finally:
        cur.close()
    flash('Request sent for donation', 'info')
    return redirect(url_for('available_donations'))

@app.route('/ngo/myrequests')
@login_required('ngo')
def my_requests():
    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    try:
        cur.execute("""SELECT r.*, d.food_name, d.location, u.name AS donor_name
                       FROM requests r JOIN donations d ON r.donation_id=d.id
                       JOIN users u ON d.donor_id = u.id
                       WHERE r.ngo_id=%s ORDER BY r.request_time DESC""", (session['user_id'],))
        rs = cur.fetchall()
    finally:
        cur.close()
    return render_template('ngo/my_requests.html', requests=rs)

# ------------------ Admin Routes (basic) ------------------
# ------------------ Admin Routes ------------------
@app.route('/admin/dashboard')
@login_required('admin')
def admin_dashboard():
    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    try:
        # Fetch system-level statistics
        cur.execute("""
            SELECT 
                (SELECT COUNT(*) FROM users WHERE user_type='donor') AS total_donors,
                (SELECT COUNT(*) FROM users WHERE user_type='ngo') AS total_ngos,
                (SELECT COUNT(*) FROM users WHERE user_type='admin') AS total_admins,
                (SELECT COUNT(*) FROM donations) AS total_donations,
                (SELECT COUNT(*) FROM requests) AS total_requests
        """)
        stats = cur.fetchone()

        # Fetch all donors
        cur.execute("SELECT id, name, email, address, phone, created_at FROM users WHERE user_type='donor'")
        donors = cur.fetchall()

        # Fetch all NGOs
        cur.execute("SELECT id, name, email, address, phone, created_at FROM users WHERE user_type='ngo'")
        ngos = cur.fetchall()

        # Fetch latest donations and requests
        cur.execute("""
            SELECT d.id, u.name AS donor_name, d.food_name, d.status, d.created_at
            FROM donations d
            JOIN users u ON d.donor_id = u.id
            ORDER BY d.created_at DESC LIMIT 10
        """)
        donations = cur.fetchall()

        cur.execute("""
            SELECT r.id, u.name AS ngo_name, r.status, r.request_time
            FROM requests r
            JOIN users u ON r.ngo_id = u.id
            ORDER BY r.request_time DESC LIMIT 10
        """)
        requests = cur.fetchall()

    finally:
        cur.close()

    return render_template(
        'admin/admin_dashboard.html',
        stats=stats,
        donors=donors,
        ngos=ngos,
        donations=donations,
        requests=requests
    )


# ------------------ A few utility routes ------------------
@app.route('/claim/complete/<int:request_id>', methods=['POST'])
@login_required('ngo')
def complete_claim(request_id):
    cur = mysql.connection.cursor()
    try:
        # mark request completed and donation completed
        cur.execute("UPDATE requests SET status='completed' WHERE id=%s", (request_id,))
        cur.execute("""UPDATE donations d JOIN requests r ON d.id=r.donation_id
                       SET d.status='completed' WHERE r.id=%s""", (request_id,))
        mysql.connection.commit()
    finally:
        cur.close()

    flash('Marked as completed', 'success')
    return redirect(url_for('my_requests'))

# ------------------ Stats API (JSON) ------------------
@app.route('/api/stats')
def api_stats():
    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    try:
        cur.execute("SELECT status, COUNT(*) AS cnt FROM donations GROUP BY status")
        status = cur.fetchall()
    finally:
        cur.close()
    return jsonify(status)


@app.route('/create_admin')
def create_admin():
    from werkzeug.security import generate_password_hash
    cur = mysql.connection.cursor()
    try:
        hashed = generate_password_hash('admin123', method='pbkdf2:sha256')
        cur.execute("""
            INSERT INTO users (name, email, password, user_type)
            VALUES (%s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE user_type='admin', password=%s
        """, ('Admin', 'admin@tracker.com', hashed, 'admin', hashed))
        mysql.connection.commit()
    finally:
        cur.close()
    return "✅ Admin account created!<br>Email: <b>admin@tracker.com</b><br>Password: <b>admin123</b>"


# ------------------ Error handler ------------------
@app.errorhandler(404)
def page_not_found(e):
    return render_template('public/404.html'), 404

if __name__ == '__main__':
    app.run(debug=True)
