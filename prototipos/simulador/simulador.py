"""Simulador de la máquina de vacunación.

Lee un vídeo, lo reescala a 1920x1080 y publica cada frame por ZeroMQ
a 15 fps, con una cabecera JSON de metadatos inventados y la imagen sin
comprimir (los píxeles en BGR, tal cual los da OpenCV).

Uso:
    python simulador.py ../videos/prueba.mp4
    python simulador.py ../videos/prueba.mp4 --fps 30
"""
import argparse
import json
import math
import time

import cv2
import zmq

ANCHO, ALTO = 1920, 1080


def metadatos_inventados(n_frame: int) -> dict:
    """Simula lo que enviaría el sistema de visión para un frame."""
    # El punto se mueve despacio en círculo alrededor del centro.
    x = int(ANCHO / 2 + 300 * math.cos(n_frame / 30))
    y = int(ALTO / 2 + 150 * math.sin(n_frame / 30))
    # La confianza oscila entre 0,55 y 0,99.
    confianza = round(0.77 + 0.22 * math.sin(n_frame / 45), 2)
    # Cada 150 frames, 15 frames sin pez.
    if n_frame % 150 >= 135:
        estado = "SIN_PEZ"
    elif confianza < 0.7:
        estado = "BAJA_CONFIANZA"
    else:
        estado = "OK"
    return {
        "frame": n_frame,
        "ancho": ANCHO,
        "alto": ALTO,
        "canales": 3,  # BGR, 1 byte por canal
        "punto": {"x": x, "y": y},
        "confianza": confianza,
        "estado": estado,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulador de la máquina")
    parser.add_argument("video", help="Ruta del vídeo de prueba")
    parser.add_argument("--fps", type=float, default=15.0)
    parser.add_argument("--direccion", default="tcp://127.0.0.1:5555")
    args = parser.parse_args()

    contexto = zmq.Context()
    socket = contexto.socket(zmq.PUB)  # publicador: solo envía
    socket.setsockopt(zmq.SNDHWM, 2)  # limita la cola de salida a 2 mensajes para no acumular frames
    socket.bind(args.direccion)
    print(f"Publicando en {args.direccion} a {args.fps} fps. Ctrl+C para parar.")

    video = cv2.VideoCapture(args.video)
    if not video.isOpened():
        raise SystemExit(f"No se puede abrir el vídeo: {args.video}")

    periodo = 1.0 / args.fps
    n_frame = 0
    siguiente = time.perf_counter()
    try:
        while True:
            ok, imagen = video.read()
            if not ok:  # fin del vídeo: volver al principio
                video.set(cv2.CAP_PROP_POS_FRAMES, 0)
                continue
            if imagen.shape[1] != ANCHO or imagen.shape[0] != ALTO:
                imagen = cv2.resize(imagen, (ANCHO, ALTO))

            cabecera = metadatos_inventados(n_frame)
            cabecera["t_envio_ns"] = time.time_ns()  # justo antes de enviar
            # copy=False: ZeroMQ envía la memoria del array sin copiarla antes.
            socket.send_multipart([json.dumps(cabecera).encode("utf-8"), imagen], copy=False)

            if n_frame % int(args.fps * 5) == 0:
                print(f"frame {n_frame}  ({imagen.nbytes / 2**20:.1f} MB)")
            n_frame += 1

            # Esperar hasta el siguiente instante para mantener el ritmo.
            siguiente += periodo
            espera = siguiente - time.perf_counter()
            if espera > 0:
                time.sleep(espera)
            else:
                siguiente = time.perf_counter()  # vamos tarde: no acumular retraso
    except KeyboardInterrupt:
        print("Simulador parado.")
    finally:
        video.release()
        socket.close()
        contexto.term()


if __name__ == "__main__":
    main()
