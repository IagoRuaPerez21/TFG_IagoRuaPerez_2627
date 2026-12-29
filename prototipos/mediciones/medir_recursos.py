"""Mide el consumo de CPU y memoria de un prototipo y lo guarda en un CSV.

Busca los procesos del prototipo por su línea de comandos y, cada medio
segundo, suma la CPU y la memoria de todos ellos. El CSV se guarda en
resultados/ con el nombre recursos_<prototipo>_<fecha>.csv.

Hay que arrancarlo cuando el prototipo ya está en marcha y mostrando vídeo,
porque solo mide los procesos que encuentra al empezar.

Uso:
    python medir_recursos.py escritorio
    python medir_recursos.py web --duracion 60
"""
import argparse
import csv
import time
from datetime import datetime
from pathlib import Path

import psutil

CARPETA_RESULTADOS = Path(__file__).resolve().parent / "resultados"

# Texto que se busca en la línea de comandos de cada proceso para saber si es
# del prototipo. En el web cuentan el servidor y el navegador. El navegador se
# abre con un perfil aparte (carpeta edge-medidas) para no medir también las
# pestañas y extensiones del navegador de uso diario; ver el README.
FILTROS = {
    "escritorio": ["app.py"],
    "web": ["uvicorn", "edge-medidas"],
    "simulador": ["simulador.py"],
}


def procesos_de(prototipo: str) -> list[psutil.Process]:
    """Devuelve los procesos cuya línea de comandos contiene alguno de los filtros del prototipo."""
    encontrados = []
    propio = psutil.Process().pid  # este mismo script no se mide
    for proceso in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            texto = " ".join(proceso.info["cmdline"] or []) + " " + (proceso.info["name"] or "")
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue  # el proceso ya no existe o Windows no deja leerlo
        if proceso.pid != propio and any(f in texto.lower() for f in FILTROS[prototipo]):
            encontrados.append(proceso)
    return encontrados


def main() -> None:
    """Lee los argumentos, localiza los procesos y escribe una muestra por intervalo hasta acabar."""
    parser = argparse.ArgumentParser(description="Mide CPU y memoria de un prototipo")
    parser.add_argument("prototipo", choices=FILTROS)
    parser.add_argument("--duracion", type=float, default=60, help="segundos que dura la medición")
    parser.add_argument("--intervalo", type=float, default=0.5, help="segundos entre muestras")
    args = parser.parse_args()

    procesos = procesos_de(args.prototipo)
    if not procesos:
        raise SystemExit(f"No encuentro procesos de '{args.prototipo}'. ¿Está arrancado?")
    print("Midiendo:", ", ".join(f"{p.name()} ({p.pid})" for p in procesos))

    # La primera llamada a cpu_percent siempre devuelve 0, porque necesita un
    # instante anterior con el que comparar. Se hace una vez aquí y se descarta.
    for proceso in procesos:
        proceso.cpu_percent(None)
    nucleos = psutil.cpu_count()

    CARPETA_RESULTADOS.mkdir(parents=True, exist_ok=True)
    nombre = CARPETA_RESULTADOS / f"recursos_{args.prototipo}_{datetime.now():%Y%m%d_%H%M%S}.csv"
    inicio = time.perf_counter()
    with open(nombre, "w", newline="") as f:
        escritor = csv.writer(f)
        escritor.writerow(["t_s", "cpu_pct", "ram_mb", "procesos"])
        while time.perf_counter() - inicio < args.duracion:
            time.sleep(args.intervalo)
            cpu = ram = 0.0
            vivos = 0
            for proceso in procesos:
                try:
                    cpu += proceso.cpu_percent(None)  # CPU usada desde la muestra anterior
                    ram += proceso.memory_info().rss  # memoria física que ocupa, en bytes
                    vivos += 1
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass  # si un proceso se cierra a mitad, se sigue con los demás
            # cpu_percent cuenta cada núcleo como un 100 %, así que la suma puede
            # pasar de 100. Al dividir entre los núcleos queda el porcentaje sobre
            # el total del equipo, que es más fácil de comparar.
            escritor.writerow([
                f"{time.perf_counter() - inicio:.2f}",
                f"{cpu / nucleos:.2f}",
                f"{ram / 2**20:.1f}",  # bytes -> MB
                vivos,
            ])
    print(f"Medidas guardadas en {nombre}")


if __name__ == "__main__":
    main()
