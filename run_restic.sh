#!/bin/bash

# 1. Definicja zmiennych (NA TWARDO, bo pkexec je czyści)
# Zakładam, że Twoim głównym ekranem jest :0.0 (standard w XFCE)
export DISPLAY=:0.0

# Wskazujemy plik autoryzacji Twojego użytkownika
# Root musi wiedzieć, gdzie szukać "klucza" do ekranu
export XAUTHORITY=/home/radek_debian/.Xauthority

# 2. Logowanie błędów do pliku w /tmp (kluczowe do diagnozy!)
LOGfile="/tmp/dragon_debug.log"

echo "--- Start: $(date) ---" > $LOGfile
echo "Użytkownik: $(whoami)" >> $LOGfile
echo "DISPLAY: $DISPLAY" >> $LOGfile
echo "XAUTHORITY: $XAUTHORITY" >> $LOGfile

# 3. Uruchomienie programu
# 2>> przekierowuje błędy do pliku loga
/usr/bin/python3 /home/radek_debian/projects/dragon_restic/dragon_restic2.py >> $LOGfile 2>&1