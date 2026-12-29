# Prototipos de visualización (apartado 3.4.1)

Dos prototipos mínimos, uno de escritorio y otro web, que muestran el vídeo de la máquina con el punto de inyección y los metadatos encima. Sirven para comparar las dos alternativas con los mismos datos y en el mismo equipo antes de elegir la tecnología de la interfaz.

| Carpeta | Contenido |
|---|---|
| `simulador/` | Simula la máquina: publica por ZeroMQ cada frame sin comprimir con su cabecera JSON de metadatos (15 fps, 1920×1080) |
| `escritorio/` | Prototipo de escritorio con PySide6 |
| `web/servidor/` | Servidor FastAPI que recibe los frames, los comprime en JPEG y los reenvía por WebSocket |
| `web/cliente/` | Cliente Vue 3 + TypeScript que pinta el vídeo y los metadatos en un canvas |
| `mediciones/` | Scripts para medir CPU y memoria y para resumir los resultados |
| `videos/` | Vídeo de prueba (no se sube al repositorio) |

## Requisitos

- Python 3.12
- Node.js 22.18 o superior (solo para el cliente web)
- Un vídeo de prueba en `videos/`, por ejemplo `videos/prueba.mp4`

## Instalación

Desde esta carpeta (`prototipos`), en PowerShell:

```
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Para el cliente web, además:

```
cd web\cliente
npm install
```

Cada vez que se abra una terminal nueva para los programas de Python hay que activar antes el entorno con `.venv\Scripts\Activate.ps1`.

## Arrancar el simulador

Los dos prototipos necesitan que el simulador esté en marcha. En una terminal:

```
cd simulador
python simulador.py ../videos/prueba.mp4
```

Por defecto publica a 15 fps en `tcp://127.0.0.1:5555`. Se puede cambiar con `--fps` y `--direccion`.

## Prototipo de escritorio

En otra terminal, con el simulador en marcha:

```
cd escritorio
python app.py
```

Al cerrar la ventana se guarda en `mediciones/resultados/` un CSV con el retardo de cada frame (`escritorio_<fecha>.csv`).

## Prototipo web

### Con el servidor de desarrollo de Vite

Hacen falta dos terminales, además de la del simulador. En la primera, el servidor:

```
cd web\servidor
uvicorn servidor:app --port 8000
```

En la segunda, el cliente:

```
cd web\cliente
npm run dev
```

La página se abre en la dirección que indica Vite (normalmente `http://localhost:5173`). Vite redirige `/ws` al servidor del puerto 8000.

### Compilado y servido por FastAPI

```
cd web\cliente
npm run build
```

Esto genera la carpeta `web/cliente/dist`. Si existe, el servidor la sirve directamente, así que basta con arrancar `uvicorn` como arriba y abrir `http://127.0.0.1:8000`. Si el servidor ya estaba en marcha, hay que reiniciarlo después de compilar.

El botón «Descargar medidas (CSV)» de la página descarga el retardo de cada frame (`web_<fecha>.csv`).
