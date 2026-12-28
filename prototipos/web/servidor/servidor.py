"""Servidor del prototipo web (FastAPI).

Recibe del simulador por ZeroMQ cada frame,
comprime la imagen en JPEG una sola vez y la reenvía por WebSocket a todos
los navegadores conectados. Si existe ../cliente/dist (el proyecto de Vue
ya compilado), sirve también la página, así que basta con un servidor para
la página y los datos.

Uso (desde la carpeta web/servidor):
    uvicorn servidor:app --port 8000
"""
import asyncio
import json
import struct
import threading
from contextlib import asynccontextmanager
from pathlib import Path

import cv2
import numpy as np
import zmq
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

DIRECCION = "tcp://127.0.0.1:5555"  # donde publica el simulador
CARPETA_CLIENTE = Path(__file__).resolve().parent.parent / "cliente" / "dist"
CALIDAD_JPEG = 85  # de 0 a 100; con 85 apenas se nota la pérdida y el frame ocupa unos 200 KB

# Estado compartido entre el hilo de ZeroMQ y las conexiones WebSocket:
# el último frame ya preparado para el navegador y un contador que sube con
# cada frame nuevo, para que cada conexión sepa si tiene algo que mandar.
ultimo_mensaje: bytes | None = None
version = 0
condicion: asyncio.Condition | None = None  # se crea al arrancar, dentro del bucle de eventos


def recibir_de_zeromq(bucle: asyncio.AbstractEventLoop, parar: threading.Event) -> None:
    """Recibe los frames del simulador en un hilo aparte y los deja listos para el navegador.
    """
    contexto = zmq.Context()
    socket = contexto.socket(zmq.SUB)  # suscriptor: solo recibe
    socket.setsockopt(zmq.RCVHWM, 2)  # limita la cola de entrada a 2 mensajes
    socket.setsockopt(zmq.SUBSCRIBE, b"")  # b"" = recibir todos los mensajes
    socket.connect(DIRECCION)
    poller = zmq.Poller()
    poller.register(socket, zmq.POLLIN)

    while not parar.is_set():
        if not poller.poll(100):  # espera 100 ms como mucho y así puede comprobar parar
            continue
        partes = socket.recv_multipart()
        # Si se han acumulado frames, se queda solo con el último.
        while True:
            try:
                partes = socket.recv_multipart(zmq.NOBLOCK)
            except zmq.Again:
                break

        cabecera, pixeles = partes
        datos = json.loads(cabecera)
        imagen = np.frombuffer(pixeles, np.uint8)  # los bytes como array, sin copiarlos
        if imagen.size != datos["ancho"] * datos["alto"] * datos["canales"]:
            continue  # mensaje incompleto o de otro tamaño: se descarta
        imagen = imagen.reshape(datos["alto"], datos["ancho"], datos["canales"])

        # Se comprime una vez por frame, haya los navegadores que haya conectados.
        ok, jpeg = cv2.imencode(".jpg", imagen, [cv2.IMWRITE_JPEG_QUALITY, CALIDAD_JPEG])
        if not ok:
            continue
        jpeg = jpeg.tobytes()

        # Mensaje para el navegador: [4 bytes con la longitud de la cabecera][cabecera JSON][JPEG].
        # ">I" es un entero sin signo de 4 bytes en big-endian, que es como lo lee el navegador.
        mensaje = struct.pack(">I", len(cabecera)) + cabecera + jpeg
        # Este hilo no puede tocar directamente el bucle de eventos de FastAPI;
        # run_coroutine_threadsafe le pasa la tarea de publicar el frame.
        asyncio.run_coroutine_threadsafe(publicar(mensaje), bucle)

    socket.close()
    contexto.term()


async def publicar(mensaje: bytes) -> None:
    """Guarda el frame nuevo y despierta a todas las conexiones que esperan uno."""
    global ultimo_mensaje, version
    async with condicion:
        ultimo_mensaje = mensaje
        version += 1
        condicion.notify_all()


@asynccontextmanager
async def ciclo_de_vida(_app: FastAPI):
    """Arranca el hilo de ZeroMQ al iniciar el servidor y lo para al apagarlo."""
    global condicion
    condicion = asyncio.Condition()
    parar = threading.Event()
    hilo = threading.Thread(target=recibir_de_zeromq, args=(asyncio.get_running_loop(), parar), daemon=True)
    hilo.start()
    yield  # aquí el servidor está funcionando
    parar.set()
    hilo.join(timeout=1)


app = FastAPI(lifespan=ciclo_de_vida)


@app.websocket("/ws")
async def enviar_frames(websocket: WebSocket) -> None:
    """Manda a un navegador cada frame nuevo mientras siga conectado."""
    await websocket.accept()
    mi_version = version  # el último frame que ha recibido esta conexión
    try:
        while True:
            # Espera a que haya un frame más nuevo que el último que mandó.
            async with condicion:
                await condicion.wait_for(lambda: version != mi_version)
                mi_version = version
                mensaje = ultimo_mensaje
            # Si el navegador va lento, al volver aquí ya habrá un frame más
            # nuevo y los intermedios se habrán saltado.
            await websocket.send_bytes(mensaje)
    except WebSocketDisconnect:
        pass  # el navegador se ha cerrado o ha recargado la página


# La página de Vue compilada se sirve en "/". Tiene que ir después de la ruta
# /ws; si no, esta ruta general se quedaría también con las peticiones a /ws.
if CARPETA_CLIENTE.exists():
    app.mount("/", StaticFiles(directory=CARPETA_CLIENTE, html=True), name="cliente")
