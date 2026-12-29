<script setup lang="ts">
// Prototipo web (Vue 3).
//
// Recibe del servidor FastAPI cada frame por WebSocket (la cabecera JSON y la
// imagen en JPEG), pinta la imagen en un canvas y dibuja encima el punto de
// inyección, la confianza, el estado y los fps. Con el botón «Descargar medidas»
// se guarda en un CSV el retardo de cada frame.
import { onMounted, onUnmounted, ref } from 'vue'

// Lo que manda el simulador en la cabecera de cada frame.
interface Cabecera {
  frame: number
  ancho: number
  alto: number
  canales: number
  punto: { x: number; y: number }
  confianza: number
  estado: 'OK' | 'BAJA_CONFIANZA' | 'SIN_PEZ'
  t_envio_ns: number
}

// Lo único reactivo es el estado de la conexión: al cambiar, Vue actualiza solo
// el texto «Conectado» / «Sin conexión» de la plantilla. Los frames no pasan
// por la reactividad de Vue, porque se dibujan directamente en el canvas: si
// cada frame fuera un ref, Vue intentaría seguir los cambios de unos 200 KB
// 15 veces por segundo para nada.
const conectado = ref(false)

const lienzo = ref<HTMLCanvasElement | null>(null) // el <canvas> de la plantilla
let ctx: CanvasRenderingContext2D | null = null // el objeto con el que se dibuja en el canvas
let socket: WebSocket | null = null
let ocupado = false // true mientras se pinta un frame
let fps = 0 // se escribe en la barra del canvas, así que no hace falta que sea reactivo
let pintados = 0 // frames pintados en el segundo actual
let inicioFps = performance.now() // cuándo empezó ese segundo
const medidas: string[] = [] // filas del CSV: frame, t_envio_ns, t_pintado_ms, retardo_ms
const decodificador = new TextDecoder() // pasa los bytes de la cabecera a texto; se crea una vez y se reutiliza

/** Abre el WebSocket con el servidor y vuelve a intentarlo si se cae. */
function conectar(): void {
  // Se conecta a /ws de la misma dirección que sirve la página. En desarrollo,
  // el proxy de Vite lo redirige a FastAPI; compilado, la página ya la sirve FastAPI.
  const protocolo = location.protocol === 'https:' ? 'wss' : 'ws'
  socket = new WebSocket(`${protocolo}://${location.host}/ws`)
  // Por defecto el navegador entrega los mensajes binarios como Blob, que no se
  // puede leer byte a byte sin esperar. Con ArrayBuffer se lee al momento.
  socket.binaryType = 'arraybuffer'
  socket.onopen = () => (conectado.value = true)
  socket.onclose = () => {
    conectado.value = false
    setTimeout(conectar, 1000) // reintenta cada segundo si se cae el servidor
  }
  socket.onmessage = (evento) => {
    // Si todavía se está pintando el anterior, este frame se descarta: se pinta
    // siempre el más reciente en vez de ir acumulando retraso.
    if (ocupado) return
    ocupado = true
    pintar(evento.data as ArrayBuffer).finally(() => (ocupado = false))
  }
}

/** Lee un mensaje del servidor y lo pinta en el canvas con la cruz y los textos. */
async function pintar(datos: ArrayBuffer): Promise<void> {
  if (!ctx || !lienzo.value) return

  // El mensaje es [4 bytes con la longitud de la cabecera][cabecera JSON][JPEG].
  // getUint32 lee en big-endian si no se le indica otra cosa, que es como lo
  // escribe el servidor con struct.pack(">I", ...).
  const longitud = new DataView(datos).getUint32(0)
  // new Uint8Array(datos, inicio, tamaño) no copia nada: es una vista sobre el mismo buffer.
  const cabecera: Cabecera = JSON.parse(decodificador.decode(new Uint8Array(datos, 4, longitud)))
  const jpeg = new Blob([new Uint8Array(datos, 4 + longitud)], { type: 'image/jpeg' })
  // createImageBitmap descomprime el JPEG sin bloquear la página.
  const imagen = await createImageBitmap(jpeg)

  // Tamaño interno del canvas (1920x1080, igual que la imagen, para no perder
  // resolución). El CSS lo adapta en pantalla, pero las coordenadas para dibujar
  // son siempre estas.
  const { width: ancho, height: alto } = lienzo.value
  // Los tamaños de la cruz y los textos están pensados para un canvas de 1280 de
  // ancho, el tamaño inicial de la ventana del escritorio; k los adapta para que
  // se vean igual en los dos prototipos.
  const k = ancho / 1280

  // 1. La imagen, escalada sin deformarla (el canvas tiene la misma proporción 16:9).
  ctx.drawImage(imagen, 0, 0, ancho, alto)
  imagen.close() // libera la memoria de la imagen en cuanto ya está pintada

  // 2. El punto de inyección. Llega en píxeles de la imagen original
  // y hay que pasarlo a píxeles del canvas.
  if (cabecera.estado !== 'SIN_PEZ') {
    const escala = ancho / cabecera.ancho
    const x = cabecera.punto.x * escala
    const y = cabecera.punto.y * escala
    ctx.strokeStyle = cabecera.estado === 'OK' ? 'lime' : 'orange'
    ctx.lineWidth = 3 * k
    ctx.beginPath()
    ctx.arc(x, y, 12 * k, 0, 2 * Math.PI) // círculo de radio 12
    ctx.moveTo(x - 20 * k, y) // línea horizontal de la cruz
    ctx.lineTo(x + 20 * k, y)
    ctx.moveTo(x, y - 20 * k) // línea vertical de la cruz
    ctx.lineTo(x, y + 20 * k)
    ctx.stroke()
  }

  // 3. Los textos, sobre una franja negra semitransparente.
  ctx.fillStyle = 'rgba(0, 0, 0, 0.6)'
  ctx.fillRect(0, 0, ancho, 36 * k)
  ctx.fillStyle = 'white'
  ctx.font = `${18 * k}px "Segoe UI", sans-serif`
  ctx.textBaseline = 'middle'
  ctx.fillText(
    `Frame ${cabecera.frame}   Confianza ${cabecera.confianza.toFixed(2)}   ${cabecera.estado}   ${fps.toFixed(1)} fps`,
    12 * k,
    18 * k,
  )

  // 4. Medidas de retardo y fps. performance.timeOrigin + performance.now() es
  // la hora del sistema en milisegundos con decimales, el mismo reloj que usa
  // el simulador (time.time_ns()) al poner t_envio_ns.
  const tPintadoMs = performance.timeOrigin + performance.now()
  const retardoMs = tPintadoMs - cabecera.t_envio_ns / 1e6
  medidas.push(`${cabecera.frame},${cabecera.t_envio_ns},${tPintadoMs.toFixed(3)},${retardoMs.toFixed(2)}`)
  pintados++
  const ahora = performance.now()
  if (ahora - inicioFps >= 1000) {
    fps = (pintados * 1000) / (ahora - inicioFps)
    pintados = 0
    inicioFps = ahora
  }
}

/** Descarga en un CSV el retardo de cada frame pintado. */
function descargarMedidas(): void {
  const csv = 'frame,t_envio_ns,t_pintado_ms,retardo_ms\n' + medidas.join('\n')
  // Se crea un enlace temporal al CSV y se pulsa desde el código para que el
  // navegador lo descargue.
  const enlace = document.createElement('a')
  enlace.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }))
  const fecha = new Date().toISOString().slice(0, 19).replace(/[-:T]/g, '') // p. ej. 20261229101500
  enlace.download = `web_${fecha}.csv`
  enlace.click()
  URL.revokeObjectURL(enlace.href)
}

// Vue llama a onMounted cuando el canvas ya existe en la página, y a
// onUnmounted cuando el componente desaparece.
onMounted(() => {
  ctx = lienzo.value?.getContext('2d') ?? null
  conectar()
})

onUnmounted(() => {
  if (socket) {
    socket.onclose = null // para que no intente reconectar al cerrar a propósito
    socket.close()
  }
})
</script>

<template>
  <main>
    <header>
      <h1>Prototipo web (Vue 3)</h1>
      <span :class="conectado ? 'ok' : 'error'">{{ conectado ? 'Conectado' : 'Sin conexión' }}</span>
      <button @click="descargarMedidas">Descargar medidas (CSV)</button>
    </header>
    <!-- Tamaño interno fijo de 1920x1080, el de la imagen; el CSS lo adapta al ancho de la ventana. -->
    <canvas ref="lienzo" width="1920" height="1080"></canvas>
  </main>
</template>

<style>
body {
  margin: 0;
  background: #282828;
  color: white;
  font-family: 'Segoe UI', sans-serif;
}
header {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 8px 16px;
}
h1 {
  font-size: 18px;
  margin: 0;
}
.ok {
  color: lime;
}
.error {
  color: orange;
}
canvas {
  display: block;
  width: 100%;
  max-width: 1280px;
  margin: 0 auto;
}
</style>
