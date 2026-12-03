#!/bin/bash
# Run this ON THE SUPERCOMPUTER to start the selfloop as a systemd user service.
# It will auto-restart on failure (like gemma-worker, embed-service, etc.)
# and survive SSH disconnects and reboots.
#
# Usage:  ssh admin@100.86.188.31
#         bash ~/munimai/selfloop/start_service.sh

set -e

# Stop old instance if running
systemctl --user stop selfloop.service 2>/dev/null || true

# Start as a transient systemd unit (same pattern as gemma-worker)
systemd-run --user \
  --unit=selfloop \
  --property=Restart=on-failure \
  --property=RestartSec=60 \
  --property=WorkingDirectory=/home/admin/munimai \
  --property="Environment=SEED_TOKEN=munimai2026" \
  --property=MemoryMax=4G \
  /home/apps/miniconda3/envs/unsloth/bin/python -m selfloop.loop \
    --target 0.97 --max-hours 720 --gen-per-cycle 40

echo ""
echo "selfloop started as systemd user service."
echo "  Check status:  systemctl --user status selfloop"
echo "  Watch log:     journalctl --user -u selfloop -f"
echo "  Also logged:   tail -f ~/munimai/selfloop_data/loop.log"
echo "  Stop:          systemctl --user stop selfloop"
