import os
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from sqlalchemy import or_, and_

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your-secret-key-change-this'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///database.db'
app.config['UPLOAD_FOLDER'] = os.path.join('static', 'uploads')
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max upload

if not os.path.exists(app.config['UPLOAD_FOLDER']):
    os.makedirs(app.config['UPLOAD_FOLDER'])

db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

# Models
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(150), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(50), default='user') # admin, user
    department = db.Column(db.String(100)) # Department name

class Incoming(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    serial_number = db.Column(db.String(50), unique=True, nullable=False)
    receipt_date = db.Column(db.Date, default=datetime.utcnow)
    sender_entity = db.Column(db.String(200), nullable=False)
    sender_ref_number = db.Column(db.String(100))
    sender_ref_date = db.Column(db.Date)
    subject = db.Column(db.String(500), nullable=False)
    notes = db.Column(db.Text)
    attachment_path = db.Column(db.String(500))
    current_department = db.Column(db.String(100)) 
    status = db.Column(db.String(50), default='New') # New, In Progress, Completed
    
    referrals = db.relationship('Referral', backref='incoming', lazy=True)

class Outgoing(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    serial_number = db.Column(db.String(50), unique=True, nullable=False)
    issue_date = db.Column(db.Date, default=datetime.utcnow)
    recipient_entity = db.Column(db.String(200), nullable=False)
    subject = db.Column(db.String(500), nullable=False)
    body = db.Column(db.Text)
    attachment_path = db.Column(db.String(500))
    linked_incoming_id = db.Column(db.Integer, db.ForeignKey('incoming.id'), nullable=True)
    send_method = db.Column(db.String(50)) # Manual, Mail, Email
    delivery_status = db.Column(db.String(50), default='Pending') # Pending, Delivered
    
    linked_incoming = db.relationship('Incoming', backref='outgoings')
    referrals = db.relationship('Referral', backref='outgoing', lazy=True)

class Referral(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    transaction_type = db.Column(db.String(20), nullable=False) # 'incoming' or 'outgoing'
    incoming_id = db.Column(db.Integer, db.ForeignKey('incoming.id'), nullable=True)
    outgoing_id = db.Column(db.Integer, db.ForeignKey('outgoing.id'), nullable=True)
    
    from_dept = db.Column(db.String(100))
    to_dept = db.Column(db.String(100), nullable=False)
    notes = db.Column(db.Text)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    status = db.Column(db.String(50), default='Pending') # Pending, Accepted, Completed
    user_id = db.Column(db.Integer, db.ForeignKey('user.id')) 

    user = db.relationship('User', backref='referrals')

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# Helper functions
def save_file(file):
    if file and file.filename:
        filename = secure_filename(file.filename)
        # Add timestamp to filename to prevent duplicates
        filename = f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{filename}"
        file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
        return filename
    return None

def generate_serial(type_prefix):
    # Simple serial generator: YEAR-COUNT
    year = datetime.now().year
    count = 0
    if type_prefix == 'IN':
        count = Incoming.query.filter(Incoming.serial_number.like(f'{type_prefix}-{year}-%')).count()
    else:
        count = Outgoing.query.filter(Outgoing.serial_number.like(f'{type_prefix}-{year}-%')).count()
    return f"{type_prefix}-{year}-{count + 1:04d}"

# Routes
@app.route('/')
@login_required
def index():
    # Dashboard Stats
    today = datetime.now().date()
    incoming_today = Incoming.query.filter(Incoming.receipt_date == today).count()
    incoming_month = Incoming.query.filter(db.extract('month', Incoming.receipt_date) == today.month).count()
    outgoing_count = Outgoing.query.count()
    late_transactions = Incoming.query.filter(Incoming.status == 'In Progress').count() # Placeholder logic
    
    # Department Stats (Example)
    my_referrals = Referral.query.filter_by(to_dept=current_user.department, status='Pending').all()
    
    return render_template('dashboard.html', 
                           incoming_today=incoming_today,
                           incoming_month=incoming_month,
                           outgoing_count=outgoing_count,
                           late_transactions=late_transactions,
                           my_referrals=my_referrals)

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            return redirect(url_for('index'))
        flash('اسم المستخدم أو كلمة المرور غير صحيحة')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        department = request.form.get('department')
        if User.query.filter_by(username=username).first():
            flash('اسم المستخدم موجود مسبقاً')
        else:
            hashed_pw = generate_password_hash(password)
            new_user = User(username=username, password_hash=hashed_pw, department=department)
            db.session.add(new_user)
            db.session.commit()
            flash('تم إنشاء الحساب بنجاح')
            return redirect(url_for('login'))
    return render_template('register.html')

# Incoming Routes
@app.route('/incoming')
@login_required
def incoming_list():
    page = request.args.get('page', 1, type=int)
    incomings = Incoming.query.order_by(Incoming.receipt_date.desc()).paginate(page=page, per_page=10)
    return render_template('incoming_list.html', incomings=incomings)

@app.route('/incoming/new', methods=['GET', 'POST'])
@login_required
def incoming_new():
    if request.method == 'POST':
        serial = generate_serial('IN')
        sender_entity = request.form.get('sender_entity')
        sender_ref_number = request.form.get('sender_ref_number')
        sender_ref_date = datetime.strptime(request.form.get('sender_ref_date'), '%Y-%m-%d').date() if request.form.get('sender_ref_date') else None
        subject = request.form.get('subject')
        notes = request.form.get('notes')
        refer_to = request.form.get('refer_to')
        
        file = request.files.get('attachment')
        filename = save_file(file)
        
        new_incoming = Incoming(
            serial_number=serial,
            sender_entity=sender_entity,
            sender_ref_number=sender_ref_number,
            sender_ref_date=sender_ref_date,
            subject=subject,
            notes=notes,
            attachment_path=filename,
            current_department=refer_to,
            status='New'
        )
        db.session.add(new_incoming)
        db.session.flush() # To get ID
        
        # Auto referral
        if refer_to:
            referral = Referral(
                transaction_type='incoming',
                incoming_id=new_incoming.id,
                from_dept=current_user.department,
                to_dept=refer_to,
                notes='إحالة تلقائية عند التسجيل',
                user_id=current_user.id
            )
            db.session.add(referral)
            
        db.session.commit()
        flash(f'تم تسجيل الوارد بنجاح برقم {serial}')
        return redirect(url_for('incoming_list'))
    return render_template('incoming_form.html')

@app.route('/incoming/<int:id>')
@login_required
def incoming_detail(id):
    incoming = Incoming.query.get_or_404(id)
    return render_template('incoming_detail.html', incoming=incoming)

# Outgoing Routes
@app.route('/outgoing')
@login_required
def outgoing_list():
    page = request.args.get('page', 1, type=int)
    outgoings = Outgoing.query.order_by(Outgoing.issue_date.desc()).paginate(page=page, per_page=10)
    return render_template('outgoing_list.html', outgoings=outgoings)

@app.route('/outgoing/new', methods=['GET', 'POST'])
@login_required
def outgoing_new():
    if request.method == 'POST':
        serial = generate_serial('OUT')
        recipient_entity = request.form.get('recipient_entity')
        subject = request.form.get('subject')
        body = request.form.get('body')
        linked_incoming_id = request.form.get('linked_incoming_id')
        send_method = request.form.get('send_method')
        
        file = request.files.get('attachment')
        filename = save_file(file)
        
        new_outgoing = Outgoing(
            serial_number=serial,
            recipient_entity=recipient_entity,
            subject=subject,
            body=body,
            attachment_path=filename,
            linked_incoming_id=linked_incoming_id if linked_incoming_id else None,
            send_method=send_method,
            delivery_status='Pending'
        )
        db.session.add(new_outgoing)
        db.session.commit()
        flash(f'تم تسجيل الصادر بنجاح برقم {serial}')
        return redirect(url_for('outgoing_list'))
    
    # Get incoming list for linking
    incomings = Incoming.query.all()
    return render_template('outgoing_form.html', incomings=incomings)

@app.route('/outgoing/<int:id>')
@login_required
def outgoing_detail(id):
    outgoing = Outgoing.query.get_or_404(id)
    return render_template('outgoing_detail.html', outgoing=outgoing)

# Referral Routes
@app.route('/referral/add', methods=['POST'])
@login_required
def add_referral():
    type = request.form.get('type')
    id = request.form.get('id')
    to_dept = request.form.get('to_dept')
    notes = request.form.get('notes')
    
    referral = Referral(
        transaction_type=type,
        incoming_id=id if type == 'incoming' else None,
        outgoing_id=id if type == 'outgoing' else None,
        from_dept=current_user.department,
        to_dept=to_dept,
        notes=notes,
        user_id=current_user.id
    )
    
    if type == 'incoming':
        incoming = Incoming.query.get(id)
        incoming.current_department = to_dept
        incoming.status = 'In Progress'
    
    db.session.add(referral)
    db.session.commit()
    flash('تمت الإحالة بنجاح')
    
    if type == 'incoming':
        return redirect(url_for('incoming_detail', id=id))
    else:
        return redirect(url_for('outgoing_detail', id=id))

# Search Route
@app.route('/search')
@login_required
def search():
    query = request.args.get('q')
    results_incoming = []
    results_outgoing = []
    if query:
        search_pattern = f"%{query}%"
        results_incoming = Incoming.query.filter(
            or_(
                Incoming.serial_number.like(search_pattern),
                Incoming.subject.like(search_pattern),
                Incoming.sender_entity.like(search_pattern)
            )
        ).all()
        results_outgoing = Outgoing.query.filter(
            or_(
                Outgoing.serial_number.like(search_pattern),
                Outgoing.subject.like(search_pattern),
                Outgoing.recipient_entity.like(search_pattern)
            )
        ).all()
    
    return render_template('search.html', results_incoming=results_incoming, results_outgoing=results_outgoing, query=query)

# Initialization
with app.app_context():
    db.create_all()

if __name__ == '__main__':
    app.run(debug=True, port=5000)
