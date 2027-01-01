#!/bin/bash
# Make one sutta unattended, restarting after a crash:   sutta_audio/autoresume.sh mn46 [MAX_RUNS]
#
# Indic-Speak sometimes crashes (a segfault) partway through. This reruns overnight.sh up to
# MAX_RUNS times (default 12); each run resumes from the lines already made. If a run adds no
# clip, the next Indic-Speak piece probably crashes on its fixed seed, so it is made once on its own
# with new seeds (seed offset 900). If that adds nothing either, it gives up.
# Its own log is logs/<sutta>.resume.log when started as
# A translation: SUTTA_LANG=hi sutta_audio/autoresume.sh mn2 (its logs are logs/mn2_hi.*)
#   nohup sutta_audio/autoresume.sh mn46 20 >> logs/mn46.resume.log 2>&1 &
[ "$SUTTA_LANG" = pli ] && unset SUTTA_LANG
S=${1:?usage: autoresume.sh SUTTA [MAX_RUNS]}; MAX=${2:-12}
cd "$(dirname "$0")/.." || exit 1
PY=${PALI_PY:-/opt/anaconda3/envs/palitts/bin/python}
PY_INDIC=${PALI_INDIC_PY:-/opt/anaconda3/envs/palitts-indicspeak/bin/python}
count() { "$PY" -c "
import json,glob
print(sum(sum(1 for k in json.load(open(f)).get('clips',{}) if k.startswith('$S:')) for f in glob.glob('cache/sutta/${SUTTA_LANG:+$SUTTA_LANG/}raw/*/manifest.json')))"; }
prev=-1
for i in $(seq 1 "$MAX"); do
  sutta_audio/overnight.sh "$S" >/dev/null 2>&1
  st=$(sutta_audio/overnight.sh status "$S" | head -1); n=$(count)
  echo "$(date +%T) run $i: $st ($n clips)"
  echo "$st" | grep -q stopped || break
  if [ "$n" -le "$prev" ]; then
    p=$("$PY" -m sutta_audio.tools.next_todo "$S")
    echo "$(date +%T) no new clips: making ${p:-nothing} alone with new seeds"
    "$PY_INDIC" -u -m sutta_audio.tools.one_piece $p 900 2>&1 | grep saved
    n2=$(count); [ "$n2" -le "$n" ] && { echo "$(date +%T) still stuck on $p: giving up"; break; }
    n=$n2
  fi
  prev=$n
done
sutta_audio/overnight.sh status "$S"
