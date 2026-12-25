"""
律隐盾 · 客户端 License SDK
============================
桌面版接入会员体系的客户端库。负责：
  1. 设备指纹采集（唯一且稳定，用于绑定 License）
  2. 激活（输入 License Key → 获取签名 Token）
  3. 本地缓存 Token（激活后离线可用）
  4. 验证（启动时 / 还原前校验 Token 有效性与是否过期）
  5. 试用管理（首次使用赠送 15 天全功能试用）

集成方式（加入主程序）：
    from license_check import LicenseManager

    lic = LicenseManager(server_url="https://your-server.com")
    if not lic.is_active():
        # 引导用户输入 License Key 或提示购买
        lic.activate(key)
    if lic.is_trial_expired() and not lic.is_active():
        # 锁定还原功能
        ...

零知识承诺不变：本模块只传输设备指纹 + License Key，绝不传输文档数据。
"""

import os
import json
import time
import base64
import hashlib
import platform
import subprocess
import datetime

import requests

# ============================================================
# 配置
# ============================================================

CONFIG_DIR = os.environ.get("LYS_CONFIG_DIR", os.path.join(os.path.expanduser("~"), ".lyinshield"))
CONFIG_FILE = os.path.join(CONFIG_DIR, "license.json")

# 试用期（天）
TRIAL_DAYS = 15
# 离线宽限期（天）：激活后服务器不可达时，允许继续使用的天数
OFFLINE_GRACE_DAYS = 7
# 请求超时（秒）
TIMEOUT = 10


# ============================================================
# 设备指纹
# ============================================================

def get_device_id() -> str:
    """
    采集设备指纹，返回稳定的设备 ID。
    组合: 主机名 + 系统信息 + 机器 GUID（Windows）/ MAC（其他）。
    结果做 SHA-256 哈希，避免明文暴露硬件信息。
    """
    parts = [platform.node(), platform.system(), platform.machine()]

    # Windows: 读机器 GUID
    if platform.system() == "Windows":
        try:
            r = subprocess.run(
                ["reg", "query", "HKLM\\SOFTWARE\\Microsoft\\Cryptography",
                 "/v", "MachineGuid"],
                capture_output=True, text=True, timeout=5)
            for line in r.stdout.splitlines():
                if "MachineGuid" in line:
                    parts.append(line.split()[-1])
                    break
        except Exception:
            pass
    else:
        # Linux/macOS: 读 /etc/machine-id 或 MAC 地址
        for p in ["/etc/machine-id", "/var/lib/dbus/machine-id"]:
            try:
                with open(p) as f:
                    parts.append(f.read().strip())
                    break
            except Exception:
                pass

    raw = "|".join(parts)
    return "DEV-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24].upper()


def _parse_iso(ts: str) -> float:
    """把 ISO 时间字符串转成时间戳；失败返回 0"""
    try:
        return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except Exception:
        try:
            return float(ts)
        except Exception:
            return 0


# ============================================================
# License 管理器
# ============================================================

class LicenseManager:
    def __init__(self, server_url: str):
        self.server_url = server_url.rstrip("/")
        self.device_id = get_device_id()
        self._config = self._load_config()

    # ---------- 配置读写 ----------

    def _load_config(self) -> dict:
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8-sig") as f:
                return json.load(f)
        except Exception:
            return {}

    def _save_config(self):
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(self._config, f, ensure_ascii=False, indent=2)

    # ---------- 状态查询 ----------

    def get_status(self) -> str:
        """
        返回当前状态：
          "trial"      — 试用期内（全功能）
          "trial_expired" — 试用到期且未激活
          "active"     — 已激活（会员）
          "expired"    — 会员已到期
        """
        now = time.time()

        # 已激活？
        token = self._config.get("token")
        expires = self._config.get("expires_at")
        if token and expires:
            if time.time() < _parse_iso(expires):
                return "active"
            return "expired"

        # 试用？
        trial_until = self._config.get("trial_until")
        if trial_until:
            if now < float(trial_until):
                return "trial"
            return "trial_expired"

        # 首次使用：启动试用
        self._config["trial_until"] = str(now + TRIAL_DAYS * 86400)
        self._config["trial_started"] = str(now)
        self._save_config()
        return "trial"

    def is_active(self) -> bool:
        return self.get_status() == "active"

    def can_restore(self) -> bool:
        """还原功能是否可用（试用期内或已激活）"""
        s = self.get_status()
        return s in ("trial", "active")

    def trial_days_left(self) -> int:
        """试用剩余天数"""
        t = self._config.get("trial_until")
        if not t:
            return TRIAL_DAYS
        return max(0, int((float(t) - time.time()) / 86400))

    # ---------- 激活 ----------

    def activate(self, license_key: str) -> dict:
        """
        用 License Key 激活。
        成功返回 {"ok": True, "expires_at": ...}
        失败返回 {"ok": False, "error": ...}
        """
        key = license_key.strip().upper()
        if not key:
            return {"ok": False, "error": "请输入 License Key"}

        try:
            r = requests.post(
                f"{self.server_url}/api/activate",
                json={"device_id": self.device_id, "license_key": key},
                timeout=TIMEOUT,
            )
            data = r.json()
        except Exception as e:
            return {"ok": False, "error": f"无法连接激活服务器: {e}"}

        if not data.get("ok"):
            return {"ok": False, "error": data.get("error", "激活失败")}

        # 保存激活状态
        self._config["token"] = data.get("activation_token", "")
        self._config["expires_at"] = data.get("expires_at", "")
        self._config["plan"] = data.get("plan", "")
        self._config["activated_at"] = str(time.time())
        self._save_config()

        return {"ok": True, "expires_at": data.get("expires_at", ""),
                "plan": data.get("plan", "")}

    # ---------- 验证（还原前调用） ----------

    def verify(self) -> dict:
        """
        验证当前 Token 是否有效。
        网络可用时请求服务器校验；服务器不可达时走离线宽限。
        返回 {"ok": True} 或 {"ok": False, "error": ...}
        """
        token = self._config.get("token")
        if not token:
            return {"ok": False, "error": "未激活"}

        try:
            r = requests.post(
                f"{self.server_url}/api/verify",
                json={"activation_token": token},
                timeout=TIMEOUT,
            )
            data = r.json()
            if data.get("valid"):
                return {"ok": True}
            return {"ok": False, "error": data.get("reason", "令牌无效")}
        except Exception:
            # 服务器不可达 → 本地离线校验（宽限期）
            expires = self._config.get("expires_at")
            if expires and time.time() < _parse_iso(expires):
                return {"ok": True, "offline": True}
            return {"ok": False, "error": "无法连接服务器且会员已到期"}

    # ---------- 状态文本（UI 展示用） ----------

    def describe(self) -> str:
        s = self.get_status()
        if s == "active":
            days = max(0, int((_parse_iso(self._config.get("expires_at", "0")) - time.time()) / 86400))
            return f"✅ 会员生效中 · 剩余 {days} 天"
        if s == "trial":
            return f"🎁 免费试用中 · 剩余 {self.trial_days_left()} 天"
        if s == "expired":
            return "⏰ 会员已到期，还原功能已锁定"
        return "🔒 试用已结束，请购买会员解锁还原功能"


# ============================================================
# 便捷入口
# ============================================================

def main():
    """命令行自检工具"""
    import argparse

    parser = argparse.ArgumentParser(description="律隐盾 License 客户端自检")
    parser.add_argument("--server", default="http://127.0.0.1:5100",
                        help="激活服务器地址")
    parser.add_argument("--status", action="store_true", help="查看状态")
    parser.add_argument("--activate", metavar="KEY", help="激活（输入 License Key）")
    parser.add_argument("--verify", action="store_true", help="验证 Token")
    parser.add_argument("--device-id", action="store_true", help="显示设备指纹")
    args = parser.parse_args()

    lic = LicenseManager(args.server)
    print(f"设备 ID: {lic.device_id}")
    print(f"配置目录: {CONFIG_FILE}")

    if args.device_id:
        return

    print(f"状态: {lic.describe()}")

    if args.activate:
        r = lic.activate(args.activate)
        print(f"激活结果: {r}")
        return

    if args.verify:
        r = lic.verify()
        print(f"验证结果: {r}")


if __name__ == "__main__":
    main()
