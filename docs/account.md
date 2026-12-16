# 登录、账号恢复与会话安全

## 忘记口令时怎么做

教务员、教师和学生均可使用恢复码。第一次登录后，建议立即打开「账号与安全」，在「一次性恢复码」里输入当前口令并生成恢复码。请存入密码管理器或妥善保管的离线副本，保存后点击「已保存，隐藏恢复码」。系统只显示一次，重新生成会立刻替换旧码。

忘记口令时，在登录页选择「忘记口令？使用恢复码」，填写登录名、恢复码和两次新口令。新口令需为 15 到 128 个 Unicode 字符，首尾空格保留，不能与当前口令相同。成功后所有旧会话和原恢复码都会失效。请重新登录并生成新码。

每个账号同时只有一个恢复码。自行生成的恢复码有效期 180 天，教务签发的临时恢复码有效期 15 分钟。输入时不区分大小写，允许省略连字符。仅凭姓名和学号无法找回已注册账号。系统不提供短信或邮件重置。

## 恢复码遗失后如何办理

1. 学生或教师携本人证件到教务处。经办教务员当面核验证件、本人和名册信息，无法确认时停止办理。系统只记录经办员的核验确认，不采集证件号码、照片，也无法替代现场核验。
2. 教务员从「学籍与专业 → 在册学生」或「教师管理 → 教师名册」选择对应行的「找回账号」。输入学生学号或教师登录名，填写**经办教务员自己的当前口令**，确认已核验后签发。仅能为已注册学生和在用教师办理。教务账号的恢复仍使用本人预先保存的恢复码。
3. 将登录名和临时码当面交给本人，点击「已交付，隐藏恢复码」。请勿截图或通过群聊传送。签发后旧恢复码立即作废，原会话在本人成功重设口令后才撤销。临时码过期、交付失败或遗失时，应重新核验并签发。
4. 申请人在自己的设备上选择「忘记口令？使用恢复码」，在 15 分钟内重设口令并重新登录。经办员无需知道新口令。教务员可在「异常与记录 → 教务操作记录」核对签发和重设两条记录。

## 浏览器与接口客户端

| 场景 | 行为 |
|---|---|
| 浏览器登录、注册 | 同源请求携带 `X-SMS-Client: browser`。响应只返回 `user` 与 `redirectTo`，凭据经 `Set-Cookie` 传递。生产配置使用 `__Host-sms-session`，设置 `Secure`、`HttpOnly`、`SameSite=Strict` 和 `Path=/`，不指定 Domain。本地 HTTP 测试使用 `sms-session`，作用域为 `/api`。 |
| 浏览器刷新页面 | 访问受保护路由时通过 `GET /api/me` 重新解析身份并读取响应头 `X-CSRF-Token`。该证明与当前会话绑定，页面只在内存中保留。旧版本的 `sms.token` 在页面加载时移除。 |
| 浏览器操作 | 客户端在后续请求中带上会话证明。使用 Cookie 的写请求缺少证明、证明不匹配或来自跨站页面时会被拒绝。不同标签页仅广播会话开启或关闭事件。 |
| 命令行与自动化接口 | 无浏览器来源头、无页面 Cookie 的客户端可按原协议向 `POST /api/auth/login` 提交 `loginName` 与 `password`，读取返回的 `token`，再使用 `Authorization: Bearer <token>`。切勿将原始令牌、口令、恢复码或 Cookie 写入日志。 |
| 退出和撤销 | 退出和结束当前会话仅撤销本次登录。退出未收到服务端确认时，登录页提供「重试退出」。更改或重设口令会撤销本人所有会话。停用教师、删除学生时也会清理对应会话和恢复码。 |

浏览器接口应与页面同源，生产入口必须使用 HTTPS。反向代理终止 TLS 时，请保持正确的外部 Host、端口和协议，覆盖客户端提供的转发头，并限制应用端口只允许可信代理访问。满足这些条件后再配置转发头处理，例如 `SERVER_FORWARD_HEADERS_STRATEGY=native`，并核实应用实际接收到的协议与来源地址。未正确配置时，浏览器可能收到 403，多个用户也可能共用代理 IP 的限额。切勿通过关闭 Cookie 的 Secure 属性来解决代理配置问题。

会话默认空闲 120 分钟、最长 12 小时。HttpOnly 可阻止脚本直接读取会话凭据，页面仍需要防止脚本注入。部署升级后旧浏览器用户需重新登录，已经签发的接口令牌仍受原有效期与撤销规则约束。

## 找回接口与限流

| 接口 | 身份与请求 | 成功结果 |
|---|---|---|
| `POST /api/auth/recovery-code` | 已登录，提交 `currentPassword` 再次验证身份 | `code` 和 UTC 时间 `expiresAt`。一次性返回 128 位随机码。 |
| `POST /api/auth/assisted-recovery` | 仅 `ADMIN`，提交经办员的 `currentPassword`、`identityVerified=true`、名册 `targetId`、`targetRole`（`STUDENT` 或 `TEACHER`）、`identifier`（学生学号或教师登录名） | 返回 `loginName`、`code` 和 UTC 时间 `expiresAt`。仅显示一次，15 分钟内有效。 |
| `POST /api/auth/recover` | 无需登录，提交 `loginName`、`code`、`newPassword` | `changed=true`、`reauthenticate=true`。不会自动登录。 |

登录失败返回 401。恢复时未知账号、停用账号、无效或过期恢复码统一返回 400 和 `RECOVERY_INVALID`。口令更新与会话、恢复码撤销在同一事务内完成。并发提交同一个恢复码至多成功一次。

登录、使用恢复码、再次验证口令各有独立的 5 分钟固定窗口。修改口令、自行生成和教务签发恢复码共用操作者的再次验证额度。每个窗口按账号最多 5 次，按来源地址最多 30 次。系统在校验前预占次数，成功只归还本次请求的额度。超限返回 429 和 `RATE_LIMITED`，等待时间由 `Retry-After` 响应头和 `retryAfterSeconds` 字段给出。重设成功会解除该账号的登录和再次验证限额，地址限额继续生效。

每个应用实例默认同时处理 8 次登录校验，其他登录按到达顺序等待，默认最长 10 秒。等待期间不获取数据库连接，也不预占上述额度。等待超时返回 503 `LOGIN_BUSY`，可按 `Retry-After` 提示稍后再试。

可用 Spring 配置 `app.auth.login-concurrency`（1 至 29）和 `app.auth.login-wait-millis`（非负毫秒数，0 表示不排队）调节。默认连接池有 10 个连接，调整并发前须为其他业务保留连接并考虑口令校验的内存成本。多实例共用数据库中的失败计数，按实际部署规模和校园网络出口复测。调整队列不会放宽账号或来源地址限额。

## 数据迁移与验证

现有 MySQL 实例使用 [Flyway V6](../backend/src/main/resources/db/migration/V6__account.sql)。`auth_attempt` 保存限流键的 SHA-256 摘要、计数与到期时间，`account_recovery` 保存用户标识、角色、与当前口令散列绑定的恢复码摘要及到期时间。共享同一数据库的实例同时执行限流，过期记录由后台任务定期清理。多个实例应保持系统时钟同步。

协助恢复复用现有表。签发时在 `campus_log` 记录经办人、目标账号角色与内部编号、核验方式和时间。签发记录编号由恢复码摘要再次散列得到，日志不含原恢复码、其存储摘要或口令。成功重设时，在更新口令、撤销凭据的同一事务内写入本人、时间、签发人及签发记录编号。自行生成的恢复码不产生这两类教务日志。

- [BrowserSessionTest](../backend/src/test/java/com/example/sms/auth/BrowserSessionTest.java) 验证浏览器和接口令牌分流、生产 Cookie 属性、跨站拒绝和会话证明。
- [AccountRecoveryTest](../backend/src/test/java/com/example/sms/auth/AccountRecoveryTest.java) 验证三种身份、替换和过期、删除后重新建档、登录限流与重设。
- [AssistedRecoveryTest](../backend/src/test/java/com/example/sms/auth/AssistedRecoveryTest.java) 验证教务权限、再次验证限额、核验声明、名册校验、替换、过期、重放和审计。
- [AuthConcurrencyTest](../backend/src/test/java/com/example/sms/auth/AuthConcurrencyTest.java) 使用独立数据库连接验证并发重设、登录、额度预占及临时码重设回滚。
- [教务协助找回浏览器测试](../backend/tools/assisted_recovery_ui_test.py) 使用独立 H2 实例，在两个隔离浏览器会话中完成教务签发、学生重设和重新登录。
- [浏览器验收](../backend/tools/enterprise_ui_test.py) 的 `test_cookie_and_single_use_recovery_work_end_to_end` 使用独立 H2 实例验证手机窄屏、刷新、退出、找回与重放拒绝。
