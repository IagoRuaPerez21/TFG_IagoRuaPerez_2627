# Prototipos de visualización (apartado 3.4.1)

Dos prototipos mínimos, uno de escritorio y otro web, que muestran el vídeo de la máquina con el punto de inyección y los metadatos encima. Sirven para comparar las dos alternativas con los mismos datos y en el mismo equipo antes de elegir la tecnología de la interfaz.

| Carpeta | Contenido |
|---|---|
| `simulador/` | Simula la máquina: publica frames JPEG con su cabecera JSON por ZeroMQ (15 fps, 1920×1080) |
| `escritorio/` | Prototipo de escritorio con PySide6 |
| `web/servidor/` | Servidor FastAPI que reenvía los frames por WebSocket |
| `web/cliente/` | Cliente Vue 3 + TypeScript que pinta en un canvas |
| `mediciones/` | Scripts para medir CPU y memoria y para resumir los resultados |
| `videos/` | Vídeo de prueba (no se sube al repositorio) |

## Puesta en marcha

Desde esta carpeta, con Python 3.12:

```
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
