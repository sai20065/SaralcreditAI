#!/bin/bash
# Run this ONCE on the supercomputer to install all services as persistent
# systemd user units that survive reboots.
#
# Usage:  ssh admin@100.86.188.31
#         bash ~/munimai/selfloop/install_services.sh
#
# After this, every reboot automatically starts:
#   - qwen-boss (vLLM on GPU0)
#   - gemma-worker (llama.cpp CPU, port 8090)
#   - gemma-math (llama.cpp CPU, port 8092)
#   - embed-service (BGE-M3 CPU, port 8095)
#   - selfloop (self-improvement loop)

set -e

UNIT_DIR="$HOME/.config/systemd/user"
mkdir -p "$UNIT_DIR"

# --- Enable linger so user services start at boot without login ---
echo "Enabling linger for user 'admin'..."
sudo loginctl enable-linger admin 2>/dev/null || {
    echo "WARNING: 'sudo loginctl enable-linger admin' failed."
    echo "Ask your sysadmin to run it, or services will only start after you log in."
}

# --- 1. qwen-boss (vLLM on GPU0, via existing wrapper script) ---
cat > "$UNIT_DIR/qwen-boss.service" << 'EOF'
[Unit]
Description=Qwen2.5-7B vLLM boss model (GPU0)
After=network.target

[Service]
Type=simple
WorkingDirectory=/home/admin
ExecStart=/usr/bin/bash /home/admin/munimai/scripts/serve_qwen_marlin.sh
Restart=on-failure
RestartSec=30

[Install]
WantedBy=default.target
EOF

# --- 2. gemma-worker (ledger extraction, port 8090) ---
cat > "$UNIT_DIR/gemma-worker.service" << 'EOF'
[Unit]
Description=Gemma 3 4B worker (CPU, ledger extraction)
After=network.target

[Service]
Type=simple
WorkingDirectory=/home/admin
ExecStart=/home/admin/llama.cpp/build/bin/llama-server \
    -m /home/admin/models/gemma3-4b-worker/gemma-3-4b-it-Q4_K_M.gguf \
    --mmproj /home/admin/models/gemma3-4b-worker/mmproj-model-f16.gguf \
    --host 0.0.0.0 --port 8090 -c 8192 -t 4 --parallel 2
MemoryMax=10G
Restart=on-failure
RestartSec=15

[Install]
WantedBy=default.target
EOF

# --- 3. gemma-math (formula proposals, port 8092) ---
cat > "$UNIT_DIR/gemma-math.service" << 'EOF'
[Unit]
Description=Gemma 3n E4B math worker (CPU)
After=network.target

[Service]
Type=simple
WorkingDirectory=/home/admin
ExecStart=/home/admin/llama.cpp/build/bin/llama-server \
    -m /home/admin/models/gemma3n-math/gemma-3n-E4B-it-Q4_K_M.gguf \
    --host 0.0.0.0 --port 8092 -c 4096 -t 6 --parallel 1 \
    --alias gemma-3n-math
MemoryMax=6G
Restart=on-failure
RestartSec=15

[Install]
WantedBy=default.target
EOF

# --- 4. embed-service (BGE-M3 embeddings, port 8095) ---
cat > "$UNIT_DIR/embed-service.service" << 'EOF'
[Unit]
Description=BGE-M3 embedding service (CPU)
After=network.target

[Service]
Type=simple
WorkingDirectory=/home/admin
ExecStart=/home/apps/miniconda3/envs/langchain/bin/python \
    /home/admin/munimai/scripts/embed_service.py
MemoryMax=8G
Restart=on-failure
RestartSec=15

[Install]
WantedBy=default.target
EOF

# --- 5. selfloop (self-improvement loop) ---
cat > "$UNIT_DIR/selfloop.service" << 'EOF'
[Unit]
Description=SaralCredit AI selfloop (agent + LLM self-improvement)
After=network.target gemma-worker.service

[Service]
Type=simple
WorkingDirectory=/home/admin/munimai
Environment=SEED_TOKEN=munimai2026
ExecStart=/home/apps/miniconda3/envs/unsloth/bin/python -m selfloop.loop \
    --target 0.97 --max-hours 720 --gen-per-cycle 40
MemoryMax=4G
Restart=on-failure
RestartSec=60

[Install]
WantedBy=default.target
EOF

# --- Stop transient units (they'll be replaced by persistent ones) ---
echo "Stopping old transient units..."
systemctl --user stop selfloop.service 2>/dev/null || true
systemctl --user stop qwen-boss.service 2>/dev/null || true
systemctl --user stop gemma-worker.service 2>/dev/null || true
systemctl --user stop gemma-math.service 2>/dev/null || true
systemctl --user stop embed-service.service 2>/dev/null || true

# --- Reload and enable all ---
echo "Reloading systemd and enabling services..."
systemctl --user daemon-reload
systemctl --user enable qwen-boss gemma-worker gemma-math embed-service selfloop

# --- Start all ---
echo "Starting all services..."
systemctl --user start qwen-boss
systemctl --user start gemma-worker
systemctl --user start gemma-math
systemctl --user start embed-service
sleep 5
systemctl --user start selfloop

echo ""
echo "============================================"
echo "  All services installed and started."
echo "  They will auto-start on every reboot."
echo "============================================"
echo ""
systemctl --user list-units --type=service | grep -E 'qwen|gemma|embed|selfloop'
echo ""
echo "Commands:"
echo "  Status:   systemctl --user status selfloop"
echo "  Logs:     journalctl --user -u selfloop -f"
echo "  Stop one: systemctl --user stop selfloop"
echo "  Stop all: systemctl --user stop qwen-boss gemma-worker gemma-math embed-service selfloop"
