"""Simulación completa y cálculos compartidos con los motores incrementales."""
import numpy as np


def nh3_desde_tan(tan, ph, temp):
    """TAN y NH3 se expresan ambos como mg de nitrogeno/L, agua dulce.

    EPA 1998 / Emerson: pKa=0.09018+2729.92/(273.2+T).
    No confundir NH3-N con mg de molecula NH3/L (factor 17/14).
    """
    return np.asarray(tan) / (1 + 10 ** (0.09018 + 2729.92 / (273.2 + np.asarray(temp)) - np.asarray(ph)))


def parametros_corrida(semilla):
    rng = np.random.default_rng(semilla)
    return {'tasa_base_h': float(rng.uniform(.00003, .0003)),
        'escala_nh3_n': float(rng.uniform(.02, .06)),
        'coef_agudo': float(rng.uniform(.002, .008)),
        'coef_cronico': float(rng.uniform(.001, .004)),
        'recuperacion': float(rng.uniform(.92, .98)),
        'excrecion_mg_n_kg_h': float(rng.uniform(15, 45)),
        'filtracion_fraccion_h': float(rng.uniform(.025, .12))}


def riesgo_horario(estres, carga, vulnerabilidad, p):
    # Una tasa no negativa se transforma en probabilidad acotada en [0,1].
    tasa = (p['tasa_base_h'] + p['coef_agudo'] * np.asarray(estres) ** 1.4
            + p['coef_cronico'] * np.asarray(carga)) * vulnerabilidad
    return -np.expm1(-np.clip(tasa, 0, 30))


def simular_corrida(fichas, corrida, semilla, escenario, particion, horas=96, peces=16):
    rng = np.random.default_rng(semilla)
    p = parametros_corrida(semilla + 100000)
    filas, eventos, ambientes = [], [], []
    for tanque in range(3):
        seleccion = rng.integers(0, len(fichas), size=peces)
        especie = fichas.iloc[seleccion].reset_index(drop=True)
        pesos = especie.peso_gramos.to_numpy() * rng.lognormal(0, .12, peces)
        vulnerabilidad = rng.lognormal(-.08, .4, peces)  # heterogeneidad no observable
        vivos = np.ones(peces, dtype=bool)
        carga = np.zeros(peces)
        volumen = float(rng.uniform(600, 7000))
        ph_base = float(rng.uniform(6.7, 8.0))
        temp_base = float(rng.uniform(22, 28))
        ph, temp, ox, tan = ph_base, temp_base, float(rng.uniform(6, 8)), float(rng.uniform(.05, .4))
        inicio, fin = int(rng.integers(12, 30)), int(rng.integers(55, 78))
        severidad = float(rng.uniform(.7, 1.8))
        historial = []
        ultimo = None
        for hora in range(horas + 1):
            biomasa = float(pesos[vivos].sum() / 1000)
            densidad = biomasa / volumen * 1000
            crisis = inicio <= hora < fin
            filtro = not (crisis and escenario in ['amonio', 'combinado'])
            aire = not (crisis and escenario in ['hipoxia', 'combinado'])
            # Estado de agua al cierre de t. Variacion temporal autocorrelada,
            # ciclo diario y balances simplificados con unidades explicitas.
            if hora:
                temp_obj = temp_base + 1.0*np.sin(2*np.pi*hora/24)
                if crisis and escenario in ['termico', 'combinado']:
                    temp_obj += 8 * severidad
                temp = float(np.clip(temp + .15*(temp_obj-temp) + rng.normal(0, .1), 10, 42))
                ph_obj = ph_base + (.95*severidad if crisis and escenario in ['ph', 'combinado'] else 0)
                ph = float(np.clip(ph + .12*(ph_obj-ph) + rng.normal(0, .015), 4.5, 10))
                carga_n = biomasa * p['excrecion_mg_n_kg_h'] / volumen
                if crisis and escenario in ['amonio', 'combinado']:
                    carga_n += .10 * severidad  # aporte hipotetico de N por alimento/residuos
                tan = max(0., (tan+carga_n) * (1-p['filtracion_fraccion_h']*filtro))
                if hora % 24 == 0:
                    tan *= .8  # recambio de agua 20%, N de entrada supuesto cero
                consumo = biomasa * float(rng.uniform(150, 250)) / volumen
                ox_obj = max(1., 8.5 - .12*(temp-20))
                ox += (.35 if aire else .025)*(ox_obj-ox) - consumo
                if crisis and escenario in ['hipoxia', 'combinado']:
                    ox -= .35*severidad
                ox = float(np.clip(ox+rng.normal(0, .025), .1, 10))
            nh3 = float(nh3_desde_tan(tan, ph, temp))
            verdadero = np.array([ph, temp, ox, tan])
            # Mediciones sinteticas con ruido: el modelo nunca recibe el valor
            # exacto usado internamente para decidir muertes.
            medido = verdadero + rng.normal(0, [.025, .12, .08, .025])
            medido[2:] = np.maximum(medido[2:], 0)
            nh3_m = float(nh3_desde_tan(medido[3], medido[0], medido[1]))
            historial.append([nh3_m, medido[2]])
            cambios = np.zeros(4) if ultimo is None else medido - ultimo
            ultimo = medido.copy()
            phdev = np.maximum(especie.ph_min.to_numpy()-ph, 0) + np.maximum(ph-especie.ph_max.to_numpy(), 0)
            tdev = np.maximum(especie.temp_min.to_numpy()-temp, 0) + np.maximum(temp-especie.temp_max.to_numpy(), 0)
            odef = np.maximum(especie.oxigeno_min.to_numpy()-ox, 0)
            estres = phdev/2 + tdev/4 + odef/2 + max(0, nh3/p['escala_nh3_n']-1)
            estres = np.minimum(estres, 15)
            ambientes.append({'corrida_id': corrida, 'pecera_id': tanque, 'hora_sim': hora,
                'particion': particion, 'escenario': escenario, 'ph_real': ph, 'temperatura_real': temp,
                'oxigeno_real': ox, 'tan_mg_n_l_real': tan, 'nh3_mg_n_l_real': nh3,
                'vivos': int(vivos.sum()), 'biomasa_kg': biomasa, 'volumen_l': volumen,
                'balance_biomasa_error': biomasa - float(pesos[vivos].sum()/1000)})
            shock = rng.uniform(.5, 2) if rng.random() < .02 else 1.
            for i in np.flatnonzero(vivos):
                ultimas = np.array(historial[-6:])
                fila = {'corrida_id': corrida, 'pez_id': tanque*peces+int(i), 'pecera_id': tanque,
                    'hora_sim': hora, 'particion': particion, 'escenario': escenario,
                    'especie_nombre': especie.especie_nombre.iloc[i], 'peso_gramos': float(pesos[i]),
                    'ph': medido[0], 'temperatura': medido[1], 'oxigeno': medido[2],
                    'tan_mg_n_l': medido[3], 'nh3_mg_n_l': nh3_m,
                    'densidad_kg_m3': densidad, 'volumen_l': volumen,
                    'ph_desvio': max(0, especie.ph_min.iloc[i]-medido[0])+max(0, medido[0]-especie.ph_max.iloc[i]),
                    'temp_desvio': max(0, especie.temp_min.iloc[i]-medido[1])+max(0, medido[1]-especie.temp_max.iloc[i]),
                    'ox_deficit': max(0, especie.oxigeno_min.iloc[i]-medido[2]),
                    'exposicion_nh3_6h': float(ultimas[:, 0].mean()),
                    'exposicion_ox_6h': float(np.maximum(especie.oxigeno_min.iloc[i]-ultimas[:, 1], 0).mean()),
                    'cambio_ph_1h': cambios[0], 'cambio_temp_1h': cambios[1],
                    'cambio_ox_1h': cambios[2], 'cambio_tan_1h': cambios[3],
                    'aireacion_activa': int(aire), 'filtro_activo': int(filtro)}
                if hora == horas:
                    eventos.append({'corrida_id': corrida, 'pez_id': fila['pez_id'],
                        'pecera_id': tanque, 'hora_evento': hora, 'evento': 'censura_fin'})
                    continue  # Sin t+1 observado no se crea ejemplo etiquetado.
                # Transicion t -> t+1. Incluye dano cronico y posibilidad de
                # shock compartido del tanque. No se exporta probabilidad oracle.
                proba = float(riesgo_horario(estres[i], carga[i], vulnerabilidad[i]*shock, p))
                muerte = bool(rng.random() < proba)
                fila['muere_siguiente_hora'] = int(muerte)
                filas.append(fila)
                carga[i] = min(30, carga[i]*p['recuperacion'] + estres[i]*.12)
                if muerte:
                    vivos[i] = False
                    eventos.append({'corrida_id': corrida, 'pez_id': fila['pez_id'], 'pecera_id': tanque,
                        'hora_evento': hora+1, 'evento': 'muerte'})
    return filas, eventos, ambientes, p
