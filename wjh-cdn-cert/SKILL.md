---
name: wjh-cdn-cert
description: 维护 wangjinghong.com 和 www.wangjinghong.com 的 HTTPS 证书。用于核实阿里云 CDN 到期邮件、排查 Certbot 自动续期、检查 ECS 实例角色权限、同步新证书、验证公网和回退。仅适用这两个站点域名。
---

# 个人站 HTTPS 证书维护

访客连接的是阿里云 CDN。CDN 再用 HTTPS 访问 ECS 的 Nginx。两段连接各自加载证书。ECS 上的 Certbot 自动签发覆盖两个域名的 Let's Encrypt 证书，独立的 `wjh-cdn-renew.timer` 每 6 小时检查一次并在开机后补查。同步由 ECS 执行，个人电脑关机不影响运行。

先区分用户要查状态、修复同步还是更换授权。收到邮件时先只读核查，按现有授权执行写操作。公开材料中不出现私钥、AccessKey、临时令牌、账号 UID、实例 ID 或 SSH 连接信息。不要把私钥复制到个人电脑，禁止把密钥粘进聊天或传入命令行。

## 1. 从站外确认访客看到的证书

在本 skill 目录运行下列脚本。它使用系统受信 CA 和各自的 SNI，检查本机能解析到的公网地址，跳过代理 fake-IP，使用 HEAD 且不跟随重定向。输出有效期为北京时间。

```sh
python3 scripts/check_public.py
```

通过条件为两域指纹相同、链和主机名有效、出现 CDN 响应头、裸域 301 跳到 www、www 返回 200。检查通过仍须比较到期时间。无公网地址时换可信 DNS 或从另一网络核验，单个网络的结果不能代表全球。若证书过期导致握手失败，用下面的控制面查询取证，勿关闭 TLS 校验后宣称通过。

## 2. 在目标 ECS 上只读对照

从站主已授权的部署环境或 ceilf6 的 `deploy/README.md` 查找 SSH 入口。核对主机指纹、上海地域及实际实例，使用现有密钥和必要的管理员权限。没有权限时先完成公网检查，再按[授权和恢复说明](references/access-recovery.md)申请缺少的访问。以下命令在 ECS 执行。

```sh
systemctl list-timers --all --no-pager | grep -E 'certbot|wjh-cdn-renew'
systemctl is-enabled snap.certbot.renew.timer wjh-cdn-renew.timer wjh-imds-guard.service
systemctl is-active snap.certbot.renew.timer wjh-cdn-renew.timer wjh-imds-guard.service
systemctl show wjh-cdn-renew.service -p Result -p ExecMainExitTimestamp -p ActiveState
journalctl -u wjh-cdn-renew.service -n 35 --no-pager -o cat
journalctl -u snap.certbot.renew.service -n 15 --no-pager -o cat
test ! -e /etc/wjh-cdn-renew.paused || echo PAUSED
openssl x509 -in /etc/letsencrypt/live/wangjinghong.com/fullchain.pem \
  -noout -dates -issuer -ext subjectAltName -sha256 -fingerprint
for host in wangjinghong.com www.wangjinghong.com; do
  openssl s_client -connect 127.0.0.1:443 -servername "$host" </dev/null 2>/dev/null |
    openssl x509 -noout -dates -sha256 -fingerprint
done
python3 -IB /usr/local/lib/wjh-cdn-renew/cdn_api.py
python3 -IB /usr/local/lib/wjh-cdn-renew --check
```

- 分别记录源站文件、Nginx 实际加载、CDN 控制面、访客 TLS 的指纹或有效期。控制面摘要含证书 ID，留在私有环境。两域的 CertType 和 CertName 可以不同，核对实际叶证书指纹。
- `--check` 仅做预检，不会写 CDN。输出 `would change` 表示需要同步。服务是 oneshot，运行结束后 inactive 正常，结合 Result、最近日志、timer 下次时间判断。已暂停时先了解回退原因。
- 邮件日期早于两个公网证书且三处均已更新时，报告旧证书提醒，无需再申请。若源站也快到期，先看 Certbot 日志和域名验证。经授权可用 `certbot renew --cert-name wangjinghong.com --dry-run` 模拟，此命令可能临时修改并重载 Nginx。到期需续签时运行同一命令去掉 `--dry-run`，再对比磁盘和 Nginx。避免强制重复签发。

## 3. 同步及验收

源站证书正确、两域归属明确、未暂停，且用户已授权维护时执行。保持 HTTPS 开启。遇到未知证书、覆盖较新证书、权限不足、已过期或预检异常，先看[故障分流与回退](references/access-recovery.md)。

```sh
systemctl start wjh-cdn-renew.service
systemctl show wjh-cdn-renew.service -p Result -p ExecMainStatus
journalctl -u wjh-cdn-renew.service -n 30 --no-pager -o cat
python3 -IB /usr/local/lib/wjh-cdn-renew/cdn_api.py
systemctl list-timers --all wjh-cdn-renew.timer
```

一次任务最多等待约 10 分钟每域名传播。首次通常先上传裸域完整链，再将 www 绑定同一证书。超时或单域失败先回读两个域名，不要循环上传。控制面和公网一致后再运行一次，日志应为两个 `no change` 和 `OK: both CDN bindings verified`。若 timer 意外停用，先排除人为暂停，得到恢复授权后再 `systemctl enable --now wjh-cdn-renew.timer`。

从 ECS 的 openssl 输出取本次叶证书 SHA-256，去除等号及左侧标签，保留冒号也可以。在站外运行下列命令。

```sh
python3 scripts/check_public.py --sha256 "${EXPECTED_SHA256:?请先设置本次源站证书指纹}"
```

汇报每个域名的北京时间到期日、HTTP 结果、抽测范围、两个 timer 状态、实际写入和剩余问题。明确区分已验证的本次同步与尚未发生的下一轮自动签发。失败日志在 journal，带外提醒依赖阿里云已有到期通知。
