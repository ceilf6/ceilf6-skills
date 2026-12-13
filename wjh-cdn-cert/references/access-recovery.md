# 申请访问、诊断与回退

## 申请权限

1. 公网探测不需要云账号。已授权的 ECS 管理会话可以直接运行已安装的查询和同步命令。若缺主机访问，请站主通过既有渠道开通目标实例的 SSH 或受控的运维会话，并确认真实主机指纹。不要索要粘贴式密钥或把 RAM 管理权限授给应用。
2. 需要创建、修复角色时，请站主在[阿里云 RAM 控制台](https://ram.console.aliyun.com/)登录正确账号并完成身份验证。可请管理员代建，或为操作者临时申请管理目标策略和角色所需的权限。向管理员说明两个域名、目标实例、所需动作和用途。单独确认有权给该实例绑定指定角色。日常同步不需要控制台登录。
3. 查找 `WjhCdnCertSyncPolicy`。缺失时在「权限策略 → 创建权限策略 → 脚本编辑」创建以下策略。将两处 `<ACCOUNT_ID>` 替换为核实过的账号 UID，地域段保留星号。已有策略先核对差异和使用者，避免覆盖共享策略。

```json
{
  "Version": "1",
  "Statement": [{
    "Effect": "Allow",
    "Action": ["cdn:DescribeDomainCertificateInfo", "cdn:SetCdnDomainSSLCertificate"],
    "Resource": [
      "acs:cdn:*:<ACCOUNT_ID>:domain/wangjinghong.com",
      "acs:cdn:*:<ACCOUNT_ID>:domain/www.wangjinghong.com"
    ]
  }]
}
```

4. 「角色 → 创建角色 → 云服务 → 云服务器 ECS」选择本账号的 ECS 服务主体。角色名 `WjhCdnCertSyncRole` 由同步客户端校验。用「新增授权」关联上面的自定义策略，回读策略版本、角色信任和实际绑定。日常同步通过 IMDSv2 获取短期身份。无需创建长期 AccessKey。
5. 在绑定角色前后执行下方隔离检查。非特权账号应无法连接，root 请求应为 200，禁止输出令牌。确认网站实际运行用户，若不是 www-data 则一并检查。若隔离失效，先修复，再绑定。已有其他实例角色时先评估它的依赖和替换影响，不要直接覆盖。
6. 在[云服务器控制台](https://ecs.console.aliyun.com/)选择上海的目标实例，核对实例 ID，「全部操作 → 实例设置 → 授予 / 收回 RAM 角色」选择专用角色。等待授权传播，使用入口文档中的 `cdn_api.py` 查询两域，再执行 `--check`。若写入仍拒绝，记录脱敏错误码，核对实际缺少的动作、资源及显式拒绝。仅针对已证实的缺口向站主说明风险并申请补权。

官方参考包括[证书查询](https://help.aliyun.com/zh/cdn/developer-reference/api-cdn-2018-05-10-describedomaincertificateinfo)、[更新证书](https://help.aliyun.com/en/cdn/developer-reference/api-cdn-2018-05-10-setcdndomainsslcertificate)及[元数据访问](https://help.aliyun.com/zh/ecs/user-guide/view-instance-metadata)。

## 隔离检查

在 ECS 上执行。探测用阿里云固定的元数据服务地址。此站初装时没有容器，若拓扑变更，另行核查容器网络路径和所有可用元数据地址。

```sh
systemctl is-active wjh-imds-guard.service
systemctl show wangjinghong-api.service -p User -p IPAddressDeny
nft list table ip wjh_imds
runuser -u www-data -- curl --noproxy '*' -sS -o /dev/null --max-time 3 \
  -w 'app %{http_code}\n' http://100.100.100.200/latest/meta-data/instance-id
curl --noproxy '*' -fsS --max-time 3 -X PUT -o /dev/null \
  -H 'X-aliyun-ecs-metadata-token-ttl-seconds: 60' \
  -w 'root %{http_code}\n' http://100.100.100.200/latest/api/token
```

应用探测应返回连接错误和 000。确认 nft 规则的拒绝计数增加，避免把网络中断误认成隔离。同步服务每次启动会单独重载 `/etc/wjh-imds-guard.nft`。应用还有独立的 `wangjinghong-api.service.d/wjh-imds-deny.conf`。不清空系统规则，不为修证书重启整个实例。

## 常见故障

| 现象 | 处理 |
|---|---|
| IMDS 404 或角色名异常 | 核对目标实例、角色名、绑定状态和元数据服务。角色分配后重新查询。不要输出凭据接口响应。 |
| 证书查询正常但写入被拒绝 | 比对两条精确 ARN 及写权限。先看控制面是否已变更。无证据时不要额外申请全账号证书管理。 |
| 控制面已更新，边缘仍返回旧指纹 | 等待传播，分别查两个域名的 CNAME 和公网 TLS。资源缓存刷新不能更新证书。检查代理、网络和节点差异。 |
| 旧证已过期，公网预检无法握手 | 查控制面公钥、历史受管记录及新证有效性。确认旧绑定属于本站且已授权修复时，可启动同步服务。它按控制面判断旧证，写后仍严格验证 TLS。 |
| 陌生指纹、状态文件丢失或防降级拒绝 | 核对人工改绑历史、Certbot 归档及控制面。先恢复可信状态备份或请站主确定要保留哪张。不要删除保护逻辑强行覆盖。 |
| 重名、重复上传、超时或仅一个域名成功 | 查下方状态文件的 pending、previous、verified，核实两个证书 ID。等待在途任务完成，已成功的域名应跳过。确认相同指纹后可复用已签发证书，不要反复新建或删除。 |
| 脚本或服务文件缺失 | 在 ECS 的 `/root/wjh-cdn-ops` 或维护机的 `~/.local/share/wjh-cdn-renewal` 查找私有备份，核对可信 SHA256SUMS 和实际版本。若缺少可信副本，先恢复备份。不要从公开文本重构凭据。 |

## 暂停与回退

仅在已授权回退时执行。先暂停新写入，等待已启动任务自然结束。若超时，先核对控制面，再判断是否停止服务。不要在操作仍进行时反向改绑。

```sh
touch /etc/wjh-cdn-renew.paused
systemctl disable --now wjh-cdn-renew.timer
systemctl show wjh-cdn-renew.service -p ActiveState -p SubState
python3 -IB /usr/local/lib/wjh-cdn-renew/cdn_api.py
```

私下核对 `/var/lib/wjh-cdn-renew/state.json` 的 previous、initial、verified 与现网。确认目标旧证仍有效、覆盖对应域名且未被吊销。按[阿里云 CDN HTTPS 配置](https://help.aliyun.com/zh/cdn/user-guide/configure-an-ssl-certificate)分别恢复两域绑定，保持 HTTPS 开启，核对旧指纹和公网结果。不要吊销或删除其他证书。

保持暂停直至根因解决。经授权恢复时先移除该暂停标记，运行预检，确认预期变更后手动同步并验收，再启用 timer。若彻底退役自动化，先核对角色是否被复用，再解绑实例角色，确认临时凭据过期后才考虑撤除保护。
