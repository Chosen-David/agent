#!/usr/bin/env bash
# Supply an absolute linux.uml executable; run on x86_64 Ubuntu with Python 3.12.
set -euo pipefail
kernel=$(realpath "${1:?supply linux.uml}")
here=$(dirname "$(realpath "$0")")
repo=$(git -C "$here" rev-parse --show-toplevel)
scratch=$(mktemp -d)
echo "Guest disk and transcripts: $scratch"
cd "$scratch"
mkdir -p root/{proc,dev,tmp,usr/bin,usr/lib,work/tests,lib64}
cp -L /usr/bin/python3.12 root/usr/bin/python3
cp -a /usr/lib/python3.12 root/usr/lib/
cp -a "$repo/agent_runtime" root/work/
cp "$repo/tests/test_mission_continuation.py" root/work/tests/
cp "$here/probe.py" root/work/
(ldd /usr/bin/python3.12; ldd /usr/lib/python3.12/lib-dynload/*.so) |
    awk '/=> \// {print $3}' | sort -u | while read -r lib; do cp -L --parents "$lib" root/; done
cp -L /lib64/ld-linux-x86-64.so.2 root/lib64/
gcc -static "$here/init-control.c" -o root/init
mode=${2:-clean}
case "$mode" in
    panic) touch root/work/inject-panic; ulimit -c 0 ;;
    pending) touch root/work/inject-pending; ulimit -c 0 ;;
    clean) ;;
    *) exit 2 ;;
esac
truncate -s 384M guest.ext4
mkfs.ext4 -q -F -d root guest.ext4
for stage in 1 2; do
    code=0
    TMPDIR="$scratch" timeout 50 "$kernel" mem=192M ubd0="$scratch/guest.ext4" root=/dev/ubda rw init=/init con0=fd:0,fd:1 con=null ssl=null >"boot-$stage.log" 2>&1 || code=$?
    if [[ "$mode" != clean && "$stage" == 1 ]]; then
        [[ "$code" == 134 ]]
        grep -F "Kernel panic - not syncing: Attempted to kill init!" "boot-$stage.log"
        continue
    fi
    [[ "$code" == 0 ]]
    grep -Eq '^GUEST_STATUS 0[[:space:]]*$' "boot-$stage.log"
done
grep -E '^(EXTERNAL_COMMITTED|COMMIT_BEFORE_CRASH|PRODUCER_RUNNING) ' boot-1.log
grep -E '^(RECOVERED|RECONCILIATION_REQUIRED) ' boot-2.log
