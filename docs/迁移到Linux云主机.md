# 迁移到 Linux 云主机

> 本手册对应骨架阶段的**可迁移性验收**：同一套 `docker/docker-compose.dev.yaml` 拓扑，
> 在 macOS 开发机跑通后，迁到 Linux 云主机只需要换 `.env` 与卷挂载，不改代码、不改拓扑。
>
> 前置阅读：[实施计划](../.superpowers/sdd/2026-11-25-骨架实施计划/task-1-brief.md)、[方案文档](wheel-first-方案-20261125.md)。

---

## 0. 迁移前速览：什么会变，什么不会变

| 项 | 开发机（macOS） | Linux 云主机 | 是否要改 |
|---|---|---|---|
| compose 文件 | `docker/docker-compose.dev.yaml` | 同文件（或复制一份 prod 版） | 否 |
| 镜像 tag | `postgres:16-alpine` / `redis:7-alpine` / `python:3.12-slim` / `node:22-alpine` / `nginx:1.27-alpine` | 同 tag | 否（G5 不允许改成 `latest`） |
| 数据库类型 | PostgreSQL 16 | PostgreSQL 16 | 否 |
| 容器内路径 | `/app`、`/app/data`、`/app/rubric` | 同 | 否（G2） |
| 数据库地址 | `postgres:5432`（compose 服务名） | 同（服务名在容器网络内不变） | 否 |
| 宿主机端口 | `8001` / `9527` | 同（生产建议只绑 `127.0.0.1`，前置 nginx） | 建议改 |
| 密钥 | `docker/.env.development` | 生产 `.env`（**另生成**） | **必须改** |
| 跨域白名单 | 空（dev 放行全部） | 生产域名 | **必须改** |
| 文件存储 | 命名卷 `hrp-uploads` | 命名卷 或 S3 适配器 | 建议改 |

---

## 1. Linux 前置依赖清单

### 1.1 系统要求

| 项 | 最低 | 推荐 | 说明 |
|---|---|---|---|
| CPU | 2 核 | 4 核 | 后端 + 前端 + PG + Redis 同机 |
| 内存 | 4 GB | 8 GB | PG `shared_buffers` + 后端 + 构建期峰值 |
| 磁盘 | 20 GB | 40 GB+ | 镜像层 + PG 数据 + 上传卷 + 构建缓存 |
| 系统 | x86_64 Linux（内核 ≥ 4.18） | Ubuntu 22.04 / Debian 12 | 需支持 `overlay2` 与 cgroup v2 |

### 1.2 安装 Docker Engine + Compose v2

```bash
# Ubuntu / Debian 官方源（国内机器见 §6「国内网络环境镜像加速」）
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh

sudo systemctl enable --now docker

# 校验
docker --version          # >= 20.10
docker compose version    # >= v2.20（本次 compose 文件用 name:/depends_on.condition 语法）
```

> **不要用 `docker-compose`（v1，Python 版）**：本项目的 compose 文件用了 `name:` 顶层字段、
> `depends_on.condition: service_healthy`、`env_file` 列表等 v2 特性。

### 1.3 拉取代码

```bash
git clone <本仓库地址> /opt/hr-p
cd /opt/hr-p
```

### 1.4 服务器上的目录约定

```
/opt/hr-p/                 # 代码目录（只读运行，代码更新 = 重新构建镜像）
/opt/hr-p/rubric/          # 方法论 YAML（卷挂载进容器 /app/rubric:ro）
```

> **不要把 `.env` / 密钥放进 `/opt/hr-p` 目录树再靠 gitignore 兜底**：
> 生产环境请把环境文件放在 `/etc/hr-p/.env`，并用 `--env-file` 显式指定（见 §3）。

---

## 2. 端口规划

云主机上建议**只让 nginx 对外**，其余端口只绑本机：

| 服务 | 开发机 | 生产建议 | 说明 |
|---|---|---|---|
| PostgreSQL | `0.0.0.0:5432` | `127.0.0.1:5432` | 只允许本机连 |
| Redis | `0.0.0.0:6379` | `127.0.0.1:6379` | 只允许本机连 |
| 后端 | `0.0.0.0:8001` | `127.0.0.1:8001` | 由 nginx 反代 |
| 前端 nginx | `0.0.0.0:9527` | `127.0.0.1:9527` | 由外层 nginx 反代 |
| 外层 nginx | — | `0.0.0.0:80` / `443` | 唯一对外入口 |

修改方式（compose 支持插值）：

```yaml
ports:
  - "127.0.0.1:${POSTGRES_HOST_PORT:-5432}:5432"
```

或直接改 `docker/.env.development` 里的 `POSTGRES_HOST_PORT` / `HTTP_PORT` / `FRONTEND_HOST_PORT`。

> **云主机安全组**：只放行 `22`、`80`、`443`；`5432` / `6379` / `8001` / `9527` 不放行。

---

## 3. 环境变量：生产必须改的项

生产环境文件建议放 `/etc/hr-p/.env`（**不在代码目录里**），并显式指定：

```bash
docker compose --env-file /etc/hr-p/.env -f docker/docker-compose.dev.yaml up -d
```

### 3.1 必须改的项

| 变量 | 说明 | 怎么生成 |
|---|---|---|
| `SECRET_KEY` | JWT 签名密钥，**绝不能沿用开发机那份** | `openssl rand -hex 32` |
| `DATA_ENCRYPTION_KEY` | 落库敏感数据（存储源口令等）的加密主密钥 | `openssl rand -hex 32` |
| `POSTGRES_PASSWORD` / `DATABASE_PASSWORD` | 数据库口令，两处必须一致 | 随机串 |
| `PROD_CORS_ORIGINS` | 生产跨域白名单，逗号分隔。**留空 = 拒绝全部跨域**（同源部署不受影响） | `https://admin.你的域名.com` |
| `ALLOW_LOCALHOST_HOSTS` | 生产建议 `false`（收敛 Host 头校验范围） | `false` |
| `ENVIRONMENT` | 生产用 `prod` | `prod` |
| `DEBUG` | 生产必须 `false` | `false` |
| `LOGGER_LEVEL` | 生产建议 `INFO` | `INFO` |
| `RUBRIC_DIR` | 方法论目录的容器内路径，卷挂载点 | `/app/rubric` |
| `LITELLM_BASE_URL` / `LLM_MODEL` | LLM 网关地址与模型名 | 按你的网关填 |

### 3.2 不用改的项

`DATABASE_TYPE=postgres`、`DATABASE_HOST=postgres`、`DATABASE_PORT=5432`、`DATABASE_NAME=hrp`、
`REDIS_HOST=redis`、`REDIS_PORT=6379` —— 容器间走 compose 网络的服务名，跨机器不变。

> **变量名必须与底座 `backend/app/config/setting.py` 一致**。底座读的是
> `DATABASE_TYPE` / `DATABASE_HOST` / `DATABASE_PORT` / `DATABASE_USER` /
> `DATABASE_PASSWORD` / `DATABASE_NAME`，**不是** `DB_TYPE` / `DB_HOST`。
> 写错名字不会报错，只会静默回落到默认值（`root@localhost:3306`），表现为连不上库。

### 3.3 生产环境的 env_file 拆分建议

开发栈为了简单，用同一份 `.env.development` 给所有服务（`env_file: [.env.development]`），
因此数据库容器里也会带 `SECRET_KEY`。**生产不要这样**：

- 基础设施（`postgres` / `redis`）用 `env_file: [.env.infrastructure]`，
  只含 `POSTGRES_*` / `REDIS_*`；
- 应用（`backend` / `frontend`）用 `env_file: [.env.app]`，含 `SECRET_KEY` 等。

---

## 4. 启动步骤（顺序）

```bash
cd /opt/hr-p

# 0) 准备环境文件（开发机跑过一次 scripts/setup-local.sh 的话，这里只需改值）
sudo mkdir -p /etc/hr-p
sudo cp docker/.env.development.example /etc/hr-p/.env
sudo chmod 600 /etc/hr-p/.env
sudo vi /etc/hr-p/.env       # 按 §3.1 改

# 1) 先单独起数据库与 Redis，确认健康（compose 的 depends_on 会等 healthy）
docker compose --env-file /etc/hr-p/.env -f docker/docker-compose.dev.yaml up -d postgres redis
docker compose --env-file /etc/hr-p/.env -f docker/docker-compose.dev.yaml ps
# 期望 postgres / redis 都是 healthy

# 2) 起后端（首次会自动建表 + 灌种子数据；表结构由模型 create_tables 引导）
docker compose --env-file /etc/hr-p/.env -f docker/docker-compose.dev.yaml up -d backend
docker compose --env-file /etc/hr-p/.env -f docker/docker-compose.dev.yaml logs -f backend
# 期望看到：postgres 连接初始化完成 / Redis 连接初始化完成 / 定时任务调度器已启动

# 3) 起前端（构建镜像较慢，第一次约 3-8 分钟）
docker compose --env-file /etc/hr-p/.env -f docker/docker-compose.dev.yaml up -d frontend
docker compose --env-file /etc/hr-p/.env -f docker/docker-compose.dev.yaml ps
# 期望 4 个服务全部 Up (healthy)

# 4) 冒烟验证
curl -s http://127.0.0.1:8001/api/v1/monitor/health/check   # db_status=1 且 redis_status=1
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:9527/   # 期望 200
```

### 4.1 关于数据库迁移

**底座在应用启动时自动完成建表与种子数据**（`app/scripts/initialize.py` 的 `init_db`）：

- 库为空（没有 `sys_menu` 表）→ 按模型 `create_tables()` 建全表，并 `alembic stamp head`；
- 库非空 → 执行 `alembic upgrade head` 增量迁移。

所以**首次部署不需要手工跑 alembic**。另外注意：底座仓库自带的迁移历史是针对
「已由 create_tables 建好表的库」生成的，**在空库上直接 `alembic upgrade head` 会失败**
（迁移里会 drop 一组还不存在的外键约束）。如果确实要手工管迁移，先让应用启动一次完成自举，
之后再 `alembic upgrade head`。

### 4.2 首次登录

底座种子账号（**生产必须改密码**）：`super` / `admin` / `user`，
默认口令见 `backend/sql/sys_user.json` 与 `backend/app/config/setting.py` 的
`PASSWORD_IMPORT_DEFAULT`。

---

## 5. 数据库备份与恢复（PostgreSQL）

### 5.1 备份

```bash
# 逻辑备份（推荐，跨版本安全）：dump 到文件
docker exec hrp-postgres pg_dump -U hrp -d hrp -Fc -f /tmp/hrp.dump
docker cp hrp-postgres:/tmp/hrp.dump ./backup/hrp-$(date +%F-%H%M).dump

# 纯 SQL 文本备份（便于人工审阅 / 跨大版本迁移）
docker exec hrp-postgres pg_dump -U hrp -d hrp --clean --if-exists > ./backup/hrp-$(date +%F).sql

# 一致性快照建议：对正在运行的库加 --serializable-deferrable 或在维护窗口内停写
```

定时备份示例（crontab，每天 03:17）：

```cron
17 3 * * * cd /opt/hr-p && mkdir -p backup && docker exec hrp-postgres pg_dump -U hrp -d hrp -Fc -f /tmp/hrp.dump && docker cp hrp-postgres:/tmp/hrp.dump backup/hrp-$(date +\%F).dump && find backup -name '*.dump' -mtime +14 -delete
```

> 备份文件里含用户表与业务数据（含个人信息），**不要进 git，也不要放公开可下载目录**。
> 异机恢复请用 scp / 内网传输，加密后再落地。

### 5.2 恢复

```bash
# 恢复到空库
docker exec hrp-postgres dropdb -U hrp --if-exists hrp
docker exec hrp-postgres createdb -U hrp hrp
docker cp ./backup/hrp-20261125-0317.dump hrp-postgres:/tmp/hrp.dump
docker exec hrp-postgres pg_restore -U hrp -d hrp --clean --if-exists --no-owner /tmp/hrp.dump
```

恢复后校验：

```bash
docker exec hrp-postgres psql -U hrp -d hrp -c "\dt" | wc -l
docker exec hrp-postgres psql -U hrp -d hrp -c "select count(*) from sys_user;"
```

### 5.3 迁移到新机器时保留数据卷

```bash
# 旧机：导出为 tar
docker run --rm -v hrp-dev_hrp-pgdata:/data -v "$PWD/backup":/backup alpine \
  tar czf /backup/pgdata.tar.gz -C /data .
# 新机：导入
docker volume create hrp-dev_hrp-pgdata
docker run --rm -v hrp-dev_hrp-pgdata:/data -v "$PWD/backup":/backup alpine \
  tar xzf /backup/pgdata.tar.gz -C /data
```

> 卷名前缀带 compose 项目名（`hrp-dev_`）。如果生产改了 compose 的 `name:` 字段，卷名会跟着变。

---

## 6. 国内网络环境镜像加速（**必读**）

**在国内云主机上直接 `docker pull` 官方镜像经常超时或失败**——本项目在开发机上就踩过：
GitHub 直连不通，Docker Hub 直连极慢，最终靠 `~/.docker/daemon.json` 配 registry-mirrors 才拉下来。
**迁到国内云主机会重蹈覆辙**，所以这一步必须做在**第一次拉镜像之前**。

### 6.1 配置 registry-mirrors

```bash
sudo mkdir -p /etc/docker
sudo tee /etc/docker/daemon.json > /dev/null <<'EOF'
{
  "registry-mirrors": [
    "https://docker.m.daocloud.io",
    "https://docker.nju.edu.cn"
  ]
}
EOF

sudo systemctl daemon-reload
sudo systemctl restart docker
```

校验：

```bash
docker info | grep -A3 "Registry Mirrors"
# 期望看到：
#  Registry Mirrors:
#   https://docker.m.daocloud.io/
#   https://docker.nju.edu.cn/
```

> 这份配置与开发机 `~/.docker/daemon.json` 的 `registry-mirrors` 一致（daocloud + 南大）。
> 如果你的云厂商提供内网镜像仓库（例如阿里云 `registry.cn-hangzhou.aliyuncs.com`、
> 腾讯云 `mirror.ccs.tencentyun.com`），**优先用厂商内网源**，速度比公共加速器快一个量级。

### 6.2 镜像本身也要考虑来源

- `python:3.12-slim` / `node:22-alpine` 等基础镜像走上面的 mirror 即可；
- **pip 依赖**：镜像内已固定清华源（`https://pypi.tuna.tsinghua.edu.cn/simple`），
  不用额外配置；若改用官方 PyPI，请自行换源；
- **npm 依赖**：镜像内用 corepack 拉 pnpm，走 npm 官方源；国内慢就设
  `npm config set registry https://registry.npmmirror.com`。
  实测在国内网络下前端镜像**首次构建约 9 分钟**（下载 928 个包 + vite 构建），
  之后命中缓存约 100 秒。第一次构建请预留时间，别误判成卡死。

### 6.3 Docker Hub 限流时的兜底

公共加速器也有配额，突发拉取被限流时：

```bash
# 用具体镜像仓库前缀手动拉，再打本地 tag
docker pull docker.m.daocloud.io/library/postgres:16-alpine
docker tag docker.m.daocloud.io/library/postgres:16-alpine postgres:16-alpine
```

---

## 7. 迁移到 Linux 时的差异点

### 7.1 语音链路（ASR）：无 GPU 时走云端

- 底座阶段**不涉及**语音；后续 Task 接入 FunASR 时，云主机默认**没有 GPU**。
- 方案：`FunASR` 在本机 CPU 上跑实时率低，长录音会积压；
  **生产走云端 ASR 服务**（把录音 POST 上去拿转写结果），本地只保留调度与落库。
- 因此 `.env` 里要给 ASR 配**云端地址 + 密钥**，不要把模型权重打进镜像
  （`modelscope` 权重数 GB，镜像会失控）。
- 若确实要在云主机本地跑 FunASR：镜像需 `+cpu` 变体、内存 ≥ 8 GB，
  并额外挂模型缓存卷；此时语音链路的部署方式与本手册其余部分**不同构**，
  建议单独开一台机器。

### 7.2 文件存储：本地卷 → S3 适配器

- 底座内置**存储适配器**（`backend/app/modules/task/storage/core/`），
  已支持 `local` / `s3` / `oss` / `cos` / `obs` / `ftp` / `sftp`。
- 云主机上如果要多机共享、或避免单盘丢失，把本地存储源换成 **S3 适配器**：
  在「存储源」管理里新建一条 `protocol=s3` 的记录，
  `host`=bucket 或 endpoint，`username`=AK，`password`=SK（**入库会被 Fernet 加密**）。
- 切换后 `UPLOAD_FILE_PATH` 不再是主要落点，S3 的 key 前缀由 `path_prefix` 控制。
- **加密主密钥 `DATA_ENCRYPTION_KEY` 一定要备份**：它由 `SECRET_KEY` 派生时，
  换了 `SECRET_KEY` 就解不开历史密文（存储源口令、接口密钥）。
  生产建议**显式设置** `DATA_ENCRYPTION_KEY` 并单独备份，换 `SECRET_KEY` 不影响它。

### 7.3 其他差异

| 差异 | macOS 开发机 | Linux 云主机 | 处理 |
|---|---|---|---|
| 路径语义 | HFS+/APFS，卷名、权限、大小写不敏感 | ext4，区分大小写 | 容器内一律 POSIX 路径（G2），别在代码里出现宿主路径 |
| 文件权限 | 宿主用户直接读写 | 容器内非 root（uid 1000） | 命名卷首挂载会继承镜像内属主；bind mount 需 `chown 1000:1000` |
| 时区 | 本机时区 | 服务器 UTC | 应用侧已统一 `TIMEZONE=Asia/Shanghai`，DB 内部存 UTC |
| 进程守护 | Docker Desktop 桌面应用 | systemd | 迁移时把 `docker compose up -d` 配成 systemd unit，开机自启（见 §8.3） |

### 7.4 开机自启（systemd）

```ini
# /etc/systemd/system/hrp.service
[Unit]
Description=hr-p stack
Requires=docker.service
After=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
WorkingDirectory=/opt/hr-p
ExecStart=/usr/bin/docker compose --env-file /etc/hr-p/.env -f docker/docker-compose.dev.yaml up -d
ExecStop=/usr/bin/docker compose --env-file /etc/hr-p/.env -f docker/docker-compose.dev.yaml down
TimeoutStartSec=0

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now hrp
```

---

## 8. 回滚

### 8.1 代码回滚（镜像重建）

本项目**镜像里烤的是代码**，所以回滚 = 切回旧版本代码 + 重建镜像：

```bash
cd /opt/hr-p
git log --oneline -5
git checkout <上一个稳定 tag>       # 例如 v0.0.1-scaffold
docker compose --env-file /etc/hr-p/.env -f docker/docker-compose.dev.yaml up -d --build
docker compose --env-file /etc/hr-p/.env -f docker/docker-compose.dev.yaml ps
```

> 回滚 tag 时**不要动数据卷**（`hrp-pgdata` / `hrp-uploads`），
> 否则会把该版本之后写入的数据一起丢掉。

### 8.2 数据回滚

数据库不自动回滚。有备份时：

```bash
docker compose --env-file /etc/hr-p/.env -f docker/docker-compose.dev.yaml stop backend
docker exec hrp-postgres dropdb -U hrp --if-exists hrp
docker exec hrp-postgres createdb -U hrp hrp
docker cp ./backup/hrp-20261125-0317.dump hrp-postgres:/tmp/hrp.dump
docker exec hrp-postgres pg_restore -U hrp -d hrp --clean --if-exists --no-owner /tmp/hrp.dump
docker compose --env-file /etc/hr-p/.env -f docker/docker-compose.dev.yaml up -d backend
```

### 8.3 紧急止血

```bash
# 只停后端，前端继续可用（减少影响面）
docker compose --env-file /etc/hr-p/.env -f docker/docker-compose.dev.yaml stop backend

# 全停但保留数据
docker compose --env-file /etc/hr-p/.env -f docker/docker-compose.dev.yaml down

# 全停并清空数据卷（**不可逆**，仅限确定要重来的场景）
docker compose --env-file /etc/hr-p/.env -f docker/docker-compose.dev.yaml down -v
```

### 8.4 回滚判据

出现下列任一情况就回滚到上一个稳定 tag：

- 启动日志里 `db_status=0` 或 `redis_status=1`（健康检查不通过）；
- 关键接口 5xx 比例超过基线；
- 迁移后模型与库结构不一致（`alembic current` 与代码期望的 head 不符）。

---

## 9. 迁移验收清单

- [ ] `docker info` 里能看到 registry-mirrors（国内机器必查）
- [ ] `docker compose ... ps` 四个服务全部 `Up (healthy)`
- [ ] `curl /api/v1/monitor/health/check` 返回 `db_status=1` 且 `redis_status=1`
- [ ] `curl http://127.0.0.1:9527/` 返回 200，页面能正常登录
- [ ] `SECRET_KEY` / `DATA_ENCRYPTION_KEY` 与开发机**不同**，且已备份
- [ ] `PROD_CORS_ORIGINS` 已填生产域名，`ALLOW_LOCALHOST_HOSTS=false`
- [ ] `pg_dump` 备份跑通，且**在另一台机器上 `pg_restore` 验证过**
- [ ] 种子账号默认口令已修改
- [ ] `/app/rubric` 挂载的是生产方法论目录，且容器内可读
