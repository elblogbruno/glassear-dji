# glassear-dji

Vídeo en directo del **DJI Mini 2** en una **Radxa Cubie A7Z** con un HUD estilo FPV encima, sin la app de DJI.
También funciona en modo passthrough: el móvil con DJI Fly sigue funcionando y la Radxa muestra el mismo vídeo a la vez.

![HUD](docs/hud1.jpg)

## Cómo funciona

El mando RC-N1 es host USB y espera un móvil Android en modo **Android Open Accessory (AOA)**.
`aoa_gadget.py` hace que la Radxa se haga pasar por ese móvil con un gadget configfs + FunctionFS (18d1:2d00).

- **Framing USB del mando:** `55 cc <canal> 57` + longitud le32. Canal `0x49` = DUML, `0x4A` = vídeo.
- **Sin móvil:** hay que responder ACK a los paquetes DUML que lo piden, o el dron no manda vídeo.
- **Pedir un fotograma IDR** (capturado de DJI Fly): DUML a `0x0e`, set `01` id `01`, payload `00 00000000 24000000 2400` dos veces y, un segundo después, lo mismo con `0x04`.
- **Códec:** por defecto H.264 1280x720. Cuando DJI Fly se conecta, el dron pasa a H.265.
- **Telemetría** (`telemetry.py`):

  | Paquete DUML | Contenido |
  |---|---|
  | `03/43` | OSD: posición, altura, velocidades, actitud, modo, GPS |
  | `03/44` | Punto de casa |
  | `0d/02` | Batería: mV, mA, % |
  | `09/08` | Señal |
  | `06/1e` | Batería del mando |

- **Visor** (`hud.py`): GStreamer con decodificación por hardware (OMX/Cedar). El HUD se dibuja con cairo y se escala a pantalla completa por Xv.

## Hardware

- Radxa Cubie A7Z (Allwinner A733, Debian 11). El mando va al USB-C OTG (`usbc0`) a través de un splitter USB/PWR, que da la alimentación.
- Opcional: móvil Android con DJI Fly en el USB 3.0 de la Radxa (modo passthrough). En el móvil, "USB controlado por: dispositivo conectado".

## Uso

```sh
sudo /home/radxa/start.sh   # gadget en modo passthrough + HUD (se relanza al cambiar de códec)
```

Por partes:

```sh
sudo sh -c "cd /home/radxa; UDC=4100000.udc-controller python3 aoa_gadget.py"   # PROXY=1 para el móvil
sudo DISPLAY=:0 XAUTHORITY=$(ls /var/run/sddm/*) python3 hud.py
```

El modo passthrough necesita `/home/radxa/rc_strings.json`, con las cadenas AOA que manda el mando. Se guarda la primera vez que el mando se conecta a la Radxa sin móvil. Contiene el número de serie del mando, así que no está en el repositorio.

`/tmp/dji_cmd` acepta comandos, uno por línea: `dst type set id [payload_hex]`, `iframe` (pedir IDR).

## Archivos

| Archivo | Qué hace |
|---|---|
| `aoa_gadget.py` | Gadget AOA, parser del protocolo del mando, ACKs, vídeo a `/tmp/dji_video`, passthrough al móvil |
| `telemetry.py` | Decodifica la telemetría DUML a `/tmp/dji_telemetry.json` (`python3 telemetry.py` ejecuta la autocomprobación) |
| `hud.py` | Visor a pantalla completa con el HUD |
| `start.sh` | Arranca todo |
| `view.sh` | Visor simple, sin HUD (decodificación por software, H.265) |
| `spspps.py` | Generador de SPS/PPS H.264 (experimento; ya no hace falta) |

## Pendiente

- Autoarranque con systemd.
- El offset del porcentaje de batería (`0d/02`, byte 26) está deducido a partir de capturas, no documentado.
- Falta verificar el tiempo de vuelo.

Proyecto de investigación personal. No está afiliado a DJI.
