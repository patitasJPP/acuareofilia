"""Transformaciones que se entrenan y guardan junto a los modelos de mortalidad."""
import numpy as np
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.compose import ColumnTransformer, make_column_selector
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


class SeleccionarColumnas(BaseEstimator, TransformerMixin):
    """Aprende constantes y correlaciones SOLO en entrenamiento de cada fold."""
    def __init__(self, umbral=0.95):
        self.umbral = umbral

    def fit(self, X, y=None):
        self.eliminadas_ = {c: 'Constante en entrenamiento' for c in X
                            if X[c].nunique(dropna=False) <= 1}
        self.columnas_ = []
        numericas = X.select_dtypes(include='number').columns
        corr = X[numericas].corr().abs()
        for c in X:
            if c in self.eliminadas_:
                continue
            previas = [p for p in self.columnas_ if p in numericas]
            iguales = [p for p in previas if c in numericas and corr.loc[p, c] > self.umbral]
            if iguales:
                self.eliminadas_[c] = f'Correlacion > {self.umbral} con {iguales[0]} en entrenamiento'
            else:
                self.columnas_.append(c)
        return self

    def transform(self, X):
        return X.loc[:, self.columnas_].copy()


def pipeline(modelo, X):
    # Selectores por tipo se ejecutan DESPUES de la seleccion de columnas.
    prep = ColumnTransformer([
        ('numericas', Pipeline([('imputar', SimpleImputer(strategy='median', add_indicator=True)),
                                 ('escalar', StandardScaler())]),
         make_column_selector(dtype_include=np.number)),
        ('categoricas', Pipeline([('imputar', SimpleImputer(strategy='most_frequent')),
                                   ('onehot', OneHotEncoder(handle_unknown='ignore', sparse_output=False))]),
         make_column_selector(dtype_exclude=np.number)),
    ], sparse_threshold=0)
    return Pipeline([('seleccion', SeleccionarColumnas()), ('preparar', prep), ('modelo', modelo)])
