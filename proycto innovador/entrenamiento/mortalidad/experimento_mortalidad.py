"""Experimento universitario reproducible, sin datos ni credenciales externos.

python -m entrenamiento.mortalidad.experimento_mortalidad
Los parametros no ajustados con observaciones son supuestos, no constantes
biologicas validadas. El CSV anterior aporta solo fichas de especie y pesos.
"""
from pathlib import Path
import argparse
import hashlib
import json
import platform

import joblib
import numpy as np
import pandas as pd
from scipy.special import logit
from sklearn.calibration import calibration_curve
from sklearn.ensemble import RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, precision_recall_curve
from xgboost import XGBClassifier
from prediccion.mortalidad.inferencia import metricas, predecir
from prediccion.mortalidad.preprocesamiento import pipeline
from prediccion.mortalidad.variables import FEATURES
from simulacion.motor.por_lotes import simular_corrida

ROOT = Path(__file__).resolve().parents[2]
FICHAS = ROOT / "simulacion/datos_base/fichas_origen.csv"
ESCENARIOS = ['estable', 'amonio', 'hipoxia', 'termico', 'ph', 'combinado']
FUENTES = {
    'amoniaco': 'https://www.epa.gov/wqc/aquatic-life-criteria-ammonia',
    'especiacion': 'https://www.epa.gov/sites/default/files/2019-02/documents/update-wqc-ammonia-1998.pdf',
    'calibracion': 'https://scikit-learn.org/stable/modules/calibration.html',
}


def generar(entrada, salida, replicas=8, horas=96, semilla_base=20261113):
    origen = pd.read_csv(entrada)
    fichas = origen[['especie_nombre', 'peso_gramos', 'ph_min', 'ph_max', 'temp_min', 'temp_max', 'oxigeno_min']].drop_duplicates('especie_nombre')
    filas, eventos, ambientes, corridas = [], [], [], []
    for escenario_id, escenario in enumerate(ESCENARIOS):
        # Particion fijada antes de generar y observar los desenlaces.
        roles = ['train']*(replicas-4) + ['calibracion', 'validacion', 'test', 'test']
        for replica, rol in enumerate(roles):
            corrida = escenario_id*replicas+replica
            semilla = semilla_base+corrida*101
            f, e, amb, parametros = simular_corrida(fichas, corrida, semilla, escenario, rol, horas)
            filas.extend(f); eventos.extend(e); ambientes.extend(amb)
            corridas.append({'corrida_id': corrida, 'semilla': semilla, 'escenario': escenario,
                            'particion': rol, **parametros})
            print(f'Corrida {corrida+1}/{replicas*6}: {escenario}, {rol}, {len(filas):,} filas acumuladas', flush=True)
    salida.mkdir(parents=True, exist_ok=True)
    d = pd.DataFrame(filas)
    d.to_csv(salida/'datos.csv', index=False)
    pd.DataFrame(eventos).to_csv(salida/'eventos.csv', index=False)
    pd.DataFrame(ambientes).to_csv(salida/'ambientes.csv', index=False)
    pd.DataFrame(corridas).to_csv(salida/'corridas.csv', index=False)
    fichas.to_csv(salida/'fichas_origen.csv', index=False)
    escribir_json(salida/'metadatos.json', {'version': 'experimento_v2', 'fuente_fichas': str(entrada.resolve()),
        'sha256_fichas_origen': hashlib.sha256(entrada.read_bytes()).hexdigest(),
        'sha256_codigo': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'filas': len(d), 'horas_por_corrida': horas, 'replicas_por_escenario': replicas, 'semilla_base': semilla_base,
        'python': platform.python_version(), 'numpy': np.__version__, 'fuentes': FUENTES,
        'advertencia': 'Datos simulados; todos los parametros de mortalidad y escenario son supuestos universitarios.'})
    auditar(d, pd.DataFrame(eventos), pd.DataFrame(ambientes))
    return d


def escribir_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')


def auditar(d, eventos, ambientes):
    assert not d.duplicated(['corrida_id', 'pez_id', 'hora_sim']).any()
    assert d[FEATURES].notna().all().all()
    assert d.groupby('corrida_id').particion.nunique().eq(1).all()
    assert d.groupby(['corrida_id', 'pez_id']).pecera_id.nunique().eq(1).all()
    for _, g in d.groupby(['corrida_id', 'pez_id']):
        g = g.sort_values('hora_sim')
        assert g.hora_sim.iloc[0] == 0 and g.hora_sim.diff().dropna().eq(1).all()
        assert g.muere_siguiente_hora.sum() <= 1
        if g.muere_siguiente_hora.sum():
            assert g.muere_siguiente_hora.iloc[-1] == 1
    muertes = eventos[eventos.evento.eq('muerte')]
    positivos = d[d.muere_siguiente_hora.eq(1)]
    ver = positivos.merge(muertes, on=['corrida_id', 'pez_id', 'pecera_id'], validate='one_to_one')
    assert len(ver) == len(muertes) == len(positivos)
    assert ver.hora_evento.eq(ver.hora_sim+1).all()
    assert ambientes.balance_biomasa_error.abs().max() < 1e-10
    assert ambientes[['tan_mg_n_l_real', 'nh3_mg_n_l_real', 'oxigeno_real']].ge(0).all().all()
    assert ambientes.nh3_mg_n_l_real.le(ambientes.tan_mg_n_l_real+1e-12).all()


def elegir_umbral(y, p):
    precision, recall, th = precision_recall_curve(y, p)
    f2 = 5*precision[:-1]*recall[:-1] / np.maximum(4*precision[:-1]+recall[:-1], 1e-12)
    return float(th[np.argmax(f2)])


def entrenar(d, salida):
    partes = {rol: d[d.particion.eq(rol)].copy() for rol in ['train', 'calibracion', 'validacion', 'test']}
    for a, da in partes.items():
        assert da.muere_siguiente_hora.nunique() == 2, f'{a} no tiene ambas clases'
        for b, db in partes.items():
            if a != b:
                assert not set(da.corrida_id) & set(db.corrida_id)
    tr, ca, va, te = [partes[x] for x in ['train', 'calibracion', 'validacion', 'test']]
    candidatos = {
        'Logistica': LogisticRegression(max_iter=1500, class_weight='balanced', random_state=42),
        'RandomForest': RandomForestClassifier(n_estimators=140, max_depth=12, min_samples_leaf=15,
            class_weight='balanced', n_jobs=4, random_state=42),
        'XGBoost': XGBClassifier(n_estimators=180, max_depth=4, learning_rate=.06, n_jobs=4,
            tree_method='hist', subsample=.85, colsample_bytree=.85, random_state=42, eval_metric='logloss'),
    }
    modelos, validacion = {}, []
    for nombre, candidato in candidatos.items():
        print('Entrenando', nombre, flush=True)
        modelo = pipeline(candidato, tr[FEATURES]).fit(tr[FEATURES], tr.muere_siguiente_hora)
        # Platt sobre corridas distintas. NO reajustar modelo tras calibrar.
        calibrador = LogisticRegression(C=1e6)
        pc = modelo.predict_proba(ca[FEATURES])[:, 1]
        calibrador.fit(logit(np.clip(pc, 1e-6, 1-1e-6)).reshape(-1, 1), ca.muere_siguiente_hora)
        pv = predecir(modelo, calibrador, va[FEATURES])
        umbral = elegir_umbral(va.muere_siguiente_hora, pv)
        validacion.append({'modelo': nombre, 'umbral_f2': umbral, **metricas(va.muere_siguiente_hora, pv, umbral)})
        modelos[nombre] = (modelo, calibrador, umbral)
    pd.DataFrame(validacion).to_csv(salida/'comparativa_validacion.csv', index=False)
    # Elegir por AP ANTES de tocar test.
    mejor = max(validacion, key=lambda r: r['pr_auc_ap'])['modelo']
    modelo, calibrador, umbral = modelos[mejor]
    prob = predecir(modelo, calibrador, te[FEATURES])
    bruto = modelo.predict_proba(te[FEATURES])[:, 1]
    resultado = {'modelo': mejor, 'umbral': umbral,
        'test': metricas(te.muere_siguiente_hora, prob, umbral),
        'brier_sin_calibrar': float(brier_score_loss(te.muere_siguiente_hora, bruto)),
        'prevalencia_test': float(te.muere_siguiente_hora.mean()),
        'baseline_brier': float(brier_score_loss(te.muere_siguiente_hora, np.full(len(te), tr.muere_siguiente_hora.mean()))),
        'baseline_accuracy_siempre_vivo': float(1-te.muere_siguiente_hora.mean()),
        'particiones': {r: {'filas': len(x), 'corridas': int(x.corrida_id.nunique()),
            'muertes': int(x.muere_siguiente_hora.sum())} for r, x in partes.items()}}
    # IC bootstrap por CORRIDA, no por fila. Variacion Monte Carlo, no IC biologico.
    rng = np.random.default_rng(42)
    muestra = te[['corrida_id', 'muere_siguiente_hora']].copy()
    muestra['p'] = prob
    bloques = {k: g for k, g in muestra.groupby('corrida_id')}
    valores = []
    for _ in range(150):
        sub = pd.concat([bloques[k] for k in rng.choice(list(bloques), len(bloques), replace=True)])
        valores.append(metricas(sub.muere_siguiente_hora, sub.p.to_numpy(), umbral))
    resultado['intervalos_bootstrap_corrida_95'] = {c: [float(np.quantile([v[c] for v in valores], q))
        for q in [.025, .975]] for c in ['recall', 'precision', 'f1', 'pr_auc_ap', 'brier']}
    escribir_json(salida/'evaluacion_test.json', resultado)
    joblib.dump({'pipeline': modelo, 'calibrador': calibrador, 'umbral': umbral,
        'features': FEATURES, 'modelo': mejor, 'horizonte_h': 1}, salida/'modelo_calibrado.joblib')
    obs, estimada = calibration_curve(te.muere_siguiente_hora, prob, n_bins=10, strategy='quantile')
    pd.DataFrame({'probabilidad_media': estimada, 'frecuencia_muerte_observada': obs}).to_csv(salida/'calibracion_test.csv', index=False)
    te['probabilidad_muerte_1h'] = prob
    te['alerta'] = prob >= umbral
    te.to_csv(salida/'predicciones_test.csv', index=False)
    agrupar_alertas(te).to_csv(salida/'alertas_por_pecera.csv', index=False)
    # Permutacion en VALIDACION, no reutilizar test para ajustar variables.
    imp = permutation_importance(modelo, va[FEATURES], va.muere_siguiente_hora,
        scoring='average_precision', n_repeats=3, max_samples=min(4000, len(va)), random_state=42)
    pd.DataFrame({'variable': FEATURES, 'caida_ap': imp.importances_mean,
        'desviacion': imp.importances_std}).sort_values('caida_ap', ascending=False).to_csv(salida/'importancias_validacion.csv', index=False)
    # Control negativo: entrenamiento con etiquetas mezcladas, validacion intacta.
    negativo = pipeline(LogisticRegression(max_iter=1000), tr[FEATURES]).fit(tr[FEATURES], rng.permutation(tr.muere_siguiente_hora))
    pn = negativo.predict_proba(va[FEATURES])[:, 1]
    resultado['control_negativo_ap_validacion'] = float(average_precision_score(va.muere_siguiente_hora, pn))
    resultado['control_negativo_prevalencia_validacion'] = float(va.muere_siguiente_hora.mean())
    # Desglose test cerrado: diagnostico, nunca usado para escoger parametros.
    desgloses = []
    for escenario, sub in te.groupby('escenario'):
        desgloses.append({'escenario': escenario, 'n': len(sub), **metricas(sub.muere_siguiente_hora,
            sub.probabilidad_muerte_1h.to_numpy(), umbral)})
    pd.DataFrame(desgloses).to_csv(salida/'test_por_escenario.csv', index=False)
    resultado['revision_necesaria'] = resultado['test']['roc_auc'] > .98
    resultado['nota_accuracy'] = 'En eventos raros accuracy >0.98 puede deberse a predecir siempre vivo; se compara con baseline.'
    escribir_json(salida/'evaluacion_test.json', resultado)
    informe(salida, resultado, validacion)
    print(json.dumps(resultado, indent=2, ensure_ascii=False), flush=True)


def agrupar_alertas(d):
    # Sumar probabilidades da el numero esperado, incluso con dependencia.
    # No usar 1-producto(1-p): requeriria independencia para prob. >=1 muerte.
    return d.groupby(['corrida_id', 'pecera_id', 'hora_sim', 'especie_nombre']).agg(
        peces_evaluados=('pez_id', 'size'), muertes_esperadas_1h=('probabilidad_muerte_1h', 'sum'),
        riesgo_medio=('probabilidad_muerte_1h', 'mean'), peces_en_alerta=('alerta', 'sum'),
        muertes_observadas=('muere_siguiente_hora', 'sum')).reset_index()


def informe(salida, r, comparativa):
    lineas = ['# Experimento universitario de alerta de mortalidad', '',
        'Objetivo: riesgo de muerte en la siguiente hora, condicionado a estar vivo y observado en t.',
        'Seis escenarios; multiples semillas, peceras nuevas, volumen, peso, ambiente, equipos y parametros inciertos. '
        'Ningun dato real de mortalidad fue utilizado ni se accedio a cuentas externas.', '',
        '## Correcciones aplicadas',
        '- Identidad compuesta corrida/pez; eventos explicitos de muerte y censura; seguimiento desde hora cero.',
        '- Sin reposicion: cada pez aporta como maximo una muerte. La diversidad procede de corridas independientes.',
        '- TAN y NH3-N separados, ambos mg N/L; dependencia de pH y temperatura segun fuente EPA.',
        '- Biomasa calculada a partir del peso de los peces vivos; probabilidad 1-exp(-tasa), siempre acotada.',
        '- Ruido de medicion e historia ambiental; variabilidad individual latente no observable. '
        'Peces con observaciones iguales pueden tener igual riesgo, aunque su desenlace difiera.',
        '- Lista explicita de predictores: se excluyen salud, carga interna, tasa generadora, muerte, '
        'causa, IDs, escenario, semilla, particion y parametros ocultos.',
        '- Corridas completas disjuntas para entrenamiento, calibracion, seleccion/umbral y prueba final.',
        '- Seleccion y one-hot ajustados solo en train; calibracion sigmoid en corridas reservadas; '
        'umbral que maximiza F2 en validacion (prioriza recall).',
        '- Importancias en validacion, control negativo e intervalos Monte Carlo por corrida. '
        'Las correlaciones no permiten inferir causalidad.', '', '## Resultados de prueba independiente',
        f"Modelo elegido antes de test: {r['modelo']}; umbral={r['umbral']:.4f}."]
    lineas += [f'- {k}: {v:.4f}' for k, v in r['test'].items() if k not in ['tn', 'fp', 'fn', 'tp'] and v is not None]
    m = r['test']
    lineas += [f"Matriz [[TN, FP], [FN, TP]]: [[{m['tn']}, {m['fp']}], [{m['fn']}, {m['tp']}]].",
        f"Brier antes de calibrar: {r['brier_sin_calibrar']:.5f}; despues: {m['brier']:.5f}; baseline: {r['baseline_brier']:.5f}.",
        f"Prevalencia test / AP de referencia: {r['prevalencia_test']:.4%}.",
        f"Control negativo AP={r['control_negativo_ap_validacion']:.4f}, prevalencia validacion={r['control_negativo_prevalencia_validacion']:.4f}.",
        '', '## Lo que sigue siendo un supuesto',
        'Las tasas base, respuesta al estres, recuperacion, sensibilidad por individuo, escenarios, '
        'excrecion, intercambio gaseoso y filtracion son supuestos exploratorios, registrados por corrida. '
        'Los limites por especie proceden de las fichas locales, sin validacion externa. '
        'El rango .02-.06 mg NH3-N/L es una escala de sensibilidad del simulador, no un umbral seguro universal.',
        'Los escenarios estables, averias, deterioro y recuperacion se muestrean deliberadamente; '
        'su proporcion no estima la frecuencia de incidentes de una empresa. Las probabilidades '
        'solo estan calibradas para esta mezcla sintetica.',
        'No se simulan nitritos, salinidad, enfermedad transmisible ni depredacion sin fichas fiables. '
        'No se presentan como mecanismos resueltos. La formula quimica no valida la tasa de mortalidad.',
        'No es posible afirmar que el simulador es realista en sentido predictivo sin contrastarlo '
        'con observaciones. Se ha mejorado coherencia, trazabilidad y evaluacion, no demostrado validez biologica.',
        'El test permanece como prueba cerrada. No ajustar parametros tras ver su rendimiento. '
        'Las alertas agregadas indican numero esperado de muertes, no certeza de muerte ni probabilidad de al menos una.',
        '', '## Reproduccion', '`python -m entrenamiento.mortalidad.experimento_mortalidad`',
        'El archivo datos.csv es la fuente completa. El Excel del experimento se genera aparte para consulta. '
        'Los resultados anteriores corresponden al motor historico y no describen este experimento.', '', '## Fuentes']
    lineas += [f'- [{k}]({v})' for k, v in FUENTES.items()]
    (salida/'INFORME.md').write_text('\n'.join(lineas)+'\n', encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--entrada', type=Path, default=FICHAS)
    parser.add_argument('--salida', type=Path, default=ROOT/'resultados/experimento_v2')
    parser.add_argument('--replicas', type=int, default=8)
    parser.add_argument('--horas', type=int, default=96)
    args = parser.parse_args()
    if args.replicas < 5:
        parser.error('Se necesitan al menos 5 replicas por escenario para separar cuatro particiones.')
    datos = generar(args.entrada, args.salida, args.replicas, args.horas)
    entrenar(datos, args.salida)
