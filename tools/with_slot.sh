#!/bin/bash
# `launch.py --fg` under its older name: with_slot.sh <dir> <job> <class> <gb> <min> <wait_min> <log> <cmd...>
exec python "$(dirname "$0")/launch.py" --fg "$@"
