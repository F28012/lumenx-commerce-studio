# LumenX 账号登录与内网穿透部署（Cloudflare Tunnel）

本方案面向 **本机/局域网先验证公网登录**：通过单一 HTTPS 同源入口（`cloudflared` → `src.lumenx_server`）同时托管静态前端、API、媒体与账号认证，保证 `__Host-lumenx_session` Secure Cookie 在所有浏览器中开箱即用。

## 1. 一键启动带账号登录的单源服务

在仓库根目录 PowerShell 运行：

```powershell
.\scripts\start_tunnel_server.ps1 -Build
```

- 首次运行会提示设置管理员账号（默认 `admin`，密码至少 8 位），并以 `scrypt` 哈希保存在 `$env:USERPROFILE\.lumenx-web\auth_users.json`。
- 静态前端会构建到 `./static/`（同源模式，不写死 `localhost:17177`）。
- 后端默认监听回环地址 `127.0.0.1:17188`，不冲突于开发端口 `17177`。

## 2. 启动 Cloudflare Tunnel 生成公网 HTTPS 网址

另开一个 PowerShell 窗口执行：

```powershell
cloudflared tunnel --url http://127.0.0.1:17188
```

终端会输出一个类似 `https://xxxx-xxxx.trycloudflare.com` 的 HTTPS 域名。直接发给对方打开即可看到 **账号 + 密码登录界面**。

> 注意：每次重启临时 `trycloudflare.com` 隧道会分配新域名；长期固定域名请使用 Cloudflare 命名隧道（Named Tunnel）或自有服务器 + Nginx HTTPS（见 [headless.md](headless.md)）。

## 3. 账号管理（管理员建号）

- **网页端（推荐）**：管理员登录后，点击左侧栏底部账号卡片 → **账号管理**，支持：
  - 新建成员或管理员账号
  - 重置密码（自动踢掉该账号旧会话）
  - 启用 / 禁用账号（禁用后立即失效）
  - 删除账号（系统禁止删除自己或最后一个可用管理员）
- **成员自助**：登录后可点击左侧栏底部账号卡片 → **修改密码**、**退出登录**。
- **命令行兜底**：
  ```powershell
  .\.venv\Scripts\python.exe -m src.utils.user_accounts --data-dir "$env:USERPROFILE\.lumenx-web" list
  .\.venv\Scripts\python.exe -m src.utils.user_accounts --data-dir "$env:USERPROFILE\.lumenx-web" create --username alice --display-name "Alice" --role member
  .\.venv\Scripts\python.exe -m src.utils.user_accounts --data-dir "$env:USERPROFILE\.lumenx-web" reset-password --username alice
  ```

## 4. 本地 ComfyUI 与模型配置

- 该模式的数据根是独立的 `$env:USERPROFILE\.lumenx-web`，首次登录后请在 **设置** 页面按需填入云端 API Key；
- 如需让公网登录的用户同时使用本机 RTX 5060 Ti ComfyUI，确保 ComfyUI Desktop 正在本机运行（默认 `http://127.0.0.1:8188`），或在 `$env:USERPROFILE\.lumenx-web\config.json` 中显式配置 `COMFYUI_BASE_URL`。

## 5. 安全边界说明

- 默认采用 **共享工作区**（所有登录账号看到同一套项目与素材，兼容单写者存储），因此只建议把账号发给可信协作者。
- 密码采用 Python 标准库 `scrypt` 随机盐哈希存储，接口永不返回哈希；登录失败连续 10 次 / 5 分钟触发 `429` 限流。
- 本机局域网纯 HTTP 测试如无 HTTPS，可临时设 `LUMENX_ACCESS_COOKIE_SECURE=false`，公网隧道/生产环境必须保持 `true`。
