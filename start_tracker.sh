#!/bin/bash
# Launch guard: refuses to start if an instance is already running.
RUNNING=$(pgrep -f perp_tracker.py | xargs -I{} ps -o comm= -p {} | grep -i python | wc -l | tr -d ' ')
if [ "$RUNNING" != "0" ]; then
    echo "ALREADY RUNNING ($RUNNING instance(s)) — not launching."
    echo "PIDs: $(pgrep -f perp_tracker.py | tr '\n' ' ')"
    echo "To restart: pkill -f perp_tracker.py  then run this again."
    exit 1
fi
cd ~/axiom/AXIOM_2.0/perp
nohup caffeinate -i python3 perp_tracker.py > tracker.log 2>&1 &
sleep 3
N=$(pgrep -f perp_tracker.py | xargs -I{} ps -o comm= -p {} | grep -i python | wc -l | tr -d ' ')
echo "launched (caffeinated). instances now: $N (must be 1)"
