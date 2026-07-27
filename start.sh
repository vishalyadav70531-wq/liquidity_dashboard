#!/bin/bash

# Navigate to project directory
cd "$(dirname "$0")"

# Activate virtual environment if it exists
if [ -d "venv" ]; then
    source venv/bin/activate
fi

echo "Starting Redis server..."
sudo systemctl start redis-server

echo "Starting MCX Liquidity Recorder (Redis-only)..."
nohup python3 liquidity_recorder.py > logs_recorder.out 2>&1 &

echo "Starting FastAPI WebSocket Backend..."
nohup python3 backend_ws.py > logs_backend.out 2>&1 &

echo "All services started successfully!"