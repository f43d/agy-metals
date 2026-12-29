#!/usr/bin/env bash
# Antigravity Remote Agents (Cloud Linux) 一次性環境初始化腳本（agy-metals）
# 由 .agents/environment.json 自動呼叫；無需 root 權限，冪等可重跑。
set -euo pipefail

echo "[setup] 1/4 檢查 uv ..."
if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi
export PATH="$HOME/.local/bin:$PATH"
uv --version

echo "[setup] 2/4 檢查 Noto Sans CJK TC 中文字體 ..."
FONT_DIR="$HOME/.local/share/fonts"
mkdir -p "$FONT_DIR"
BASE_FONT_URL="https://cdn.jsdelivr.net/gh/notofonts/noto-cjk@main/Sans/OTF/TraditionalChinese"
for f in NotoSansCJKtc-Regular.otf NotoSansCJKtc-Bold.otf; do
  if [ ! -f "$FONT_DIR/$f" ]; then
    curl -fsSL "$BASE_FONT_URL/$f" -o "$FONT_DIR/$f"
  fi
done
if command -v fc-cache >/dev/null 2>&1; then
  fc-cache -f "$FONT_DIR" || true
fi

echo "[setup] 3/4 檢查 Chromium（供 build_metals_report.py 輸出 A4 PDF）..."
if ! command -v chromium >/dev/null 2>&1 && ! command -v google-chrome >/dev/null 2>&1 && [ -z "${CHROME_BIN:-}" ]; then
  if [ ! -d "$HOME/.cache/ms-playwright" ] || [ -z "$(ls -A "$HOME/.cache/ms-playwright" 2>/dev/null || true)" ]; then
    uv run --python 3.12 --with playwright python -m playwright install chromium || true
  fi
fi

echo "[setup] 4/4 預熱貴金屬一手數據擷取 Python 依賴快取 ..."
uv run --python 3.12 \
  --with yfinance \
  --with requests \
  --with curl_cffi \
  --with akshare \
  --with xlrd \
  --with openpyxl \
  --with pypdfium2 \
  --with pillow \
  python -c "import yfinance, requests, curl_cffi, akshare, xlrd, openpyxl, pypdfium2, PIL; print('[OK] Metals Python deps ready')"

echo "[setup] 完成！agy-metals 雲端環境已就緒。"
