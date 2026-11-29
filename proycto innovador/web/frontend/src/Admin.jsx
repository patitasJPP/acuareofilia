import React,{useEffect,useState} from 'react';
import {Check,Eye,EyeOff,KeyRound,LoaderCircle,Plus,RefreshCw,Save,ShieldCheck,TriangleAlert,Users,X} from 'lucide-react';
import './admin.css';

async function api(url,options){
 const response=await fetch('/api'+url,options);
 if(!response.ok){
  const body=await response.json().catch(()=>({}));
  throw Error(typeof body.detail==='string'?body.detail:'No se pudo completar la solicitud');
 }
 return response.json();
}

export function AdminPanel(){
 const [users,setUsers]=useState([]),[roles,setRoles]=useState([]),[permissions,setPermissions]=useState([]),[audit,setAudit]=useState([]);
 const [tab,setTab]=useState('users'),[loading,setLoading]=useState(true),[saving,setSaving]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
 const [name,setName]=useState(''),[username,setUsername]=useState(''),[password,setPassword]=useState(''),[role,setRole]=useState('operator'),[tanks,setTanks]=useState([]),[showCreatePassword,setShowCreatePassword]=useState(false);
 async function reload(){
  setLoading(true);setError('');
  try{
   const [userRows,roleData,auditRows]=await Promise.all([api('/admin/users'),api('/admin/roles'),api('/admin/audit')]);
   setUsers(userRows);setRoles(roleData.roles);setPermissions(roleData.permissions);setAudit(auditRows);
  }catch(e){setError(e.message)}finally{setLoading(false)}
 }
 useEffect(()=>{reload()},[]);
 async function createUser(event){
  event.preventDefault();setSaving(true);setError('');setNotice('');
  try{
   await api('/admin/users',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,username,password,role,tank_ids:role==='operator'?tanks:[]})});
   setName('');setUsername('');setPassword('');setShowCreatePassword(false);setTanks([]);setNotice('Cuenta creada. Entrega al usuario las credenciales de forma segura.');await reload();
  }catch(e){setError(e.message)}finally{setSaving(false)}
 }
 async function updateUser(user){
  setSaving(true);setError('');setNotice('');
  try{
   await api(`/admin/users/${user.id}`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:user.name,role:user.role,active:user.active,tank_ids:user.role==='operator'?user.tanks:[]})});
   setNotice(`Se guardaron los cambios de ${user.username}.`);await reload();
  }catch(e){setError(e.message);await reload()}finally{setSaving(false)}
 }
 async function savePermissions(roleRow){
  setSaving(true);setError('');setNotice('');
  try{
   const result=await api(`/admin/roles/${roleRow.code}/permissions`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({permissions:roleRow.permissions})});
   setRoles(result.roles);setNotice(`Permisos actualizados para ${roleRow.name}.`);await reload();
  }catch(e){setError(e.message)}finally{setSaving(false)}
 }
 function changeRolePermission(roleCode,permissionCode,enabled){
  setRoles(current=>current.map(item=>item.code===roleCode?{...item,permissions:enabled?[...new Set([...item.permissions,permissionCode])]:item.permissions.filter(code=>code!==permissionCode)}:item));
 }
 return <div className="admin-content">
  <section className="panel admin-panel">
   <div className="panel-heading"><div><h2><Users size={18}/> Administración de acceso</h2><p>Cuentas, roles, permisos y bitácora. Las contraseñas no se muestran.</p></div><button className="icon-button" onClick={reload} aria-label="Actualizar administración"><RefreshCw size={17}/></button></div>
   <div className="admin-tabs" role="tablist" aria-label="Administración"><button role="tab" aria-selected={tab==='users'} className={tab==='users'?'selected':''} onClick={()=>setTab('users')}>Usuarios</button><button role="tab" aria-selected={tab==='roles'} className={tab==='roles'?'selected':''} onClick={()=>setTab('roles')}>Roles y permisos</button><button role="tab" aria-selected={tab==='audit'} className={tab==='audit'?'selected':''} onClick={()=>setTab('audit')}>Auditoría</button></div>
   {error&&<div className="error admin-alert"><TriangleAlert size={17}/><span>{error}</span></div>}
   {notice&&<div className="admin-notice" role="status"><Check size={16}/>{notice}</div>}
   {loading?<div className="loading"><LoaderCircle className="spin" size={20}/> Cargando administración…</div>:<>
    {tab==='users'&&<><form className="admin-create sim-form" onSubmit={createUser}>
     <h3>Crear cuenta</h3><div className="admin-create-grid"><label>Nombre<input required maxLength="80" value={name} onChange={event=>setName(event.target.value)} placeholder="Nombre completo"/></label><label>Usuario<input required minLength="3" maxLength="30" pattern="[A-Za-z0-9._-]+" value={username} onChange={event=>setUsername(event.target.value)} placeholder="usuario"/></label><label>Contraseña<div className="auth-password-field"><input required minLength="9" maxLength="128" pattern="(?=.*[A-Z])(?=.*[0-9])(?=.*[^A-Za-z0-9]).{9,}" title="Mínimo 9 caracteres, mayúscula, número y carácter especial." type={showCreatePassword?'text':'password'} value={password} onChange={event=>setPassword(event.target.value)} placeholder="Mín. 9 caracteres, mayúscula, número y símbolo"/><button type="button" className="auth-password-toggle" onClick={()=>setShowCreatePassword(!showCreatePassword)} aria-label={showCreatePassword?'Ocultar contraseña':'Mostrar contraseña'}>{showCreatePassword?<EyeOff size={17}/>:<Eye size={17}/>}</button></div></label><label>Rol<select value={role} onChange={event=>setRole(event.target.value)}>{roles.map(item=><option key={item.code} value={item.code}>{item.name}</option>)}</select></label></div>{role==='operator'&&<div className="admin-tank-assignment"><span>Peceras asignadas al operario</span>{[0,1,2].map(id=><label key={id}><input type="checkbox" checked={tanks.includes(id)} onChange={event=>setTanks(current=>event.target.checked?[...current,id]:current.filter(value=>value!==id))}/> Pecera {id+1}</label>)}</div>}<p>El administrador crea todas las cuentas. Comparte las credenciales directamente con cada persona.</p><button className="button primary" disabled={saving}><Plus size={16}/>{saving?'Creando…':'Crear cuenta'}</button>
    </form><div className="table-scroll"><table><thead><tr><th>Nombre / usuario</th><th>Rol</th><th>Peceras</th><th>Estado</th><th>Creada</th><th/></tr></thead><tbody>{users.map(item=><tr key={item.id}><td><input className="admin-name" aria-label={`Nombre de ${item.username}`} value={item.name} onChange={event=>setUsers(current=>current.map(user=>user.id===item.id?{...user,name:event.target.value}:user))}/><small>{item.username}</small></td><td><select aria-label={`Rol de ${item.username}`} value={item.role} onChange={event=>setUsers(current=>current.map(user=>user.id===item.id?{...user,role:event.target.value,tanks:event.target.value==='operator'?(user.role==='operator'?user.tanks:[]):[]}:user))}>{roles.map(row=><option key={row.code} value={row.code}>{row.name}</option>)}</select></td><td>{item.role==='operator'?<div className="admin-row-tanks">{[0,1,2].map(id=><label key={id}><input type="checkbox" checked={(item.tanks||[]).includes(id)} onChange={event=>setUsers(current=>current.map(user=>user.id===item.id?{...user,tanks:event.target.checked?[...new Set([...(user.tanks||[]),id])]:user.tanks.filter(value=>value!==id)}:user))}/> {id+1}</label>)}</div>:'—'}</td><td><label className="admin-active"><input type="checkbox" checked={item.active} onChange={event=>setUsers(current=>current.map(user=>user.id===item.id?{...user,active:event.target.checked}:user))}/> Activa</label></td><td>{new Date(item.created_at).toLocaleDateString('es-PE')}</td><td><button className="icon-button" disabled={saving} onClick={()=>updateUser(item)} aria-label={`Guardar cambios de ${item.username}`}><Save size={16}/></button></td></tr>)}</tbody></table></div></>}
    {tab==='roles'&&<div className="admin-role-list">{roles.map(roleRow=><section className="admin-role" key={roleRow.code}><div className="admin-role-heading"><div><h3>{roleRow.name}</h3><p>{roleRow.description}</p></div><button className="button" disabled={saving||roleRow.code==='admin'} onClick={()=>savePermissions(roleRow)}><Save size={15}/>Guardar permisos</button></div><div className="admin-permissions">{permissions.map(permission=><label key={permission.code} title={permission.description}><input type="checkbox" checked={roleRow.permissions.includes(permission.code)} disabled={roleRow.code==='admin'} onChange={event=>changeRolePermission(roleRow.code,permission.code,event.target.checked)}/><span><b>{permission.code}</b><small>{permission.description}</small></span></label>)}</div>{roleRow.code==='admin'&&<p className="admin-role-lock"><ShieldCheck size={15}/> El administrador conserva todos los permisos para evitar bloquear la gestión.</p>}</section>)}</div>}
    {tab==='audit'&&<div className="table-scroll"><table><thead><tr><th>Fecha</th><th>Usuario</th><th>Acción</th><th>Detalle</th></tr></thead><tbody>{audit.map(item=><tr key={item.id}><td>{new Date(item.created_at).toLocaleString('es-PE')}</td><td>{item.username||'Sistema'}</td><td><b>{item.action}</b></td><td className="conditions">{item.detail}</td></tr>)}</tbody></table>{!audit.length&&<div className="empty">Todavía no hay acciones registradas.</div>}</div>}
   </>}
  </section>
 </div>
}

export function ChangePassword(){
 const [open,setOpen]=useState(false),[currentPassword,setCurrentPassword]=useState(''),[password,setPassword]=useState(''),[confirmation,setConfirmation]=useState('');
 const [showCurrent,setShowCurrent]=useState(false),[showPassword,setShowPassword]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
 async function submit(event){
  event.preventDefault();setError('');setNotice('');
  if(password!==confirmation){setError('Las contraseñas nuevas no coinciden.');return}
  setBusy(true);
  try{
   await api('/auth/change-password',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({current_password:currentPassword,new_password:password})});
   setCurrentPassword('');setPassword('');setConfirmation('');setNotice('Contraseña actualizada correctamente.');
  }catch(e){setError(e.message)}finally{setBusy(false)}
 }
 return <><button className="button account-password-button" onClick={()=>{setOpen(true);setError('');setNotice('')}}><KeyRound size={15}/> Cambiar contraseña</button>
  {open&&<div className="modal-backdrop" onClick={()=>setOpen(false)}><section className="drawer account-drawer" role="dialog" aria-modal="true" aria-label="Cambiar contraseña" onClick={event=>event.stopPropagation()}>
   <div className="drawer-header"><span className="eyebrow">SEGURIDAD DE LA CUENTA</span><button className="icon-button" onClick={()=>setOpen(false)} aria-label="Cerrar"><X size={18}/></button></div><h2>Cambiar contraseña</h2><p>Usa 9 o más caracteres, una mayúscula, un número y un carácter especial.</p>
   <form className="auth-form account-password-form" onSubmit={submit}>
    <label>Contraseña actual<div className="auth-password-field"><input required type={showCurrent?'text':'password'} autoComplete="current-password" value={currentPassword} onChange={event=>setCurrentPassword(event.target.value)}/><button type="button" className="auth-password-toggle" onClick={()=>setShowCurrent(!showCurrent)} aria-label={showCurrent?'Ocultar contraseña actual':'Mostrar contraseña actual'}>{showCurrent?<EyeOff size={17}/>:<Eye size={17}/>}</button></div></label>
    <label>Nueva contraseña<div className="auth-password-field"><input required minLength="9" maxLength="128" pattern="(?=.*[A-Z])(?=.*[0-9])(?=.*[^A-Za-z0-9]).{9,}" title="Mínimo 9 caracteres, mayúscula, número y carácter especial." type={showPassword?'text':'password'} autoComplete="new-password" value={password} onChange={event=>setPassword(event.target.value)}/><button type="button" className="auth-password-toggle" onClick={()=>setShowPassword(!showPassword)} aria-label={showPassword?'Ocultar contraseña nueva':'Mostrar contraseña nueva'}>{showPassword?<EyeOff size={17}/>:<Eye size={17}/>}</button></div></label>
    <label>Confirmar nueva contraseña<input required minLength="9" maxLength="128" type="password" autoComplete="new-password" value={confirmation} onChange={event=>setConfirmation(event.target.value)}/></label>
    {error&&<div className="auth-error" role="alert"><TriangleAlert size={16}/><span>{error}</span></div>}
    {notice&&<div className="admin-notice" role="status"><Check size={16}/>{notice}</div>}
    <button className="button primary auth-submit" disabled={busy}>{busy?<LoaderCircle className="spin" size={17}/>:<KeyRound size={16}/>} Actualizar contraseña</button>
   </form>
  </section></div>}
 </>
}
