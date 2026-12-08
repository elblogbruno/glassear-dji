#!/bin/sh
# Muestra en pantalla completa del Radxa el vídeo que saca aoa_gadget.py por /tmp/dji_video (H.265).
# Uso: sudo DISPLAY=:0 XAUTHORITY=$(ls /var/run/sddm/*) ./view.sh
W=${W:-1920}; H=${H:-1080}   # resolución de la pantalla
xset s off -dpms 2>/dev/null  # que no se apague la pantalla
exec gst-launch-1.0 -q filesrc location=/tmp/dji_video ! h265parse ! avdec_h265 ! \
    videoscale ! video/x-raw,width=$W,height=$H ! xvimagesink sync=false
