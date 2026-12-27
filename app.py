import os, io, base64
from datetime import date, datetime
from flask import Flask, render_template, request, redirect, url_for, flash, send_file, abort
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy import select, or_
import qrcode
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ["SECRET_KEY"]
database_url = os.environ.get("DATABASE_URL", "sqlite:///permits.db")
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
elif database_url.startswith("postgresql://"):
    database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("COOKIE_SECURE", "true").lower() == "true"
db = SQLAlchemy(app)
csrf = CSRFProtect(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    def set_password(self, password): self.password_hash = generate_password_hash(password)
    def check_password(self, password): return check_password_hash(self.password_hash, password)

class Counter(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    next_value = db.Column(db.Integer, nullable=False, default=1)

class Permit(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    permit_number = db.Column(db.String(40), unique=True, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    issue_date = db.Column(db.Date, nullable=False)
    delivery_date = db.Column(db.Date)
    company = db.Column(db.String(200), nullable=False)
    registration = db.Column(db.String(100)); company_phone = db.Column(db.String(60)); company_address = db.Column(db.String(250))
    driver = db.Column(db.String(200)); driver_id = db.Column(db.String(100)); driver_phone = db.Column(db.String(60))
    plate = db.Column(db.String(80)); owner = db.Column(db.String(200)); owner_id = db.Column(db.String(100))
    from_city = db.Column(db.String(150)); to_city = db.Column(db.String(150)); notes = db.Column(db.Text)
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    items = db.relationship("PermitItem", cascade="all, delete-orphan", lazy=True)

class PermitItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    permit_id = db.Column(db.Integer, db.ForeignKey("permit.id"), nullable=False)
    item_number = db.Column(db.String(60)); description = db.Column(db.String(250))
    quantity = db.Column(db.String(60)); weight = db.Column(db.String(80))

@login_manager.user_loader
def load_user(uid): return db.session.get(User, int(uid))

@app.context_processor
def globals_for_templates(): return {"year": date.today().year}

def initialize():
    with app.app_context():
        db.create_all()
        if not db.session.get(Counter, 1): db.session.add(Counter(id=1, next_value=1))
        username, password = os.environ.get("ADMIN_USERNAME", "admin"), os.environ.get("ADMIN_PASSWORD")
        if not password: raise RuntimeError("ADMIN_PASSWORD must be configured.")
        user = db.session.scalar(select(User).where(User.username == username))
        if not user:
            user = User(username=username); user.set_password(password); db.session.add(user)
        db.session.commit()

def new_number():
    counter = db.session.execute(select(Counter).where(Counter.id == 1).with_for_update()).scalar_one()
    n = counter.next_value; counter.next_value += 1; db.session.flush()
    return f"TP-{date.today().year}-{n:06d}"

@app.route("/")
@login_required
def index():
    q = request.args.get("q", "").strip()
    stmt = select(Permit).order_by(Permit.created_at.desc())
    if q: stmt = stmt.where(or_(Permit.permit_number.ilike(f"%{q}%"), Permit.company.ilike(f"%{q}%"), Permit.driver.ilike(f"%{q}%")))
    return render_template("index.html", permits=db.session.scalars(stmt.limit(150)).all(), q=q)

@app.route("/login", methods=["GET","POST"])
def login():
    if current_user.is_authenticated: return redirect(url_for("index"))
    if request.method == "POST":
        u = db.session.scalar(select(User).where(User.username == request.form.get("username","").strip()))
        if u and u.check_password(request.form.get("password","")):
            login_user(u); return redirect(url_for("index"))
        flash("Invalid username or password.", "error")
    return render_template("login.html")

@app.post("/logout")
@login_required
def logout(): logout_user(); return redirect(url_for("login"))

@app.route("/new", methods=["GET","POST"])
@login_required
def create_permit():
    if request.method == "POST":
        company = request.form.get("company","").strip()
        if not company: flash("Company name is required.", "error"); return redirect(url_for("create_permit"))
        try:
            issue = date.fromisoformat(request.form.get("issue_date") or date.today().isoformat())
            raw = request.form.get("delivery_date",""); delivery = date.fromisoformat(raw) if raw else None
        except ValueError: flash("Invalid date.", "error"); return redirect(url_for("create_permit"))
        p = Permit(permit_number=new_number(), issue_date=issue, delivery_date=delivery, company=company,
            registration=request.form.get("registration","").strip(), company_phone=request.form.get("company_phone","").strip(),
            company_address=request.form.get("company_address","").strip(), driver=request.form.get("driver","").strip(),
            driver_id=request.form.get("driver_id","").strip(), driver_phone=request.form.get("driver_phone","").strip(),
            plate=request.form.get("plate","").strip(), owner=request.form.get("owner","").strip(), owner_id=request.form.get("owner_id","").strip(),
            from_city=request.form.get("from_city","").strip(), to_city=request.form.get("to_city","").strip(),
            notes=request.form.get("notes","").strip(), created_by=current_user.id)
        for i, desc in enumerate(request.form.getlist("item_description[]")):
            nums=request.form.getlist("item_number[]"); qty=request.form.getlist("item_quantity[]"); weights=request.form.getlist("item_weight[]")
            p.items.append(PermitItem(item_number=nums[i] if i<len(nums) else "", description=desc,
                quantity=qty[i] if i<len(qty) else "", weight=weights[i] if i<len(weights) else ""))
        db.session.add(p); db.session.commit()
        flash("Permit saved: " + p.permit_number, "success"); return redirect(url_for("show_permit", pid=p.id))
    return render_template("form.html", today=date.today().isoformat())

@app.route("/permit/<int:pid>")
@login_required
def show_permit(pid):
    p=db.get_or_404(Permit,pid); img=qrcode.make(url_for("verify", number=p.permit_number, _external=True))
    b=io.BytesIO(); img.save(b,format="PNG"); qr=base64.b64encode(b.getvalue()).decode()
    return render_template("permit.html", permit=p, qr=qr)

@app.route("/verify/<number>")
def verify(number):
    p=db.session.scalar(select(Permit).where(Permit.permit_number==number))
    if not p: abort(404)
    return render_template("verify.html", permit=p)

@app.route("/permit/<int:pid>/pdf")
@login_required
def pdf(pid):
    p=db.get_or_404(Permit,pid); buf=io.BytesIO(); doc=SimpleDocTemplate(buf,pagesize=A4)
    st=getSampleStyleSheet(); title=ParagraphStyle("title",parent=st["Title"],textColor=colors.HexColor("#173b59"),alignment=TA_CENTER)
    safe=lambda x:(x or "—").replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")
    story=[Paragraph("TRANSPORT PERMIT / تصريح نقل",title),Spacer(1,12),Paragraph(f"<b>{p.permit_number}</b> &nbsp; Issue: {p.issue_date} &nbsp; Delivery: {p.delivery_date or '—'}",st["Normal"]),Spacer(1,12)]
    data=[["Company",safe(p.company),"Registration",safe(p.registration)],["Phone",safe(p.company_phone),"Address",safe(p.company_address)],["Driver",safe(p.driver),"Driver ID",safe(p.driver_id)],["Driver phone",safe(p.driver_phone),"Plate",safe(p.plate)],["Owner",safe(p.owner),"Owner ID",safe(p.owner_id)],["From",safe(p.from_city),"To",safe(p.to_city)]]
    t=Table(data,colWidths=[75,175,75,175]); t.setStyle(TableStyle([("GRID",(0,0),(-1,-1),.5,colors.grey),("BACKGROUND",(0,0),(0,-1),colors.HexColor("#eaf3f8")),("BACKGROUND",(2,0),(2,-1),colors.HexColor("#eaf3f8")),("PADDING",(0,0),(-1,-1),7)])); story += [t,Spacer(1,14),Paragraph("Cargo details / تفاصيل الحمولة",st["Heading2"])]
    rows=[["Item no.","Description","Quantity","Weight"]]+[[safe(x.item_number),safe(x.description),safe(x.quantity),safe(x.weight)] for x in p.items]
    t=Table(rows,colWidths=[70,240,75,115],repeatRows=1); t.setStyle(TableStyle([("GRID",(0,0),(-1,-1),.5,colors.grey),("BACKGROUND",(0,0),(-1,0),colors.HexColor("#eaf3f8")),("PADDING",(0,0),(-1,-1),7)])); story += [t,Spacer(1,12),Paragraph("<b>Notes:</b> "+safe(p.notes),st["Normal"])]
    doc.build(story); buf.seek(0); return send_file(buf,mimetype="application/pdf",as_attachment=True,download_name=f"{p.permit_number}.pdf")

initialize()
if __name__ == "__main__": app.run(host="0.0.0.0",port=int(os.environ.get("PORT",8000)))
