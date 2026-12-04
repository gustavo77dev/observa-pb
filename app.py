from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import unicodedata
from datetime import date, datetime
from pathlib import Path
from typing import Any, Generator

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile # pyright: ignore[reportMissingImports]
from fastapi.responses import HTMLResponse, JSONResponse, Response # pyright: ignore[reportMissingImports]
from fastapi.staticfiles import StaticFiles # pyright: ignore[reportMissingImports]
from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, create_engine, func, select, inspect as sa_inspect, text # pyright: ignore[reportMissingImports]
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker # pyright: ignore[reportMissingImports]
from starlette.middleware.sessions import SessionMiddleware # pyright: ignore[reportMissingImports]
from jinja2 import Environment, FileSystemLoader, select_autoescape # pyright: ignore[reportMissingImports]

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
INSTANCE_DIR.mkdir(exist_ok=True)

INDICATORS: dict[str, dict[str, Any]] = {
    "saude": {"label": "Saúde", "weight": 25, "color": "#159b9a"},
    "educacao": {"label": "Educação", "weight": 25, "color": "#5277d6"},
    "economia": {"label": "Economia", "weight": 13, "color": "#d69a3a"},
    "meio_ambiente": {"label": "Meio ambiente", "weight": 12, "color": "#36a477"},
    "ods": {"label": "ODS", "weight": 10, "color": "#9674c8"},
    "seguranca": {"label": "Segurança", "weight": 15, "color": "#dc7770"},
}
ALIASES = {
    "municipio": ["municipio", "nome municipio", "nome do municipio", "cidade"],
    "ranking": ["ranking", "rank", "posicao", "classificacao"],
    "score_geral": ["score geral", "pontuacao geral", "pontuacao total", "indice geral", "eficiencia geral", "nota geral"],
    "saude": ["score saude", "score de saude", "saude", "pontuacao saude", "indicador saude"],
    "educacao": ["score educacao", "score de educacao", "educacao", "pontuacao educacao", "indicador educacao"],
    "economia": ["score economia", "score de economia", "economia", "pontuacao economia", "indicador economia"],
    "meio_ambiente": ["score meio ambiente", "score de meio ambiente", "meio ambiente", "pontuacao meio ambiente", "indicador meio ambiente"],
    "ods": ["score ods", "score de ods", "ods", "pontuacao ods", "indicador ods"],
    "seguranca": ["score seguranca", "score de seguranca", "seguranca", "pontuacao seguranca", "indicador seguranca"],
}
VALID_RESULTS = {"nao_verificado", "confere", "divergencia", "pendente", "sem_dado"}
VALID_PRIORITIES = {"nenhuma", "baixa", "media", "alta"}

class Base(DeclarativeBase):
    pass

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(160))
    email: Mapped[str | None] = mapped_column(String(180), unique=True, nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="auditor")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    visits: Mapped[list["Visit"]] = relationship(back_populates="user")

class Municipality(Base):
    __tablename__ = "municipalities"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    ranking_position: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    score_general: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_saude: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_educacao: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_economia: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_meio_ambiente: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_ods: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_seguranca: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_dataset: Mapped[str | None] = mapped_column(String(255), nullable=True)
    imported_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    visits: Mapped[list["Visit"]] = relationship(back_populates="municipality")

class Visit(Base):
    __tablename__ = "visits"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    municipality_id: Mapped[int] = mapped_column(ForeignKey("municipalities.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    visit_date: Mapped[date] = mapped_column(Date, default=date.today)
    objective: Mapped[str | None] = mapped_column(String(240), nullable=True)
    general_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="em_andamento")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    municipality: Mapped[Municipality] = relationship(back_populates="visits")
    user: Mapped[User] = relationship(back_populates="visits")
    items: Mapped[list["VisitItem"]] = relationship(back_populates="visit", cascade="all, delete-orphan")

class VisitItem(Base):
    __tablename__ = "visit_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    visit_id: Mapped[int] = mapped_column(ForeignKey("visits.id"), index=True)
    indicator: Mapped[str] = mapped_column(String(40))
    priority: Mapped[str] = mapped_column(String(20), default="media")
    result: Mapped[str] = mapped_column(String(30), default="nao_verificado")
    base_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    observation: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommendation: Mapped[str | None] = mapped_column(Text, nullable=True)
    visit: Mapped[Visit] = relationship(back_populates="items")

class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(60))
    entity: Mapped[str] = mapped_column(String(60))
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


def make_engine():
    url = os.getenv("DATABASE_URL", f"sqlite:///{INSTANCE_DIR / 'observa_pb.db'}")
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, future=True, pool_pre_ping=True, connect_args=connect_args)

engine = make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
Base.metadata.create_all(engine)
# Migração leve e compatível com SQLite/PostgreSQL para bases já existentes.
_existing_columns = {column["name"] for column in sa_inspect(engine).get_columns("municipalities")}
if "ranking_position" not in _existing_columns:
    with engine.begin() as _connection:
        if engine.dialect.name == "postgresql":
            _connection.execute(text("ALTER TABLE municipalities ADD COLUMN IF NOT EXISTS ranking_position INTEGER"))
        else:
            _connection.execute(text("ALTER TABLE municipalities ADD COLUMN ranking_position INTEGER"))

app = FastAPI(title="Observa PB", version="1.1.0")
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Environment(loader=FileSystemLoader(str(BASE_DIR / "templates")), autoescape=select_autoescape(["html", "xml"]))

@app.middleware("http")
async def csrf_middleware(request: Request, call_next):
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and request.url.path.startswith("/api/"):
        token = request.headers.get("X-CSRF-Token", "")
        if not token or not hmac.compare_digest(token, str(request.session.get("csrf_token", ""))):
            return JSONResponse({"error": "Token de segurança inválido. Atualize a página e tente novamente."}, status_code=400)
    return await call_next(request)

# Session middleware must wrap the CSRF middleware so request.session is available there.
app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv("SECRET_KEY", "dev-only-change-this-secret-before-deploying"),
    session_cookie="observa_session",
    same_site="lax",
    https_only=os.getenv("COOKIE_SECURE", "0") == "1",
    max_age=60 * 60 * 12,
)

@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Request, exc: HTTPException):
    detail = exc.detail if isinstance(exc.detail, str) else "Não foi possível concluir a operação."
    return JSONResponse({"error": detail}, status_code=exc.status_code, headers=exc.headers)

@app.exception_handler(413)
async def too_large_handler(_request: Request, _exc):
    return JSONResponse({"error": "Arquivo muito grande. O limite por arquivo é de 10 MB."}, status_code=413)

def get_db() -> Generator[Session, None, None]:
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()

def normalized(value: str) -> str:
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = "".join(c for c in value if not unicodedata.combining(c))
    value = re.sub(r"[^a-zA-Z0-9]+", " ", value.lower()).strip()
    return re.sub(r"\s+", " ", value)

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 310_000)
    return f"pbkdf2_sha256$310000${salt.hex()}${digest.hex()}"

def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt_hex, digest_hex = stored.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations))
        return hmac.compare_digest(digest.hex(), digest_hex)
    except Exception:
        return False

def parse_number(value: Any) -> float | None:
    if value is None:
        return None
    raw = str(value).strip()
    if not raw or raw in {"-", "—", "–", "n/a", "na", "null"}:
        return None
    raw = raw.replace("%", "").replace(" ", "")
    if "," in raw and "." in raw:
        raw = raw.replace(".", "").replace(",", ".") if raw.rfind(",") > raw.rfind(".") else raw.replace(",", "")
    elif "," in raw:
        raw = raw.replace(",", ".")
    try:
        return float(raw)
    except ValueError:
        raise ValueError(f"Valor numérico inválido: {value}")

def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    uid = request.session.get("user_id")
    if not uid:
        raise HTTPException(401, "Faça login para continuar.")
    user = db.get(User, uid)
    if not user or not user.active:
        request.session.clear()
        raise HTTPException(401, "Sua sessão expirou ou o acesso foi desativado. Entre novamente.")
    return user

def get_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Apenas administradores podem executar esta ação.")
    return user

def log_action(db: Session, user_id: int | None, action: str, entity: str, entity_id: int | None = None, details: dict | None = None):
    db.add(AuditLog(user_id=user_id, action=action, entity=entity, entity_id=entity_id,
                    details=json.dumps(details or {}, ensure_ascii=False)))
    db.commit()

def score_map(m: Municipality) -> dict[str, float | None]:
    return {"geral": m.score_general, "saude": m.score_saude, "educacao": m.score_educacao,
            "economia": m.score_economia, "meio_ambiente": m.score_meio_ambiente,
            "ods": m.score_ods, "seguranca": m.score_seguranca}

def municipality_dict(m: Municipality, visit_counts: dict[int, int] | None = None) -> dict[str, Any]:
    return {"id": m.id, "name": m.name, "ranking_position": m.ranking_position, "scores": score_map(m), "source_dataset": m.source_dataset,
            "imported_at": m.imported_at.isoformat() if m.imported_at else None,
            "visits_count": (visit_counts or {}).get(m.id, len(m.visits) if m.visits else 0)}

def visit_dict(v: Visit, include_items: bool = True) -> dict[str, Any]:
    result = {"id": v.id, "municipality_id": v.municipality_id, "municipality": v.municipality.name,
              "auditor": v.user.full_name, "user_id": v.user_id, "date": v.visit_date.isoformat(),
              "objective": v.objective or "", "general_notes": v.general_notes or "", "status": v.status,
              "created_at": v.created_at.isoformat(), "updated_at": v.updated_at.isoformat(),
              "items_count": len(v.items), "divergences": sum(1 for i in v.items if i.result == "divergencia")}
    if include_items:
        result["items"] = [{"id": i.id, "indicator": i.indicator, "priority": i.priority, "result": i.result,
                             "base_score": i.base_score, "observation": i.observation or "", "evidence": i.evidence or "",
                             "recommendation": i.recommendation or ""}
                            for i in sorted(v.items, key=lambda x: list(INDICATORS).index(x.indicator) if x.indicator in INDICATORS else 99)]
    return result

def set_visit_status(items: list[VisitItem]) -> str:
    if any(i.result == "divergencia" for i in items): return "divergencia"
    if any(i.result in {"pendente", "nao_verificado"} for i in items): return "em_andamento"
    return "concluida"

def validate_visit_payload(data: dict) -> str | None:
    if not data.get("municipality_id"): return "Selecione um município."
    try: datetime.strptime(data.get("date", ""), "%Y-%m-%d")
    except ValueError: return "Informe uma data de visita válida."
    items = data.get("items")
    if not isinstance(items, list): return "Informe os indicadores analisados."
    valid_items = [i for i in items if i.get("indicator") in INDICATORS]
    if not valid_items: return "Selecione pelo menos um indicador para analisar."
    for item in valid_items:
        if item.get("result", "nao_verificado") not in VALID_RESULTS: return "Resultado de conferência inválido."
        if item.get("priority", "media") not in VALID_PRIORITIES: return "Prioridade de análise inválida."
    selected = [i for i in valid_items if i.get("priority", "nenhuma") != "nenhuma" or i.get("result", "nao_verificado") != "nao_verificado" or any(str(i.get(k, "")).strip() for k in ["observation", "evidence", "recommendation"])]
    if not selected: return "Selecione ou preencha pelo menos um indicador."
    return None

def save_visit_items(v: Visit, data: dict):
    v.items.clear()
    values = score_map(v.municipality)
    for item in data.get("items", []):
        indicator = item.get("indicator")
        if indicator not in INDICATORS: continue
        has_content = any(str(item.get(k, "")).strip() for k in ["observation", "evidence", "recommendation"])
        priority = item.get("priority", "nenhuma")
        result = item.get("result", "nao_verificado")
        if priority == "nenhuma" and result == "nao_verificado" and not has_content: continue
        v.items.append(VisitItem(indicator=indicator, priority=priority, result=result, base_score=values[indicator],
                                 observation=str(item.get("observation", "")).strip() or None,
                                 evidence=str(item.get("evidence", "")).strip() or None,
                                 recommendation=str(item.get("recommendation", "")).strip() or None))
    v.status = set_visit_status(v.items)

def can_access_visit(v: Visit, u: User) -> bool:
    return u.role == "admin" or v.user_id == u.id

@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    template = templates.get_template("index.html")
    return HTMLResponse(template.render(request=request))

@app.get("/api/status")
def status(request: Request, db: Session = Depends(get_db)):
    token = request.session.setdefault("csrf_token", secrets.token_hex(24))
    has_users = (db.scalar(select(func.count(User.id))) or 0) > 0
    return {"setup_required": not has_users, "csrf_token": token, "authenticated": bool(request.session.get("user_id"))}

@app.post("/api/setup")
async def setup(request: Request, db: Session = Depends(get_db)):
    if (db.scalar(select(func.count(User.id))) or 0) > 0:
        raise HTTPException(409, "A configuração inicial já foi concluída.")
    data = await request.json()
    full_name = str(data.get("full_name", "")).strip()
    username = str(data.get("username", "")).strip().lower()
    password = str(data.get("password", ""))
    if not full_name or not username or len(password) < 10:
        raise HTTPException(400, "Informe nome, usuário e senha com pelo menos 10 caracteres.")
    user = User(full_name=full_name, username=username, password_hash=hash_password(password), role="admin")
    db.add(user); db.commit(); db.refresh(user)
    request.session["user_id"] = user.id
    log_action(db, user.id, "criou_administrador_inicial", "user", user.id)
    return {"ok": True, "user": {"id": user.id, "name": user.full_name, "username": user.username, "role": user.role}}

@app.post("/api/login")
async def login(request: Request, db: Session = Depends(get_db)):
    data = await request.json(); username = str(data.get("username", "")).strip().lower(); password = str(data.get("password", ""))
    user = db.scalar(select(User).where(User.username == username))
    if not user or not user.active or not verify_password(password, user.password_hash):
        raise HTTPException(401, "Usuário ou senha inválidos.")
    request.session.clear(); request.session["user_id"] = user.id; request.session["csrf_token"] = secrets.token_hex(24)
    log_action(db, user.id, "login", "user", user.id)
    return {"ok": True, "user": {"id": user.id, "name": user.full_name, "username": user.username, "role": user.role}, "csrf_token": request.session["csrf_token"]}

@app.post("/api/logout")
def logout(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    log_action(db, user.id, "logout", "user", user.id); request.session.clear(); return {"ok": True}

@app.get("/api/me")
def me(user: User = Depends(get_current_user)):
    return {"user": {"id": user.id, "name": user.full_name, "username": user.username, "role": user.role}}

@app.get("/api/dashboard")
def dashboard(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    municipalities = db.scalars(select(Municipality)).all()
    stmt = select(Visit).order_by(Visit.visit_date.desc(), Visit.id.desc())
    if user.role != "admin": stmt = stmt.where(Visit.user_id == user.id)
    visits = db.scalars(stmt).all()
    items = [item for visit in visits for item in visit.items]
    score_values = [m.score_general for m in municipalities if m.score_general is not None]
    indicator_summary = {}
    for key, info in INDICATORS.items():
        group = [i for i in items if i.indicator == key]
        indicator_summary[key] = {"label": info["label"], "weight": info["weight"], "total": len(group),
                                  "conferem": sum(i.result == "confere" for i in group),
                                  "divergencias": sum(i.result == "divergencia" for i in group),
                                  "pendentes": sum(i.result in {"pendente", "nao_verificado"} for i in group)}
    return {"municipalities": len(municipalities), "visits": len(visits),
            "divergences": sum(i.result == "divergencia" for i in items),
            "pending": sum(i.result in {"pendente", "nao_verificado"} for i in items),
            "average_score": round(sum(score_values) / len(score_values), 2) if score_values else None,
            "indicator_summary": indicator_summary, "recent_visits": [visit_dict(v, False) for v in visits[:6]], "weights": INDICATORS}

@app.get("/api/municipalities")
def municipalities(q: str = "", db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.scalars(select(Municipality).order_by(Municipality.ranking_position.asc().nullslast(), Municipality.name)).all(); needle = normalized(q)
    if needle: rows = [m for m in rows if needle in normalized(m.name)]
    counts = dict(db.execute(select(Visit.municipality_id, func.count(Visit.id)).group_by(Visit.municipality_id)).all())
    return {"items": [municipality_dict(m, counts) for m in rows]}

@app.get("/api/municipalities/{municipality_id}")
def municipality_detail(municipality_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    m = db.get(Municipality, municipality_id)
    if not m: raise HTTPException(404, "Município não encontrado.")
    stmt = select(Visit).where(Visit.municipality_id == m.id).order_by(Visit.visit_date.desc()).limit(8)
    if user.role != "admin": stmt = stmt.where(Visit.user_id == user.id)
    visits = db.scalars(stmt).all()
    return {"municipality": municipality_dict(m), "visits": [visit_dict(v, True) for v in visits]}

@app.get("/api/template.csv")
def template_csv(user: User = Depends(get_current_user)):
    output = io.StringIO(newline=""); writer = csv.writer(output, delimiter=";", lineterminator="\n")
    writer.writerow(["município", "score geral", "score saúde", "score educação", "score economia", "score meio ambiente", "score ods", "score segurança"])
    return Response(("\ufeff" + output.getvalue()).encode("utf-8"), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": "attachment; filename=modelo_base_municipal_paraiba.csv"})

@app.post("/api/import/csv")
async def import_csv(file: UploadFile = File(...), db: Session = Depends(get_db), admin: User = Depends(get_admin)):
    if not file.filename or not file.filename.lower().endswith(".csv"): raise HTTPException(400, "O arquivo deve estar no formato .csv.")
    raw = await file.read(10 * 1024 * 1024 + 1)
    if len(raw) > 10 * 1024 * 1024: raise HTTPException(413, "Arquivo muito grande. O limite por arquivo é de 10 MB.")
    try: text = raw.decode("utf-8-sig")
    except UnicodeDecodeError: text = raw.decode("cp1252")
    try: dialect = csv.Sniffer().sniff(text[:4096], delimiters=";,\t")
    except csv.Error:
        dialect = csv.excel; dialect.delimiter = ";" if text[:4096].count(";") > text[:4096].count(",") else ","
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    if not reader.fieldnames: raise HTTPException(400, "Não foi possível identificar o cabeçalho do CSV.")
    mapped = {}
    for header in reader.fieldnames:
        nh = normalized(header)
        for key, aliases in ALIASES.items():
            if nh in aliases: mapped[key] = header; break
    if "municipio" not in mapped: raise HTTPException(400, "A coluna de município não foi identificada. Use o modelo CSV disponibilizado no sistema.")
    if not (set(mapped) & ({"score_geral"} | set(INDICATORS))): raise HTTPException(400, "Nenhuma coluna de pontuação foi identificada no arquivo.")
    created = updated = skipped = 0; now = datetime.utcnow()
    try:
        for row in reader:
            name = str(row.get(mapped["municipio"], "")).strip()
            if not name: skipped += 1; continue
            m = db.scalar(select(Municipality).where(func.lower(Municipality.name) == name.lower()))
            if not m: m = Municipality(name=name); db.add(m); created += 1
            else: updated += 1
            for key, header in mapped.items():
                if key == "municipio": continue
                value = parse_number(row.get(header))
                if key == "ranking":
                    if value is not None and not float(value).is_integer():
                        raise ValueError(f"A posição do ranking deve ser um número inteiro: {value}")
                    m.ranking_position = int(value) if value is not None else None
                elif key == "score_geral": m.score_general = value
                else: setattr(m, f"score_{key}", value)
            if "score_geral" not in mapped:
                available = [(key, getattr(m, f"score_{key}")) for key in INDICATORS if getattr(m, f"score_{key}") is not None]
                weight_sum = sum(INDICATORS[key]["weight"] for key, _ in available)
                m.score_general = sum(score * INDICATORS[key]["weight"] for key, score in available) / weight_sum if weight_sum else None
            m.source_dataset = (file.filename or "base.csv")[:255]; m.imported_at = now
        db.commit()
    except ValueError as exc:
        db.rollback(); raise HTTPException(400, str(exc))
    except Exception:
        db.rollback(); raise
    log_action(db, admin.id, "importou_base_csv", "municipality", None, {"arquivo": file.filename, "novos": created, "atualizados": updated, "ignorados": skipped})
    return {"ok": True, "created": created, "updated": updated, "skipped": skipped, "total": created + updated, "file": file.filename}

@app.post("/api/visits")
async def create_visit(request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    data = await request.json(); error = validate_visit_payload(data)
    if error: raise HTTPException(400, error)
    m = db.get(Municipality, int(data["municipality_id"]))
    if not m: raise HTTPException(404, "Município não encontrado.")
    visit = Visit(municipality=m, user_id=user.id, visit_date=date.fromisoformat(data["date"]),
                  objective=str(data.get("objective", "")).strip() or None,
                  general_notes=str(data.get("general_notes", "")).strip() or None)
    db.add(visit); save_visit_items(visit, data); db.commit(); db.refresh(visit)
    log_action(db, user.id, "registrou_visita", "visit", visit.id, {"municipio": m.name})
    return JSONResponse({"ok": True, "visit": visit_dict(visit, True)}, status_code=201)

@app.get("/api/visits")
def list_visits(q: str = "", status: str = "", db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    stmt = select(Visit).order_by(Visit.visit_date.desc(), Visit.id.desc())
    if user.role != "admin": stmt = stmt.where(Visit.user_id == user.id)
    rows = db.scalars(stmt).all(); needle = normalized(q)
    if needle: rows = [v for v in rows if needle in normalized(v.municipality.name) or needle in normalized(v.user.full_name)]
    if status: rows = [v for v in rows if v.status == status]
    return {"items": [visit_dict(v, False) for v in rows]}

@app.get("/api/visits/{visit_id}")
def get_visit(visit_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    v = db.get(Visit, visit_id)
    if not v: raise HTTPException(404, "Auditoria não encontrada.")
    if not can_access_visit(v, user): raise HTTPException(403, "Você não tem permissão para acessar esta auditoria.")
    return {"visit": visit_dict(v, True)}

@app.put("/api/visits/{visit_id}")
async def update_visit(visit_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    v = db.get(Visit, visit_id)
    if not v: raise HTTPException(404, "Auditoria não encontrada.")
    if not can_access_visit(v, user): raise HTTPException(403, "Você não tem permissão para editar esta auditoria.")
    data = await request.json(); error = validate_visit_payload(data)
    if error: raise HTTPException(400, error)
    m = db.get(Municipality, int(data["municipality_id"]))
    if not m: raise HTTPException(404, "Município não encontrado.")
    v.municipality = m; v.visit_date = date.fromisoformat(data["date"])
    v.objective = str(data.get("objective", "")).strip() or None
    v.general_notes = str(data.get("general_notes", "")).strip() or None
    save_visit_items(v, data); db.commit(); db.refresh(v)
    log_action(db, user.id, "editou_visita", "visit", v.id, {"municipio": m.name})
    return {"ok": True, "visit": visit_dict(v, True)}

@app.delete("/api/visits/{visit_id}")
def delete_visit(visit_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    v = db.get(Visit, visit_id)
    if not v: raise HTTPException(404, "Auditoria não encontrada.")
    if not can_access_visit(v, user): raise HTTPException(403, "Você não tem permissão para excluir esta auditoria.")
    details = {"municipio": v.municipality.name, "data": v.visit_date.isoformat()}
    db.delete(v); db.commit(); log_action(db, user.id, "excluiu_visita", "visit", visit_id, details)
    return {"ok": True}

@app.get("/api/export/visits.csv")
def export_visits_csv(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    stmt = select(Visit).order_by(Visit.visit_date.desc())
    if user.role != "admin": stmt = stmt.where(Visit.user_id == user.id)
    visits = db.scalars(stmt).all(); output = io.StringIO(newline=""); writer = csv.writer(output, delimiter=";", lineterminator="\n")
    writer.writerow(["ID visita", "Município", "Data", "Auditor", "Situação", "Objetivo", "Indicador", "Prioridade", "Resultado", "Score na base", "Constatação", "Evidência/fonte", "Recomendação", "Observações gerais"])
    for v in visits:
        for item in v.items:
            writer.writerow([v.id, v.municipality.name, v.visit_date.isoformat(), v.user.full_name, v.status, v.objective or "",
                             INDICATORS[item.indicator]["label"], item.priority, item.result, item.base_score if item.base_score is not None else "",
                             item.observation or "", item.evidence or "", item.recommendation or "", v.general_notes or ""])
    return Response(("\ufeff" + output.getvalue()).encode("utf-8"), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": "attachment; filename=relatorio_auditorias_observa_pb.csv"})

@app.get("/api/export/backup.json")
def export_backup(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    municipalities_rows = db.scalars(select(Municipality).order_by(Municipality.name)).all()
    visits = db.scalars(select(Visit).order_by(Visit.id)).all()
    if user.role != "admin": visits = [v for v in visits if v.user_id == user.id]
    payload = {"generated_at": datetime.utcnow().isoformat() + "Z", "methodology": {k: v["weight"] for k, v in INDICATORS.items()},
               "municipalities": [municipality_dict(m) for m in municipalities_rows], "visits": [visit_dict(v, True) for v in visits]}
    return Response(json.dumps(payload, ensure_ascii=False, indent=2), media_type="application/json", headers={"Content-Disposition": "attachment; filename=backup_observa_pb.json"})

@app.get("/api/users")
def list_users(db: Session = Depends(get_db), admin: User = Depends(get_admin)):
    rows = db.scalars(select(User).order_by(User.full_name)).all()
    return {"items": [{"id": u.id, "name": u.full_name, "username": u.username, "email": u.email or "", "role": u.role, "active": u.active, "created_at": u.created_at.isoformat()} for u in rows]}

@app.post("/api/users")
async def create_user(request: Request, db: Session = Depends(get_db), admin: User = Depends(get_admin)):
    data = await request.json(); full_name = str(data.get("full_name", "")).strip(); username = str(data.get("username", "")).strip().lower()
    password = str(data.get("password", "")); role = data.get("role", "auditor")
    if not full_name or not username or len(password) < 10 or role not in {"admin", "auditor"}:
        raise HTTPException(400, "Preencha nome, usuário, perfil e senha com pelo menos 10 caracteres.")
    if db.scalar(select(User).where(User.username == username)): raise HTTPException(409, "Este nome de usuário já está em uso.")
    email = str(data.get("email", "")).strip().lower() or None
    if email and db.scalar(select(User).where(User.email == email)): raise HTTPException(409, "Este e-mail já está cadastrado.")
    user = User(full_name=full_name, username=username, email=email, password_hash=hash_password(password), role=role)
    db.add(user); db.commit(); db.refresh(user); log_action(db, admin.id, "criou_usuario", "user", user.id, {"perfil": role})
    return JSONResponse({"ok": True, "id": user.id}, status_code=201)

@app.patch("/api/users/{user_id}")
async def update_user(user_id: int, request: Request, db: Session = Depends(get_db), admin: User = Depends(get_admin)):
    user = db.get(User, user_id)
    if not user: raise HTTPException(404, "Usuário não encontrado.")
    data = await request.json()
    if "active" in data:
        if user.id == admin.id and not data["active"]: raise HTTPException(400, "Você não pode desativar sua própria conta.")
        user.active = bool(data["active"])
    if data.get("password"):
        if len(data["password"]) < 10: raise HTTPException(400, "A nova senha precisa ter pelo menos 10 caracteres.")
        user.password_hash = hash_password(data["password"])
    if data.get("role") in {"admin", "auditor"}:
        if user.id == admin.id and data["role"] != "admin": raise HTTPException(400, "Você não pode remover seu próprio perfil de administrador.")
        user.role = data["role"]
    db.commit(); log_action(db, admin.id, "atualizou_usuario", "user", user.id, {"active": user.active, "role": user.role})
    return {"ok": True}

@app.get("/api/audit-logs")
def audit_logs(db: Session = Depends(get_db), admin: User = Depends(get_admin)):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(120)).all(); output = []
    for row in rows:
        u = db.get(User, row.user_id) if row.user_id else None
        output.append({"id": row.id, "user": u.full_name if u else "Sistema", "action": row.action, "entity": row.entity,
                       "entity_id": row.entity_id, "details": row.details or "{}", "created_at": row.created_at.isoformat()})
    return {"items": output}
