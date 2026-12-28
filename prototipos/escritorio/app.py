"""Prototipo de escritorio con PySide6.

Recibe del simulador por ZeroMQ cada frame (la imagen sin comprimir), la pinta
y dibuja encima el punto de inyección, la confianza, el estado y los fps.
Al cerrar la ventana guarda en un CSV el retardo de cada frame.

Uso:
    python app.py
"""
import csv
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import zmq
from PySide6.QtCore import QPointF, QRectF, Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget

DIRECCION = "tcp://127.0.0.1:5555"
CARPETA_RESULTADOS = Path(__file__).resolve().parent.parent / "mediciones" / "resultados"


class Receptor(QThread):
    """Hilo aparte que recibe los frames y los convierte en QImage para no bloquear la ventana."""

    frame_recibido = Signal(dict, QImage)

    def __init__(self) -> None:
        """Prepara el hilo; no empieza a recibir hasta que se llama a start()."""
        super().__init__()
        self._activo = True

    def run(self) -> None:
        """Bucle del hilo: recibe frames del simulador hasta que se llama a parar()."""
        contexto = zmq.Context()
        socket = contexto.socket(zmq.SUB)  # suscriptor: solo recibe
        socket.setsockopt(zmq.RCVHWM, 2)  # limita la cola de entrada a 2 mensajes
        socket.setsockopt(zmq.SUBSCRIBE, b"")  # b"" = recibir todos los mensajes
        socket.connect(DIRECCION)
        poller = zmq.Poller()
        poller.register(socket, zmq.POLLIN)

        while self._activo:
            if not poller.poll(100):  # espera 100 ms como mucho y así puede comprobar _activo
                continue
            partes = socket.recv_multipart()
            # Si se han acumulado frames, se queda solo con el último.
            while True:
                try:
                    partes = socket.recv_multipart(zmq.NOBLOCK)
                except zmq.Again:
                    break

            cabecera = json.loads(partes[0])
            ancho, alto, canales = cabecera["ancho"], cabecera["alto"], cabecera["canales"]
            if len(partes[1]) != ancho * alto * canales:
                continue  # mensaje incompleto o de otro tamaño: se descarta
            # Los bytes ya son los píxeles en BGR, así que no hay nada que descomprimir.
            qimagen = QImage(partes[1], ancho, alto, canales * ancho, QImage.Format.Format_BGR888).copy()
            self.frame_recibido.emit(cabecera, qimagen)

        socket.close()
        contexto.term()

    def parar(self) -> None:
        """Pide al bucle que termine y espera a que el hilo acabe."""
        self._activo = False
        self.wait()


class Vista(QWidget):
    """Ventana que pinta la imagen y dibuja encima los datos del frame."""

    def __init__(self) -> None:
        """Crea la ventana y arranca el hilo que recibe los frames."""
        super().__init__()
        self.setWindowTitle("Prototipo de escritorio (PySide6)")
        self.resize(1280, 720)
        self.imagen: QImage | None = None
        self.cabecera: dict | None = None
        self.medidas: list[tuple[int, int, int]] = []  # (frame, t_envio_ns, t_pintado_ns)
        self.fps = 0.0
        self._ultimo_medido = -1  # último frame apuntado en las medidas
        self._pintados = 0
        self._inicio_fps = time.perf_counter()

        self.receptor = Receptor()
        self.receptor.frame_recibido.connect(self.nuevo_frame)
        self.receptor.start()

    def nuevo_frame(self, cabecera: dict, imagen: QImage) -> None:
        """Se ejecuta cada vez que el receptor manda un frame: lo guarda y pide repintar."""
        self.cabecera = cabecera
        self.imagen = imagen
        self.update()  # le pide a Qt que llame a paintEvent en cuanto pueda

    def paintEvent(self, _evento) -> None:
        """Qt lo llama cada vez que hay que dibujar la ventana.

        Pinta la imagen, la cruz y los textos, y apunta la medida del frame.
        """
        pintor = QPainter(self)
        pintor.fillRect(self.rect(), QColor(40, 40, 40))
        if self.imagen is None or self.cabecera is None:
            pintor.setPen(QColor("white"))
            pintor.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Esperando al simulador…")
            return

        # 1. La imagen, escalada sin deformarla.
        destino = self._rectangulo_imagen()
        pintor.drawImage(destino, self.imagen)

        # 2. El punto de inyección. Llega en píxeles de la imagen original
        # y hay que pasarlo a píxeles de pantalla.
        c = self.cabecera
        escala = destino.width() / c["ancho"]
        punto = QPointF(destino.x() + c["punto"]["x"] * escala, destino.y() + c["punto"]["y"] * escala)
        color = QColor("lime") if c["estado"] == "OK" else QColor("orange")
        if c["estado"] != "SIN_PEZ":
            pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
            pintor.setPen(QPen(color, 3))
            pintor.drawEllipse(punto, 12, 12)
            pintor.drawLine(punto - QPointF(20, 0), punto + QPointF(20, 0))
            pintor.drawLine(punto - QPointF(0, 20), punto + QPointF(0, 20))

        # 3. Los textos.
        pintor.setFont(QFont("Segoe UI", 14))
        pintor.setPen(QColor("white"))
        texto = f"Frame {c['frame']}   Confianza {c['confianza']:.2f}   {c['estado']}   {self.fps:.1f} fps"
        pintor.fillRect(QRectF(destino.x(), destino.y(), destino.width(), 36), QColor(0, 0, 0, 150))
        pintor.drawText(QRectF(destino.x() + 12, destino.y(), destino.width(), 36),
                        Qt.AlignmentFlag.AlignVCenter, texto)
        pintor.end()

        # 4. Medidas de retardo y fps. Qt también repinta la ventana al redimensionarla o
        # al taparla con otra; en esos casos el frame es el mismo y no se vuelve a contar.
        if c["frame"] == self._ultimo_medido:
            return
        self._ultimo_medido = c["frame"]
        self.medidas.append((c["frame"], c["t_envio_ns"], time.time_ns()))
        self._pintados += 1
        transcurrido = time.perf_counter() - self._inicio_fps
        if transcurrido >= 1.0:
            self.fps = self._pintados / transcurrido
            self._pintados = 0
            self._inicio_fps = time.perf_counter()

    def _rectangulo_imagen(self) -> QRectF:
        """Rectángulo centrado en la ventana con la proporción de la imagen."""
        proporcion = self.imagen.width() / self.imagen.height()
        ancho, alto = self.width(), self.height()
        if ancho / alto > proporcion:
            ancho = alto * proporcion
        else:
            alto = ancho / proporcion
        return QRectF((self.width() - ancho) / 2, (self.height() - alto) / 2, ancho, alto)

    def closeEvent(self, evento) -> None:
        """Qt lo llama al cerrar la ventana. Para el hilo y guarda las medidas antes de salir."""
        self.receptor.parar()
        self.guardar_medidas()
        super().closeEvent(evento)

    def guardar_medidas(self) -> None:
        """Escribe en un CSV el retardo de cada frame pintado."""
        if not self.medidas:
            return
        CARPETA_RESULTADOS.mkdir(parents=True, exist_ok=True)
        nombre = CARPETA_RESULTADOS / f"escritorio_{datetime.now():%Y%m%d_%H%M%S}.csv"
        with open(nombre, "w", newline="") as f:
            escritor = csv.writer(f)
            escritor.writerow(["frame", "t_envio_ns", "t_pintado_ns", "retardo_ms"])
            for frame, t_envio, t_pintado in self.medidas:
                escritor.writerow([frame, t_envio, t_pintado, f"{(t_pintado - t_envio) / 1e6:.2f}"])
        print(f"Medidas guardadas en {nombre}")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    vista = Vista()
    vista.show()
    sys.exit(app.exec())
