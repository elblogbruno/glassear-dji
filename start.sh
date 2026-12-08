#!/bin/sh
# Arranca el gadget (passthrough al móvil en el USB 3.0) y el HUD, que se relanza si se cierra
# (p. ej. cuando DJI Fly cambia el vídeo de H.264 a H.265). Uso: sudo /home/radxa/start.sh
cd /home/radxa
pkill -f "python3 /home/radxa/hud[.]py"; pkill -f "python3 /home/radxa/aoa_[g]adget"; pkill -f "hud_[l]oop"
sleep 2
PROXY=1 RCLOG=${RCLOG:-} UDC=4100000.udc-controller nohup python3 /home/radxa/aoa_gadget.py > /home/radxa/aoa.log 2>&1 &
export DISPLAY=:0 XAUTHORITY=$(ls /var/run/sddm/* | head -1)
nohup sh -c 'while :; do python3 /home/radxa/hud.py; sleep 1; done # hud_loop' > /home/radxa/hud.log 2>&1 &
