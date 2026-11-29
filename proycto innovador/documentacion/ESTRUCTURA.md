# Organización del proyecto

La carpeta principal conserva `INICIAR.bat`, `iniciar.ps1`, las dependencias y el archivo privado `.env`.

| Carpeta | Contenido |
|---|---|
| `web/frontend` | React, estilos, componentes, configuración Vite y compilación `dist`. |
| `web/frontend/src/features/mortalidad` | Estadísticas, seguimiento y comparación de mortalidad (`Insights.jsx`). |
| `web/frontend/src/features/simulacion` | Configuración y evaluación del simulador (`SimulationPanels.jsx`). |
| `web/frontend/src/features/demanda` | Panel comercial, reloj semanal y estilos de ventas. |
| `web/frontend/src/styles` | Estilos generales y del reloj de las peceras. |
| `web/backend` | API FastAPI, conexión, estadísticas, atención de alertas, exportación y reloj del servidor. |
| `simulacion/motor` | Motor incremental que genera las condiciones y muertes simuladas. Funciona sin interfaz web. |
| `simulacion/motor/por_lotes.py` | Motor de la modalidad de corrida completa y cálculos compartidos. |
| `simulacion/mercado.py` | Simulación de pedidos, ventas e inventario. |
| `simulacion/datos_base` | Insumos y evaluaciones del experimento local v3. |
| `prediccion/mortalidad` | Variables, predicción de riesgo, umbrales y carga de modelos. |
| `prediccion/mortalidad/modelos` | Modelos XGBoost por horizonte y versión. El archivo `activo.json` indica cuáles usa cada corrida nueva. |
| `prediccion/demanda` | Variables y pronóstico comercial. El modelo que usa la aplicación está en `modelos/demanda_v1.joblib`. |
| `entrenamiento/mortalidad` | Protocolos de entrenamiento y evaluación de los modelos de mortalidad. |
| `entrenamiento/demanda` | Ajuste y evaluación temporal del pronóstico de ventas. |
| `datos/corridas` | CSV de corridas, checkpoints y base SQLite local cuando se utiliza. |
| `datos/ventas` | Historial comercial inicial en CSV y sesiones semanales en vivo en `en_vivo.db` (SQLite). |
| `resultados/demanda` | Pronósticos, evaluación temporal, calibración, informe y modelos candidatos. |
| `resultados/entrenamiento_v4` | Evaluación, predicciones de prueba y modelo candidato de mortalidad v4 a 1 h. |
| `resultados/exportaciones` | Excel que genera la aplicación. |
| `resultados/simulaciones` | Resultados CSV del motor ejecutado de forma independiente. |
| `documentacion` | Guía de presentación, funcionalidades y estructura. |

El backend coordina la simulación y carga los modelos para predecir. Los programas de entrenamiento se ejecutan por separado. `entrenar_mortalidad.py`, `demanda/generar.py`, `simulacion/motor/features.py` y `web/backend/live_engine.py` mantienen los nombres que usan los modelos y estados ya guardados.

Ejecutar el motor por separado desde la carpeta principal:

```powershell
.\.venv\Scripts\python.exe -m simulacion.ejecutar --escenario hipoxia --semilla 100000501 --horas 96
```

Este comando genera mediciones y eventos simulados, sin ejecutar el modelo de predicción. La aplicación web combina el motor con XGBoost para obtener las probabilidades.

No mover archivos dentro de `datos/corridas` manualmente: los registros de PostgreSQL apuntan a sus nombres. Para respaldar, conservar esa carpeta y la base PostgreSQL.
