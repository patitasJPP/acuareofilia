"""Crea la cuenta administradora inicial desde una consola interactiva."""
from getpass import getpass

from . import auth
from .storage import Role, Session


def main():
    with Session() as db:
        if db.query(Role).filter_by(code='admin').first() is None:
            raise RuntimeError('No se inicializaron los roles; revisa la base de datos.')
    username=input('Usuario administrador: ').strip()
    name=input('Nombre del administrador: ').strip()
    password=getpass('Contraseña (mínimo 9 caracteres, mayúscula, número y carácter especial): ')
    confirmation=getpass('Confirma la contraseña: ')
    if password!=confirmation:
        raise SystemExit('Las contraseñas no coinciden.')
    user=auth.create_user(name,username,password,'admin')
    print(f"Cuenta administradora creada para {user['username']}.")


if __name__=='__main__':
    main()
