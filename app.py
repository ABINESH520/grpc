import os
import io
import hashlib
import uuid
import math
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, session, flash, send_file, abort # type: ignore
from werkzeug.utils import secure_filename # type: ignore
import openpyxl # type: ignore
import pyzipper # type: ignore
from typing import Dict, Any, Optional

app = Flask(__name__)
app.secret_key = 'super_secret_blockchain_key_12345'
app.config['UPLOAD_FOLDER'] = 'data/uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16 MB limit

DATA_DIR = 'data'
USERS_EXCEL = os.path.join(DATA_DIR, 'users.xlsx')
FILES_EXCEL = os.path.join(DATA_DIR, 'files.xlsx')
BLOCKCHAIN_EXCEL = os.path.join(DATA_DIR, 'blockchain.xlsx')

# ----- Utility Functions -----

def hash_string(text):
    return hashlib.sha256(str(text).encode('utf-8')).hexdigest()

def hash_file(filepath):
    sha256_hash = hashlib.sha256()
    try:
        with open(filepath, "rb") as f:
            for byte_block in iter(lambda: f.read(4096), b""):
                sha256_hash.update(byte_block)
        return sha256_hash.hexdigest()
    except FileNotFoundError:
        return None

def build_password_protected_zip(file_path, original_name, zip_password):
    with open(file_path, "rb") as source_file:
        source_bytes = source_file.read()

    zip_buffer = io.BytesIO()
    with pyzipper.AESZipFile(
        zip_buffer,
        "w",
        compression=pyzipper.ZIP_DEFLATED,
        encryption=pyzipper.WZ_AES
    ) as zip_file:
        zip_file.setpassword(zip_password.encode("utf-8"))
        zip_file.writestr(original_name, source_bytes)

    zip_buffer.seek(0)
    return zip_buffer

def send_protected_file_zip(stored_name, original_name, zip_password):
    zip_password = (zip_password or "").strip()
    if not zip_password:
        flash("A download ZIP passcode is required.", "danger")
        return None

    file_path = os.path.join(app.config['UPLOAD_FOLDER'], stored_name)
    if not os.path.exists(file_path):
        abort(404)

    zip_buffer = build_password_protected_zip(file_path, original_name, zip_password)
    zip_name = f"{os.path.splitext(original_name)[0]}.zip"

    return send_file(
        zip_buffer,
        as_attachment=True,
        download_name=zip_name,
        mimetype="application/zip"
    )

def format_size(size_bytes):
    if not isinstance(size_bytes, (int, float)):
        try:
            size_bytes = float(size_bytes)
        except (ValueError, TypeError):
            return "0 B"
        
    if size_bytes == 0:
        return "0 B"
        
    size_name = ("B", "KB", "MB", "GB", "TB")
    i = int(math.floor(math.log(size_bytes, 1024)))
    p = math.pow(1024, i)
    val = float(size_bytes) / float(p)
    s = float(f"{val:.2f}")
    return f"{s} {size_name[i]}"

# ----- Database Initialization -----

def init_excel_files():
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    
    if not os.path.exists(USERS_EXCEL):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Users"
        ws.append(["Username", "Email", "PasswordHash", "SecurityQuestion", "SecurityAnswerHash", "Role", "RegistrationDate"])
        # Add default admin
        ws.append(["admin", "admin@system.local", hash_string("admin123"), "Role?", hash_string("admin"), "admin", datetime.now().isoformat()])
        wb.save(USERS_EXCEL)
        
    if not os.path.exists(FILES_EXCEL):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Files"
        ws.append(["FileID", "Username", "OriginalName", "StoredName", "FileSize", "UploadDate", "FilePasswordHash", "BlockchainHash"])
        wb.save(FILES_EXCEL)
        
    if not os.path.exists(BLOCKCHAIN_EXCEL):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Blockchain"
        ws.append(["Index", "Timestamp", "Data", "PreviousHash", "Hash"])
        # Genesis block
        genesis_timestamp = datetime.now().isoformat()
        genesis_data = "Genesis Block"
        genesis_prev_hash = "0" * 64
        genesis_str = f"1{genesis_timestamp}{genesis_data}{genesis_prev_hash}"
        genesis_hash = hash_string(genesis_str)
        ws.append([1, genesis_timestamp, genesis_data, genesis_prev_hash, genesis_hash])
        wb.save(BLOCKCHAIN_EXCEL)

# ----- Authentication Decorators -----

from functools import wraps

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'username' not in session:
            flash("Please log in to access this page.", "warning")
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'username' not in session or session.get('role') != 'admin':
            flash("Administrator access required.", "danger")
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated_function

# ----- Database Access Functions -----

def get_user(username) -> Optional[Dict[str, Any]]:
    wb = openpyxl.load_workbook(USERS_EXCEL)
    ws = wb.active
    for row in ws.iter_rows(min_row=2, values_only=True):
        if str(row[0]) == username:
            return {
                "Username": str(row[0]), "Email": str(row[1]), "PasswordHash": str(row[2]),
                "SecurityQuestion": str(row[3]), "SecurityAnswerHash": str(row[4]),
                "Role": str(row[5]), "RegistrationDate": str(row[6])
            }
    return None

def add_user(username, email, password, sec_q, sec_a):
    wb = openpyxl.load_workbook(USERS_EXCEL)
    ws = wb.active
    ws.append([
        username, email, hash_string(password),
        sec_q, hash_string(sec_a.strip().lower()), "user", datetime.now().isoformat()
    ])
    wb.save(USERS_EXCEL)

def update_user_password(username, new_password):
    wb = openpyxl.load_workbook(USERS_EXCEL)
    ws = wb.active
    for row_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        if row[0] == username:
            ws.cell(row=row_idx, column=3, value=hash_string(new_password))
            wb.save(USERS_EXCEL)
            return True
    return False

def add_block_to_blockchain(data):
    wb = openpyxl.load_workbook(BLOCKCHAIN_EXCEL)
    ws = wb.active
    last_row = list(ws.iter_rows(values_only=True))[-1]
    last_index = last_row[0]
    last_hash = last_row[4]
    
    new_index = last_index + 1
    timestamp = datetime.now().isoformat()
    # Combine ingredients for hash
    block_str = f"{new_index}{timestamp}{data}{last_hash}"
    new_hash = hash_string(block_str)
    
    ws.append([new_index, timestamp, data, last_hash, new_hash])
    wb.save(BLOCKCHAIN_EXCEL)
    return new_hash

def get_blockchain():
    wb = openpyxl.load_workbook(BLOCKCHAIN_EXCEL)
    ws = wb.active
    blocks = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        blocks.append({
            "Index": row[0], "Timestamp": row[1], "Data": row[2],
            "PreviousHash": row[3], "Hash": row[4]
        })
    return blocks

def record_file(file_id, username, original_name, stored_name, file_size, file_pw_hash, block_hash):
    wb = openpyxl.load_workbook(FILES_EXCEL)
    ws = wb.active
    ws.append([
        file_id, username, original_name, stored_name, file_size,
        datetime.now().isoformat(), file_pw_hash, block_hash
    ])
    wb.save(FILES_EXCEL)

def get_files_by_user(username):
    wb = openpyxl.load_workbook(FILES_EXCEL)
    ws = wb.active
    files = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        if row[1] == username:
            files.append({
                "FileID": row[0], "Username": row[1], "OriginalName": row[2],
                "StoredName": row[3], "FileSize": row[4], "UploadDate": row[5],
                "FilePasswordHash": row[6], "BlockchainHash": row[7],
                "FormattedSize": format_size(row[4])
            })
    return files

def get_file_by_id(file_id) -> Optional[Dict[str, Any]]:
    wb = openpyxl.load_workbook(FILES_EXCEL)
    ws = wb.active
    for row in ws.iter_rows(min_row=2, values_only=True):
        if str(row[0]) == file_id:
            size_val = row[4] if row[4] is not None else 0
            return {
                "FileID": str(row[0]), "Username": str(row[1]), "OriginalName": str(row[2]),
                "StoredName": str(row[3]), "FileSize": size_val, "UploadDate": str(row[5]),
                "FilePasswordHash": str(row[6]) if row[6] else "", "BlockchainHash": str(row[7]),
                "FormattedSize": format_size(size_val)
            }
    return None

def get_all_users():
    wb = openpyxl.load_workbook(USERS_EXCEL)
    ws = wb.active
    users = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        users.append({
            "Username": row[0], "Email": row[1], "Role": row[5], "RegistrationDate": row[6]
        })
    return users

def get_all_files():
    wb = openpyxl.load_workbook(FILES_EXCEL)
    ws = wb.active
    files = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        files.append({
            "FileID": row[0], "Username": row[1], "OriginalName": row[2],
            "FileSize": row[4], "FormattedSize": format_size(row[4]), "UploadDate": row[5]
        })
    return files

def delete_user(username):
    wb = openpyxl.load_workbook(USERS_EXCEL)
    ws = wb.active
    user_deleted = False
    
    for row_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        if row[0] == username:
            user_role = row[5]
            if user_role == 'admin':
                return False, "Cannot delete admin accounts"
            ws.delete_rows(row_idx)
            user_deleted = True
            break
    
    if user_deleted:
        wb.save(USERS_EXCEL)
        return True, "User deleted successfully"
    return False, "User not found"

def delete_user_files(username):
    wb = openpyxl.load_workbook(FILES_EXCEL)
    ws = wb.active
    files_to_delete = []
    
    for row_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        if row[1] == username:
            files_to_delete.append({
                'row_idx': row_idx,
                'stored_name': row[3],
                'file_id': row[0]
            })
    
    for file_info in reversed(files_to_delete):
        ws.delete_rows(file_info['row_idx'])
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], file_info['stored_name'])
        if os.path.exists(file_path):
            os.remove(file_path)
    
    if files_to_delete:
        wb.save(FILES_EXCEL)
    
    return len(files_to_delete)

# ----- App Routes: Public & Info -----

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/about')
def about():
    return render_template('about.html')

@app.route('/features')
def features():
    return render_template('features.html')

@app.route('/contact')
def contact():
    return render_template('contact.html')

# ----- App Routes: Auth -----

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        user = get_user(username)
        if user is not None and user.get('PasswordHash') == hash_string(password):
            session['username'] = user.get('Username')
            session['role'] = user.get('Role')
            flash('Login successful!', 'success')
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid username or password', 'danger')
    return render_template('login.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']
        confirm_password = request.form['confirm_password']
        sec_q = request.form['security_question']
        sec_a = request.form['security_answer']
        
        if password != confirm_password:
            flash('Passwords do not match', 'danger')
            return redirect(url_for('signup'))
            
        if get_user(username):
            flash('Username already exists', 'danger')
            return redirect(url_for('signup'))
            
        add_user(username, email, password, sec_q, sec_a)
        flash('Registration successful! Please login.', 'success')
        return redirect(url_for('login'))
        
    return render_template('signup.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('index'))

@app.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        username = request.form['username']
        user = get_user(username)
        if user:
            session['reset_user'] = username
            return redirect(url_for('reset_password'))
        else:
            flash('User not found.', 'danger')
    return render_template('forgot_password.html')

@app.route('/reset_password', methods=['GET', 'POST'])
def reset_password():
    if 'reset_user' not in session:
        return redirect(url_for('forgot_password'))
        
    username = session['reset_user']
    user = get_user(username)
    if not user:
        flash('Session expired or user not found.', 'danger')
        return redirect(url_for('login'))
    
    if request.method == 'POST':
        sec_a_attempt = request.form['security_answer'].strip().lower()
        if hash_string(sec_a_attempt) == user.get('SecurityAnswerHash'):
            new_password = request.form['new_password']
            update_user_password(username, new_password)
            session.pop('reset_user', None)
            flash('Password successfully reset. You can now log in.', 'success')
            return redirect(url_for('login'))
        else:
            flash('Incorrect security answer.', 'danger')
            
    return render_template('reset_password.html', question=user.get('SecurityQuestion'))

# ----- App Routes: User Area -----

@app.route('/dashboard')
@login_required
def dashboard():
    files = get_files_by_user(session['username'])
    total_size = sum(f['FileSize'] for f in files)
    return render_template('dashboard.html', files=files, total_size=format_size(total_size), file_count=len(files))

@app.route('/profile')
@login_required
def profile():
    user = get_user(session['username'])
    return render_template('profile.html', user=user)

@app.route('/change_password', methods=['GET', 'POST'])
@login_required
def change_password():
    if request.method == 'POST':
        current_password = request.form['current_password']
        new_password = request.form['new_password']
        
        user = get_user(session['username'])
        if user and user.get('PasswordHash') == hash_string(current_password):
            update_user_password(session['username'], new_password)
            flash('Password successfully updated.', 'success')
            return redirect(url_for('profile'))
        else:
            flash('Incorrect current password.', 'danger')
            
    return render_template('change_password.html')

# ----- App Routes: Files & Blockchain -----

@app.route('/upload', methods=['GET', 'POST'])
@login_required
def upload():
    if request.method == 'POST':
        if 'file' not in request.files:
            flash('No file part', 'danger')
            return redirect(request.url)
        file = request.files['file']
        if file.filename == '':
            flash('No selected file', 'danger')
            return redirect(request.url)
            
        file_password = request.form.get('file_password', '')
        file_pw_hash = hash_string(file_password) if file_password else ''
            
        if file:
            original_filename = secure_filename(file.filename)
            file_id = str(uuid.uuid4())
            stored_name = f"{file_id}_{original_filename}"
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], stored_name)
            
            file.save(filepath)
            
            # File info
            file_size = os.path.getsize(filepath)
            file_hash = hash_file(filepath)
            
            # Record in blockchain
            block_data = f"FILE_UPLOAD|User:{session['username']}|File:{original_filename}|Size:{file_size}|Hash:{file_hash}"
            block_hash = add_block_to_blockchain(block_data)
            
            # Record in DB
            record_file(file_id, session['username'], original_filename, stored_name, file_size, file_pw_hash, block_hash)
            
            flash('File uploaded and secured on blockchain successfully!', 'success')
            return redirect(url_for('file_list'))
            
    return render_template('upload.html')

@app.route('/files')
@login_required
def file_list():
    files = get_files_by_user(session['username'])
    return render_template('file_list.html', files=files)

@app.route('/file/<file_id>')
@login_required
def file_details(file_id):
    file_info = get_file_by_id(file_id)
    if not file_info or file_info['Username'] != session['username']:
        abort(404)
    return render_template('file_details.html', file=file_info)

@app.route('/hash_preview/<file_id>', methods=['GET', 'POST'])
@login_required
def hash_preview(file_id):
    file_info = get_file_by_id(file_id)
    if file_info is None or not isinstance(file_info, dict):
        abort(404)
    assert isinstance(file_info, dict)
    if file_info.get('Username') != session.get('username'):
        abort(404)
        
    file_pw = file_info.get('FilePasswordHash')
    stored_name = str(file_info.get('StoredName', ''))
    orig_name = str(file_info.get('OriginalName', ''))

    if request.method == 'POST':
        password_attempt = request.form.get('file_password', '')
        zip_passcode_input = request.form.get('download_passcode', '').strip()

        if file_pw and hash_string(password_attempt) != file_pw:
            flash('Incorrect file password.', 'danger')
            return render_template('hash_preview.html', file=file_info)

        zip_passcode = zip_passcode_input or password_attempt
        zip_response = send_protected_file_zip(stored_name, orig_name, zip_passcode)
        if zip_response is not None:
            return zip_response
            
    return render_template('hash_preview.html', file=file_info)

# ----- App Routes: Recovery Flows -----

@app.route('/recovery_default/<file_id>', methods=['GET', 'POST'])
@login_required
def recovery_default(file_id):
    file_info = get_file_by_id(file_id)
    if file_info is None or not isinstance(file_info, dict):
        abort(404)
    assert isinstance(file_info, dict)
    if file_info.get('Username') != session.get('username'):
        abort(404)
        
    if request.method == 'POST':
        user = get_user(str(session.get('username', '')))
        account_password = request.form.get('account_password')
        if not isinstance(user, dict):
            flash('Invalid user.', 'danger')
            return render_template('recovery_default.html', file=file_info)
            
        if user.get('PasswordHash') == hash_string(account_password):
            zip_passcode = request.form.get('download_passcode', '').strip() or account_password
            zip_response = send_protected_file_zip(
                str(file_info.get('StoredName', '')),
                str(file_info.get('OriginalName', '')),
                zip_passcode
            )
            if zip_response is not None:
                return zip_response
        else:
            flash('Incorrect account password.', 'danger')
            
    return render_template('recovery_default.html', file=file_info)

@app.route('/recovery_details/<file_id>', methods=['GET', 'POST'])
@login_required
def recovery_details(file_id):
    file_info = get_file_by_id(file_id)
    if file_info is None or not isinstance(file_info, dict):
        abort(404)
    assert isinstance(file_info, dict)
    if file_info.get('Username') != session.get('username'):
        abort(404)
        
    if request.method == 'POST':
        filename_attempt = request.form.get('original_filename')
        size_attempt = request.form.get('file_size_bytes')
        zip_passcode = request.form.get('download_passcode', '').strip()
        
        if filename_attempt == str(file_info.get('OriginalName', '')) and str(size_attempt) == str(file_info.get('FileSize', 0)):
            zip_response = send_protected_file_zip(
                str(file_info.get('StoredName', '')),
                str(file_info.get('OriginalName', '')),
                zip_passcode
            )
            if zip_response is not None:
                return zip_response
        else:
            flash('File details do not match records.', 'danger')
            
    return render_template('recovery_details.html', file=file_info)

# ----- App Routes: Admin Area -----

@app.route('/admin')
@admin_required
def admin():
    users = get_all_users()
    files = get_all_files()
    total_storage = sum(f['FileSize'] for f in files)
    return render_template('admin.html', user_count=len(users), file_count=len(files), total_storage=format_size(total_storage))

@app.route('/admin/users')
@admin_required
def admin_users():
    users = get_all_users()
    return render_template('admin_users.html', users=users)

@app.route('/admin/files')
@admin_required
def admin_files():
    files = get_all_files()
    return render_template('admin_files.html', files=files)

@app.route('/admin/blockchain')
@admin_required
def admin_blockchain():
    blocks = get_blockchain()
    return render_template('admin_blockchain.html', blockchain=blocks)

@app.route('/admin/excel')
@admin_required
def admin_excel():
    dbs = {
        'Users (users.xlsx)': {
            "cols": ["Username", "Email", "PasswordHash", "SecurityQuestion", "SecurityAnswerHash", "Role", "RegistrationDate"],
            "data": [],
            "path": USERS_EXCEL
        },
        'Files (files.xlsx)': {
            "cols": ["FileID", "Username", "OriginalName", "StoredName", "FileSize", "UploadDate", "FilePasswordHash", "BlockchainHash"],
            "data": [],
            "path": FILES_EXCEL
        },
        'Blockchain (blockchain.xlsx)': {
            "cols": ["Index", "Timestamp", "Data", "PreviousHash", "Hash"],
            "data": [],
            "path": BLOCKCHAIN_EXCEL
        }
    }
    
    for db_name, db_info in dbs.items():
        try:
            wb = openpyxl.load_workbook(db_info["path"], data_only=True)
            ws = wb.active
            # Read rows omitting header
            rows = []
            for row in ws.iter_rows(min_row=2, values_only=True):
                # Convert any None values to empty string for cleaner display
                rows.append([str(cell) if cell is not None else "" for cell in row])
            dbs[db_name]["data"] = rows
        except Exception as e:
            # If for some reason file doesn't exist or is locked
            print(f"Error loading {db_info['path']}: {e}")
            pass

    return render_template('admin_excel.html', schemas=dbs)

@app.route('/admin/delete_user/<username>', methods=['POST'])
@admin_required
def admin_delete_user(username):
    if username == session['username']:
        flash("You cannot delete your own admin account.", "danger")
        return redirect(url_for('admin_users'))
    
    success, message = delete_user(username)
    if success:
        deleted_files_count = delete_user_files(username)
        block_data = f"USER_DELETE|Admin:{session['username']}|User:{username}|FilesDeleted:{deleted_files_count}"
        add_block_to_blockchain(block_data)
        flash(f"User '{username}' deleted successfully. {deleted_files_count} files removed.", "success")
    else:
        flash(message, "danger")
    
    return redirect(url_for('admin_users'))

# ----- Initializer & Runner -----

if __name__ == '__main__':
    init_excel_files()
    app.run(debug=True, port=5000)

