"""Resume los CSV de retardo y de recursos de una carpeta de resultados.

Para cada CSV calcula sus estadísticas, las muestra en la terminal y las
guarda en resumen_retardo.csv y resumen_recursos.csv, dentro de la misma
carpeta. Los primeros segundos de cada medición no cuentan, porque al arrancar
los prototipos van más lentos (carga de librerías, primer pintado, etc.).

Cada prueba guarda sus CSV en su propia subcarpeta de resultados/ (por ejemplo
resultados/portatil_15fps), para no mezclar los resultados de pruebas distintas.

Uso:
    python analizar.py resultados/portatil_15fps
    python analizar.py resultados/portatil_larga --descartar 10
"""
import argparse
import csv
import statistics
from pathlib import Path

# Segundos que se usan para comparar el principio y el final de cada medición.
# En las pasadas largas sirve para ver si el retardo o la memoria crecen con el tiempo.
VENTANA_S = 60


def percentil(valores: list[float], p: float) -> float:
    """Devuelve el percentil p (de 0 a 100), interpolando entre los dos valores más cercanos."""
    ordenados = sorted(valores)
    posicion = (len(ordenados) - 1) * p / 100
    i = int(posicion)
    j = min(i + 1, len(ordenados) - 1)
    return ordenados[i] + (ordenados[j] - ordenados[i]) * (posicion - i)


def media_ventana(tiempos: list[float], valores: list[float], desde: float, hasta: float) -> float:
    """Media de los valores cuyo tiempo cae entre desde y hasta (en segundos)."""
    elegidos = [v for t, v in zip(tiempos, valores) if desde <= t <= hasta]
    return statistics.mean(elegidos) if elegidos else float("nan")


def leer(ruta: Path) -> list[dict]:
    """Lee un CSV y devuelve sus filas como diccionarios con el nombre de cada columna."""
    with open(ruta, newline="") as f:
        return list(csv.DictReader(f))


def prototipo_de(ruta: Path) -> str:
    """Saca el prototipo del nombre del fichero: escritorio_..., web_... o recursos_web_..."""
    partes = ruta.stem.split("_")
    return partes[1] if partes[0] == "recursos" else partes[0]


def analizar_retardo(ruta: Path, descartar_s: float) -> dict | None:
    """Calcula el retardo, los fps y los frames perdidos de un CSV de escritorio o web."""
    filas = leer(ruta)
    if not filas:
        return None
    # t_envio_ns lo pone el simulador al mandar cada frame, así que sirve de
    # reloj común para los dos prototipos.
    t0 = int(filas[0]["t_envio_ns"])
    filas = [f for f in filas if (int(f["t_envio_ns"]) - t0) / 1e9 >= descartar_s]
    if len(filas) < 2:
        return None
    retardos = [float(f["retardo_ms"]) for f in filas]
    frames = [int(f["frame"]) for f in filas]
    duracion = (int(filas[-1]["t_envio_ns"]) - int(filas[0]["t_envio_ns"])) / 1e9
    # Los frames van numerados seguidos, así que los que faltan entre el primero
    # y el último son los que el prototipo no llegó a pintar.
    esperados = frames[-1] - frames[0] + 1
    # Tiempo de cada frame en segundos desde el primero que cuenta.
    tiempos = [(int(f["t_envio_ns"]) - int(filas[0]["t_envio_ns"])) / 1e9 for f in filas]
    return {
        "fichero": ruta.name,
        "prototipo": prototipo_de(ruta),
        "muestras": len(filas),
        "media_ms": statistics.mean(retardos),
        "mediana_ms": statistics.median(retardos),
        "p95_ms": percentil(retardos, 95),
        "max_ms": max(retardos),
        "fps": (len(filas) - 1) / duracion if duracion else 0.0,
        "perdidos_pct": 100 * (esperados - len(filas)) / esperados,
        "media_ini_ms": media_ventana(tiempos, retardos, 0, VENTANA_S),  # primer minuto
        "media_fin_ms": media_ventana(tiempos, retardos, duracion - VENTANA_S, duracion),  # último minuto
    }


def analizar_recursos(ruta: Path, descartar_s: float) -> dict | None:
    """Calcula la CPU y la memoria media y máxima de un CSV de medir_recursos.py."""
    filas = [f for f in leer(ruta) if float(f["t_s"]) >= descartar_s]
    if not filas:
        return None
    cpu = [float(f["cpu_pct"]) for f in filas]
    ram = [float(f["ram_mb"]) for f in filas]
    tiempos = [float(f["t_s"]) for f in filas]
    return {
        "fichero": ruta.name,
        "prototipo": prototipo_de(ruta),
        "muestras": len(filas),
        "cpu_media_pct": statistics.mean(cpu),
        "cpu_p95_pct": percentil(cpu, 95),
        "ram_media_mb": statistics.mean(ram),
        "ram_max_mb": max(ram),
        "ram_ini_mb": media_ventana(tiempos, ram, tiempos[0], tiempos[0] + VENTANA_S),  # primer minuto
        "ram_fin_mb": media_ventana(tiempos, ram, tiempos[-1] - VENTANA_S, tiempos[-1]),  # último minuto
    }


def mostrar_y_guardar(carpeta: Path, nombre: str, filas: list[dict]) -> None:
    """Imprime una tabla con los resultados y la guarda en resumen_<nombre>.csv dentro de la carpeta."""
    if not filas:
        return
    columnas = list(filas[0])
    print(f"\n== {nombre} ==")
    print("  ".join(f"{c:>14}" for c in columnas))
    for fila in filas:
        print("  ".join(f"{v:>14.2f}" if isinstance(v, float) else f"{str(v):>14}" for v in fila.values()))
    with open(carpeta / f"resumen_{nombre}.csv", "w", newline="") as f:
        escritor = csv.DictWriter(f, columnas)
        escritor.writeheader()
        for fila in filas:
            escritor.writerow({k: round(v, 2) if isinstance(v, float) else v for k, v in fila.items()})


def main() -> None:
    """Recorre los CSV de la carpeta, separa los de retardo de los de recursos y resume cada uno."""
    parser = argparse.ArgumentParser(description="Resume las mediciones de los prototipos")
    parser.add_argument("carpeta", type=Path, help="carpeta con los CSV de una prueba, p. ej. resultados/portatil_15fps")
    parser.add_argument("--descartar", type=float, default=5, help="segundos iniciales que no cuentan")
    args = parser.parse_args()
    if not args.carpeta.is_dir():
        raise SystemExit(f"No existe la carpeta {args.carpeta}")

    retardo, recursos = [], []
    for ruta in sorted(args.carpeta.glob("*.csv")):
        if ruta.name.startswith("resumen_"):
            continue  # son la salida de este mismo script
        if ruta.name.startswith("recursos_"):
            resultado = analizar_recursos(ruta, args.descartar)
            if resultado:
                recursos.append(resultado)
        else:
            resultado = analizar_retardo(ruta, args.descartar)
            if resultado:
                retardo.append(resultado)
    mostrar_y_guardar(args.carpeta, "retardo", retardo)
    mostrar_y_guardar(args.carpeta, "recursos", recursos)


if __name__ == "__main__":
    main()
