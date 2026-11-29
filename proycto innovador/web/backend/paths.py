from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
SIMULATION=ROOT/'simulacion'
SEED=SIMULATION/'datos_base'
DATA=ROOT/'datos/corridas'
EXPORTS=ROOT/'resultados/exportaciones'
for folder in (DATA, EXPORTS):
    folder.mkdir(parents=True, exist_ok=True)
