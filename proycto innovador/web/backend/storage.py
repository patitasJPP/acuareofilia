"""Registro persistente. SQLite local; PostgreSQL mediante DATABASE_URL."""
import os
from pathlib import Path
from datetime import datetime, timezone
from sqlalchemy import create_engine, String, Integer, Text, DateTime, ForeignKey, Boolean, inspect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .paths import ROOT, DATA
(DATA).mkdir(exist_ok=True)
# Variables locales opcionales; el archivo .env nunca se versiona.
if (ROOT/'.env').exists():
    for line in (ROOT/'.env').read_text(encoding='utf-8').splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            key,value=line.split('=',1)
            os.environ.setdefault(key.strip(),value.strip())
URL = os.getenv('DATABASE_URL', f"sqlite:///{(DATA/'pisciber.db').as_posix()}")
engine = create_engine(URL, connect_args={'check_same_thread': False} if URL.startswith('sqlite') else {})
Session = sessionmaker(engine, expire_on_commit=False)
class Base(DeclarativeBase): pass
class Run(Base):
    __tablename__='pisciber_corridas'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nombre: Mapped[str] = mapped_column(String(120))
    escenario: Mapped[str] = mapped_column(String(30))
    semilla: Mapped[int] = mapped_column(Integer)
    origen: Mapped[str] = mapped_column(String(30), default='nueva')
    estado: Mapped[str] = mapped_column(String(20), default='pendiente')
    archivo: Mapped[str] = mapped_column(Text, default='')
    error: Mapped[str] = mapped_column(Text, default='')
    creado: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

class User(Base):
    __tablename__='pisciber_usuarios'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(80))
    username: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    password_salt: Mapped[str] = mapped_column(String(32))
    password_hash: Mapped[str] = mapped_column(String(128))
    role_id: Mapped[int | None] = mapped_column(ForeignKey('pisciber_roles.id'), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    creado: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

class Role(Base):
    __tablename__='pisciber_roles'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text, default='')

class Permission(Base):
    __tablename__='pisciber_permisos'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    description: Mapped[str] = mapped_column(Text)

class RolePermission(Base):
    __tablename__='pisciber_rol_permiso'
    role_id: Mapped[int] = mapped_column(ForeignKey('pisciber_roles.id'), primary_key=True)
    permission_id: Mapped[int] = mapped_column(ForeignKey('pisciber_permisos.id'), primary_key=True)

class UserTankAssignment(Base):
    __tablename__='pisciber_usuario_pecera'
    user_id: Mapped[int] = mapped_column(ForeignKey('pisciber_usuarios.id'), primary_key=True)
    tank_id: Mapped[int] = mapped_column(Integer, primary_key=True)

class AuthSession(Base):
    __tablename__='pisciber_sesiones'
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('pisciber_usuarios.id', ondelete='CASCADE'), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)

class LoginAttempt(Base):
    __tablename__='pisciber_intentos_login'
    username: Mapped[str] = mapped_column(String(30), primary_key=True)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

class AuditLog(Base):
    __tablename__='pisciber_auditoria'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey('pisciber_usuarios.id'), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(80), index=True)
    detail: Mapped[str] = mapped_column(Text, default='')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)

class AccessControlMigration(Base):
    __tablename__='pisciber_migraciones_acceso'
    name: Mapped[str] = mapped_column(String(80), primary_key=True)
    applied_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

Base.metadata.create_all(engine)

def migrate_auth_schema():
    columns={column['name'] for column in inspect(engine).get_columns('pisciber_usuarios')}
    with engine.begin() as connection:
        if 'role_id' not in columns:
            connection.exec_driver_sql(
                'ALTER TABLE pisciber_usuarios ADD COLUMN role_id INTEGER REFERENCES pisciber_roles(id)'
            )
        if 'active' not in columns:
            connection.exec_driver_sql(
                'ALTER TABLE pisciber_usuarios ADD COLUMN active BOOLEAN NOT NULL DEFAULT TRUE'
            )

def seed_access_control():
    role_data=[
        ('admin','Administrador','Control total de usuarios, permisos y plataforma.'),
        ('manager_analyst','Gerente / Analista','Consulta pronósticos, estadísticas y reportes.'),
        ('operator','Operario de acuarios','Revisa peces, alertas y opera simulaciones.'),
        ('viewer','Usuario de consulta','Sin acceso a datos internos; reservado para consultas públicas futuras.'),
    ]
    permission_data={
        'dashboard.view':'Ver corridas disponibles.',
        'predictions.summary':'Ver resúmenes e historial agregado de predicciones.',
        'predictions.detail':'Ver predicción y detalle por pez.',
        'analytics.view':'Ver estadísticas, alertas y métricas.',
        'model.evaluate':'Consultar evaluación y métricas detalladas del modelo.',
        'scenarios.compare':'Comparar resultados entre corridas y ambientes.',
        'reports.export':'Exportar reportes.',
        'simulations.run':'Crear simulaciones.',
        'simulations.control':'Controlar simulaciones e intervenciones.',
        'users.manage':'Crear, editar y deshabilitar usuarios.',
        'roles.manage':'Asignar roles y permisos.',
        'audit.view':'Consultar la bitácora de auditoría.',
        'password.change':'Cambiar la contraseña propia.',
        'alerts.configure':'Configurar umbrales de alerta.',
        'knowledge.manage':'Administrar la base de conocimiento.',
        'chat.use':'Consultar el chatbot de especies cuando esté disponible.',
    }
    grants={
        'admin':set(permission_data),
        'manager_analyst':{
            'dashboard.view','predictions.summary','analytics.view','model.evaluate',
            'reports.export','password.change','chat.use','scenarios.compare',
        },
        'operator':{
            'dashboard.view','predictions.summary','predictions.detail','analytics.view',
            'simulations.run','simulations.control','password.change','chat.use',
        },
        'viewer':{'password.change','chat.use'},
    }
    with Session() as db:
        roles={}
        for code,name,description in role_data:
            role=db.query(Role).filter_by(code=code).first()
            if not role:
                role=Role(code=code,name=name,description=description)
                db.add(role)
                db.flush()
            roles[code]=role
        permissions={}
        new_permissions=set()
        for code,description in permission_data.items():
            permission=db.query(Permission).filter_by(code=code).first()
            if not permission:
                permission=Permission(code=code,description=description)
                db.add(permission)
                db.flush()
                new_permissions.add(code)
            permissions[code]=permission
        if db.query(RolePermission).count()==0:
            for role_code,codes in grants.items():
                for permission_code in codes:
                    db.add(RolePermission(
                        role_id=roles[role_code].id,
                        permission_id=permissions[permission_code].id,
                    ))
        elif new_permissions:
            for role_code,codes in grants.items():
                for permission_code in codes & new_permissions:
                    db.add(RolePermission(
                        role_id=roles[role_code].id,
                        permission_id=permissions[permission_code].id,
                    ))
        migration_name='analysis-access-v1'
        if not db.get(AccessControlMigration,migration_name):
            for role_code in ('admin','manager_analyst'):
                for permission_code in ('model.evaluate','scenarios.compare'):
                    exists=db.query(RolePermission).filter_by(
                        role_id=roles[role_code].id,
                        permission_id=permissions[permission_code].id,
                    ).first()
                    if not exists:
                        db.add(RolePermission(
                            role_id=roles[role_code].id,
                            permission_id=permissions[permission_code].id,
                        ))
            db.add(AccessControlMigration(name=migration_name))
        viewer=roles['viewer']
        db.query(User).filter(User.role_id.is_(None)).update(
            {User.role_id:viewer.id},synchronize_session=False,
        )
        db.commit()

migrate_auth_schema()
seed_access_control()

def as_dict(r):
    return {c:getattr(r,c) for c in ['id','nombre','escenario','semilla','origen','estado','error']} | {'creado':r.creado.isoformat()}
