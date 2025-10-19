from flask import Flask, render_template, request, jsonify, send_file
from flask_sqlalchemy import SQLAlchemy
from flask_bcrypt import Bcrypt
import jwt
import datetime
from functools import wraps
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
import io
import os

app = Flask(__name__, template_folder="templates", static_folder="static")
app.config['SECRET_KEY'] = 'your_secret_key_here'  # change this for production
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///resume.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
bcrypt = Bcrypt(app)

# ----------------------------
# Models
# ----------------------------
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    role = db.Column(db.String(20), default='student')

class Resume(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    skills = db.Column(db.String(1000), default='')
    projects = db.Column(db.String(1000), default='')
    certifications = db.Column(db.String(1000), default='')

# ----------------------------
# Helpers / Auth
# ----------------------------
def token_required(f):
    @wraps(f)
    def decorator(*args, **kwargs):
        token = request.headers.get('x-access-token')
        if not token:
            return jsonify({'message': 'Token missing!'}), 401
        try:
            data = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'])
            current_user = User.query.filter_by(id=data['user_id']).first()
            if not current_user:
                raise Exception("User not found")
        except Exception as e:
            return jsonify({'message': 'Invalid token!', 'error': str(e)}), 401
        return f(current_user, *args, **kwargs)
    return decorator

# ----------------------------
# Frontend
# ----------------------------
@app.route('/')
def home():
    return render_template('index.html')

# ----------------------------
# Auth APIs
# ----------------------------
@app.route('/register', methods=['POST'])
def register():
    data = request.json or {}
    username = data.get('username','').strip()
    password = data.get('password','')
    if not username or not password:
        return jsonify({'message':'username and password required'}), 400
    if User.query.filter_by(username=username).first():
        return jsonify({'message':'Username already exists'}), 400
    hashed = bcrypt.generate_password_hash(password).decode('utf-8')
    user = User(username=username, password=hashed)
    db.session.add(user)
    db.session.commit()
    return jsonify({'message': 'User registered successfully!'})

@app.route('/login', methods=['POST'])
def login():
    data = request.json or {}
    user = User.query.filter_by(username=data.get('username')).first()
    if user and bcrypt.check_password_hash(user.password, data.get('password','')):
        token = jwt.encode({
            'user_id': user.id,
            'exp': datetime.datetime.utcnow() + datetime.timedelta(hours=6)
        }, app.config['SECRET_KEY'], algorithm='HS256')
        # pyjwt returns str
        return jsonify({'token': token})
    return jsonify({'message': 'Invalid credentials!'}), 401

@app.route('/me', methods=['GET'])
@token_required
def me(current_user):
    return jsonify({'id': current_user.id, 'username': current_user.username, 'role': current_user.role})

# ----------------------------
# Resume APIs
# ----------------------------
@app.route('/resume', methods=['GET'])
@token_required
def get_resume(current_user):
    resume = Resume.query.filter_by(user_id=current_user.id).first()
    if not resume:
        resume = Resume(user_id=current_user.id)
        db.session.add(resume)
        db.session.commit()
    return jsonify({
        'skills': resume.skills,
        'projects': resume.projects,
        'certifications': resume.certifications
    })

@app.route('/resume', methods=['POST'])
@token_required
def update_resume(current_user):
    data = request.json or {}
    resume = Resume.query.filter_by(user_id=current_user.id).first()
    if not resume:
        resume = Resume(user_id=current_user.id)
        db.session.add(resume)
    resume.skills = data.get('skills', resume.skills)
    resume.projects = data.get('projects', resume.projects)
    resume.certifications = data.get('certifications', resume.certifications)
    db.session.commit()
    return jsonify({'message': 'Resume updated successfully!'})

@app.route('/activity', methods=['POST'])
@token_required
def add_activity(current_user):
    data = request.json or {}
    resume = Resume.query.filter_by(user_id=current_user.id).first()
    if not resume:
        resume = Resume(user_id=current_user.id)
        db.session.add(resume)
    if data.get('skill'):
        resume.skills = (resume.skills + (", " if resume.skills else "") + data['skill']).strip()
    if data.get('project'):
        resume.projects = (resume.projects + (", " if resume.projects else "") + data['project']).strip()
    if data.get('certification'):
        resume.certifications = (resume.certifications + (", " if resume.certifications else "") + data['certification']).strip()
    db.session.commit()
    return jsonify({'message': 'Activity added & resume updated!'})

# ----------------------------
# PDF Generation
# ----------------------------
@app.route('/download_resume', methods=['GET'])
@token_required
def download_resume(current_user):
    resume = Resume.query.filter_by(user_id=current_user.id).first()
    if not resume:
        resume = Resume(user_id=current_user.id)
        db.session.add(resume)
        db.session.commit()

    buffer = io.BytesIO()
    p = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    # Simple formatted resume
    margin = 40
    y = height - margin
    p.setFont("Helvetica-Bold", 18)
    p.drawString(margin, y, f"{current_user.username} — Professional Resume")
    y -= 30

    p.setFont("Helvetica-Bold", 12)
    p.drawString(margin, y, "Skills:")
    p.setFont("Helvetica", 11)
    p.drawString(margin + 60, y, resume.skills or "None")
    y -= 20

    p.setFont("Helvetica-Bold", 12)
    p.drawString(margin, y, "Projects:")
    p.setFont("Helvetica", 11)
    lines = (resume.projects or "None").split(", ")
    for line in lines:
        if y < 80:
            p.showPage(); y = height - margin
        p.drawString(margin + 60, y, "- " + (line or ""))
        y -= 16

    y -= 8
    p.setFont("Helvetica-Bold", 12)
    p.drawString(margin, y, "Certifications:")
    y -= 16
    p.setFont("Helvetica", 11)
    lines = (resume.certifications or "None").split(", ")
    for line in lines:
        if y < 80:
            p.showPage(); y = height - margin
        p.drawString(margin + 60, y, "- " + (line or ""))
        y -= 16

    # Footer
    p.setFont("Helvetica-Oblique", 9)
    p.drawString(margin, 30, f"Generated by Connected Resume System — {datetime.datetime.utcnow().date()}")

    p.save()
    buffer.seek(0)

    return send_file(buffer, as_attachment=True, download_name=f"{current_user.username}_resume.pdf", mimetype='application/pdf')

# ----------------------------
# Run
# ----------------------------
if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)
