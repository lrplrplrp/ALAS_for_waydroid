#!/bin/bash
# ALAS Waydroid 启动器
# 自动激活 pyenv、连接 ADB、启动 ALAS WebUI、打开 Chrome 独立窗口

set -e

# ===== 配置 =====
ALAS_DIR="$HOME/Games/AzurLaneAutoScript"
WAYDROID_IP="192.168.240.112"
ADB_PORT="5555"
WEBUI_PORT="22267"
PYENV_ENV="alas37"

# 检测 Chrome 可执行文件（优先级：chrome > chromium > chromium-browser > google-chrome-stable）
detect_chrome() {
    for cmd in google-chrome chromium chromium-browser google-chrome-stable firefox; do
        if command -v "$cmd" >/dev/null 2>&1; then
            echo "$cmd"
            return 0
        fi
    done
    # 在 snap 路径里找
    for snap in /snap/bin/chromium /var/lib/flatpak/exports/bin/com.google.Chrome; do
        if [ -x "$snap" ]; then
            echo "$snap"
            return 0
        fi
    done
    echo ""
    return 1
}

CHROME_BIN=$(detect_chrome)

# ===== 加载 pyenv =====
export PATH="$HOME/.pyenv/bin:$PATH"
eval "$(pyenv init -)"
eval "$(pyenv virtualenv-init -)"

# ===== 激活虚拟环境 =====
cd "$ALAS_DIR"
pyenv activate "$PYENV_ENV" 2>/dev/null || pyenv local "$PYENV_ENV"

echo "[1/5] Python 环境: $(python --version)"

# ===== 检查 Waydroid 容器状态 =====
if ! waydroid status 2>/dev/null | grep -q "Container:.*RUNNING"; then
    echo "[2/5] 启动 Waydroid 容器..."
    sudo systemctl start waydroid-container 2>/dev/null || sudo waydroid container start
    sleep 5
fi
echo "[2/5] Waydroid 容器运行中"

# ===== 连接 ADB =====
echo "[3/5] 连接 ADB..."
adb kill-server 2>/dev/null || true
adb start-server
adb connect "${WAYDROID_IP}:${ADB_PORT}"

# 等待设备就绪
for i in {1..10}; do
    if adb devices | grep -q "${WAYDROID_IP}:${ADB_PORT}.*device"; then
        echo "[3/5] ADB 已连接: ${WAYDROID_IP}:${ADB_PORT}"
        break
    fi
    echo "    等待设备就绪... ($i/10)"
    sleep 2
done

# ===== 设置分辨率（确保 1280x720）=====
adb -s "${WAYDROID_IP}:${ADB_PORT}" shell wm size 1280x720 2>/dev/null || true
adb -s "${WAYDROID_IP}:${ADB_PORT}" shell wm density 240 2>/dev/null || true

# ===== 启动 ALAS WebUI =====
echo "[4/5] 启动 ALAS WebUI: http://localhost:${WEBUI_PORT}"

# 后台启动 WebUI，记录 PID
python "$ALAS_DIR/gui.py" --port "$WEBUI_PORT" &
WEBUI_PID=$!

# 清理函数：退出时关闭 WebUI
cleanup() {
    echo ""
    echo "[清理] 停止 ALAS WebUI (PID: $WEBUI_PID)..."
    kill $WEBUI_PID 2>/dev/null || true
    wait $WEBUI_PID 2>/dev/null || true
    echo "已退出"
}
trap cleanup EXIT INT TERM

# ===== 等待 WebUI 就绪后打开 Chrome --app =====
echo "[5/5] 等待 WebUI 就绪..."
for i in {1..30}; do
    if curl -s "http://localhost:${WEBUI_PORT}" >/dev/null 2>&1; then
        echo "[5/5] WebUI 已就绪"
        break
    fi
    if [ $i -eq 30 ]; then
        echo "[5/5] WebUI 启动超时，请检查日志"
        break
    fi
    sleep 1
done

# 打开 Chrome --app 独立窗口
if [ -n "$CHROME_BIN" ]; then
    echo "[5/5] 打开独立窗口: $CHROME_BIN"
    case "$CHROME_BIN" in
        firefox)
            # Firefox 不支持 --app，用 --ssb 或新窗口替代
            "$CHROME_BIN" --ssb "http://localhost:${WEBUI_PORT}" --width=1280 --height=880 &
            ;;
        *)
            # Chrome/Chromium 用 --app 模式
            "$CHROME_BIN" --app="http://localhost:${WEBUI_PORT}" \
                --window-size=1280,880 \
                --disable-dev-tools \
                --no-first-run \
                --no-default-browser-check \
                >/dev/null 2>&1 &
            ;;
    esac
    CHROME_PID=$!
    echo "[5/5] Chrome 窗口已打开 (PID: $CHROME_PID)"

    # 等待 Chrome 窗口关闭，关闭后自动退出 WebUI
    wait $CHROME_PID 2>/dev/null || true
    echo "[5/5] Chrome 窗口已关闭，准备退出"
else
    echo "[5/5] 未检测到浏览器，请手动访问 http://localhost:${WEBUI_PORT}"
    echo "    按 Ctrl+C 退出"
    # 没有 Chrome 时，直接等待 WebUI 进程
    wait $WEBUI_PID
fi

echo "退出中..."
