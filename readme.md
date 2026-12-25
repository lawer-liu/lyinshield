# 律隐盾 v1.5.10 · 会员版

外壳式升级版本：内嵌 v1.5.9 脱敏引擎，外层集成**会员体系**与**批量还原**，与批量脱敏形成完整闭环。

## 版本亮点

| 能力 | 说明 |
|---|---|
| 会员体系 | 首次使用赠送 15 天全功能试用 → 到期锁定还原 → License Key 激活解锁 |
| 批量还原 | 一批脱敏的文件，传对应 .safe + 密码，一次全部还原，可打包 zip |
| 脱敏全免费 | 扫描 / 脱敏 / 下载脱敏稿永久免费（获客钩子） |
| 零知识不变 | 全部本地处理，SDK 只传设备指纹 + License Key，绝不碰文档数据 |
| 会员 UI | 顶部状态条 + 会员中心（状态 / 激活 / 定价） |

## 快速开始（开发模式）

```bash
# 1. 安装依赖
pip install flask requests cryptography python-docx openpyxl python-pptx

# 2. 启动激活服务器（终端 1）
cd activation-server
python app.py                # 端口 5100

# 3. 启动 v1.5.10（终端 2，会自动拉起内嵌引擎）
cd v1.5.10
python launcher.py           # 打开 http://127.0.0.1:5200
```

## 打包成 exe

```bash
cd v1.5.10
build.bat
# 产物: dist\律隐盾_v1.5.10.exe
```

首次运行 exe 会自动把内嵌引擎部署到 `~\.lyinshield\engine\`（只解压一次）。

## 目录结构

```
v1.5.10/
├── launcher.py                    # 启动器（引擎管理 + License 门禁 + 代理 + UI 服务）
├── license_check.py               # License SDK（设备指纹 / 试用 / 激活 / 验证）
├── batch_restore_blueprint.py     # 批量还原蓝图（含门禁钩子）
├── templates/
│   └── index.html                 # 完整 UI（脱敏 / 还原 / 批量还原 / 会员中心）
├── engine/
│   └── 律隐盾_engine_v1.5.9.exe   # 内嵌脱敏引擎
├── build.bat                      # PyInstaller 打包脚本
└── test_unlock.py                 # 激活解锁验证脚本
```

## 环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `LYS_ACTIVATE_SERVER` | `http://127.0.0.1:5100` | 激活服务器地址（生产改为部署地址） |
| `LYS_CONFIG_DIR` | `~/.lyinshield` | License 配置目录（测试用） |
| `LYS_MAIN_PORT` / `LYS_PORT` | `5000` / `5200` | 端口配置 |

## 修改指南

- **UI 文案 / 样式**：`templates/index.html`（顶部 `<style>` 与各面板）
- **定价**：`launcher.py` 的 `license_gate()` 里 `pricing` 字典 + `templates/index.html` 价格卡片
- **试用天数**：`license_check.py` 的 `TRIAL_DAYS`
- **激活服务器地址**：环境变量 `LYS_ACTIVATE_SERVER`
- **引擎**：替换 `engine/` 下的 exe 即可升级脱敏核心（版本标记自动触发重新部署）

## 已验证

- ✅ 脱敏（免费）代理：扫描 15 条检出
- ✅ 单份还原（会员）：成功还原
- ✅ 批量还原（会员）：2/2 + zip 打包
- ✅ 试用到期：还原 403 + `locked:true` + 定价提示
- ✅ 激活解锁：`active` + `can_restore=True` + 还原恢复 200
- ✅ BOM 兼容：Windows 记事本/PowerShell 写入的 license.json 可正常读取

## 下一步（生产落地）

1. 部署激活服务器到云（HTTPS + 域名），改 `LYS_ACTIVATE_SERVER`
2. 接入支付（微信/支付宝 → 自动发 License Key）
3. 正式发布 exe（分发渠道：落地页下载 + 法律社区推广）
