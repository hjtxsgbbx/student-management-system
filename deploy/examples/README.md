# MySQL 8.4 部署样例

适用于 Java 17 与 Spring Boot 3.5。完整迁移、备份、权限和回滚步骤见[企业部署运行手册](../../02-交付报告/企业部署运行手册.md)。空库只迁移结构，不创建演示账号，也不导入 `backend/sql/02-data.sql`。

若只需要验证镜像，请使用[隔离镜像验收](../../backend/tools/README.md#生产镜像与重启)。该脚本会在独立的 Compose 项目里检查迁移、健康探针、首位教师和重启后的会话。下文的启动命令用于保留数据的部署。

## 启动

以下命令在仓库根目录的 Bash 中执行，要求 Docker Engine 与 Compose 插件可用：

```bash
umask 077
cp deploy/examples/.env.example deploy/.env
# 由密码管理器填入两个独立随机口令。模板中的空值不能启动。
chmod 600 deploy/.env

docker compose --env-file deploy/.env \
  -f deploy/examples/docker-compose.mysql8.yml config --quiet

docker compose --env-file deploy/.env \
  -f deploy/examples/docker-compose.mysql8.yml up -d --build

curl --fail --silent --show-error --max-time 5 \
  http://127.0.0.1:8080/actuator/health/liveness
curl --fail --silent --show-error --max-time 5 \
  http://127.0.0.1:8080/actuator/health/readiness
```

`deploy/.env` 已被仓库现有 `.gitignore` 排除，仍须限制文件权限，不发送到日志或工单。Compose 中含 `$`、`#` 等字符的值按官方 `.env` 引号规则填写；不要运行会输出解析后秘密的普通 `docker compose config`，使用 `config --quiet`。

## 网络与持久化

- 应用只映射 `127.0.0.1:8080:8080`；已有服务占用 8080 时应先选择部署窗口或修改自己的映射，不停止其它服务。
- MySQL 不发布任何宿主机端口。`expose: 3306` 只声明容器网络端口，不创建公网 3306 映射。
- MySQL 命名卷保存数据库。重建应用或执行普通 `down` 不删除卷；禁止把 `down -v` 当作重启命令。
- `mysqladmin ping` 仅检查数据库进程可达。应用 readiness 才检查连接池能访问数据库；Compose 不会自动因应用未就绪而阻断宿主机流量。
- JDBC 使用 `sslMode=REQUIRED` 强制加密，但样例没有配置私有 CA 和主机名校验。跨主机部署需配置可信 CA、使用 `sslMode=VERIFY_IDENTITY`，并在 TLS 反向代理之后发布应用。

## 权限与升级

本样例由 MySQL 官方镜像为 `MYSQL_USER` 初始化数据库范围的权限，便于首次执行 Flyway；它不是严格的最小权限样例。运行时启用 Flyway，待执行的迁移需要相应 CREATE/ALTER/INDEX 等 DDL 权限。正式环境应由 DBA 选择受控迁移窗口或独立迁移凭据，核验后回收额外权限；不能在未设计迁移权限时直接把账号降为仅 SELECT。

MySQL 初始化变量只在空数据卷上建立数据库/账号。修改 `.env` 不会替已有卷改密码；轮换必须先按 MySQL 流程改账号，再同步应用密钥，最后重建应用并验证 readiness。

镜像构建使用 BuildKit 的 Maven artifact cache mount；空缓存仍需连接可信依赖源，缓存不包含 Maven settings，也不会进入运行镜像。

Dockerfile 默认启用 `prod`，使用非 root Java 17 运行进程，并留出 30 秒停止宽限期。镜像不依赖运行时 curl/wget；在宿主机、入口代理或编排平台执行上面的 HTTP 探针。镜像标签 `mysql:8.4`、`maven:3.9-eclipse-temurin-17` 和 `eclipse-temurin:17-jre-jammy` 是维护标签，正式发布需记录实际镜像 digest。

## 双应用节点与故障切换

在同一目录叠加 [双节点配置](docker-compose.ha.yml)，需要支持 `!reset` 的 Docker Compose。该部署与单实例使用相同的数据库卷和入口端口。切换拓扑时先备份、停写、停止旧应用，确认 MySQL 卷和 Compose 项目名一致。以下命令用于已备妥 `deploy/.env` 的环境。

```bash
docker compose --env-file deploy/.env \
  -f deploy/examples/docker-compose.mysql8.yml \
  -f deploy/examples/docker-compose.ha.yml config --quiet
docker compose --env-file deploy/.env \
  -f deploy/examples/docker-compose.mysql8.yml \
  -f deploy/examples/docker-compose.ha.yml up -d --build
```

- 仅网关发布回环端口。公网 TLS 终止在外层可信代理，保留已核验的域名，覆盖外来转发头。网关按 HTTPS 443 设置转发协议和端口。其他端口须同步调整[网关配置](upstreams.conf)。应用使用原生转发头处理，限制可信代理与内网访问范围。浏览器经公网域名登录时核对 Secure Cookie 与 CSRF。
- 默认网关用直接连接地址覆盖转发来源。外层代理后面的用户可能共用地址配额。上线前按实际拓扑只信任指定入口，恢复并核对客户端地址，在公网入口按来源独立限流。
- 主节点连接失败时 Nginx 转发给备用节点。已发往上游的非幂等写请求不会强制重放。写入超时先回查状态。节点重建导致地址变化时重新加载或重建网关，分别检查两节点 readiness 再切流量。
- 两个 JVM 共享 MySQL 会话、限流和业务锁，各自最多使用 10 条数据库连接。保留迁移、管理和监控连接余量。单机、网关与数据库仍是故障点。隔离演练见[测试工具](../../backend/tools/README.md#生产镜像与重启)。
