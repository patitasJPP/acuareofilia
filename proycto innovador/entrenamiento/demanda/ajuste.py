"""Ajuste y comparación temporal de los candidatos de demanda."""
import math

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor

from prediccion.demanda.inferencia import predecir, variables


def aprendizaje(historia, corte, especies):
    xs, ys, auditoria = [], [], []
    lookup = historia.set_index(['especie_nombre', 'semana_indice']).pedidos_solicitados
    for origen in range(11, corte):
        for especie in especies:
            for h in range(1, 5):
                if origen + h > corte:
                    continue  # Purga: ninguna etiqueta sobrepasa el corte de entrenamiento.
                xs.append(variables(historia, especie, origen, h, especies))
                ys.append(lookup.loc[(especie, origen + h)])
                auditoria.append({'origen': origen, 'objetivo': origen + h, 'especie': especie})
    return pd.DataFrame(xs), np.asarray(ys), pd.DataFrame(auditoria)


def entrenar(nombre, historia, corte, especies):
    if nombre in ['ultima', 'media4']:
        return None
    x, y, _ = aprendizaje(historia, corte, especies)
    if nombre == 'rf':
        modelo = RandomForestRegressor(n_estimators=180, min_samples_leaf=6,
            max_features=.85, n_jobs=2, random_state=721)
    else:
        modelo = HistGradientBoostingRegressor(loss='poisson', max_iter=160,
            max_leaf_nodes=12, min_samples_leaf=18, l2_regularization=5,
            early_stopping=False, random_state=721)
    modelo.fit(x, y)
    return modelo


def evaluar(nombre, modelo, historia, origenes, especies):
    resultados = pd.concat([predecir(nombre, modelo, historia, o, especies) for o in origenes], ignore_index=True)
    verdad = historia[['especie_nombre', 'semana_indice', 'semana_inicio', 'semana_fin', 'pedidos_solicitados']]
    resultados = resultados.merge(verdad, on=['especie_nombre', 'semana_indice'], validate='many_to_one')
    resultados['modelo'] = nombre
    resultados['error'] = resultados.prediccion - resultados.pedidos_solicitados
    return resultados


def radios_calibracion(tabla, cobertura=.9):
    """Radio relativo calibrado por horizonte; el test no interviene aquí."""
    radios = {}
    for h, grupo in tabla.groupby('horizonte_semanas'):
        scores = np.sort(np.abs(grupo.error) / np.maximum(grupo.prediccion, 5))
        indice = min(len(scores), math.ceil((len(scores) + 1) * cobertura)) - 1
        radios[int(h)] = float(scores[indice])
    return radios
