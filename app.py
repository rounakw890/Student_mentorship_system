from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from flask_bcrypt import Bcrypt
import mysql.connector
from mysql.connector import Error
from datetime import datetime
import os
from werkzeug.utils import secure_filename
from config import Config

app = Flask(__name__)
app.config.from_object(Config)
bcrypt = Bcrypt(app)

# Database connection
def get_db_connection():
    try:
        connection = mysql.connector.connect(
            host=app.config['DB_HOST'],
            user=app.config['DB_USER'],
            password=app.config['DB_PASSWORD'],
            database=app.config['DB_NAME']
        )
        return connection
    except Error as e:
        print(f"Error connecting to MySQL: {e}")
        return None

# Home route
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

# Authentication routes
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        connection = get_db_connection()
        if connection:
            cursor = connection.cursor(dictionary=True)
            cursor.execute("SELECT * FROM users WHERE username = %s", (username,))
            user = cursor.fetchone()
            cursor.close()
            connection.close()
            
            if user and bcrypt.check_password_hash(user['password'], password):
                # session['user_id'] = user['id']
                # session['username'] = user['username']
                # session['role'] = user['role']
                # session['email'] = user['email']
                
                # Check if profile exists
                if user['role'] == 'student':
                    connection = get_db_connection()
                    cursor = connection.cursor(dictionary=True)
                    cursor.execute("SELECT * FROM student_profiles WHERE user_id = %s", (user['id'],))
                    profile = cursor.fetchone()
                    cursor.close()
                    connection.close()
                    
                    if not profile:
                        return redirect(url_for('complete_profile'))
                
                flash('Login successful!', 'success')
                return redirect(url_for('home'))
            
        flash('Invalid username or password', 'danger')
    
    return render_template('auth/login.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']
        confirm_password = request.form['confirm_password']
        role = request.form['role']
        
        if password != confirm_password:
            flash('Passwords do not match', 'danger')
            return redirect(url_for('signup'))
        
        hashed_password = bcrypt.generate_password_hash(password).decode('utf-8')
        
        connection = get_db_connection()
        if connection:
            try:
                cursor = connection.cursor()
                cursor.execute(
                    "INSERT INTO users (username, email, password, role) VALUES (%s, %s, %s, %s)",
                    (username, email, hashed_password, role)
                )
                connection.commit()
                cursor.close()
                connection.close()
                
                flash('Account created successfully! Please login.', 'success')
                return redirect(url_for('login'))
            except Error as e:
                connection.rollback()
                flash('Username or email already exists', 'danger')
                cursor.close()
                connection.close()
    
    return render_template('auth/signup.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out', 'info')
    return redirect(url_for('login'))

# Student routes
@app.route('/student/dashboard')
def student_dashboard():
    if 'user_id' not in session or session['role'] != 'student':
        return redirect(url_for('login'))
    
    connection = get_db_connection()
    if connection:
        cursor = connection.cursor(dictionary=True)
        
        # Get student profile
        cursor.execute("""
            SELECT sp.*, u.username as mentor_username 
            FROM student_profiles sp 
            LEFT JOIN users u ON sp.mentor_id = u.id 
            WHERE sp.user_id = %s
        """, (session['user_id'],))
        profile = cursor.fetchone()
        
        # Get notifications
        cursor.execute("""
            SELECT * FROM notifications 
            WHERE user_id = %s 
            ORDER BY created_at DESC 
            LIMIT 5
        """, (session['user_id'],))
        notifications = cursor.fetchall()
        
        # Get query stats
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
        
        # Get recent queries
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
        
        cursor.close()
        connection.close()
        
        return render_template('student/dashboard.html', 
                             profile=profile, 
                             notifications=notifications,
                             stats=stats,
                             queries=queries)
    
    return redirect(url_for('login'))

@app.route('/student/query', methods=['GET', 'POST'])
def student_query():
    if 'user_id' not in session or session['role'] != 'student':
        return redirect(url_for('login'))

    if request.method == 'POST':
        try:
            mentor_id = request.form['mentor_id']
            category_id = request.form['category']
            title = request.form['title']
            description = request.form['description']

            connection = get_db_connection()
            if connection:
                cursor = connection.cursor()
                try:
                    # Insert query with mentor_id
                    cursor.execute("""
                        INSERT INTO student_queries 
                        (student_id, mentor_id, category_id, title, description) 
                        VALUES (%s, %s, %s, %s, %s)
                    """, (session['user_id'], mentor_id, category_id, title, description))
                    
                    # Create notification for the mentor
                    query_id = cursor.lastrowid
                    cursor.execute("""
                        INSERT INTO notifications 
                        (user_id, message, related_query_id) 
                        VALUES (%s, %s, %s)
                    """, (mentor_id, "New query assigned to you", query_id))
                    
                    connection.commit()
                    flash('Query submitted successfully!', 'success')
                    return redirect(url_for('student_dashboard'))
                except Error as e:
                    connection.rollback()
                    flash(f'Error submitting query: {e}', 'danger')
                finally:
                    cursor.close()
                    connection.close()
        except KeyError as e:
            flash(f'Missing required field: {str(e)}', 'danger')

    # GET request - show form
    connection = get_db_connection()
    if connection:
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
        
        cursor.close()
        connection.close()
        
        return render_template('student/query.html', 
                            categories=categories, 
                            mentors=mentors)
    
    return redirect(url_for('student_dashboard'))

@app.route('/mentor/profile/<int:mentor_id>')
def view_mentor_profile(mentor_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    connection = get_db_connection()
    try:
        cursor = connection.cursor(dictionary=True)
        
        # Get public mentor profile data
        cursor.execute("""
            SELECT 
                mp.full_name,
                mp.department,
                mp.specialization,
                u.username,
                mp.profile_picture_path
            FROM mentor_profiles mp
            JOIN users u ON mp.user_id = u.id
            WHERE mp.user_id = %s
        """, (mentor_id,))
        mentor = cursor.fetchone()
        
        if not mentor:
            flash('Mentor profile not found', 'danger')
            return redirect(url_for('student_dashboard' if session['role'] == 'student' else 'mentor_dashboard'))
        
        return render_template('mentor/profile_view.html', mentor=mentor)
        
    except Exception as e:
        flash(f'Error loading profile: {str(e)}', 'danger')
        return redirect(url_for('student_dashboard' if session['role'] == 'student' else 'mentor_dashboard'))
    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'connection' in locals():
            connection.close()

@app.route('/mentor/profile', methods=['GET', 'POST'])
def mentor_profile():
    if 'user_id' not in session or session['role'] != 'mentor':
        return redirect(url_for('login'))

    connection = get_db_connection()
    if not connection:
        flash('Database connection error', 'danger')
        return redirect(url_for('mentor_dashboard'))

    try:
        cursor = connection.cursor(dictionary=True)

        if request.method == 'POST':
            # Handle profile update
            full_name = request.form['full_name']
            department = request.form['department']
            specialization = request.form['specialization']
            contact = request.form['contact']
            
            # Handle file upload
            profile_picture = request.files.get('profile_picture')
            profile_picture_path = None
            
            if profile_picture and allowed_file(profile_picture.filename):
                filename = secure_filename(f"{session['user_id']}_{profile_picture.filename}")
                profile_picture_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                profile_picture.save(profile_picture_path)
                profile_picture_path = 'uploads/' + filename

            cursor.execute("""
                UPDATE mentor_profiles 
                SET full_name = %s, 
                    department = %s, 
                    specialization = %s, 
                    contact_number = %s,
                    profile_picture_path = COALESCE(%s, profile_picture_path)
                WHERE user_id = %s
            """, (full_name, department, specialization, contact, profile_picture_path, session['user_id']))
            connection.commit()
            flash('Profile updated successfully!', 'success')
            return redirect(url_for('mentor_profile'))

        # Get current profile data
        cursor.execute("""
            SELECT * FROM mentor_profiles 
            WHERE user_id = %s
        """, (session['user_id'],))
        profile = cursor.fetchone()

        if not profile:
            # Initialize empty profile if doesn't exist
            cursor.execute("""
                INSERT INTO mentor_profiles (user_id)
                VALUES (%s)
            """, (session['user_id'],))
            connection.commit()
            profile = {
                'full_name': '',
                'department': '',
                'specialization': '',
                'contact_number': ''
            }

    except Exception as e:
        flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('mentor_dashboard'))
    finally:
        cursor.close()
        connection.close()

    return render_template('mentor/profile_edit.html', profile=profile)
@app.route('/student/complete_profile', methods=['GET', 'POST'])
def complete_profile():
    if 'user_id' not in session or session['role'] != 'student':
        return redirect(url_for('login'))
    
    if request.method == 'POST':
        uid = request.form['uid']
        full_name = request.form['full_name']
        department = request.form['department']
        semester = request.form['semester']
        hobbies = request.form['hobbies']
        contact_number = request.form['contact_number']
        mentor_id = request.form.get('mentor_id')
        
        # Handle file upload
        photo = request.files['photo']
        photo_path = None
        if photo and allowed_file(photo.filename):
            filename = secure_filename(f"{session['user_id']}_{photo.filename}")
            photo_path = os.path.join(app.config['UPLOAD_FOLDER'], 'profile_pics', filename)
            os.makedirs(os.path.dirname(photo_path), exist_ok=True)
            photo.save(photo_path)
            photo_path = f"profile_pics/{filename}"
        
        connection = get_db_connection()
        if connection:
            cursor = connection.cursor()
            try:
                cursor.execute("""
                    INSERT INTO student_profiles 
                    (user_id, uid, full_name, photo_path, mentor_id, department, semester, hobbies, contact_number) 
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """, (session['user_id'], uid, full_name, photo_path, mentor_id, department, semester, hobbies, contact_number))
                connection.commit()
                cursor.close()
                connection.close()
                
                flash('Profile completed successfully!', 'success')
                return redirect(url_for('student_dashboard'))
            except Error as e:
                connection.rollback()
                flash(f'Error completing profile: {e}', 'danger')
                cursor.close()
                connection.close()
    
    # Get available mentors for dropdown
    connection = get_db_connection()
    if connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute("""
            SELECT u.id, mp.full_name, mp.department 
            FROM mentor_profiles mp 
            JOIN users u ON mp.user_id = u.id 
            ORDER BY mp.full_name
        """)
        mentors = cursor.fetchall()
        cursor.close()
        connection.close()
        
        return render_template('student/profile.html', mentors=mentors)
    
    return redirect(url_for('student_dashboard'))


@app.route('/student/query/<int:query_id>')
def student_query_detail(query_id):
    if 'user_id' not in session or session['role'] != 'student':
        return redirect(url_for('login'))
    
    connection = get_db_connection()
    if connection:
        cursor = connection.cursor(dictionary=True)
        
        # Get query details
        cursor.execute("""
            SELECT sq.*, qc.name as category_name, u.username as mentor_username, 
                   mp.full_name as mentor_name, sp.full_name as student_name
            FROM student_queries sq 
            JOIN query_categories qc ON sq.category_id = qc.id 
            JOIN users u ON sq.mentor_id = u.id 
            JOIN mentor_profiles mp ON u.id = mp.user_id
            JOIN student_profiles sp ON sq.student_id = sp.user_id
            WHERE sq.id = %s AND sq.student_id = %s
        """, (query_id, session['user_id']))
        query = cursor.fetchone()
        
        if not query:
            flash('Query not found', 'danger')
            return redirect(url_for('student_dashboard'))
        
        # Get response if exists
        cursor.execute("""
            SELECT qr.*, 
                   CASE 
                       WHEN qr.response_type = 'mentor' THEN mp.full_name
                       WHEN qr.response_type = 'hod' THEN hp.full_name
                   END as responder_name
            FROM query_responses qr
            LEFT JOIN mentor_profiles mp ON qr.response_type = 'mentor' AND qr.responder_id = mp.user_id
            LEFT JOIN hod_profiles hp ON qr.response_type = 'hod' AND qr.responder_id = hp.user_id
            WHERE qr.query_id = %s
            ORDER BY qr.created_at DESC
        """, (query_id,))
        responses = cursor.fetchall()
        
        cursor.close()
        connection.close()
        
        return render_template('student/query_detail.html', query=query, responses=responses)
    
    return redirect(url_for('student_dashboard'))

# Mentor routes
@app.route('/mentor/response/<int:query_id>', methods=['GET', 'POST'])
def mentor_response(query_id):
    if 'user_id' not in session or session['role'] != 'mentor':
        return redirect(url_for('login'))

    connection = get_db_connection()
    if not connection:
        flash('Database connection error', 'danger')
        return redirect(url_for('mentor_dashboard'))

    try:
        cursor = connection.cursor(dictionary=True)

        # Get query details and verify mentor owns this query
        cursor.execute("""
            SELECT sq.*, qc.name as category, sp.full_name as student_name
            FROM student_queries sq
            JOIN query_categories qc ON sq.category_id = qc.id
            JOIN student_profiles sp ON sq.student_id = sp.user_id
            WHERE sq.id = %s AND sq.mentor_id = %s
        """, (query_id, session['user_id']))
        query = cursor.fetchone()

        if not query:
            flash('Query not found or not assigned to you', 'danger')
            return redirect(url_for('mentor_dashboard'))

        if request.method == 'POST':
            response_text = request.form.get('response_text')
            action = request.form.get('action')

            if not response_text:
                flash('Response text is required', 'danger')
                return redirect(url_for('mentor_response', query_id=query_id))

            # Get mentor's full name
            cursor.execute("SELECT full_name FROM mentor_profiles WHERE user_id = %s", (session['user_id'],))
            mentor_name = cursor.fetchone()['full_name']

            if action == 'solve':
                # Insert response
                cursor.execute("""
                    INSERT INTO query_responses 
                    (query_id, responder_id, response_type, response_text, responder_name)
                    VALUES (%s, %s, 'mentor', %s, %s)
                """, (query_id, session['user_id'], response_text, mentor_name))

                # Update query status
                cursor.execute("""
                    UPDATE student_queries 
                    SET status = 'solved', solved_at = NOW() 
                    WHERE id = %s
                """, (query_id,))

                # Create notification for student
                cursor.execute("""
                    INSERT INTO notifications 
                    (user_id, message, related_query_id)
                    VALUES (%s, %s, %s)
                """, (query['student_id'], f"Your query has been resolved by {mentor_name}", query_id))

                connection.commit()
                flash('Query marked as solved and response saved!', 'success')
                return redirect(url_for('mentor_dashboard'))

            elif action == 'forward':
                # Similar logic for forwarding to HOD
                pass

    except Exception as e:
        connection.rollback()
        flash(f'Error processing response: {str(e)}', 'danger')
    finally:
        cursor.close()
        connection.close()

    return render_template('mentor/response_form.html', query=query)
@app.route('/mentor/dashboard')
def mentor_dashboard():
    if 'user_id' not in session or session['role'] != 'mentor':
        return redirect(url_for('login'))

    # Initialize default stats
    stats = {
        'total_queries': 0,
        'solved_queries': 0,
        'pending_queries': 0,
        'forwarded_queries': 0
    }

    connection = get_db_connection()
    if not connection:
        flash('Database connection error', 'danger')
        return render_template('mentor/dashboard.html',
                            profile=None,
                            notifications=[],
                            stats=stats,
                            queries=[])

    try:
        cursor = connection.cursor(dictionary=True)
        
        # Get query stats for this mentor
        cursor.execute("""
            SELECT 
                COUNT(*) as total_queries,
                SUM(CASE WHEN status IN ('solved', 'solved_by_hod') THEN 1 ELSE 0 END) as solved_queries,
                SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) as pending_queries,
                SUM(CASE WHEN status = 'forwarded_to_hod' THEN 1 ELSE 0 END) as forwarded_queries
            FROM student_queries 
            WHERE mentor_id = %s
        """, (session['user_id'],))
        db_stats = cursor.fetchone()
        
        if db_stats:  # Only update if we got results
            stats.update(db_stats)
        
        # Get recent queries
        cursor.execute("""
            SELECT sq.*, qc.name as category_name, sp.full_name as student_name
            FROM student_queries sq
            JOIN query_categories qc ON sq.category_id = qc.id
            JOIN student_profiles sp ON sq.student_id = sp.user_id
            WHERE sq.mentor_id = %s
            ORDER BY sq.created_at DESC
            LIMIT 5
        """, (session['user_id'],))
        queries = cursor.fetchall()
        
        # Get mentor profile
        cursor.execute("SELECT * FROM mentor_profiles WHERE user_id = %s", (session['user_id'],))
        profile = cursor.fetchone()
        
        # Get notifications
        cursor.execute("""
            SELECT * FROM notifications 
            WHERE user_id = %s 
            ORDER BY created_at DESC 
            LIMIT 5
        """, (session['user_id'],))
        notifications = cursor.fetchall()
        
        return render_template('mentor/dashboard.html',
                            profile=profile,
                            notifications=notifications,
                            stats=stats,
                            queries=queries)
        
    except Exception as e:
        flash(f'Error loading dashboard: {str(e)}', 'danger')
        return render_template('mentor/dashboard.html',
                            profile=None,
                            notifications=[],
                            stats=stats,
                            queries=[])
    finally:
        if connection:
            cursor.close()
            connection.close()
@app.route('/mentor/student_query_detail', methods=['POST'])
def mentor_solve_query(query_id):
    print(query_id)
    if 'user_id' not in session or session['role'] != 'mentor':
        return redirect(url_for('login'))

    response_text = request.form.get('response_text')
    if not response_text:
        flash('Response text cannot be empty', 'danger')
        return redirect(url_for('mentor_query_detail', query_id=query_id))

    connection = get_db_connection()
    if not connection:
        flash('Database connection error', 'danger')
        return redirect(url_for('mentor_dashboard'))

    try:
        cursor = connection.cursor(dictionary=True)

        # Verify the query belongs to this mentor
        cursor.execute("""
            SELECT student_id FROM student_queries 
            WHERE id = %s AND mentor_id = %s
        """, (query_id, session['user_id']))
        query = cursor.fetchone()

        if not query:
            flash('Query not found or not assigned to you', 'danger')
            return redirect(url_for('mentor_dashboard'))

        # Get mentor's name
        cursor.execute("SELECT full_name FROM mentor_profiles WHERE user_id = %s", (session['user_id'],))
        mentor = cursor.fetchone()
        mentor_name = mentor['full_name'] if mentor else "Your mentor"

        # 1. Store the response
        cursor.execute("""
            INSERT INTO query_responses 
            (query_id, responder_id, response_text)
            VALUES (%s, %s, %s)
        """, (query_id, session['user_id'], response_text))

        # 2. Update query status
        cursor.execute("""
            UPDATE student_queries 
            SET status = 'solved', solved_at = NOW()
            WHERE id = %s
        """, (query_id,))

        # 3. Create notification for student
        cursor.execute("""
            INSERT INTO notifications 
            (user_id, message, related_query_id)
            VALUES (%s, %s, %s)
        """, (query['student_id'], 
             f"Your query has been resolved by {mentor_name}. View response", 
             query_id))

        connection.commit()
        flash('Response submitted and query marked as solved!', 'success')

    except Exception as e:
        connection.rollback()
        flash(f'Error processing response: {str(e)}', 'danger')
    finally:
        if connection:
            cursor.close()
            connection.close()

    return redirect(url_for('mentor_dashboard'))



@app.route('/test_add_response/<int:query_id>')
def test_add_response(query_id):
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute("""
            INSERT INTO query_responses 
            (query_id, response_type, message, responder_id, created_at)
            VALUES (%s, 'mentor', 'Test response message', 1, NOW())
            """, (query_id,))
        connection.commit()
        return "Test response added"
    except Exception as e:
        return f"Error: {str(e)}"

@app.route('/hod/dashboard')
def hod_dashboard():
    if 'user_id' not in session or session['role'] != 'hod':
        return redirect(url_for('login'))
    
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        if not connection:
            flash('Database connection error', 'danger')
            return render_template('hod/dashboard.html', 
                                profile=None, 
                                notifications=[], 
                                stats=None, 
                                queries=[])

        cursor = connection.cursor(dictionary=True)
        
        # Get HOD profile with error handling
        cursor.execute("SELECT * FROM hod_profiles WHERE user_id = %s", (session['user_id'],))
        profile = cursor.fetchone()
        
        if not profile or not profile.get('department'):
            flash('HOD profile not complete. Please set up your department.', 'danger')
            return redirect(url_for('hod_profile'))
        
        # Get notifications
        notifications = []
        cursor.execute("""
            SELECT * FROM notifications 
            WHERE user_id = %s 
            ORDER BY created_at DESC 
            LIMIT 5
        """, (session['user_id'],))
        notifications = cursor.fetchall()
        
        # Initialize default stats
        stats = {
            'total_queries': 0,
            'solved_queries': 0,
            'pending_queries': 0
        }
        
        # Get query stats
        cursor.execute("""
            SELECT 
                COUNT(*) as total_queries,
                SUM(CASE WHEN status = 'solved_by_hod' THEN 1 ELSE 0 END) as solved_queries,
                SUM(CASE WHEN status = 'forwarded_to_hod' THEN 1 ELSE 0 END) as pending_queries
            FROM student_queries 
            WHERE status = 'forwarded_to_hod' 
            AND student_id IN (
                SELECT sp.user_id 
                FROM student_profiles sp 
                WHERE sp.department = %s
            )
        """, (profile['department'],))
        stats_result = cursor.fetchone()
        if stats_result:
            stats = stats_result
        
        # Get recent queries
        queries = []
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
        """, (profile['department'],))
        queries = cursor.fetchall()
        
        return render_template('hod/dashboard.html', 
                            profile=profile, 
                            notifications=notifications,
                            stats=stats,
                            queries=queries)
        
    except Exception as e:
        flash(f'Error loading dashboard: {str(e)}', 'danger')
        app.logger.error(f"HOD Dashboard Error: {str(e)}")
        return render_template('hod/dashboard.html', 
                            profile=None, 
                            notifications=[], 
                            stats=None, 
                            queries=[])
    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()
@app.route('/hod/query/<int:query_id>', methods=['GET', 'POST'])
def hod_query_detail(query_id):
    if 'user_id' not in session or session['role'] != 'hod':
        return redirect(url_for('login'))
    
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        if not connection:
            flash('Database connection error', 'danger')
            return redirect(url_for('hod_dashboard'))

        cursor = connection.cursor(dictionary=True)
        
        # Get HOD information
        cursor.execute("""
            SELECT hp.department, hp.full_name 
            FROM hod_profiles hp 
            WHERE hp.user_id = %s
        """, (session['user_id'],))
        hod = cursor.fetchone()
        
        if not hod:
            flash('HOD profile not found', 'danger')
            return redirect(url_for('hod_dashboard'))

        # Get query details with department check
        cursor.execute("""
            SELECT sq.*, qc.name as category_name, 
                   sp.full_name as student_name, sp.uid as student_uid,
                   mp.full_name as mentor_name, sp.user_id as student_id,
                   mp.user_id as mentor_id
            FROM student_queries sq
            JOIN query_categories qc ON sq.category_id = qc.id
            JOIN student_profiles sp ON sq.student_id = sp.user_id
            JOIN mentor_profiles mp ON sq.mentor_id = mp.user_id
            WHERE sq.id = %s 
            AND sq.status = 'forwarded_to_hod'
            AND sp.department = %s
        """, (query_id, hod['department']))
        query = cursor.fetchone()
        
        if not query:
            flash('Query not found or not in your department', 'danger')
            return redirect(url_for('hod_dashboard'))

        if request.method == 'POST':
            response_text = request.form.get('response', '').strip()
            if not response_text:
                flash('Response cannot be empty', 'danger')
                return redirect(url_for('hod_query_detail', query_id=query_id))

            try:
                # Save HOD response with all required fields
                cursor.execute("""
                    INSERT INTO query_responses (
                        query_id, 
                        responder_id, 
                        response_type, 
                        response_text,
                        created_at
                    ) VALUES (
                        %s, %s, 'hod', %s, NOW()
                    )
                """, (
                    query_id,
                    session['user_id'],  # HOD's user_id as responder_id
                    response_text,
                 # HOD's name
                ))
                
                # Update query status
                cursor.execute("""
                    UPDATE student_queries 
                    SET status = 'solved_by_hod',
                        solved_at = NOW(),
                        solved_by = %s
                    WHERE id = %s
                """, (session['user_id'], query_id))
                
                # Create notifications
                notifications = [
                    (query['student_id'], f"HOD {hod['full_name']} resolved your query", query_id),
                    (query['mentor_id'], f"HOD resolved the query you forwarded", query_id)
                ]
                
                for user_id, message, related_id in notifications:
                    cursor.execute("""
                        INSERT INTO notifications (
                            user_id, 
                            message, 
                            related_query_id,
                            type,
                            created_at
                        ) VALUES (%s, %s, %s, 'query_resolved', NOW())
                    """, (user_id, message, related_id))
                
                connection.commit()
                flash('Response submitted successfully!', 'success')
                return redirect(url_for('hod_query_detail', query_id=query_id))
                
            except Exception as e:
                connection.rollback()
                flash(f'Error saving response: {str(e)}', 'danger')
                app.logger.error(f"HOD response error: {str(e)}")

        # Get existing responses
        cursor.execute("""
            SELECT * FROM query_responses 
            WHERE query_id = %s 
            ORDER BY created_at DESC
        """, (query_id,))
        responses = cursor.fetchall()
        
        return render_template('hod/query_detail.html', 
                            query=query, 
                            responses=responses,
                            hod_name=hod['full_name'])
        
    except Exception as e:
        flash(f'System error: {str(e)}', 'danger')
        app.logger.error(f"HOD query detail error: {str(e)}")
        return redirect(url_for('hod_dashboard'))
    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()
@app.before_request
def check_hod_profile():
    if 'user_id' in session and session['role'] == 'hod' \
       and request.endpoint not in ['hod_profile', 'static', 'logout']:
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


@app.route('/mentor/query/<int:query_id>/forward', methods=['POST'])
def mentor_forward_to_hod(query_id):
    print(query_id)
    selected_hod_id = request.form.get('hod_id')
    forward_reason = request.form.get('forward_reason', '')
    print(selected_hod_id, forward_reason)
    try:
        if 'user_id' not in session or session['role'] != 'mentor':
            return redirect(url_for('login'))

        connection = get_db_connection()
        if not connection:
            flash('Database connection error', 'danger')
            return redirect(url_for('mentor_dashboard'))

        cursor = connection.cursor(dictionary=True)
        
        # 1. First get the existing query
        cursor.execute("""
            SELECT id, title, description 
            FROM student_queries 
            WHERE id = %s
        """, (query_id,))
        query = cursor.fetchone()
        
        if not query:
            flash('Query not found', 'danger')
            return redirect(url_for('mentor_dashboard'))

        # 2. Process forwarding
        hod_id = request.form.get('hod_id')
        if not hod_id:
            flash('Please select a HOD', 'danger')
            return redirect(url_for('mentor_query_detail', query_id=query_id))

        forward_reason = request.form.get('forward_reason', '')

        # 3. Update query status
        cursor.execute("""
            UPDATE student_queries
            SET status = 'forwarded_to_hod',
                forwarded_at = NOW(),
                forwarded_reason = %s,
                forwarded_by = %s,
                forwarded_to = %s
            WHERE id = %s
        """, (forward_reason, session['user_id'], hod_id, query_id))
        
        # 4. Create notification
        cursor.execute("""
            INSERT INTO notifications 
            (user_id, title, message, related_id, type)
            VALUES (%s, %s, %s, %s, 'query_forwarded')
        """, (hod_id, 
             f"Query: {query['title']}",  # Using the title we fetched
             f"Forwarded: {forward_reason}", 
             query_id))
        
        connection.commit()
        flash('Query forwarded successfully!', 'success')
        
    except Exception as e:
        connection.rollback()
        flash(f'Database error: {str(e)}', 'danger')
    finally:
        cursor.close()
        connection.close()
    
    return redirect(url_for('mentor_query_detail', query_id=query_id))
@app.route('/mentor/query/<int:query_id>/respond', methods=['POST'])
def mentor_respond_to_query(query_id):
    
    
    if 'user_id' not in session or session['role'] != 'mentor':
        return redirect(url_for('login'))

    connection = get_db_connection()
    if not connection:
        flash('Database connection error', 'danger')
        return redirect(url_for('mentor_query_detail', query_id=query_id))
    
    try:
        cursor = connection.cursor(dictionary=True)
        response_text = request.form.get('response_text', '').strip()
        
        if not response_text:
            flash('Response text cannot be empty', 'danger')
            return redirect(url_for('mentor_query_detail', query_id=query_id))

        # 1. Store the response
        cursor.execute("""
            INSERT INTO query_responses 
            (query_id, responder_id, response_type, response_text)
            VALUES (%s, %s, 'mentor', %s)
        """, (query_id, session['user_id'], response_text))

        # 2. Update query status to 'completed'
        cursor.execute("""
            UPDATE student_queries 
            SET status = 'completed', 
                completed_at = NOW()
            WHERE id = %s
        """, (query_id,))

        # 3. Get mentor and student details
        cursor.execute("""
            SELECT sp.user_id as student_id, mp.full_name as mentor_name
            FROM student_queries sq
            JOIN student_profiles sp ON sq.student_id = sp.user_id
            JOIN mentor_profiles mp ON sq.mentor_id = mp.user_id
            WHERE sq.id = %s
        """, (query_id,))
        details = cursor.fetchone()

        # 4. Create notification for student
        cursor.execute("""
            INSERT INTO notifications 
            (user_id, message, related_query_id)
            VALUES (%s, %s, %s)
        """, (details['student_id'], 
             f"Your query has been resolved by {details['mentor_name']}", 
             query_id))

        connection.commit()
        flash('Response submitted and query marked as completed!', 'success')
        return redirect(url_for('mentor_dashboard'))

    except Exception as e:
        connection.rollback()
        flash(f'Error submitting response: {str(e)}', 'danger')
        return redirect(url_for('mentor_query_detail', query_id=query_id))
    finally:
        if connection:
            cursor.close()
            connection.close()

@app.route('/get_notifications')
def get_notifications():
    if 'user_id' not in session:
        return jsonify({})
    
    connection = get_db_connection()
    if not connection:
        return jsonify({})
    
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute("""
            SELECT message FROM notifications 
            WHERE user_id = %s AND is_read = 0
            ORDER BY created_at DESC LIMIT 1
        """, (session['user_id'],))
        notification = cursor.fetchone()
        
        if notification:
            # Mark as read
            cursor.execute("""
                UPDATE notifications SET is_read = 1 
                WHERE user_id = %s
            """, (session['user_id'],))
            connection.commit()
            return jsonify({'message': notification['message']})
        
        return jsonify({})
    except Exception as e:
        return jsonify({})
    finally:
        if connection:
            cursor.close()
            connection.close()

if __name__ == '__main__':
    app.run(debug=True)