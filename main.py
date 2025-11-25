import uuid
from datetime import datetime, timedelta, timezone

from fastapi import (
    FastAPI,
    Depends,
    HTTPException,
    UploadFile,
    File,
    Form,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm

from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.orm import Session
from passlib.hash import bcrypt
from jose import jwt, JWTError

from database import (
    get_db,
    create_tables,
    seed_tags_once,
    seed_admin_once,
    upload_dir,
)
from models import User, Pin, Tag, Role, pin_tags


SECRET_KEY = "f53ff5180813595ddbada7c30631094b7ddafd3b4a7a9bc889dc4ca27224fd89"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 # 1 dag
CET = timezone(timedelta(hours=1))

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

# Pydantic models
# BaseModel Automatic Data Validation
class PinOut(BaseModel):
    id: int
    title: str
    description: str
    image_url: str
    tags: list[str] = []
    owner_id: int | None = None


class TagOut(BaseModel):
    name: str


class UserOut(BaseModel):
    id: int
    email: EmailStr
    role: Role


class RegisterIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"




async def lifespan(app: FastAPI):
    create_tables()
    seed_tags_once()
    seed_admin_once()
    yield


app = FastAPI(title="Dineterest API", lifespan=lifespan)

# Browser blocks cross-origin by default
# Yo, every HTTP method is allowed when calling my API from another origin.
# You can send any headers you want, no restrictions.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/uploads", StaticFiles(directory=str(upload_dir)), name="uploads")


def to_pin_out(pin: Pin):
    return PinOut(
        id=pin.id,
        title=pin.title,
        description=pin.description,
        image_url=pin.image_url,
        tags=[tag.name for tag in pin.tags],
        owner_id=pin.owner_id,
    )


# Fetches a list of tags.
def fetch_existing_tags(db: Session, names: list[str]):
    cleaned = [name.strip() for name in names if name is not None and name.strip() != ""]
    if not cleaned:
        return []

    rows = db.execute(select(Tag).where(Tag.name.in_(cleaned))).scalars().all()
    by_name = {tag.name: tag for tag in rows}

    return [by_name[name] for name in cleaned if name in by_name]


# Saves an uploaded image and returns its URL.
def save_image(file: UploadFile):
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid image file",
        )

    unique_id = uuid.uuid4().hex
    safe_name = (
        unique_id
        + "_"
        + file.filename.replace("/", "_").replace("\\", "_")
        if file.filename
        else unique_id + "_image.bin"
    )

    file_path = upload_dir / safe_name # / voegt samen

    with open(file_path, "wb") as saved_file: # write mode, binary mode, reads&saves byte for byte
        saved_file.write(file.file.read())

    return "/uploads/" + safe_name

# Creates a JWT access token (string).
def create_access_token(data: dict, expires_delta: timedelta | None = None):
    payload = data.copy()
    expire = datetime.now(CET) + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    payload["exp"] = expire
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM) 
# algorithm=ALGORITHM zegt welk beveiligings-algoritme gebruikt moet worden 
# voor het signeren van de JWT (meestal "HS256")

# Returns the current user.
def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
):
    error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    try:
        data = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise error

    subject = data.get("sub")
    if not subject:
        raise error

    try:
        user_id = int(subject)
    except ValueError:
        raise error

    user = db.get(User, user_id)
    if not user:
        raise error

    return user

# Ensures non owner/admin cannot modify pin.
def require_owner_or_admin(pin_id: int, db: Session, current_user: User):
    pin = db.get(Pin, pin_id)
    if not pin:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pin not found",
        )

    is_admin = current_user.role == Role.admin
    is_owner = pin.owner_id == current_user.id

    if not (is_admin or is_owner):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden",
        )

    return pin



@app.post("/auth/register", response_model=UserOut) # Returns user
def register(
    body: RegisterIn,
    db: Session = Depends(get_db),
):
    existing = db.execute(
        select(User).where(User.email == body.email)
    ).scalars().first()

    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email in use",
        )

    user = User(
        email=body.email,
        password_hash=bcrypt.hash(body.password),
        role=Role.user,
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    return user


@app.post("/auth/login", response_model=TokenOut)
def login(
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    user = db.execute(
        select(User).where(User.email == form.username)
    ).scalars().first()

    if not user or not bcrypt.verify(form.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid credentials",
        )

    token = create_access_token({"sub": str(user.id)})
    return TokenOut(access_token=token)


@app.get("/me", response_model=UserOut)
def me(
    current_user: User = Depends(get_current_user),
):
    return current_user

# Returns a list of all tags.
@app.get("/tags", response_model=list[TagOut])
def list_tags(
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(Tag).order_by(Tag.name)
    ).scalars().all()
    return [TagOut(name=tag.name) for tag in rows]

# Returns a list of all pins.
# Ordered by most recent first.
@app.get("/pins", response_model=list[PinOut])
def list_pins(
    limit: int = 25,
    offset: int = 0,
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(Pin).order_by(Pin.id.desc()).limit(limit).offset(offset) 
    ).scalars().all()
    return [to_pin_out(pin) for pin in rows]


@app.get("/pins/{pin_id}", response_model=PinOut)
def get_pin(
    pin_id: int,
    db: Session = Depends(get_db),
):
    pin = db.get(Pin, pin_id)
    if not pin:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not found",
        )
    return to_pin_out(pin)


@app.get("/search", response_model=list[PinOut])
def search(
    query: str,
    db: Session = Depends(get_db),
):
    title_hits = db.execute(
        select(Pin).where(Pin.title.ilike("%" + query + "%"))
    ).scalars().all()

    tag_hits = db.execute(
        select(Pin)
        .join(pin_tags)
        .join(Tag)
        .where(Tag.name.ilike("%" + query + "%"))
    ).scalars().all()

    pins = title_hits + tag_hits

    unique: dict[int, Pin] = {}
    for pin in pins:
        if pin.id not in unique:
            unique[pin.id] = pin

    return [to_pin_out(pin) for pin in unique.values()]


@app.post("/pins", response_model=PinOut, status_code=status.HTTP_201_CREATED)
def create_pin(
    title: str = Form(...),
    description: str = Form(""),
    tags: str | None = Form(None),
    image: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    image_url = save_image(image)

    pin = Pin(
        title=title,
        description=description,
        image_url=image_url,
        owner_id=current_user.id,
    )

    if tags:
        parts = [name.strip() for name in tags.split(",") if name.strip()]
        pin.tags = fetch_existing_tags(db, parts)
    else:
        pin.tags = []

    db.add(pin)
    db.commit()
    db.refresh(pin)

    return to_pin_out(pin)


@app.post("/pins/{pin_id}", response_model=PinOut)
def update_pin(
    pin_id: int,
    title: str | None = Form(None),
    description: str | None = Form(None),
    tags: str | None = Form(None),
    image: UploadFile | None = File(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    pin = require_owner_or_admin(pin_id, db, current_user)

    if title is not None:
        pin.title = title

    if description is not None:
        pin.description = description

    if tags is not None:
        parts = [name.strip() for name in tags.split(",") if name.strip()]
        pin.tags = fetch_existing_tags(db, parts)

    if image is not None and image.filename:
        pin.image_url = save_image(image)

    db.commit()
    db.refresh(pin)

    return to_pin_out(pin)


@app.delete("/pins/{pin_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_pin(
    pin_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    pin = require_owner_or_admin(pin_id, db, current_user)
    db.delete(pin)
    db.commit()
    return None
