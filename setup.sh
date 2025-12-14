#!/usr/bin/env bash
set -euo pipefail

echo "=== Aegis Zero-Touch Setup ==="

# --- 1. Locate Python 3.11+ (prefer python3.11) ---
PYTHON=""
if command -v python3.11 >/dev/null 2>&1; then
    PYTHON="python3.11"
else
    for candidate in python3 python3.12; do
        if command -v "$candidate" >/dev/null 2>&1; then
            if "$candidate" -c "import sys; print(sys.version_info[:2] >= (3,11))" | grep -q True; then
                PYTHON="$candidate"
                break
            fi
        fi
    done
fi

if [ -z "$PYTHON" ]; then
    echo "Python 3.11+ not found. Installing python@3.11 via Homebrew..."
    if ! command -v brew >/dev/null 2>&1; then
        echo "Homebrew is required but not installed."
        exit 1
    fi
    brew install python@3.11
    if command -v python3.11 >/dev/null 2>&1; then
        PYTHON="python3.11"
    else
        PYTHON="/opt/homebrew/bin/python3.11"
    fi
fi

echo "Using interpreter: $PYTHON"

# --- 2. Create venv if missing ---
if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    "$PYTHON" -m venv venv
else
    echo "venv already exists. Reusing it."
fi

# --- 3. Activate venv ---
source venv/bin/activate

echo "Upgrading pip..."
python -m pip install --upgrade pip

# --- 4. Install dependencies ---
echo "Installing Python dependencies..."
python -m pip install \
    ollama \
    mss \
    pyautogui \
    opencv-python-headless \
    numpy \
    pillow \
    pytest \
    pyobjc-framework-Quartz \
    pyobjc-framework-Cocoa

# --- 5. Verify Ollama installation ---
if ! command -v ollama >/dev/null 2>&1; then
    echo "ERROR: Ollama is not installed. Please install from https://ollama.ai"
    exit 1
fi

echo "Checking installed Ollama models..."
INSTALLED=$(ollama list)

if ! echo "$INSTALLED" | grep -q "gemma3:latest"; then
    echo "Pulling gemma3:latest..."
    ollama pull gemma3:latest
else
    echo "gemma3:latest already available."
fi

if ! echo "$INSTALLED" | grep -q "gpt-oss:20b"; then
    echo "Pulling gpt-oss:20b..."
    ollama pull gpt-oss:20b
else
    echo "gpt-oss:20b already available."
fi

cat <<'EOF'
=== Setup Complete ===
Quick Start:
 - macOS Privacy & Security: enable Accessibility + Screen Recording for your terminal.
 - Steam and Bloons TD 6 can be closed; the agent will bring Steam forward when needed.
 - Activate venv:
     source venv/bin/activate
 - Run vision test (locks to window if present):
     python main.py --test-vision
 - Run the autonomous agent (navigates Steam -> game -> playing):
     python main.py --run
EOF
