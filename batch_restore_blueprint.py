"""
律隐盾 · 批量还原 Flask 蓝图
==============================
提供 POST /restore_batch 端点：
  接收 N 份脱敏稿（*_redacted.docx/xlsx/pptx）+ 1 份 .safe 映射包 + 密码
  一次性还原全部文件，返回每份还原稿的下载链接，并可打包 zip 下载。

集成方式（加入主程序 app.py）：
    from batch_restore_blueprint import batch_restore_bp
    app.register_blueprint(batch_restore_bp)

依赖：requests（用于调用主程序 /restore 端点）
本实现采用"调用主程序已验证的 /restore 端点"策略，保证还原逻辑与单份还原完全一致。
"""

import io
import os
import json
import zipfile
import time

import requests

from flask import Blueprint, request, jsonify, send_file

batch_restore_bp = Blueprint("batch_restore", __name__)

# 门禁钩子：由宿主程序注入（如 launcher 注入 License 检查）
# 返回 None 表示放行；返回 (jsonify_response, status_code) 表示拦截
license_gate_hook = None


def set_license_gate(fn):
    """注入还原门禁函数 fn() -> None | (response, status_code)"""
    global license_gate_hook
    license_gate_hook = fn

# 允许的脱敏稿扩展名
ALLOWED_EXTS = {".docx", ".xlsx", ".pptx"}
# 单文件还原超时（秒）
RESTORE_TIMEOUT = 300

# zip 内存缓存（{zip_name: bytes}）
_zip_cache = {}


def _call_single_restore(file_bytes, file_name, safe_bytes, safe_name, password, server_base):
    """
    调用主程序 /restore 端点还原单个文件。
    返回 (是否成功, 还原后的文件名, 还原后字节数, 错误信息)
    """
    try:
        r = requests.post(
            f"{server_base}/restore",
            files={
                "file": (file_name, io.BytesIO(file_bytes),
                         "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
                "safe": (safe_name, io.BytesIO(safe_bytes), "application/octet-stream"),
            },
            data={"password": password},
            timeout=RESTORE_TIMEOUT,
        )
        data = r.json()
        if "error" in data:
            return False, None, 0, data["error"]
        restored_name = data.get("restored", "")
        if not restored_name:
            return False, None, 0, "服务器未返回还原文件名"

        # 下载还原稿
        dl = requests.get(f"{server_base}/download/{restored_name}", timeout=RESTORE_TIMEOUT)
        if dl.status_code != 200:
            return False, None, 0, f"还原稿下载失败 (HTTP {dl.status_code})"

        return True, restored_name, len(dl.content), ""
    except Exception as e:
        return False, None, 0, str(e)


@batch_restore_bp.route("/restore_batch", methods=["POST"])
def restore_batch():
    """
    批量还原。
    请求（multipart/form-data）：
        files[]   : N 份脱敏稿（字段名 files，可重复）
        safe      : 1 份 .safe 映射包
        password  : 还原密码
        server    : （可选）主程序地址，默认 http://127.0.0.1:5000
        zip       : （可选）"1" 时打包 zip 返回
    响应：
        ok=true 时返回 { files: [{name, restored_name, size}], zip_name? }
        ok=false 时返回 { error }
    """
    files = request.files.getlist("files")
    safe_file = request.files.get("safe")
    password = request.form.get("password", "")
    server_base = request.form.get("server", "http://127.0.0.1:5000").rstrip("/")
    want_zip = request.form.get("zip", "0") == "1"

    # ---- 门禁检查（宿主注入） ----
    if license_gate_hook is not None:
        gate = license_gate_hook()
        if gate is not None:
            return gate

    # ---- 参数校验 ----
    if not files:
        return jsonify({"ok": False, "error": "请至少上传 1 份脱敏稿"}), 400
    if not safe_file or not safe_file.filename:
        return jsonify({"ok": False, "error": "请上传 .safe 映射包"}), 400
    if not safe_file.filename.endswith(".safe"):
        return jsonify({"ok": False, "error": "映射包必须是 .safe 文件"}), 400
    if not password:
        return jsonify({"ok": False, "error": "请输入还原密码"}), 400

    bad_exts = [f.filename for f in files
                if not f.filename.lower().endswith(tuple(ALLOWED_EXTS))]
    if bad_exts:
        return jsonify({"ok": False,
                        "error": f"不支持的脱敏稿格式: {', '.join(bad_exts)}（仅支持 .docx/.xlsx/.pptx）"}), 400

    # ---- 逐个还原 ----
    safe_bytes = safe_file.read()
    safe_name = safe_file.filename

    results = []
    failed = []
    total = len(files)

    for i, f in enumerate(files):
        fname = f.filename
        fbytes = f.read()
        ok, restored_name, size, err = _call_single_restore(
            fbytes, fname, safe_bytes, safe_name, password, server_base
        )
        if ok:
            results.append({"name": fname, "restored_name": restored_name, "size": size})
        else:
            failed.append({"name": fname, "error": err})

    # ---- 打包 zip（可选） ----
    zip_name = None
    if want_zip and results:
        zip_name = f"restored_batch_{int(time.time())}.zip"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for r in results:
                dl = requests.get(f"{server_base}/download/{r['restored_name']}",
                                  timeout=RESTORE_TIMEOUT)
                if dl.status_code == 200:
                    zf.writestr(r["restored_name"], dl.content)
        buf.seek(0)
        _zip_cache[zip_name] = buf.getvalue()

    return jsonify({
        "ok": True,
        "total": total,
        "success": len(results),
        "failed": len(failed),
        "files": results,
        "failures": failed,
        "zip": zip_name,
    })


@batch_restore_bp.route("/download_zip/<zip_name>", methods=["GET"])
def download_zip(zip_name):
    """下载批量还原打包的 zip"""
    if zip_name not in _zip_cache:
        return jsonify({"ok": False, "error": "zip 不存在或已过期"}), 404
    return send_file(
        io.BytesIO(_zip_cache[zip_name]),
        mimetype="application/zip",
        as_attachment=True,
        download_name=zip_name,
    )
