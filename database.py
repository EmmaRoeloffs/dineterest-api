from pathlib import Path
from sqlalchemy import create_engine, select
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from passlib.hash import bcrypt

DB_URL = "mysql+pymysql://root:@localhost:3306/pinterest"

engine = create_engine(DB_URL, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
db = SessionLocal()
    
class Base(DeclarativeBase): # Base (en alle andere models met Base) erft van DeclarativeBase
    pass

def get_db():
    close = db.close
    try:
        yield db
    finally:
        close()


upload_dir = Path("uploads")
upload_dir.mkdir(exist_ok=True)

DEFAULT_TAGS: list[str] = [
    "breakfast","lunch","dinner","dessert","vegan","vegetarian",
    "gluten-free","low-carb","quick","one-pot","baking","drinks",
]

def create_tables() -> None:
    from models import Base 
    Base.metadata.create_all(engine)

def seed_tags_once() -> None:
    from models import Tag
    with SessionLocal() as db:
        existing = {t.name for t in db.execute(select(Tag)).scalars().all()}
        to_add = [Tag(name=n) for n in DEFAULT_TAGS if n not in existing]
        if to_add:
            db.add_all(to_add)
            db.commit()

def seed_admin_once() -> None:
    from models import User, Role
    admin_email = "admin@example.com"
    admin_pass = "Admin123!"
    with db:
        exists = db.scalar(select(User).where(User.email == admin_email))
        if not exists:
            db.add(User(email=admin_email, password_hash=bcrypt.hash(admin_pass), role=Role.admin))
            db.commit()
