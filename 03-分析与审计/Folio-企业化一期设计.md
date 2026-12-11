# Folio 企业化一期：账号、教学追溯与运行保障

日期：2026-12-11。范围：单学校、教师按课程归属协作。保持 Java 17 / Spring Boot / MyBatis 和 Folio 原有视觉。

## 交付与验收

1. 账号：Argon2id（盐 16 字节、摘要 32 字节、m=19456 KiB、t=2、p=1）；数据库只留摘要。现有演示账号继续可用，生产新账号使用随机初始口令；自助修改须验证旧口令，并撤销全部会话。禁止生产环境自动接受明文旧口令，提供显式离线迁移路径。
2. 会话：保留现有 Bearer API，改为 JDBC 持久化；随机 256 位 token 仅把 SHA-256 校验值入库，另有公开会话 ID。空闲 120 分钟、绝对 12 小时到期，均在服务端校验。列出本人会话，撤销单个或其他会话，退出仍只撤销当前会话。登录与改密以账号行锁协调，避免旧凭据并发补发会话。
3. 教学追溯：成绩暂存（只记实际变化）、整班公布、评语修改与审计在同一事务提交。记录前后值、教师/学生/课程快照、版本、时间和请求 ID。教师仅查本人课程记录；学生与其他教师不可读取。页面支持筛选、分页、空态与错误态。
4. 运行保障：升级至已核验的 Spring Boot 3.5 系列 / MyBatis 3.0 系列维护版本，新增 Actuator、生产配置、Flyway 增量迁移、CI 和部署/备份/回滚指引。公网仅允许健康状态，不暴露数据库或配置详情；生产无演示种子和 H2 控制台。
5. 验证：安全/审计新增测试先失败后实现；完整 H2、独立 MySQL、浏览器回归；数据库重启后的会话、到期与撤销、权限与回滚、生产空库迁移必须有证据。使用隔离数据库和端口，不复位现有演示服务。

## 实施顺序与边界

- 本地先做口令与 JDBC 会话；并行完成教学审计（独立 Java 文件/业务服务）和新页面（独立 JS/CSS 与路由接入）。统一整合 SQL、依赖和配置。
- 之后做部署工具与文档，再集成测试、独立审查、修复、提交和推送。
- 新页面通过客户端导航接入，保留 `/api/me` 既有业务导航契约。
- 保留 null 与 0 区别、课程归属校验、未公布成绩/评语隐私、成绩公布后不可修改、乐观锁冲突和成员分页一致性。
- 当前 Bearer 前端仍有 XSS 可读的存储边界；HttpOnly Cookie + CSRF、SSO/MFA、租户隔离、校级审批、集中限流、外部防篡改审计与正式灾备演练留作后续。此次测试不等同于生产认证。

## 一手资料与采用理由

- [Spring Security 密码存储](https://docs.spring.io/spring-security/reference/features/authentication/password-storage.html)：使用成熟自适应单向编码器，不自制密码算法。
- [OWASP 密码存储](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)：Argon2id 参数基线。
- [Argon2PasswordEncoder API](https://docs.spring.io/spring-security/site/docs/6.4.5/api/org/springframework/security/crypto/argon2/Argon2PasswordEncoder.html)：构造参数与 Bouncy Castle 依赖，调用前按实际依赖编译验证。
- [OWASP Authentication](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html)：验证当前口令、长度策略、敏感操作后撤销会话。
- [OWASP Session Management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)：高熵会话、服务端撤销、空闲与绝对到期。
- [Spring Session JDBC](https://docs.spring.io/spring-session/reference/guides/boot-jdbc.html)：JDBC 共享状态的参考；本轮为兼容既有 Bearer API 不改 HttpSession Cookie 协议。
- [OWASP Logging](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html)：记录 when/who/what/result/request ID，不写口令与 token。
- [OWASP Authorization](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html)：每次查询执行角色和归属校验。
- [Canvas Grade Change Log](https://developerdocs.instructure.com/services/canvas/resources/grade_change_log)：教学历史的前后值、版本和教师边界。
- [Spring Boot Actuator](https://docs.spring.io/spring-boot/3.5/reference/actuator/endpoints.html)：最小端点暴露，健康信息不公开细节。
- [Flyway Versioned Migrations](https://documentation.red-gate.com/flyway/flyway-concepts/migrations/versioned-migrations)：有序、校验和、已应用版本向前修复；旧库须显式 baseline。
- [Maven Central Boot metadata](https://repo.maven.apache.org/maven2/org/springframework/boot/spring-boot-starter-parent/maven-metadata.xml)：已核验 3.5.16 可用，不称其为所有主版本中的最新版。
- [MyBatis Starter 兼容矩阵](https://mybatis.org/spring-boot-starter/mybatis-spring-boot-autoconfigure/)：3.0 系列支持 Boot 3.2–3.5 / Java 17，避免不兼容的主版本升级。
- [Docker 构建缓存](https://docs.docker.com/build/cache/optimize/)：仅复用 Maven artifact repository，运行层只复制应用构件。

研究采用官方页面及仓库元数据；代码不上传第三方扫描平台。具体测试结果见本轮交付报告。
