"""通过 v1.5.10 API 完成激活解锁验证"""
import requests, json

BASE = "http://127.0.0.1:5200"

# 1. 激活
print("=== 1. 激活 ===")
r = requests.post(f"{BASE}/api/license/activate", json={"key": "LYS-XON8-CY6J-I7VI-09LB"}, timeout=15)
d = r.json()
print(json.dumps(d, ensure_ascii=False, indent=2))

# 2. 状态
print("\n=== 2. 状态 ===")
r2 = requests.get(f"{BASE}/api/license/status", timeout=10)
d2 = r2.json()
print(f"status={d2['status']} | can_restore={d2['can_restore']} | {d2['describe']}")

# 3. 还原（应恢复可用）
print("\n=== 3. 还原（解锁后）===")
import os
out = os.path.expandvars(r"%USERPROFILE%\.openclaw-autoclaw\agents\auto-designer\workspace\律隐盾\test_data\batch_output")
f1 = os.path.join(out, "附件5-股权转让协议_redacted.docx")
safe = os.path.join(out, "batch_output.safe")
with open(f1, "rb") as fh, open(safe, "rb") as sh:
    r3 = requests.post(f"{BASE}/restore",
                       files={
                           "file": ("附件5_redacted.docx", fh,
                                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
                           "safe": ("out.safe", sh, "application/octet-stream"),
                       },
                       data={"password": "batchtest888"},
                       timeout=300)
print(f"HTTP {r3.status_code}")
d3 = r3.json()
if "restored" in d3:
    print(f"✅ 解锁成功，还原: {d3['restored']}")
elif d3.get("locked"):
    print(f"❌ 仍被锁定: {d3.get('describe')}")
else:
    print(json.dumps(d3, ensure_ascii=False))
