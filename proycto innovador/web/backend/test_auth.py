"""Pruebas de RBAC, creación administrativa, sesiones y contraseñas."""
import secrets
import unittest

from fastapi.testclient import TestClient

from . import auth
from .main import app


class AuthTests(unittest.TestCase):
    def test_admin_managed_accounts_roles_password_lockout_and_audit(self):
        admin_name = f'root{secrets.token_hex(6)}'
        username = f'qa{secrets.token_hex(6)}'
        operator_name = f'op{secrets.token_hex(6)}'
        admin_password = 'Pisciber-Admin-123'
        password = 'Pisciber-segura-123'
        auth.create_user('Administradora de prueba',admin_name,admin_password,'admin')

        with TestClient(app) as client:
            self.assertEqual(client.get('/api/corridas').status_code, 401)
            self.assertEqual(client.post('/api/auth/register',json={
                'name':'No permitido','username':username,'password':password,
            }).status_code,401)
            self.assertEqual(client.post('/api/auth/login',json={
                'username':admin_name,'password':admin_password,
            }).status_code,200)

            role_data=client.get('/api/admin/roles')
            self.assertEqual(role_data.status_code,200)
            self.assertEqual({role['code'] for role in role_data.json()['roles']},{
                'admin','manager_analyst','operator','viewer',
            })
            self.assertEqual(client.get('/api/admin/audit').status_code,200)

            for invalid_password in (
                'minuscula123!',
                'MayusculaLarga!',
                'Mayuscula123',
                'Aa1!cort',
            ):
                invalid=client.post('/api/admin/users',json={
                    'name':'Cuenta inválida','username':username,
                    'password':invalid_password,'role':'manager_analyst',
                })
                self.assertEqual(invalid.status_code,422,invalid_password)

            created=client.post('/api/admin/users',json={
                'name':'Cuenta de prueba','username':username,
                'password':password,'role':'manager_analyst',
            })
            self.assertEqual(created.status_code,201,created.text)
            self.assertEqual(created.json()['role'],'manager_analyst')
            self.assertNotIn('password_hash',created.json())
            created_operator=client.post('/api/admin/users',json={
                'name':'Operaria de prueba','username':operator_name,
                'password':password,'role':'operator','tank_ids':[1],
            })
            self.assertEqual(created_operator.status_code,201,created_operator.text)

            runs=client.get('/api/corridas').json()
            test_run=next(row for row in runs if row['origen']=='test_v3' and row['estado']=='lista')
            self.assertEqual(client.post('/api/auth/logout').status_code,200)
            self.assertEqual(client.post('/api/auth/login',json={
                'username':username,'password':password,
            }).status_code,200)
            self.assertEqual(client.get('/api/admin/users').status_code,403)
            self.assertEqual(client.get('/api/pez/1/1').status_code,403)
            manager_summary=client.get(f"/api/resumen/{test_run['id']}?hora=48").json()
            self.assertEqual(manager_summary['detalle'],[])
            self.assertEqual(len(manager_summary['peceras']),3)
            self.assertEqual(client.post('/api/auth/logout').status_code,200)
            self.assertEqual(client.post('/api/auth/login',json={
                'username':operator_name,'password':password,
            }).status_code,200)
            operator_summary=client.get(f"/api/resumen/{test_run['id']}?hora=48").json()
            self.assertEqual([tank['id'] for tank in operator_summary['peceras']],[1])
            self.assertTrue(all(fish['pecera_id']==1 for fish in operator_summary['detalle']))
            self.assertEqual(client.get('/api/admin/users').status_code,403)
            self.assertEqual(client.post('/api/auth/logout').status_code,200)
            self.assertEqual(client.post('/api/auth/login',json={
                'username':username,'password':password,
            }).status_code,200)
            changed=client.post('/api/auth/change-password',json={
                'current_password':password,'new_password':'Cambio-seguro-456!',
            })
            self.assertEqual(changed.status_code,200,changed.text)
            self.assertEqual(client.get('/api/auth/me').json()['user']['username'],username)
            self.assertEqual(client.post('/api/auth/logout').status_code,200)
            self.assertEqual(client.post('/api/auth/login',json={
                'username':username,'password':password,
            }).status_code,401)
            self.assertEqual(client.post('/api/auth/login',json={
                'username':username,'password':'Cambio-seguro-456!',
            }).status_code,200)
            self.assertEqual(client.post('/api/auth/logout').status_code,200)

            for _ in range(3):
                response=client.post('/api/auth/login',json={
                    'username':username,'password':'incorrecta',
                })
                self.assertEqual(response.status_code,401)
            limited=client.post('/api/auth/login',json={
                'username':username,'password':'incorrecta',
            })
            self.assertEqual(limited.status_code,429)
            self.assertIn('Alcanzaste el límite de intentos',limited.json()['detail'])
            self.assertEqual(client.post('/api/auth/login',json={
                'username':username,'password':'Cambio-seguro-456!',
            }).status_code,429)

            self.assertEqual(client.post('/api/auth/login',json={
                'username':admin_name,'password':admin_password,
            }).status_code,200)
            user_row=next(row for row in client.get('/api/admin/users').json() if row['username']==username)
            disabled=client.patch(f"/api/admin/users/{user_row['id']}",json={
                'name':user_row['name'],'role':user_row['role'],'active':False,
            })
            self.assertEqual(disabled.status_code,200,disabled.text)
            self.assertEqual(client.post('/api/auth/logout').status_code,200)
            self.assertEqual(client.post('/api/auth/login',json={
                'username':username,'password':'Cambio-seguro-456!',
            }).status_code,401)


if __name__ == '__main__':
    unittest.main()
