#!/bin/bash
# Make one sutta on this Mac, unattended:      sutta_audio/overnight.sh mn46
# Ask how it is going (or how it ended):       sutta_audio/overnight.sh status mn46
#
# Rerun the same line to resume: finished lines are kept. The Mac stays awake while it runs
# (caffeinate; it still needs power and an open lid). The log, logs/<sutta>.log, ends with
# "FINISHED" or "STOPPED EARLY"; a stop also shows a Mac notification. If the job vanishes
# without a word (the Mac shut down, or the job was killed outright), "status" says so.
set -o pipefail
[ "$SUTTA_LANG" = pli ] && unset SUTTA_LANG
ext=${SUTTA_LANG:+_$SUTTA_LANG}  # a translation (SUTTA_LANG=hi) has its own log: logs/mn2_hi.log
cd "$(dirname "$0")/.." || exit 1
export PATH=/opt/anaconda3/bin:/opt/homebrew/bin:$PATH
PY=${PALI_PY:-/opt/anaconda3/envs/palitts/bin/python}
mkdir -p logs

if [ "$1" = status ]; then
  sutta=${2:?usage: overnight.sh status SUTTA}
  st=logs/$sutta$ext.status
  [ -f "$st" ] || { echo "$sutta: never started"; exit 1; }
  read -r state pid rest < "$st"
  if [ "$state" = running ] && ! kill -0 "$pid" 2>/dev/null; then
    echo "$sutta: STOPPED EARLY, the job is gone (the Mac shut down or it was killed); started $rest"
    exit 1
  fi
  echo "$sutta: $state $rest"; tail -n 3 "logs/$sutta$ext.log"
  [ "$state" != stopped ]; exit
fi

sutta=${1:?usage: overnight.sh SUTTA   or   overnight.sh status SUTTA}
log=logs/$sutta$ext.log
st=logs/$sutta$ext.status
now() { date '+%H:%M:%S'; }
notify() { osascript -e "display notification \"$1\" with title \"Sutta audio\"" >/dev/null 2>&1; }
job=
stopped() {
  [ -n "$job" ] && kill -TERM -- "-$job" 2>/dev/null  # the whole job: caffeinate, python and its helpers
  echo "$(now) STOPPED EARLY: $1" >> "$log"
  echo "stopped $$ $(date '+%F %T') $1" > "$st"
  notify "$sutta stopped early: $1"
  exit 1
}
trap 'stopped "got SIGTERM"' TERM
trap 'stopped "got SIGINT"' INT
trap 'stopped "got SIGHUP"' HUP

set -m  # the job below gets a process group of its own, so a stop can end all of it
echo "running $$ $(date '+%F %T')" > "$st"
echo "$(now) start $sutta" >> "$log"
caffeinate -i "$PY" -u -m sutta_audio "$sutta" --serial 2>&1 \
  | while IFS= read -r l; do echo "$(now) $l"; done >> "$log" &
job=$!
wait "$job"  # (a plain foreground run would hold off the traps until it ended)
code=$?
[ "$code" -eq 0 ] || stopped "exit $code (see the lines above)"
echo "$(now) FINISHED" >> "$log"
echo "finished $$ $(date '+%F %T')" > "$st"
notify "$sutta is ready"
