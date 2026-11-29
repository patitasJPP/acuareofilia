"""Autenticación, roles, permisos y auditoría."""
import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .storage import (
    AuditLog, AuthSession, LoginAttempt, Permission, Role, RolePermission,
    Session, User, UserTankAssignment,
)

SESSION_COOKIE = 'pisciber_session'
SESSION_DAYS = 14
MAX_LOGIN_ATTEMPTS = 4
LOCKOUT_MINUTES = 1
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_DUMMY_SALT = bytes(16)
_DUMMY_HASH = hashlib.scrypt(
    b'not-a-password', salt=_DUMMY_SALT, n=_SCRYPT_N, r=_SCRYPT_R,
    p=_SCRYPT_P, dklen=64,
)
_ROLE_CODES = {'admin', 'manager_analyst', 'operator', 'viewer'}


class AuthError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def validate_password(password: str):
    if (
        len(password) < 9
        or not any('A' <= char <= 'Z' for char in password)
        or not any('0' <= char <= '9' for char in password)
        or not re.search(r'[^A-Za-z0-9]', password)
    ):
        raise AuthError(
            422,
            'La contraseña requiere al menos 9 caracteres, una mayúscula, un número y un carácter especial.',
        )


def _password_hash(password: str):
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode('utf-8'), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R,
        p=_SCRYPT_P, dklen=64,
    )
    return salt.hex(), derived.hex()


def _password_matches(password: str, salt_hex: str, expected_hex: str):
    actual = hashlib.scrypt(
        password.encode('utf-8'), salt=bytes.fromhex(salt_hex),
        n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=64,
    )
    return hmac.compare_digest(actual.hex(), expected_hex)


def _audit(db, user_id: int | None, action: str, detail: str = ''):
    db.add(AuditLog(user_id=user_id, action=action, detail=detail))


def _user_data(db, user):
    role = db.get(Role, user.role_id) if user.role_id else None
    permission_codes = db.execute(
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id == user.role_id)
        .order_by(Permission.code)
    ).scalars().all() if user.role_id else []
    tank_ids = (
        db.query(UserTankAssignment.tank_id)
        .filter_by(user_id=user.id)
        .order_by(UserTankAssignment.tank_id)
        .all()
    ) if role and role.code == 'operator' else []
    return {
        'id': user.id,
        'username': user.username,
        'name': user.name,
        'role': role.code if role else 'viewer',
        'role_name': role.name if role else 'Usuario de consulta',
        'active': user.active,
        'permissions': permission_codes,
        'tanks': [tank_id for (tank_id,) in tank_ids] if role and role.code == 'operator' else [0,1,2],
    }


def _new_session(db, user):
    token = secrets.token_urlsafe(32)
    db.add(AuthSession(
        token_hash=hashlib.sha256(token.encode('ascii')).hexdigest(),
        user_id=user.id,
        expires_at=_now() + timedelta(days=SESSION_DAYS),
    ))
    return token


def create_user(
    name: str, username: str, password: str, role_code: str,
    actor_id: int | None = None, tank_ids: list[int] | None = None,
):
    name = name.strip()
    username = username.strip().lower()
    if not name:
        raise AuthError(422, 'Escribe el nombre de la persona.')
    if not re.fullmatch(r'[a-zA-Z0-9._-]{3,30}', username):
        raise AuthError(422, 'El usuario debe tener entre 3 y 30 letras, números, puntos, guiones o guiones bajos.')
    validate_password(password)
    if role_code not in _ROLE_CODES:
        raise AuthError(422, 'Selecciona un rol válido.')
    tank_ids=sorted(set(tank_ids or []))
    if any(tank_id not in range(3) for tank_id in tank_ids):
        raise AuthError(422, 'Selecciona peceras válidas.')
    if role_code!='operator' and tank_ids:
        raise AuthError(422, 'Solo se asignan peceras a usuarios con rol Operario.')
    salt, password_hash = _password_hash(password)
    try:
        with Session() as db:
            if db.query(User).filter_by(username=username).first():
                raise AuthError(409, 'Ese nombre de usuario ya está registrado.')
            role = db.query(Role).filter_by(code=role_code).first()
            if not role:
                raise AuthError(422, 'El rol seleccionado no existe.')
            user = User(
                name=name, username=username, password_salt=salt,
                password_hash=password_hash, role_id=role.id, active=True,
            )
            db.add(user)
            db.flush()
            db.add_all([
                UserTankAssignment(user_id=user.id,tank_id=tank_id)
                for tank_id in tank_ids
            ])
            _audit(db, actor_id, 'user.created', f'Cuenta {username}; rol {role_code}; peceras {tank_ids}.')
            db.commit()
            return _user_data(db, user)
    except IntegrityError as exc:
        raise AuthError(409, 'Ese nombre de usuario ya está registrado.') from exc


def login(username: str, password: str):
    username = username.strip().lower()
    now = _now()
    with Session() as db:
        attempt = db.get(LoginAttempt, username)
        if attempt and attempt.locked_until:
            if attempt.locked_until > now:
                raise AuthError(429, 'Alcanzaste el límite de intentos. Intenta de nuevo en 1 minuto.')
            attempt.failed_attempts = 0
            attempt.locked_until = None

        user = db.query(User).filter_by(username=username).first()
        if not user or not user.active or not _password_matches(password, user.password_salt, user.password_hash):
            if not user:
                _password_matches(password, _DUMMY_SALT.hex(), _DUMMY_HASH.hex())
            if not attempt:
                attempt = LoginAttempt(username=username, failed_attempts=0)
                db.add(attempt)
            attempt.failed_attempts += 1
            if attempt.failed_attempts >= MAX_LOGIN_ATTEMPTS:
                attempt.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
                db.commit()
                raise AuthError(429, 'Alcanzaste el límite de intentos. Intenta de nuevo en 1 minuto.')
            db.commit()
            raise AuthError(401, 'Usuario o contraseña incorrectos.')

        if attempt:
            db.delete(attempt)
        token = _new_session(db, user)
        _audit(db, user.id, 'auth.login', 'Inicio de sesión correcto.')
        db.commit()
        return _user_data(db, user), token


def user_for_token(token: str | None):
    if not token or not token.isascii():
        return None
    token_hash = hashlib.sha256(token.encode('ascii')).hexdigest()
    with Session() as db:
        session = db.query(AuthSession).filter_by(token_hash=token_hash).first()
        if not session or session.expires_at <= _now():
            return None
        user = db.get(User, session.user_id)
        return _user_data(db, user) if user and user.active else None


def revoke_token(token: str | None):
    if not token or not token.isascii():
        return
    token_hash = hashlib.sha256(token.encode('ascii')).hexdigest()
    with Session() as db:
        session = db.query(AuthSession).filter_by(token_hash=token_hash).first()
        if session:
            _audit(db, session.user_id, 'auth.logout', 'Cierre de sesión.')
            db.delete(session)
            db.commit()


def change_password(user_id: int, token: str, current_password: str, new_password: str):
    validate_password(new_password)
    token_hash = hashlib.sha256(token.encode('ascii')).hexdigest()
    with Session() as db:
        user = db.get(User, user_id)
        if not user or not _password_matches(current_password, user.password_salt, user.password_hash):
            raise AuthError(401, 'La contraseña actual no es correcta.')
        user.password_salt, user.password_hash = _password_hash(new_password)
        db.query(AuthSession).filter(
            AuthSession.user_id == user_id,
            AuthSession.token_hash != token_hash,
        ).delete(synchronize_session=False)
        _audit(db, user_id, 'auth.password_changed', 'Contraseña actualizada.')
        db.commit()


def list_users():
    with Session() as db:
        users = db.query(User).order_by(User.id).all()
        return [
            _user_data(db, user) | {'created_at': user.creado.isoformat()}
            for user in users
        ]


def update_user(
    actor_id: int, user_id: int, name: str, role_code: str,
    active: bool, tank_ids: list[int] | None = None,
):
    if role_code not in _ROLE_CODES:
        raise AuthError(422, 'Selecciona un rol válido.')
    tank_ids=sorted(set(tank_ids or []))
    if any(tank_id not in range(3) for tank_id in tank_ids):
        raise AuthError(422, 'Selecciona peceras válidas.')
    if role_code!='operator' and tank_ids:
        raise AuthError(422, 'Solo se asignan peceras a usuarios con rol Operario.')
    with Session() as db:
        user = db.get(User, user_id)
        role = db.query(Role).filter_by(code=role_code).first()
        if not user or not role:
            raise AuthError(404, 'No se encontró el usuario o el rol.')
        current_role = db.get(Role, user.role_id) if user.role_id else None
        if user.id == actor_id and (not active or role_code != 'admin'):
            raise AuthError(409, 'No puedes deshabilitarte ni quitarte el rol de administrador.')
        if current_role and current_role.code == 'admin' and (not active or role_code != 'admin'):
            other_admins = db.query(User).join(Role, User.role_id == Role.id).filter(
                Role.code == 'admin', User.active.is_(True), User.id != user.id,
            ).count()
            if other_admins == 0:
                raise AuthError(409, 'Debe permanecer al menos un administrador activo.')
        user.name = name.strip()
        user.role_id = role.id
        user.active = active
        db.query(UserTankAssignment).filter_by(user_id=user.id).delete(synchronize_session=False)
        if role_code=='operator':
            db.add_all([
                UserTankAssignment(user_id=user.id,tank_id=tank_id)
                for tank_id in tank_ids
            ])
        if not active:
            db.query(AuthSession).filter_by(user_id=user.id).delete(synchronize_session=False)
            db.query(LoginAttempt).filter_by(username=user.username).delete(synchronize_session=False)
        _audit(db, actor_id, 'user.updated', f'Cuenta {user.username}; rol {role_code}; activa={active}; peceras {tank_ids}.')
        db.commit()
        return _user_data(db, user)


def roles_and_permissions():
    with Session() as db:
        permissions = db.query(Permission).order_by(Permission.code).all()
        roles = db.query(Role).order_by(Role.id).all()
        return {
            'permissions': [{'code': p.code, 'description': p.description} for p in permissions],
            'roles': [
                {
                    'code': role.code,
                    'name': role.name,
                    'description': role.description,
                    'permissions': db.execute(
                        select(Permission.code)
                        .join(RolePermission, RolePermission.permission_id == Permission.id)
                        .where(RolePermission.role_id == role.id)
                        .order_by(Permission.code)
                    ).scalars().all(),
                }
                for role in roles
            ],
        }


def set_role_permissions(actor_id: int, role_code: str, permission_codes: list[str]):
    with Session() as db:
        role = db.query(Role).filter_by(code=role_code).first()
        if not role:
            raise AuthError(404, 'No se encontró el rol.')
        if role_code == 'admin':
            raise AuthError(409, 'Los permisos del administrador no se pueden reducir.')
        permissions = db.query(Permission).filter(Permission.code.in_(set(permission_codes))).all()
        if {permission.code for permission in permissions} != set(permission_codes):
            raise AuthError(422, 'La lista contiene permisos no reconocidos.')
        db.query(RolePermission).filter_by(role_id=role.id).delete()
        db.add_all([
            RolePermission(role_id=role.id, permission_id=permission.id)
            for permission in permissions
        ])
        _audit(db, actor_id, 'role.permissions_updated', f'Permisos actualizados para {role_code}.')
        db.commit()
    return roles_and_permissions()


def audit_entries(limit: int = 200):
    with Session() as db:
        rows = db.query(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit).all()
        return [
            {
                'id': row.id,
                'username': db.get(User, row.user_id).username if row.user_id and db.get(User, row.user_id) else None,
                'action': row.action,
                'detail': row.detail,
                'created_at': row.created_at.isoformat(),
            }
            for row in rows
        ]
