# home-golink

家庭局域网 `go/` 短链服务。在浏览器输入 `http://go/nas` 直接跳转到对应网址。

- 零第三方依赖：只用 Python 3 标准库 + SQLite
- 配合 `dnsmasq`，全家设备不用装任何东西
- 可选：配合 Tailscale MagicDNS，在外面也能用

## 工作原理

```
浏览器输入 go/google
  → DNS: 路由器转发给 dnsmasq，go = 服务器 IP
  → HTTP: GET /google 到服务器 80 端口
  → server.py 在 SQLite 中查到 https://www.google.com，返回 302 跳转
```

## 功能

- **跳转**：`go/名称`
- **子路径透传**：`go/gh` → `https://github.com`，那么 `go/gh/foo` → `https://github.com/foo`
- **快速创建**：访问不存在的 `go/新名字`，自动跳到创建页并预填名称
- **快速编辑**：`go/名称+`
- **管理后台**：`http://go/`，可以增删改查、搜索，有点击统计
- **API**：`GET/POST /api/links`、`DELETE /api/links/<slug>`

## 安装（macOS）

需要先装好 Homebrew 和 Python 3。

```bash
git clone https://github.com/wang3303/home-golink.git
cd home-golink
sudo ./install.sh                     # 自动检测局域网 IP
# 或：sudo LAN_IP=192.168.1.10 ./install.sh
```

脚本会做这几件事：
1. 把 `server.py` 注册为 `launchd` 系统服务，监听 80 端口，开机自启
2. 安装 `dnsmasq`，监听 53 端口，把 `go` 解析到本机，其余域名转发给 `1.1.1.1` / `8.8.8.8`
3. 在 macOS 防火墙中放行 Python 和 dnsmasq

只想先试用、不装成服务的话：

```bash
python3 server.py --port 8080         # 打开 http://localhost:8080/
```

## 路由器配置

1. **固定服务器 IP**：在路由器的 DHCP 设置里给服务器做 IP 预留
2. **设置局域网 DNS**：主 DNS 填服务器 IP；备用 DNS 可以填运营商的 DNS 或 `1.1.1.1`，服务器宕机时还能上网，但偶尔会导致 `go` 解析失败

> 第一次在浏览器里访问请输入完整的 `http://go/xxx`，否则浏览器可能把它当成搜索词。

## 在外面使用（Tailscale，可选）

```bash
tailscale set --hostname=go
```

MagicDNS 会把 `go` 解析到服务器的 Tailscale IP，在外面开着 Tailscale 也能用 `http://go/xxx`。

链接的目标地址：
- 服务器本机上的服务：写成 `http://go:端口`，在家和在外面都能打开
- 家里其他设备：在那台设备上也装 Tailscale，或者把服务器设成子网路由（`--advertise-routes`）

## AI Agent Skill（可选）

[`skills/golink/SKILL.md`](skills/golink/SKILL.md) 是一个 Agent Skill，装上后可以直接用自然语言让 AI 助手管理链接，比如「加一个 go/nas 到 http://go:5000」。

```bash
# Antigravity：链接到全局 skills 目录
mkdir -p ~/.gemini/config/skills
ln -s "$(pwd)/skills/golink" ~/.gemini/config/skills/golink
```

如果本机解析不了 `go`，设置环境变量 `GOLINK_URL=http://<服务器IP>`。

## 维护

```bash
tail -f golink.log                                 # 查看日志
sudo launchctl kickstart -k system/com.home.golink # 重启服务
dig @<服务器IP> go +short                          # 验证 DNS
```

链接数据保存在 `golinks.db`，备份时复制这个文件就行。
