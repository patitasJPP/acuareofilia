"""Probabilidades calibradas, alertas y evaluación de mortalidad."""
import numpy as np
import pandas as pd
from scipy.special import logit
from sklearn.metrics import (
    accuracy_score, average_precision_score, brier_score_loss, confusion_matrix,
    f1_score, precision_score, recall_score, roc_auc_score,
)

from .registro import models
from .variables import historia, prepare


def predecir(modelo, calibrador, X):
    p = modelo.predict_proba(X)[:, 1]
    return calibrador.predict_proba(logit(np.clip(p, 1e-6, 1-1e-6)).reshape(-1, 1))[:, 1]


def metricas(y, prob, umbral):
    pred = prob >= umbral
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    return {'accuracy': float(accuracy_score(y, pred)), 'precision': float(precision_score(y, pred, zero_division=0)),
        'recall': float(recall_score(y, pred, zero_division=0)), 'f1': float(f1_score(y, pred, zero_division=0)),
        'roc_auc': float(roc_auc_score(y, prob)) if len(np.unique(y)) == 2 else None,
        'pr_auc_ap': float(average_precision_score(y, prob)) if np.sum(y) else None,
        'brier': float(brier_score_loss(y, prob)), 'tn': int(tn), 'fp': int(fp), 'fn': int(fn), 'tp': int(tp)}


def score(d,events):
    d, _ = historia(d)
    deaths=events[events.evento.eq('muerte')][['corrida_id','pez_id','hora_evento']]
    d=d.merge(deaths,on=['corrida_id','pez_id'],how='left',validate='many_to_one')
    for h,b in models().items():
        d[f'riesgo_{h}h']=predecir(b['pipeline'],b['calibrador'],d[b['features']])
        d[f'alerta_{h}h']=d[f'riesgo_{h}h'].ge(b['umbrales']['F2'])
        # Todos los casos, positivos y negativos, necesitan seguimiento completo.
        d[f'observado_{h}h']=np.where(d.hora_sim+h<=96,
            (d.hora_evento.gt(d.hora_sim)&d.hora_evento.le(d.hora_sim+h)).astype(int),np.nan)
    d=d.drop(columns=['muere_siguiente_hora','particion'],errors='ignore')
    return d


def score_v2(raw, version='v3'):
    """Una fila sin lectura conserva el riesgo como dato ausente."""
    result, features, _ = prepare(pd.DataFrame(raw))
    return puntuar_hora(result, features, result.prediccion_disponible, version)


def puntuar_hora(result, features, available, version):
    result['modelo_version'] = version
    for horizon, bundle in models(version).items():
        risk = f'riesgo_{horizon}h'
        result[risk] = np.nan
        if available.any():
            result.loc[available, risk] = predecir(
                bundle['pipeline'], bundle['calibrador'], features.loc[available, bundle['features']]
            )
        threshold = bundle['umbrales']['F2']
        result[f'alerta_{horizon}h'] = result[risk].ge(threshold)
        result[f'umbral_{horizon}h'] = threshold
        result[f'modelo_{horizon}h'] = bundle.get('version', 'v3')
    return result
