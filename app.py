from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, abort
from flask_bcrypt import Bcrypt
from flask_mail import Mail, Message
import mysql.connector
from mysql.connector import Error, pooling
from datetime import datetime, timedelta
import os
import uuid
import random
import string
from functools import wraps
from werkzeug.utils import secure_filename
from config import Config

app = Flask(__name__)
app.config.from_object(Config)
bcrypt = Bcrypt(app)
mail = Mail(app)

# Database connection pool setup
connection_pool = None

def init_db_pool():
    global connection_pool
    connection_pool = pooling.MySQLConnectionPool(
        pool_name="mss_pool",
        pool_size=10,
        pool_reset_session=True,
        host=app.config['DB_HOST'],
        user=app.config['DB_USER'],
        password=app.config['DB_PASSWORD'],
        database=app.config['DB_NAME'],
        autocommit=False
    )

def get_db_connection():
    if connection_pool is None:
        init_db_pool()
    return connection_pool.get_connection()

# UPLOAD FOLDER CONFIG
app.config['UPLOAD_FOLDER'] = os.path.join('static', 'uploads')
app.config['ALLOWED_EXTENSIONS'] = {'png', 'jpg', 'jpeg', 'gif', 'pdf', 'doc', 'docx'}
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB limit
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# Helper functions
def send_email(to, subject, template_name, **kwargs):
    msg = Message(
        subject,
        recipients=[to],
        html=render_template(template_name, **kwargs),
        sender=app.config['MAIL_DEFAULT_SENDER']
    )
    try:
        mail.send(msg)
        app.logger.info(f"Email sent to {to} for subject: {subject}")
    except Exception as e:
        app.logger.error(f"Failed to send email to {to}: {str(e)}", exc_info=True)

def humanize_time(dt):
    now = datetime.now()
    diff = now - dt
    if diff.days > 365:
        return f"{diff.days // 365} years ago"
    if diff.days > 30:
        return f"{diff.days // 30} months ago"
    if diff.days > 0:
        return f"{diff.days} days ago"
    if diff.seconds > 3600:
        return f"{diff.seconds // 3600} hours ago"
    if diff.seconds > 60:
        return f"{diff.seconds // 60} minutes ago"
    return "Just now"

app.jinja_env.filters['humanize'] = humanize_time

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']

def generate_otp():
    return ''.join(random.choices(string.digits, k=6))

# Authentication Routes
@app.route('/')
def home():
    if 'user_id' in session:
        role = session['role']
        if role == 'student':
            return redirect(url_for('student_dashboard'))
        elif role == 'mentor':
            return redirect(url_for('mentor_dashboard'))
        elif role == 'hod':
            return redirect(url_for('hod_dashboard'))
    return redirect(url_for('login'))

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        session['signup_data'] = {
            'username': request.form['username'],
            'email': request.form['email'],
            'password': request.form['password'],
            'role': request.form['role']
        }
        if session['signup_data']['password'] != request.form['confirm_password']:
            flash('Passwords do not match', 'danger')
            return redirect(url_for('signup'))
        connection = get_db_connection()
        if connection:
            try:
                cursor = connection.cursor(dictionary=True)
                cursor.execute("SELECT id FROM users WHERE username = %s OR email = %s", (session['signup_data']['username'], session['signup_data']['email']))
                if cursor.fetchone():
                    flash('Username or email already exists', 'danger')
                    return redirect(url_for('signup'))
            except Exception as e:
                flash(f'Database error: {str(e)}', 'danger')
                return redirect(url_for('signup'))
            finally:
                cursor.close()
                connection.close()
        otp = generate_otp()
        session['otp_code'] = otp
        session['otp_expires'] = (datetime.now() + timedelta(minutes=5)).strftime('%Y-%m-%d %H:%M:%S')
        send_email(
            session['signup_data']['email'],
            "Verify Your Email for Account Creation",
            "emails/otp_template.html",
            otp=otp,
            username=session['signup_data']['username']
        )
        flash('A verification code has been sent to your email. Please enter it to complete your registration.', 'info')
        return redirect(url_for('confirm_signup_otp'))
    return render_template('auth/signup.html')

@app.route('/confirm-signup-otp', methods=['GET', 'POST'])
def confirm_signup_otp():
    if 'signup_data' not in session:
        flash('Your session expired or is invalid. Please start again.', 'danger')
        return redirect(url_for('signup'))
    if request.method == 'POST':
        otp_submitted = request.form.get('otp')
        if 'otp_code' not in session or 'otp_expires' not in session:
            flash('Verification session expired. Please resend OTP.', 'danger')
            return redirect(url_for('signup'))
        if otp_submitted != session['otp_code']:
            flash('Invalid verification code.', 'danger')
        elif datetime.now() > datetime.strptime(session['otp_expires'], '%Y-%m-%d %H:%M:%S'):
            flash('Verification code has expired. Please resend OTP.', 'danger')
        else:
            try:
                data = session['signup_data']
                connection = get_db_connection()
                cursor = connection.cursor()
                hashed_password = bcrypt.generate_password_hash(data['password']).decode('utf-8')
                cursor.execute(
                    "INSERT INTO users (username, email, password, role, is_verified) VALUES (%s, %s, %s, %s, %s)",
                    (data['username'], data['email'], hashed_password, data['role'], True)
                )
                connection.commit()
                session.pop('signup_data', None)
                session.pop('otp_code', None)
                session.pop('otp_expires', None)
                flash('Account created and email verified successfully! You can now log in.', 'success')
                return redirect(url_for('login'))
            except Error as e:
                connection.rollback()
                flash('An error occurred during account creation. Please try again.', 'danger')
            finally:
                if 'cursor' in locals():
                    cursor.close()
                connection.close()
    return render_template('auth/confirm_signup_otp.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        connection = get_db_connection()
        if connection:
            try:
                cursor = connection.cursor(dictionary=True)
                cursor.execute("SELECT id, username, password, role, email, is_verified FROM users WHERE username = %s", (username,))
                user = cursor.fetchone()
                if user and bcrypt.check_password_hash(user['password'], password):
                    session['user_id'] = user['id']
                    session['username'] = user['username']
                    session['role'] = user['role']
                    session['email'] = user['email']
                    if user['role'] == 'student':
                        cursor.execute("SELECT * FROM student_profiles WHERE user_id = %s", (user['id'],))
                        profile = cursor.fetchone()
                        if not profile:
                            return redirect(url_for('complete_profile'))
                    flash('Login successful!', 'success')
                    return redirect(url_for('home'))
            except Exception as e:
                app.logger.error(f"Login error: {str(e)}")
            finally:
                if 'cursor' in locals():
                    cursor.close()
                connection.close()
        flash('Invalid username or password', 'danger')
    return render_template('auth/login.html')

@app.route('/test-email')
def test_email():
    try:
        msg = Message(
            subject="Test Email from Flask",
            recipients=["recipient@example.com"],
            body="If you can read this, Flask-Mail is configured correctly!"
        )
        mail.send(msg)
        flash("Test email sent successfully!", "success")
    except Exception as e:
        flash(f"Failed to send test email: {str(e)}", "danger")
    return redirect(url_for('home'))

@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out', 'info')
    return redirect(url_for('login'))

@app.route('/update_password', methods=['GET', 'POST'])
def update_password():
    if request.method == 'POST':
        user_id = request.form.get('user_id')
        new_password = request.form.get('new_password')
        confirm_password = request.form.get('confirm_password')
        if not user_id or not new_password or not confirm_password:
            flash('All fields are required.', 'danger')
            return redirect(url_for('update_password'))
        if new_password != confirm_password:
            flash('New passwords do not match.', 'danger')
            return redirect(url_for('update_password'))
        connection = get_db_connection()
        if not connection:
            flash('Database connection error.', 'danger')
            return redirect(url_for('update_password'))
        try:
            cursor = connection.cursor(dictionary=True)
            cursor.execute("SELECT username FROM users WHERE username = %s", (user_id,))
            user = cursor.fetchone()
            if not user:
                flash('User ID does not exist.', 'danger')
                return redirect(url_for('update_password'))
            hashed_password = bcrypt.generate_password_hash(new_password).decode('utf-8')
            cursor.execute("UPDATE users SET password = %s WHERE username = %s", (hashed_password, user_id))
            connection.commit()
            flash('Your password has been updated successfully!', 'success')
            return redirect(url_for('login'))
        except Exception as e:
            connection.rollback()
        finally:
            if 'cursor' in locals():
                cursor.close()
            connection.close()
    return render_template('auth/update_password.html')

@app.route('/verify-email')
def verify_email():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    connection = get_db_connection()
    if not connection:
        flash('Database connection error.', 'danger')
        return redirect(url_for('home'))
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute("SELECT email FROM users WHERE id = %s", (session['user_id'],))
        user = cursor.fetchone()
        if not user or not user['email']:
            flash('Your email address is not registered.', 'danger')
            return redirect(url_for('home'))
        otp = generate_otp()
        expires_at = datetime.now() + timedelta(minutes=5)
        cursor.execute("""
            INSERT INTO email_verifications (user_id, otp, expires_at)
            VALUES (%s, %s, %s)
            ON DUPLICATE KEY UPDATE
            otp = VALUES(otp), expires_at = VALUES(expires_at)
        """, (session['user_id'], otp, expires_at))
        connection.commit()
        send_email(
            user['email'],
            "Your Email Verification Code",
            "emails/otp_template.html",
            otp=otp,
            username=session['username']
        )
        flash('A verification code has been sent to your email.', 'success')
        return redirect(url_for('submit_otp'))
    except Exception as e:
        connection.rollback()
        flash(f'An error occurred: {str(e)}', 'danger')
    finally:
        if 'cursor' in locals():
            cursor.close()
        connection.close()
    return redirect(url_for('home'))

@app.route('/submit-otp', methods=['GET', 'POST'])
def submit_otp():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    if request.method == 'POST':
        otp_submitted = request.form.get('otp')
        connection = get_db_connection()
        if not connection:
            flash('Database connection error.', 'danger')
            return redirect(url_for('home'))
        try:
            cursor = connection.cursor(dictionary=True)
            cursor.execute("SELECT otp, expires_at FROM email_verifications WHERE user_id = %s", (session['user_id'],))
            verification_data = cursor.fetchone()
            if not verification_data:
                flash('No verification code found. Please resend.', 'danger')
            elif verification_data['otp'] != otp_submitted:
                flash('Invalid verification code.', 'danger')
            elif datetime.now() > verification_data['expires_at']:
                flash('Verification code has expired. Please resend.', 'danger')
            else:
                cursor.execute("UPDATE users SET is_verified = TRUE WHERE id = %s", (session['user_id'],))
                connection.commit()
                flash('Email verified successfully!', 'success')
                return redirect(url_for('home'))
        except Exception as e:
            connection.rollback()
            flash(f'An error occurred: {str(e)}', 'danger')
        finally:
            if 'cursor' in locals():
                cursor.close()
            connection.close()
    return render_template('auth/submit_otp.html')

def send_email(to, subject, template_name, **kwargs):
    msg = Message(
        subject,
        recipients=[to],
        html=render_template(template_name, **kwargs),
        sender=app.config['MAIL_DEFAULT_SENDER']
    )
    try:
        mail.send(msg)
        app.logger.info(f"Email sent to {to} for subject: {subject}")
    except Exception as e:
        app.logger.error(f"Failed to send email to {to}: {str(e)}", exc_info=True)



# Student routes
@app.route('/student/dashboard')
def student_dashboard():
    if 'user_id' not in session or session['role'] != 'student':
        return redirect(url_for('login'))
    connection = get_db_connection()
    if connection:
        try:
            cursor = connection.cursor(dictionary=True)
            cursor.execute("""
                SELECT sp.*, u.username as mentor_username 
                FROM student_profiles sp 
                LEFT JOIN users u ON sp.mentor_id = u.id 
                WHERE sp.user_id = %s
            """, (session['user_id'],))
            profile = cursor.fetchone()
            cursor.execute("""
                SELECT * FROM notifications 
                WHERE user_id = %s 
                ORDER BY created_at DESC 
                LIMIT 5
            """, (session['user_id'],))
            notifications = cursor.fetchall()
            cursor.execute("""
                SELECT 
                    COUNT(*) as total_queries,
                    SUM(CASE WHEN status = 'solved' OR status = 'solved_by_hod' THEN 1 ELSE 0 END) as solved_queries,
                    SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) as pending_queries,
                    SUM(CASE WHEN status = 'forwarded_to_hod' THEN 1 ELSE 0 END) as forwarded_queries
                FROM student_queries 
                WHERE student_id = %s
            """, (session['user_id'],))
            stats = cursor.fetchone()
            cursor.execute("""
                SELECT sq.*, qc.name as category_name, u.username as mentor_username 
                FROM student_queries sq 
                JOIN query_categories qc ON sq.category_id = qc.id 
                JOIN users u ON sq.mentor_id = u.id 
                WHERE sq.student_id = %s 
                ORDER BY sq.created_at DESC 
                LIMIT 5
            """, (session['user_id'],))
            queries = cursor.fetchall()
            return render_template('student/dashboard.html', 
                                profile=profile, 
                                notifications=notifications,
                                stats=stats,
                                queries=queries)
        except Exception as e:
            flash(f'Error loading dashboard: {str(e)}', 'danger')
        finally:
            if 'cursor' in locals():
                cursor.close()
            connection.close()
    return redirect(url_for('login'))
# app.py

# ... (other imports and routes)

@app.route('/student/query/<int:query_id>/edit', methods=['GET', 'POST'])
def edit_student_query(query_id):
    if 'user_id' not in session or session['role'] != 'student':
        return redirect(url_for('login'))
    
    connection = get_db_connection()
    if not connection:
        flash('Database connection error.', 'danger')
        return redirect(url_for('student_dashboard'))
    
    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)
        # Fetch the query and its attachments
        cursor.execute("""
            SELECT * FROM student_queries WHERE id = %s AND student_id = %s
        """, (query_id, session['user_id']))
        query = cursor.fetchone()
        
        if not query:
            flash('Query not found or you do not have permission to edit it.', 'danger')
            return redirect(url_for('student_dashboard'))
        
        if query['status'] != 'pending':
            flash('Only pending queries can be edited.', 'warning')
            return redirect(url_for('student_query_detail', query_id=query_id))

        if request.method == 'POST':
            # Handle form submission
            title = request.form['title']
            description = request.form['description']
            
            cursor.execute("""
                UPDATE student_queries 
                SET title = %s, description = %s, updated_at = NOW() 
                WHERE id = %s
            """, (title, description, query_id))
            
            connection.commit()
            flash('Query updated successfully!', 'success')
            return redirect(url_for('student_query_detail', query_id=query_id))
        
        # Handle GET request
        return render_template('student/edit_query.html', query=query)
    
    except Exception as e:
        connection.rollback()
        flash(f'An error occurred: {str(e)}', 'danger')
    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()
    
    return redirect(url_for('student_query_detail', query_id=query_id))
@app.route('/student/complete_profile', methods=['GET', 'POST'])
def complete_profile():
    if 'user_id' not in session or session['role'] != 'student':
        return redirect(url_for('login'))
    if request.method == 'POST':
        try:
            uid = request.form['uid']
            full_name = request.form['full_name']
            department = request.form['department']
            semester = request.form['semester']
            hobbies = request.form['hobbies']
            contact_number = request.form['contact_number']
            mentor_id = request.form.get('mentor_id')
            photo = request.files.get('photo')
            photo_path = None
            if photo and allowed_file(photo.filename):
                filename = secure_filename(f"{session['user_id']}_{photo.filename}")
                upload_dir = os.path.join(app.config['UPLOAD_FOLDER'], 'profile_pics')
                os.makedirs(upload_dir, exist_ok=True)
                photo_path = os.path.join(upload_dir, filename)
                photo.save(photo_path)
                photo_path = f"profile_pics/{filename}"
            connection = get_db_connection()
            if not connection:
                flash('Database connection error', 'danger')
                return render_template('student/profile.html', mentors=[])
            try:
                with connection.cursor() as cursor:
                    cursor.execute("""
                        INSERT INTO student_profiles 
                        (user_id, uid, full_name, photo_path, mentor_id, department, semester, hobbies, contact_number) 
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """, (session['user_id'], uid, full_name, photo_path, mentor_id, department, semester, hobbies, contact_number))
                    connection.commit()
                    flash('Profile completed successfully!', 'success')
                    return redirect(url_for('student_dashboard'))
            except Error as e:
                connection.rollback()
                flash(f'Error completing profile: {str(e)}', 'danger')
            finally:
                connection.close()
        except KeyError as e:
            flash(f'Missing required field: {str(e)}', 'danger')
        except Exception as e:
            flash(f'Unexpected error: {str(e)}', 'danger')
    mentors = []
    connection = get_db_connection()
    if connection:
        try:
            cursor = connection.cursor(dictionary=True)
            cursor.execute("""
                SELECT u.id, mp.full_name, mp.department 
                FROM mentor_profiles mp 
                JOIN users u ON mp.user_id = u.id 
                WHERE u.role = 'mentor'
                ORDER BY mp.full_name
            """)
            mentors = cursor.fetchall()
        finally:
            connection.close()
    return render_template('student/profile.html', mentors=mentors)

# In app.py, add this route
@app.route('/student/ratings')
def student_ratings():
    if 'user_id' not in session or session['role'] != 'student':
        return redirect(url_for('login'))

    connection = get_db_connection()
    if not connection:
        flash('Database connection error', 'danger')
        return redirect(url_for('student_dashboard'))

    try:
        cursor = connection.cursor(dictionary=True)
        
        # Get all ratings given by the student
        cursor.execute("""
            SELECT r.*, mp.full_name as mentor_name, sq.title as query_title
            FROM mentor_ratings r
            JOIN mentor_profiles mp ON r.mentor_id = mp.user_id
            JOIN student_queries sq ON r.query_id = sq.id
            WHERE r.student_id = %s
            ORDER BY r.created_at DESC
        """, (session['user_id'],))
        ratings = cursor.fetchall()
        
        return render_template('student/ratings.html', ratings=ratings)
        
    except Exception as e:
        flash(f'Error loading ratings: {str(e)}', 'danger')
        app.logger.error(f"Error loading student ratings: {str(e)}")
    finally:
        if 'cursor' in locals():
            cursor.close()
        if connection:
            connection.close()
    
    return redirect(url_for('student_dashboard'))

@app.route('/student/query', methods=['GET', 'POST'])
def student_query():
    if 'user_id' not in session or session['role'] != 'student':
        return redirect(url_for('login'))
    form_data = {
        'mentor_id': request.form.get('mentor_id', '').strip(),
        'category': request.form.get('category', '').strip(),
        'title': request.form.get('title', '').strip(),
        'description': request.form.get('description', '').strip()
    }
    errors = {}
    if request.method == 'POST':
        if not form_data['mentor_id']:
            errors['mentor_id'] = 'Please select a mentor'
        if not form_data['category']:
            errors['category'] = 'Please select a category'
        if not form_data['title']:
            errors['title'] = 'Title is required'
        elif len(form_data['title']) < 5:
            errors['title'] = 'Title must be at least 5 characters'
        if not form_data['description']:
            errors['description'] = 'Description is required'
        elif len(form_data['description']) < 10:
            errors['description'] = 'Description must be at least 10 characters'
        if not errors:
            connection = get_db_connection()
            if connection:
                try:
                    cursor = connection.cursor()
                    cursor.execute("""
                        INSERT INTO student_queries 
                        (student_id, mentor_id, category_id, title, description) 
                        VALUES (%s, %s, %s, %s, %s)
                    """, (session['user_id'], form_data['mentor_id'], 
                         form_data['category'], form_data['title'], 
                         form_data['description']))
                    query_id = cursor.lastrowid
                    files = request.files.getlist('attachments')
                    for file in files:
                        if file.filename:
                            if not save_attachment(file, query_id):
                                flash(f'Could not save attachment: {file.filename}', 'warning')
                    cursor.execute("""
                        INSERT INTO notifications 
                        (user_id, message, related_query_id) 
                        VALUES (%s, %s, %s)
                    """, (form_data['mentor_id'], "New query assigned to you", query_id))
                    connection.commit()
                    flash('Query submitted successfully!', 'success')
                    return redirect(url_for('student_query_detail', query_id=query_id))
                except Error as e:
                    connection.rollback()
                    flash(f'Database error: {str(e)}', 'danger')
                finally:
                    cursor.close()
                    connection.close()
        else:
            for error in errors.values():
                flash(error, 'danger')
    connection = get_db_connection()
    if connection:
        try:
            cursor = connection.cursor(dictionary=True)
            cursor.execute("SELECT * FROM query_categories ORDER BY name")
            categories = cursor.fetchall()
            cursor.execute("""
                SELECT u.id, mp.full_name, mp.department 
                FROM users u
                JOIN mentor_profiles mp ON u.id = mp.user_id
                WHERE u.role = 'mentor'
                ORDER BY mp.full_name
            """)
            mentors = cursor.fetchall()
            return render_template('student/query.html',
                                categories=categories,
                                mentors=mentors,
                                form_data=form_data,
                                errors=errors)
        finally:
            cursor.close()
            connection.close()

@app.route('/student/query/<int:query_id>')
def student_query_detail(query_id):
    if 'user_id' not in session or session['role'] != 'student':
        return redirect(url_for('login'))
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        if not connection:
            flash('Database connection error', 'danger')
            return redirect(url_for('student_dashboard'))
        cursor = connection.cursor(dictionary=True)
        cursor.execute("""
            SELECT 
                sq.*,
                u.id as mentor_id,
                u.username as mentor_username,
                COALESCE(mp.full_name, 'Mentor') as mentor_name,
                sp.full_name as student_name,
                qc.name as category_name,
                (SELECT COUNT(*) FROM query_attachments 
                 WHERE query_id = sq.id) as attachment_count
            FROM student_queries sq
            JOIN users u ON sq.mentor_id = u.id
            LEFT JOIN mentor_profiles mp ON u.id = mp.user_id
            JOIN student_profiles sp ON sq.student_id = sp.user_id
            JOIN query_categories qc ON sq.category_id = qc.id
            WHERE sq.id = %s AND sq.student_id = %s
        """, (query_id, session['user_id']))
        query = cursor.fetchone()
        if not query:
            flash('Query not found or access denied', 'danger')
            return redirect(url_for('student_dashboard'))
        cursor.execute("""
            SELECT 
                qr.*,
                CASE
                    WHEN qr.response_type = 'mentor' THEN mp.full_name
                    WHEN qr.response_type = 'hod' THEN hp.full_name
                    WHEN qr.response_type = 'student' THEN sp.full_name
                    ELSE 'System'
                END as responder_name,
                CASE
                    WHEN qr.response_type = 'mentor' THEN 'mentor'
                    WHEN qr.response_type = 'hod' THEN 'hod'
                    WHEN qr.response_type = 'student' THEN 'student'
                    ELSE 'system'
                END as responder_role
            FROM query_responses qr
            LEFT JOIN mentor_profiles mp ON qr.response_type = 'mentor' AND qr.responder_id = mp.user_id
            LEFT JOIN hod_profiles hp ON qr.response_type = 'hod' AND qr.responder_id = hp.user_id
            LEFT JOIN student_profiles sp ON qr.response_type = 'student' AND qr.responder_id = sp.user_id
            WHERE qr.query_id = %s
            ORDER BY qr.created_at
        """, (query_id,))
        responses = cursor.fetchall()
        cursor.execute("""
            SELECT rating, feedback 
            FROM mentor_ratings 
            WHERE query_id = %s AND student_id = %s
            LIMIT 1
        """, (query_id, session['user_id']))
        existing_rating = cursor.fetchone()
        cursor.execute("""
            SELECT * FROM query_attachments
            WHERE query_id = %s
        """, (query_id,))
        attachments = cursor.fetchall()
        return render_template('student/query_detail.html',
            query=query,
            mentor={
                'id': query['mentor_id'],
                'username': query['mentor_username'],
                'name': query['mentor_name']
            },
            existing_rating=existing_rating,
            responses=responses,
            attachments=attachments
        )
    except Exception as e:
        flash('An error occurred while loading the query', 'danger')
    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()
    return redirect(url_for('student_dashboard'))
    
@app.route('/student/query/<int:query_id>/reopen', methods=['POST'])
def reopen_query(query_id):
    if 'user_id' not in session or session['role'] != 'student':
        abort(403)
    reason = request.form.get('reason', '').strip()
    if not reason:
        flash('Please provide a reason for reopening', 'danger')
        return redirect(url_for('student_query_detail', query_id=query_id))
    connection = get_db_connection()
    if not connection:
        flash('Database connection error', 'danger')
        return redirect(url_for('student_dashboard'))
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute("""
            SELECT sq.*, u.email as mentor_email
            FROM student_queries sq
            JOIN users u ON sq.mentor_id = u.id
            WHERE sq.id = %s AND sq.student_id = %s 
            AND (sq.status = 'solved' OR sq.status = 'solved_by_hod')
        """, (query_id, session['user_id']))
        query = cursor.fetchone()
        if not query:
            flash('Query not found or cannot be reopened', 'danger')
            return redirect(url_for('student_dashboard'))
        cursor.execute("""
            UPDATE student_queries 
            SET status = 'reopened', 
                reopened_at = NOW(),
                reopened_count = reopened_count + 1,
                updated_at = NOW()
            WHERE id = %s
        """, (query_id,))
        cursor.execute("""
            INSERT INTO query_responses 
            (query_id, responder_id, response_type, response_text)
            VALUES (%s, %s, 'student', %s)
        """, (query_id, session['user_id'], f"Student reopened query: {reason}"))
        cursor.execute("""
            INSERT INTO notifications 
            (user_id, message, related_query_id)
            VALUES (%s, %s, %s)
        """, (query['mentor_id'], f"Query #{query_id} has been reopened by student", query_id))
        
        # --- Send email to mentor ---
        if query.get('mentor_email'):
            send_email(
                query['mentor_email'],
                f"Query #{query_id} Reopened",
                "emails/query_reopened.html",
                query_id=query_id,
                reason=reason,
                now=datetime.now()
            )
        connection.commit()
        flash('Query reopened successfully. Your mentor has been notified.', 'success')
    except Exception as e:
        connection.rollback()
        flash(f'Error reopening query: {str(e)}', 'danger')
    finally:
        cursor.close()
        connection.close()
    return redirect(url_for('student_query_detail', query_id=query_id))

@app.route('/mentor/dashboard')
def mentor_dashboard():
    if 'user_id' not in session or session['role'] != 'mentor':
        return redirect(url_for('login'))
    connection = get_db_connection()
    if connection:
        try:
            cursor = connection.cursor(dictionary=True)
            cursor.execute("SELECT * FROM mentor_profiles WHERE user_id = %s", (session['user_id'],))
            profile = cursor.fetchone()
            cursor.execute("""
                SELECT * FROM notifications 
                WHERE user_id = %s 
                ORDER BY created_at DESC 
                LIMIT 5
            """, (session['user_id'],))
            notifications = cursor.fetchall()
            cursor.execute("""
                SELECT 
                    COUNT(*) as total_queries,
                    SUM(CASE WHEN status = 'solved' THEN 1 ELSE 0 END) as solved_queries,
                    SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) as pending_queries,
                    SUM(CASE WHEN status = 'forwarded_to_hod' THEN 1 ELSE 0 END) as forwarded_queries
                FROM student_queries 
                WHERE mentor_id = %s
            """, (session['user_id'],))
            stats = cursor.fetchone()
            cursor.execute("""
                SELECT average_rating, total_ratings FROM mentor_stats WHERE user_id = %s
            """, (session['user_id'],))
            mentor_stats = cursor.fetchone() or {'average_rating': 0, 'total_ratings': 0}
            cursor.execute("""
                SELECT sq.*, qc.name as category_name, sp.full_name as student_name, sp.uid as student_uid
                FROM student_queries sq 
                JOIN query_categories qc ON sq.category_id = qc.id 
                JOIN student_profiles sp ON sq.student_id = sp.user_id 
                WHERE sq.mentor_id = %s 
                ORDER BY sq.created_at DESC 
                LIMIT 5
            """, (session['user_id'],))
            queries = cursor.fetchall()
            return render_template('mentor/dashboard.html', 
                                profile=profile, 
                                notifications=notifications,
                                stats=stats,
                                queries=queries,
                                mentor_stats=mentor_stats)
        finally:
            if 'cursor' in locals():
                cursor.close()
            connection.close()
    return redirect(url_for('login'))
    
@app.route('/mentor/query/<int:query_id>', methods=['GET'])
def mentor_query_detail(query_id):
    if 'user_id' not in session or session['role'] != 'mentor':
        return redirect(url_for('login'))
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        if not connection:
            flash('Database connection error', 'danger')
            return redirect(url_for('mentor_dashboard'))
        cursor = connection.cursor(dictionary=True)
        cursor.execute("""
            SELECT sq.*, qc.name as category_name, sp.full_name as student_name, 
                   sp.uid as student_uid, sp.department as student_department
            FROM student_queries sq 
            JOIN query_categories qc ON sq.category_id = qc.id 
            JOIN student_profiles sp ON sq.student_id = sp.user_id
            WHERE sq.id = %s AND sq.mentor_id = %s
        """, (query_id, session['user_id']))
        query = cursor.fetchone()
        if not query:
            flash('Query not found', 'danger')
            return redirect(url_for('mentor_dashboard'))
        cursor.execute("""
            SELECT 
                qr.*,
                CASE
                    WHEN qr.response_type = 'mentor' THEN mp.full_name
                    WHEN qr.response_type = 'hod' THEN hp.full_name
                    WHEN qr.response_type = 'student' THEN sp.full_name
                    ELSE 'System'
                END as responder_name,
                CASE
                    WHEN qr.response_type = 'mentor' THEN 'mentor'
                    WHEN qr.response_type = 'hod' THEN 'hod'
                    WHEN qr.response_type = 'student' THEN 'student'
                    ELSE 'system'
                END as responder_role
            FROM query_responses qr
            LEFT JOIN mentor_profiles mp ON qr.response_type = 'mentor' AND qr.responder_id = mp.user_id
            LEFT JOIN hod_profiles hp ON qr.response_type = 'hod' AND qr.responder_id = hp.user_id
            LEFT JOIN student_profiles sp ON qr.response_type = 'student' AND qr.responder_id = sp.user_id
            WHERE qr.query_id = %s
            ORDER BY qr.created_at
        """, (query_id,))
        responses = cursor.fetchall()
        cursor.execute("""
            SELECT hp.user_id, hp.full_name, u.username
            FROM hod_profiles hp
            JOIN users u ON hp.user_id = u.id
            WHERE hp.department = %s
        """, (query['student_department'],))
        hods = cursor.fetchall()
        return render_template('mentor/query_detail.html', 
                             query=query, 
                             responses=responses, 
                             hods=hods)
    except Exception as e:
        flash('An error occurred while loading the query', 'danger')
    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()
    return redirect(url_for('mentor_dashboard'))

# app.py

@app.route('/mentor/query/<int:query_id>/respond', methods=['POST'])
def mentor_respond_to_query(query_id):
    if 'user_id' not in session or session['role'] != 'mentor':
        return redirect(url_for('login'))

    response_text = request.form.get('response_text', '').strip()
    if not response_text:
        flash('Response cannot be empty', 'danger')
        return redirect(url_for('mentor_query_detail', query_id=query_id))

    connection = get_db_connection()
    if not connection:
        flash('Database connection error', 'danger')
        return redirect(url_for('mentor_dashboard'))

    try:
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute("""
                SELECT student_id, title FROM student_queries 
                WHERE id = %s AND mentor_id = %s AND (status = 'pending' OR status = 'reopened')
            """, (query_id, session['user_id']))
            query = cursor.fetchone()
            
            if not query:
                flash('Query not found or already processed', 'danger')
                return redirect(url_for('mentor_dashboard'))

            cursor.execute("""
                INSERT INTO query_responses 
                (query_id, responder_id, response_type, response_text)
                VALUES (%s, %s, 'mentor', %s)
            """, (query_id, session['user_id'], response_text))

            cursor.execute("""
                UPDATE student_queries 
                SET status = 'solved',
                    solved_at = NOW()
                WHERE id = %s
            """, (query_id,))
            
            cursor.execute("""
                SELECT full_name FROM mentor_profiles WHERE user_id = %s
            """, (session['user_id'],))
            mentor = cursor.fetchone()
            mentor_name = mentor['full_name'] if mentor else "Mentor"

            cursor.execute("""
                INSERT INTO notifications 
                (user_id, message, related_query_id)
                VALUES (%s, %s, %s)
            """, (query['student_id'], 
                  f"Your query has been resolved by {mentor_name}", 
                  query_id))
            
            cursor.execute("SELECT email FROM users WHERE id = %s", (query['student_id'],))
            student_email = cursor.fetchone()['email']
            if student_email:
                send_email(
                    student_email,
                    f"Query #{query_id} Has Been Resolved",
                    "emails/query_resolved.html",
                    mentor_name=mentor_name,
                    response_text=response_text,
                    query=query
                )

            connection.commit()
            flash('Response submitted successfully!', 'success')
            return redirect(url_for('mentor_query_detail', query_id=query_id))

    except Exception as e:
        connection.rollback()
        flash(f"Error processing response: {str(e)}", 'danger')
    finally:
        connection.close()
    return redirect(url_for('mentor_query_detail', query_id=query_id))

@app.route('/mentor/query/<int:query_id>/forward', methods=['POST'])
def mentor_forward_to_hod(query_id):
    if 'user_id' not in session or session['role'] != 'mentor':
        return redirect(url_for('login'))
    hod_id = request.form.get('hod_id')
    forward_reason = request.form.get('forward_reason', '').strip()
    if not hod_id or not forward_reason:
        flash('Please select HOD and provide reason', 'danger')
        return redirect(url_for('mentor_query_detail', query_id=query_id))
    connection = get_db_connection()
    if not connection:
        flash('Database connection error', 'danger')
        return redirect(url_for('mentor_dashboard'))
    try:
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute("""
                SELECT student_id, title FROM student_queries 
                WHERE id = %s AND mentor_id = %s AND (status = 'pending' OR status = 'reopened')
            """, (query_id, session['user_id']))
            query = cursor.fetchone()
            if not query:
                flash('Query not found or already processed', 'danger')
                return redirect(url_for('mentor_dashboard'))
            cursor.execute("""
                SELECT department FROM hod_profiles 
                WHERE user_id = %s
            """, (hod_id,))
            hod = cursor.fetchone()
            if not hod:
                flash('Selected HOD not found', 'danger')
                return redirect(url_for('mentor_query_detail', query_id=query_id))
            cursor.execute("""
                UPDATE student_queries 
                SET status = 'forwarded_to_hod',
                    forwarded_to = %s,
                    forwarded_at = NOW(),
                    forwarded_reason = %s
                WHERE id = %s
            """, (hod_id, forward_reason, query_id))
            cursor.execute("""
                INSERT INTO notifications 
                (user_id, message, related_query_id)
                VALUES (%s, %s, %s)
            """, (hod_id, 
                 f"New query forwarded from mentor: {forward_reason}", 
                 query_id))
            
            # --- Send email to HOD ---
            cursor.execute("SELECT email FROM users WHERE id = %s", (hod_id,))
            hod_email = cursor.fetchone()['email']
            if hod_email:
                send_email(
                    hod_email,
                    f"New Query Forwarded: #{query_id}",
                    "emails/query_forwarded_hod.html", 
                    mentor_name=session['username'],
                    forward_reason=forward_reason,
                    query=query
                )
            connection.commit()
            flash('Query forwarded to HOD successfully!', 'success')
            return redirect(url_for('mentor_query_detail', query_id=query_id))
    except Exception as e:
        connection.rollback()
        flash(f'Error forwarding query: {str(e)}', 'danger')
    finally:
        connection.close()
    return redirect(url_for('mentor_query_detail', query_id=query_id))
@app.route('/mentor/profile', methods=['GET', 'POST'])
def mentor_profile():
    if 'user_id' not in session or session['role'] != 'mentor':
        return redirect(url_for('login'))
    connection = get_db_connection()
    if not connection:
        flash('Database connection error', 'danger')
        return redirect(url_for('mentor_dashboard'))
    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)
        if request.method == 'POST':
            full_name = request.form['full_name']
            department = request.form['department']
            specialization = request.form['specialization']
            contact_number = request.form['contact_number']
            cursor.execute("""
                INSERT INTO mentor_profiles 
                (user_id, full_name, department, specialization, contact_number)
                VALUES (%s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                full_name = VALUES(full_name),
                department = VALUES(department),
                specialization = VALUES(specialization),
                contact_number = VALUES(contact_number)
            """, (session['user_id'], full_name, department, specialization, contact_number))
            connection.commit()
            flash('Profile updated successfully!', 'success')
            return redirect(url_for('mentor_dashboard'))
        cursor.execute("SELECT * FROM mentor_profiles WHERE user_id = %s", (session['user_id'],))
        profile = cursor.fetchone()
        return render_template('mentor/profile.html', profile=profile)
    except Exception as e:
        connection.rollback()
        flash(f'Error: {str(e)}', 'danger')
    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()
    return redirect(url_for('mentor_dashboard'))

@app.route('/student/query/<int:query_id>/rate', methods=['POST'])
def rate_mentor(query_id):
    if 'user_id' not in session or session['role'] != 'student':
        flash('You must be a student to rate a mentor.', 'danger')
        return redirect(url_for('login'))

    rating = request.form.get('rating')
    feedback = request.form.get('feedback', '').strip()
    
    if not rating or not rating.isdigit() or int(rating) < 1 or int(rating) > 5:
        flash('Please provide a valid rating (1-5 stars).', 'danger')
        return redirect(url_for('student_query_detail', query_id=query_id))

    connection = get_db_connection()
    if not connection:
        flash('Database connection error.', 'danger')
        return redirect(url_for('student_dashboard'))

    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)
        
        # Verify query belongs to student and is solved
        cursor.execute("""
            SELECT mentor_id FROM student_queries 
            WHERE id = %s AND student_id = %s AND (status = 'solved' OR status = 'solved_by_hod')
        """, (query_id, session['user_id']))
        query = cursor.fetchone()
        
        if not query:
            flash('Query not found or cannot be rated.', 'danger')
            return redirect(url_for('student_dashboard'))
        
        mentor_id = query['mentor_id']
        
        # Insert or update rating
        cursor.execute("""
            INSERT INTO mentor_ratings 
            (mentor_id, student_id, query_id, rating, feedback)
            VALUES (%s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            rating = VALUES(rating),
            feedback = VALUES(feedback),
            updated_at = NOW()
        """, (mentor_id, session['user_id'], query_id, int(rating), feedback))
        
        # Update mentor stats (average and total count)
        cursor.execute("""
            INSERT INTO mentor_stats (user_id, average_rating, total_ratings)
            SELECT %s, AVG(rating), COUNT(rating)
            FROM mentor_ratings
            WHERE mentor_id = %s
            ON DUPLICATE KEY UPDATE
            average_rating = (SELECT AVG(rating) FROM mentor_ratings WHERE mentor_id = %s),
            total_ratings = (SELECT COUNT(rating) FROM mentor_ratings WHERE mentor_id = %s)
        """, (mentor_id, mentor_id, mentor_id, mentor_id))
        
        connection.commit()
        flash('Thank you for your feedback!', 'success')
        return redirect(url_for('student_query_detail', query_id=query_id))
    except Exception as e:
        connection.rollback()
        flash(f'Error submitting rating: {str(e)}', 'danger')
        app.logger.error(f"Error submitting rating: {str(e)}")
    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()
    
    return redirect(url_for('student_query_detail', query_id=query_id))


# In app.py, add this route
@app.route('/mentor/ratings')
def mentor_ratings():
    if 'user_id' not in session or session['role'] != 'mentor':
        return redirect(url_for('login'))

    connection = get_db_connection()
    if not connection:
        flash('Database connection error', 'danger')
        return redirect(url_for('mentor_dashboard'))

    try:
        cursor = connection.cursor(dictionary=True)
        
        # Get mentor stats
        cursor.execute("""
            SELECT * FROM mentor_stats WHERE user_id = %s
        """, (session['user_id'],))
        stats = cursor.fetchone() or {'average_rating': 0, 'total_ratings': 0}
        
        # Get all ratings
        cursor.execute("""
            SELECT r.*, u.username as student_username, sq.title as query_title
            FROM mentor_ratings r
            JOIN users u ON r.student_id = u.id
            JOIN student_queries sq ON r.query_id = sq.id
            WHERE r.mentor_id = %s
            ORDER BY r.created_at DESC
        """, (session['user_id'],))
        ratings = cursor.fetchall()
        
        return render_template('mentor/ratings.html', stats=stats, ratings=ratings)
        
    except Exception as e:
        flash(f'Error loading ratings: {str(e)}', 'danger')
        app.logger.error(f"Error loading ratings: {str(e)}")
    finally:
        if 'cursor' in locals():
            cursor.close()
        if connection:
            connection.close()
    
    return redirect(url_for('mentor_dashboard'))
@app.route('/hod/dashboard')
def hod_dashboard():
    if 'user_id' not in session or session['role'] != 'hod':
        return redirect(url_for('login'))
    connection = get_db_connection()
    if not connection:
        flash('Database connection error', 'danger')
        return redirect(url_for('login'))
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute("SELECT department FROM hod_profiles WHERE user_id = %s", 
                     (session['user_id'],))
        hod_profile = cursor.fetchone()
        if not hod_profile or not hod_profile.get('department'):
            flash('Department not set in your profile', 'danger')
            return redirect(url_for('hod_profile'))
        department = hod_profile['department']
        cursor.execute("""
            SELECT 
                COUNT(*) as total_queries,
                SUM(CASE WHEN status = 'solved_by_hod' THEN 1 ELSE 0 END) as solved_queries,
                SUM(CASE WHEN status = 'forwarded_to_hod' THEN 1 ELSE 0 END) as pending_queries
            FROM student_queries 
            WHERE status = 'forwarded_to_hod'
            AND student_id IN (
                SELECT user_id FROM student_profiles WHERE department = %s
            )
        """, (department,))
        stats = cursor.fetchone() or {'total_queries': 0, 'solved_queries': 0, 'pending_queries': 0}
        cursor.execute("""
            SELECT sq.*, qc.name as category_name, sp.full_name as student_name, 
                   sp.uid as student_uid, mp.full_name as mentor_name
            FROM student_queries sq 
            JOIN query_categories qc ON sq.category_id = qc.id 
            JOIN student_profiles sp ON sq.student_id = sp.user_id 
            JOIN mentor_profiles mp ON sq.mentor_id = mp.user_id
            WHERE sq.status = 'forwarded_to_hod'
            AND sp.department = %s
            ORDER BY sq.created_at DESC 
            LIMIT 5
        """, (department,))
        queries = cursor.fetchall()
        cursor.execute("""
            SELECT * FROM notifications 
            WHERE user_id = %s 
            ORDER BY created_at DESC 
            LIMIT 5
        """, (session['user_id'],))
        notifications = cursor.fetchall()
        return render_template('hod/dashboard.html', 
                            profile=hod_profile,
                            notifications=notifications,
                            stats=stats,
                            queries=queries)
    except Exception as e:
        flash(f'Error loading dashboard: {str(e)}', 'danger')
    finally:
        connection.close()
    return render_template('hod/dashboard.html', 
                        profile=None,
                        notifications=[],
                        stats=None,
                        queries=[])

@app.route('/hod/profile', methods=['GET', 'POST'])
def hod_profile():
    if 'user_id' not in session or session['role'] != 'hod':
        return redirect(url_for('login'))
    connection = get_db_connection()
    if not connection:
        flash('Database connection error', 'danger')
        return redirect(url_for('hod_dashboard'))
    try:
        if request.method == 'POST':
            full_name = request.form['full_name']
            department = request.form['department']
            contact = request.form['contact']
            cursor = connection.cursor()
            cursor.execute("""
                INSERT INTO hod_profiles (user_id, full_name, department, contact)
                VALUES (%s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                full_name = VALUES(full_name),
                department = VALUES(department),
                contact = VALUES(contact)
            """, (session['user_id'], full_name, department, contact))
            connection.commit()
            flash('Profile updated successfully!', 'success')
            return redirect(url_for('hod_dashboard'))
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute("SELECT * FROM hod_profiles WHERE user_id = %s", (session['user_id'],))
            profile = cursor.fetchone()
            return render_template('hod/profile.html', profile=profile)
    except Exception as e:
        connection.rollback()
    finally:
        connection.close()
    return redirect(url_for('hod_dashboard'))

@app.before_request
def check_hod_profile():
    if 'user_id' in session and session['role'] == 'hod' \
       and request.endpoint not in ['hod_profile', 'static', 'logout', 'login']:
        connection = get_db_connection()
        if connection:
            try:
                cursor = connection.cursor()
                cursor.execute("SELECT 1 FROM hod_profiles WHERE user_id = %s", (session['user_id'],))
                if not cursor.fetchone():
                    return redirect(url_for('hod_profile'))
            finally:
                cursor.close()
                connection.close()

if __name__ == '__main__':
    app.run(debug=True)