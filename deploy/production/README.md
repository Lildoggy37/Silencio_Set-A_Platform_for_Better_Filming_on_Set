# 单机云端部署

目标是让课程检查期间持续访问，不依赖开发者电脑。单台Linux主机运行前端、API、PostgreSQL、Redis、RabbitMQ及Diane Worker，不使用微服务集群或云数据库。

## 资源与上线前提

- 建议2核4GB起、40GB系统盘，Ubuntu 22.04／24.04；最终按免费额度和控制台实际可选规格确定。
- 实例和公网流量须能覆盖至少一个月。试用的有效期不等于额度一定能覆盖该配置的整月费用，开通前核对抵扣范围、到期时间及用尽后处理方式。
- 公网80和443用于网站，SSH仅用于部署；数据库、Redis和RabbitMQ没有映射到宿主机公网端口。
- `PUBLIC_HOST`填写域名或公网IP，并取得浏览器信任的HTTPS证书。本部署通过Caddy显式选择Let's Encrypt `shortlived` ACME配置，可为公网IP申请可信证书，无需额外域名；`default_sni`支持未携带SNI的IP访问。证书由Caddy自动续期，证书数据卷必须持久化。
- 如选择中国内地资源，网站接入条件须按云平台要求核对；不要在未核对时承诺某个任意域名可长期访问。

## 结构与配置

`compose.yaml`：云端专用配置，不替代上一级的本地开发模板。Web容器构建React静态产物，由Caddy提供同源HTTPS和`/api/`反向代理；`flush_interval -1`保留Diane SSE即时进度。

后端及Agent使用同一份模型、认证和存储配置。数据库、队列、私有文件和证书均使用持久卷，服务设置`restart: unless-stopped`。只有Web公开80/443。

在服务器上复制`.env.example`为`.env`，保留权限600。数据库、Redis和RabbitMQ密码使用随机十六进制字符串，避免URL保留字符需要额外编码。`AUTH_SECRET`至少32字节；模型密钥仅填写到服务器私有配置，不写入镜像、前端或Git。

如暂不配置真实SMTP，设置`MAIL_ENABLED=false`，通过初始化账号试用；这不代表公网邮箱注册可用。需要开放注册时另行配置SMTP、独立`MAIL_PAYLOAD_KEY`，并启动mail profile。

## 首次启动

以下命令从本目录执行。开始前应已完成实例领取、SSH连接、Docker Engine与Compose安装及域名解析。

```bash
chmod 600 .env
docker compose build
docker compose up -d postgres redis rabbitmq
docker compose run --rm api python -m alembic upgrade head
docker compose --profile setup run --rm bootstrap
docker compose up -d api agent-dispatcher agent-worker notifications web
docker compose ps
```

bootstrap从私有`.env`读取`BOOTSTRAP_EMAIL`、`BOOTSTRAP_PASSWORD`及昵称；账号已存在则不改原密码。它仅建立首个已验证账号，不授予跨剧组权限。登录后创建剧组、为自己分配导演／制片／编剧等岗位。初始化后移除`.env`里的bootstrap密码。

如需课堂演示用的完整虚构案例，可在全新空库中用以下步骤代替bootstrap；不要在已有用户的数据库上运行：

```bash
docker compose --profile demo run --rm demo-seed
```

`seed_demo.py`创建《末班信号》的7名成员、3场戏、10个分镜、资源、任务、正式排期、冲突草稿和每日通告，拍摄日取执行时的次日，不调用模型。主账号固定为`director@example.com`，密码取私有`BOOTSTRAP_PASSWORD`；其他虚构成员使用随机密码，保存到私有数据卷，不提交或公开旧测试凭据。

SMTP就绪后启用邮件组件：

```bash
docker compose --profile mail up -d mail-dispatcher mail-worker
```

现有本机样例数据和照片不随Git自动迁移。若需要迁移，部署时另做数据库与私有文件的配套导入，替换公开样例登录凭据，再确认演示数据来源；不将本机旧账号密码原样公开。

## 最小公网验收

执行[AT-01—AT-05](../../docs/report/02_测试取舍与待测清单.md)：HTTPS登录及刷新、任务保存重开、剧本读取与PDF、Diane单次真实工具查询、通告及创作入口。记录实际结果，不为上线重跑所有历史测试。

常用状态查看：

```bash
docker compose ps
docker compose logs --tail=60 api agent-worker agent-dispatcher web
```

更新代码后重新构建、执行迁移，再`docker compose up -d`。不要使用`down -v`删除持久卷。

## 一个月检查期间

以实际部署验收日开始计算检查周期，至少保留到对应的下一月同日。记录实例到期、额度、流量、访问地址、交付版本及可联系的维护人；不要将当前准备文件的日期写成实际上线日期。

已在香港Ubuntu 22.04云主机构建前后端镜像、完成迁移和虚构数据初始化，可信IP证书签发成功。2026-12-05完成AT-01—AT-05公网验收，见[实际部署记录](../../docs/report/03_云端部署与验收记录.md)。这不等于长期稳定性已经得到验证。

在升级或迁移前备份数据库及私有文件。仓库保留使用说明和稳定访问地址。尚未领取实例、完成证书和公网验收时，只能称“部署方案已准备”，不能称“已上线”。

配置依据：[阿里云ECS试用说明](https://help.aliyun.com/zh/ecs/user-guide/ecs-free-trial)、[Let's Encrypt IP证书](https://letsencrypt.org/2026/01/15/6day-and-ip-general-availability)、[Caddy TLS配置](https://caddyserver.com/docs/caddyfile/directives/tls)。免费资格和实际额度需登录账号核对。
