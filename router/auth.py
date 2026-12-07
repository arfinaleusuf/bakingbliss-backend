from fastapi import APIRouter, Depends, HTTPException
from passlib.context import CryptContext
from typing import Annotated, Optional
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr
from models import Users, PasswordResetOtp
import random
from database import get_db
from sqlalchemy.orm import Session
from datetime import timedelta, datetime
from fastapi.security import OAuth2PasswordRequestForm, OAuth2PasswordBearer
from jose import jwt, JWTError
from dotenv import load_dotenv
import os
import smtplib
import asyncio
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

router = APIRouter(tags=["Auth"])
load_dotenv()

bcrypt_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
OAuth2_bearer = OAuth2PasswordBearer(tokenUrl="login")

SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", 587))
SMTP_EMAIL = os.getenv("SMTP_EMAIL")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD")

SECRET_KEY = os.getenv("MY_SECRET_KEY")
ALGORITHM = "HS256"


class CreateUsers(BaseModel):
    email: EmailStr
    username: str
    firstname: str
    lastname: str
    password: str
    phone_number: str
    img_url: Optional[str] = None


class UpdateUser(BaseModel):
    email: Optional[EmailStr] = None
    username: Optional[str] = None
    firstname: Optional[str] = None
    lastname: Optional[str] = None
    phone_number: Optional[str] = None
    img_url: Optional[str] = None
    is_active: Optional[bool] = None


class UpdatePassword(BaseModel):
    current_password: str
    new_password: str


class ForgotPasswordRequest(BaseModel):
    email: str


class VerifyOtpRequest(BaseModel):
    email: str
    otp: str


class ResetPasswordRequest(BaseModel):
    email: str
    otp: str
    new_password: str


db_dependency = Annotated[Session, Depends(get_db)]


def authenticate_user(username: str, password: str, db: Session):
    """Verify username and password and return the user if valid."""
    user = db.query(Users).filter(Users.username == username).first()
    if user is None:
        return None
    if not bcrypt_context.verify(password, user.hash_password):
        return None
    return user


def create_access_token(username: str, user_id: int, role: str, expires_delta: timedelta):
    """Generate a signed JWT access token."""
    encode = {'sub': username, 'id': user_id, 'role': role}
    expires = datetime.now() + expires_delta
    encode.update({'exp': expires})
    return jwt.encode(encode, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(token: Annotated[str, Depends(OAuth2_bearer)]):
    """Decode and validate the bearer JWT token."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get('sub')
        user_id: int = payload.get('id')
        role: str = payload.get('role')
        if username is None or user_id is None:
            raise HTTPException(status_code=401, detail='Could not validate credentials')
        return {'username': username, 'id': user_id, 'role': role}
    except JWTError:
        raise HTTPException(status_code=401, detail='Could not validate credentials')


@router.post("/login")
def login_user(db: db_dependency, form_data: Annotated[OAuth2PasswordRequestForm, Depends()]):
    user = authenticate_user(form_data.username, form_data.password, db)
    if not user:
        raise HTTPException(status_code=401, detail="Incorrect username or password")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is deactivated")
    token = create_access_token(user.username, user.id, user.role, timedelta(minutes=30))
    return {"access_token": token, "token_type": "bearer"}


user_dependency = Annotated[dict, Depends(get_current_user)]


@router.get("/user")
def userInfo(db: db_dependency, user: user_dependency):
    current_user = db.query(Users).filter(Users.id == user.get("id")).first()
    if current_user is None:
        raise HTTPException(status_code=404, detail="User Not Found")
    return {
        "id": current_user.id,
        "username": current_user.username,
        "email": current_user.email,
        "firstname": current_user.firstname,
        "lastname": current_user.lastname,
        "phone_number": current_user.phone_number,
        "img_url": current_user.img_url,
        "role": current_user.role,
        "is_active": current_user.is_active,
        "created_at": (
            current_user.created_at.isoformat() if current_user.created_at else None
        ),
    }


def _create_user_account(db: Session, new_user: CreateUsers, role: str):
    """Create a user or admin account after validating unique email and username."""
    existing_email = db.query(Users).filter(Users.email == new_user.email).first()
    if existing_email:
        raise HTTPException(status_code=400, detail="Email already registered")
    existing_username = db.query(Users).filter(Users.username == new_user.username).first()
    if existing_username:
        raise HTTPException(status_code=400, detail="Username already taken")

    user_model = Users(
        email=new_user.email,
        username=new_user.username,
        firstname=new_user.firstname,
        lastname=new_user.lastname,
        hash_password=bcrypt_context.hash(new_user.password),
        is_active=True,
        phone_number=new_user.phone_number,
        img_url=new_user.img_url,
        role=role,
    )
    db.add(user_model)
    db.commit()
    db.refresh(user_model)
    return user_model


@router.post('/createuser')
def createuser(db: db_dependency, new_user: CreateUsers):
    _create_user_account(db, new_user, role="customer")
    return JSONResponse(status_code=201, content={'messege': 'User added Successfully'})


@router.put("/update_user/{user_id}")
def update_user(db: db_dependency, user: user_dependency, update: UpdateUser, user_id: int):
    if user is None:
        raise HTTPException(status_code=401, detail="User is unauthenticated")

    is_admin = user.get("role") == "admin"
    if not is_admin and user.get("id") != user_id:
        raise HTTPException(status_code=403, detail="Not authorized to update this user")

    user_info = db.query(Users).filter(Users.id == user_id).first()
    if user_info is None:
        raise HTTPException(status_code=404, detail="User not found")

    update_model = update.model_dump(exclude_unset=True)
    if not is_admin:
        update_model.pop("is_active", None)

    if "email" in update_model:
        conflict = db.query(Users).filter(Users.email == update_model["email"], Users.id != user_id).first()
        if conflict:
            raise HTTPException(status_code=400, detail="Email already in use")
    if "username" in update_model:
        conflict = db.query(Users).filter(Users.username == update_model["username"], Users.id != user_id).first()
        if conflict:
            raise HTTPException(status_code=400, detail="Username already in use")

    for key, value in update_model.items():
        setattr(user_info, key, value)

    db.commit()
    db.refresh(user_info)

    return JSONResponse(status_code=200, content={"message": "User updated successfully"})


@router.post('/createadmin')
def create_admin(db: db_dependency, new_user: CreateUsers):
    _create_user_account(db, new_user, role="admin")
    return JSONResponse(status_code=201, content={'messege': 'User added Successfully'})


@router.put("/passwordChange")
def update_password(user: user_dependency, db: db_dependency, update_password: UpdatePassword):
    current_user = db.query(Users).filter(Users.id == user.get("id")).first()

    if current_user is None:
        raise HTTPException(status_code=401, detail="User not found")

    if not bcrypt_context.verify(update_password.current_password, current_user.hash_password):
        raise HTTPException(status_code=401, detail="Wrong password")

    current_user.hash_password = bcrypt_context.hash(update_password.new_password)

    db.commit()

    return {"message": "Password updated successfully"}


def send_email_sync(receiver_email: str, otp: str):
    html_content = f"""
    <div style="font-family: Arial, sans-serif; line-height: 1.6; color: #333; max-width: 600px; margin: auto; padding: 20px;">
        <h2 style="color: #2563eb;">Baking Bliss - Password Reset</h2>
        <p>Hello,</p>
        <p>Your password reset OTP is:</p>
        <h1 style="color: #2563eb; letter-spacing: 6px;">{otp}</h1>
        <p>This OTP will expire in <strong>5 minutes</strong>.</p>
        <p>If you did not request a password reset, please ignore this email.</p>
        <br>
        <p>Thank you,<br><strong>Baking Bliss</strong></p>
    </div>
    """

    message = MIMEMultipart("alternative")
    message["Subject"] = "OTP For Password Reset "
    message["From"] = f"Baking Bliss <{SMTP_EMAIL}>"
    message["To"] = receiver_email

    # HTML বডি সেট করা
    message.attach(MIMEText(html_content, "html"))

    try:
        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
            server.ehlo()
            server.starttls()
            server.login(SMTP_EMAIL, SMTP_PASSWORD)
            server.sendmail(SMTP_EMAIL, receiver_email, message.as_string())
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Email sending failed: {str(e)}"
        )


async def send_otp_email(receiver_email: str, otp: str):
    # smtplib ব্লকিং হওয়ায় ব্যাকগ্রাউন্ড থ্রেডে রান করানো হচ্ছে
    await asyncio.to_thread(send_email_sync, receiver_email, otp)


def _get_valid_otp_record(db: Session, email: str, otp: str):
    """Look up user and validate their latest unused password reset OTP."""
    user = db.query(Users).filter(Users.email == email).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    reset_data = (
        db.query(PasswordResetOtp)
        .filter(PasswordResetOtp.user_id == user.id, PasswordResetOtp.is_used == False)
        .order_by(PasswordResetOtp.id.desc())
        .first()
    )

    if reset_data is None:
        raise HTTPException(status_code=400, detail="OTP not found")

    if reset_data.expires_at < datetime.now():
        raise HTTPException(status_code=400, detail="OTP expired")

    if not bcrypt_context.verify(otp, reset_data.otp):
        raise HTTPException(status_code=400, detail="Invalid OTP")

    return user, reset_data


@router.post("/forgot-password")
async def forgot_password(request: ForgotPasswordRequest, db: db_dependency):
    user = db.query(Users).filter(Users.email == request.email).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    otp = str(random.randint(100000, 999999))

    reset_otp = PasswordResetOtp(
        user_id=user.id,
        otp=bcrypt_context.hash(otp),
        expires_at=datetime.now() + timedelta(minutes=5),
        is_used=False
    )

    await send_otp_email(user.email, otp)

    db.add(reset_otp)
    db.commit()

    return {"message": "OTP sent successfully"}


@router.post("/verify-otp")
def verify_otp(request: VerifyOtpRequest, db: db_dependency):
    _get_valid_otp_record(db, request.email, request.otp)
    return {"message": "OTP verified successfully"}


@router.post("/reset-password")
def reset_password(request: ResetPasswordRequest, db: db_dependency):
    user, reset_data = _get_valid_otp_record(db, request.email, request.otp)

    user.hash_password = bcrypt_context.hash(request.new_password)
    reset_data.is_used = True

    db.commit()

    return {"message": "Password reset successfully"}