"""
律隐盾 v1.5.10 · 启动器
========================
外壳式升级：内嵌 v1.5.9 引擎（脱敏/还原核心），外层提供：

  · 会员体系（15 天免费试用 → 到期锁定还原 → License Key 激活）
  · 批量还原（与批量脱敏闭环）
  · 完整 UI（脱敏 / 还原 / 批量还原 / 会员中心）

运行方式：
  python launcher.py            # 开发模式
  python launcher.py --no-browser

打包方式（PyInstaller）：
  pyinstaller -F -w --add-data "engine;engine" --add-data "templates;templates" \
      --add-data "license_check.py;." --add-data "batch_restore_blueprint.py;." launcher.py
"""

import os
import sys
import time
import threading
import subprocess
import webbrowser
import platform
import tempfile

# 确保能导入同目录模块（某些环境下脚本目录不在 sys.path）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# ------------------------------------------------------------
# 路径处理（兼容 PyInstaller 打包后的 _MEIPASS）
# ------------------------------------------------------------
def app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

def resource_path(rel: str) -> str:
    """资源文件路径：打包后从 _MEIPASS 读取"""
    base = getattr(sys, "_MEIPASS", app_dir())
    return os.path.join(base, rel)

# ------------------------------------------------------------
# 引擎管理（内嵌 v1.5.9 exe）
# ------------------------------------------------------------
ENGINE_DIR = os.path.join(os.path.expanduser("~"), ".lyinshield", "engine")
ENGINE_EXE_NAME = "律隐盾_engine.exe"
ENGINE_PORT = 5000
UI_PORT = 5200

def ensure_engine() -> str:
    """
    把内嵌引擎 exe 部署到 ~/.lyinshield/engine/ 并返回路径。
    引擎只解压一次，后续直接复用（体积大，避免每次启动复制）。
    """
    src = resource_path(os.path.join("engine", "律隐盾_engine_v1.5.9.exe"))
    dst = os.path.join(ENGINE_DIR, ENGINE_EXE_NAME)

    if not os.path.exists(src):
        raise FileNotFoundError(f"内嵌引擎缺失: {src}")

    # 版本标记：只有源文件更新（大小/时间变化）才重新部署
    marker = dst + ".ver"
    src_size = os.path.getsize(src)
    deployed = ""
    if os.path.exists(marker):
        with open(marker, "r", encoding="utf-8") as f:
            deployed = f.read().strip()

    if not os.path.exists(dst) or deployed != str(src_size):
        os.makedirs(ENGINE_DIR, exist_ok=True)
        with open(src, "rb") as fin, open(dst, "wb") as fout:
            fout.write(fin.read())
        with open(marker, "w", encoding="utf-8") as f:
            f.write(str(src_size))

    return dst


def engine_alive() -> bool:
    """检查引擎是否在运行"""
    try:
        import requests
        r = requests.get(f"http://127.0.0.1:{ENGINE_PORT}/", timeout=2)
        return r.status_code == 200
    except Exception:
        return False


def start_engine():
    """启动内嵌引擎（独立进程）"""
    exe = ensure_engine()
    if engine_alive():
        print(f"引擎已在运行 (port {ENGINE_PORT})")
        return

    # 用 subprocess.Popen 启动，进程独立于本启动器
    kwargs = {}
    if platform.system() == "Windows":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

    proc = subprocess.Popen(
        [exe],
        cwd=ENGINE_DIR,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        **kwargs,
    )
    print(f"引擎启动中 PID={proc.pid} ...")

    # 等待引擎就绪（最多 30 秒）
    import requests
    for i in range(60):
        try:
            r = requests.get(f"http://127.0.0.1:{ENGINE_PORT}/", timeout=2)
            if r.status_code == 200:
                print(f"引擎就绪 (port {ENGINE_PORT})")
                return
        except Exception:
            pass
        time.sleep(0.5)
    raise RuntimeError("引擎启动超时")


# ------------------------------------------------------------
# Flask 应用
# ------------------------------------------------------------
from flask import Flask, request, jsonify, send_file, Response
import requests as http_requests

# License SDK
from license_check import LicenseManager

# 批量还原蓝图（带门禁注入）
from batch_restore_blueprint import batch_restore_bp, set_license_gate

# 激活服务器地址（v1.5.10 默认本机；生产环境改为部署地址）
ACTIVATE_SERVER = os.environ.get("LYS_ACTIVATE_SERVER", "https://lys.lawyer666.top")

app = Flask(__name__)
app.register_blueprint(batch_restore_bp)

lic = LicenseManager(server_url=ACTIVATE_SERVER)
ENGINE_BASE = f"http://127.0.0.1:{ENGINE_PORT}"


# ---------- 还原门禁中间件 ----------
def license_gate():
    """还原操作门禁：试用内或会员可用，否则返回付费提示"""
    if lic.can_restore():
        return None
    return jsonify({
        "error": "还原功能需要会员",
        "locked": True,
        "status": lic.get_status(),
        "describe": lic.describe(),
        "pricing": {"monthly": 9.9, "half_year": 45, "yearly": 79},
        "tip": "购买会员或输入 License Key 解锁还原功能",
    }), 403

# 注入门禁到批量还原蓝图
set_license_gate(license_gate)


# ---------- 页面 ----------
@app.route("/")
def index():
    tpl = resource_path(os.path.join("templates", "index.html"))
    with open(tpl, "r", encoding="utf-8") as f:
        return f.read()


# ---------- License 接口 ----------
@app.route("/api/license/status")
def license_status():
    return jsonify({
        "status": lic.get_status(),
        "describe": lic.describe(),
        "can_restore": lic.can_restore(),
        "trial_days_left": lic.trial_days_left(),
        "server": ACTIVATE_SERVER,
    })


@app.route("/api/license/activate", methods=["POST"])
def license_activate():
    data = request.get_json(silent=True) or {}
    key = data.get("key", "")
    r = lic.activate(key)
    return jsonify(r)


@app.route("/api/license/verify")
def license_verify():
    r = lic.verify()
    return jsonify(r)


# ---------- 还原门禁中间件 ----------
def license_gate():
    """还原操作门禁：试用内或会员可用，否则返回付费提示"""
    if lic.can_restore():
        return None
    return jsonify({
        "error": "还原功能需要会员",
        "locked": True,
        "status": lic.get_status(),
        "describe": lic.describe(),
        "pricing": {"monthly": 9.9, "half_year": 45, "yearly": 79},
        "tip": "购买会员或输入 License Key 解锁还原功能",
    }), 403


# ---------- 代理：脱敏（免费） ----------
@app.route("/scan", methods=["POST"])
def proxy_scan():
    try:
        files = {k: (v.filename, v.read(), v.mimetype) for k, v in request.files.items()}
        r = http_requests.post(f"{ENGINE_BASE}/scan", files=files,
                               data=request.form, timeout=180)
        return Response(r.content, r.status_code,
                        content_type=r.headers.get("Content-Type", "application/json"))
    except Exception as e:
        return jsonify({"error": f"引擎连接失败: {e}"}), 502


@app.route("/scan_batch", methods=["POST"])
def proxy_scan_batch():
    try:
        files = {k: (v.filename, v.read(), v.mimetype) for k, v in request.files.items()}
        r = http_requests.post(f"{ENGINE_BASE}/scan_batch", files=files,
                               data=request.form, timeout=300)
        return Response(r.content, r.status_code,
                        content_type=r.headers.get("Content-Type", "application/json"))
    except Exception as e:
        return jsonify({"error": f"引擎连接失败: {e}"}), 502


@app.route("/desensitize", methods=["POST"])
def proxy_desensitize():
    try:
        files = {k: (v.filename, v.read(), v.mimetype) for k, v in request.files.items()}
        r = http_requests.post(f"{ENGINE_BASE}/desensitize", files=files,
                               data=request.form, timeout=300)
        return Response(r.content, r.status_code,
                        content_type=r.headers.get("Content-Type", "application/json"))
    except Exception as e:
        return jsonify({"error": f"引擎连接失败: {e}"}), 502


@app.route("/desensitize_batch", methods=["POST"])
def proxy_desensitize_batch():
    try:
        files = {k: (v.filename, v.read(), v.mimetype) for k, v in request.files.items()}
        r = http_requests.post(f"{ENGINE_BASE}/desensitize_batch", files=files,
                               data=request.form, timeout=600)
        return Response(r.content, r.status_code,
                        content_type=r.headers.get("Content-Type", "application/json"))
    except Exception as e:
        return jsonify({"error": f"引擎连接失败: {e}"}), 502


# ---------- 代理：还原（会员门禁） ----------
@app.route("/restore", methods=["POST"])
def proxy_restore():
    gate = license_gate()
    if gate:
        return gate
    try:
        files = {k: (v.filename, v.read(), v.mimetype) for k, v in request.files.items()}
        r = http_requests.post(f"{ENGINE_BASE}/restore", files=files,
                               data=request.form, timeout=300)
        return Response(r.content, r.status_code,
                        content_type=r.headers.get("Content-Type", "application/json"))
    except Exception as e:
        return jsonify({"error": f"引擎连接失败: {e}"}), 502


# ---------- 批量还原（蓝图已注册，门禁已注入） ----------


# ---------- 代理：下载 ----------
@app.route("/download/<path:fname>", methods=["GET"])
def proxy_download(fname):
    try:
        r = http_requests.get(f"{ENGINE_BASE}/download/{fname}", timeout=300)
        if r.status_code != 200:
            return jsonify({"error": f"下载失败 HTTP {r.status_code}"}), r.status_code
        return send_file(
            __import__("io").BytesIO(r.content),
            as_attachment=True,
            download_name=fname,
        )
    except Exception as e:
        return jsonify({"error": f"引擎连接失败: {e}"}), 502


# ---------- 健康检查 ----------
@app.route("/api/health")
def health():
    return jsonify({
        "version": "1.5.10",
        "engine_alive": engine_alive(),
        "engine_port": ENGINE_PORT,
        "license": lic.get_status(),
        "activate_server": ACTIVATE_SERVER,
    })


# ------------------------------------------------------------
# 入口
# ------------------------------------------------------------
def main():
    import argparse
    parser = argparse.ArgumentParser(description="律隐盾 v1.5.10")
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    parser.add_argument("--port", type=int, default=UI_PORT)
    args = parser.parse_args()

    print("=" * 60)
    print("  律隐盾 v1.5.10 · 本地零知识脱敏")
    print("  会员体系 + 批量还原 已集成")
    print(f"  界面地址: http://127.0.0.1:{args.port}/")
    print(f"  激活服务器: {ACTIVATE_SERVER}")
    print("=" * 60)

    # 启动引擎
    start_engine()

    # 打开浏览器
    if not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{args.port}/")).start()

    # 启动 UI 服务
    app.run(host="127.0.0.1", port=args.port, debug=False)


if __name__ == "__main__":
    main()
