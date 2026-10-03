#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# sonde_appareil.sh — Diagnostic d'un telephone cloud GeeLark (ou de tout
# appareil Android joignable en ADB) avant de decider de l'architecture
# d'injection de gestes.
#
# Usage :
#   bash outils/sonde_appareil.sh                 # appareil ADB unique
#   bash outils/sonde_appareil.sh 127.0.0.1:5555  # cible explicite
#
# Le script n'ecrit rien sur l'appareil et ne fait qu'interroger. Sa sortie
# repond a 5 questions : root ? evdev accessible ? uiautomator installable ?
# capteurs presents ? quelles traces d'automatisation sont deja visibles ?
# ---------------------------------------------------------------------------
set -uo pipefail

# Meme regle que le reste du projet : le reglage ADB d'abord, puis le PATH, puis
# le binaire qu'embarque adbutils. Un poste sans platform-tools marche donc aussi.
EXE_ADB="${ADB:-}"
if [ -z "$EXE_ADB" ]; then
  if command -v adb >/dev/null 2>&1; then
    EXE_ADB=adb
  else
    EXE_ADB=$(uv run python -c \
      'from insta_sender.transport.session_adb import resoudre_adb; print(resoudre_adb())' \
      2>/dev/null)
  fi
fi
if [ -z "$EXE_ADB" ] || ! "$EXE_ADB" version >/dev/null 2>&1; then
  echo "adb introuvable. Lance 'uv sync', ou donne son chemin complet dans ADB." >&2
  exit 1
fi

CIBLE="${1:-}"
if [ -n "$CIBLE" ]; then
  "$EXE_ADB" connect "$CIBLE" >/dev/null 2>&1
  ADB_CMD=("$EXE_ADB" -s "$CIBLE")
else
  ADB_CMD=("$EXE_ADB")
fi

titre() { printf '\n=== %s ===\n' "$1"; }
sh_appareil() { "${ADB_CMD[@]}" shell "$@" 2>&1; }

titre "1. IDENTITE DE L'APPAREIL"
sh_appareil getprop ro.product.manufacturer
sh_appareil getprop ro.product.model
sh_appareil getprop ro.build.version.release
sh_appareil getprop ro.build.version.sdk
sh_appareil getprop ro.build.fingerprint
sh_appareil getprop ro.build.tags
sh_appareil getprop ro.debuggable
sh_appareil getprop ro.secure
sh_appareil getprop ro.product.cpu.abi
echo "-- resolution / densite --"
sh_appareil wm size
sh_appareil wm density

titre "2. ROOT — QUESTION BLOQUANTE N.1"
echo "-- identite du shell adb --"
sh_appareil id
echo "-- 'su' present dans le PATH ? --"
sh_appareil "command -v su || echo ABSENT"
echo "-- 'su -c id' fonctionne ? (uid=0 => root disponible) --"
sh_appareil "su -c id 2>&1 || echo ECHEC_SU"
echo "-- gestionnaires de root connus installes ? --"
sh_appareil "pm list packages 2>/dev/null | grep -Ei 'magisk|supersu|kingroot|superuser' || echo AUCUN"

titre "3. COUCHE GESTE — /dev/input"
echo "-- lecture du repertoire /dev/input --"
sh_appareil "ls -l /dev/input/ 2>&1"
echo "-- peripheriques d'entree declares --"
sh_appareil "cat /proc/bus/input/devices 2>&1 | head -80"
echo "-- enumeration getevent (nom + bornes ABS du digitizer) --"
sh_appareil "getevent -pl 2>&1 | head -120"
echo "-- binaires d'injection disponibles --"
for b in sendevent getevent input; do
  sh_appareil "command -v $b || echo ABSENT:$b"
done

titre "4. COUCHE PERCEPTION — uiautomator"
echo "-- dump de la hierarchie possible ? (et en combien de temps) --"
sh_appareil "time uiautomator dump /sdcard/_sonde.xml 2>&1 | tail -5"
sh_appareil "ls -l /sdcard/_sonde.xml 2>&1"
sh_appareil "rm -f /sdcard/_sonde.xml"
echo "-- agents d'automatisation deja presents (trace detectable par l'app) --"
sh_appareil "pm list packages 2>/dev/null | grep -Ei 'uiautomator|atx|appium|droidcast' || echo AUCUN"
echo "-- services d'accessibilite actifs --"
sh_appareil "settings get secure enabled_accessibility_services"
echo "-- ports en ecoute (7912 = atx-agent, 5555 = adb tcp) --"
sh_appareil "netstat -tlnp 2>/dev/null | head -30 || echo INDISPONIBLE"

titre "5. CAPTEURS ET COHERENCE (signaux comportementaux)"
sh_appareil "dumpsys sensorservice 2>/dev/null | head -40 || echo INDISPONIBLE"
echo "-- fuseau horaire / langue / operateur --"
sh_appareil getprop persist.sys.timezone
sh_appareil getprop persist.sys.locale
sh_appareil getprop gsm.operator.alpha
sh_appareil getprop gsm.sim.operator.iso-country

titre "6. INSTAGRAM"
sh_appareil "dumpsys package com.instagram.android 2>/dev/null | grep -E 'versionName|versionCode|firstInstallTime' | head -5 || echo NON_INSTALLE"

titre "7. INSTALLATION D'APK ARBITRAIRE"
echo "-- installation autorisee ? (sources inconnues / verification) --"
sh_appareil "settings get global install_non_market_apps"
sh_appareil "settings get global verifier_verify_adb_installs"

printf '\nSonde terminee. Colle cette sortie complete dans la conversation.\n'
