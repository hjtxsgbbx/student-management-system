# S01b 教师登录后读取身份失败

2026 年 12 月 23 日，Edge 159.0.4402.72。对照[附件三](../../../../01-需求与设计/附件三-用户故事清单.docx)场景一，S01b 要求“身份读取 401 时直接落回登录页且不显示任何业务数据”。两档视口均符合这条异常要求。[原始记录](results.json) · [复测脚本](run.py) · [核对脚本](verify.py)

| 模拟视口 | 首次登录 → 读取身份 | 401 后 | 同页再次登录 |
| --- | --- | --- | --- |
| 1440 × 900 | 200 → 模拟 401 | [过期提示](notice-1440.png)完整可见，登录按钮可用 | 200 → 200，看板五组进度 |
| 320 × 800 | 200 → 模拟 401 | [过期提示](notice-320.png)完整可见，登录按钮可用 | 200 → 200，看板五组进度 |

两次都先出现一次身份加载界面，随后恢复登录表单，显示“登录已过期，请重新登录”。地址始终停留在 `#/login`，没有先进入看板。第一次提交到表单恢复后，除登录、读取身份和重新读取登录选项，未见其他 API 请求。未观察到业务界面挂载或残留、页面脚本异常或横向溢出。重新提交后均到达 `#/teacher/dashboard`，导航可见，旧登录表单及错误框消失。正常看板仍会请求成绩册，S01b 关于两个并列入口和不查列表的[原判定](../../第十五轮/entry/README.md)保留。

## 模拟范围和记录口径

- 正式 JAR 摘要与[第十六轮构建记录](../rebuild.json)相符。沿用项目本机测试服务器，随机回环端口，独立内存 H2 和教学夹具。单个无头 Edge 依次运行两个独立浏览器上下文。320 是模拟视口。
- 点击演示教师按钮和登录按钮。仅在真实 `POST /api/auth/login` 返回 200 后，由 Playwright 为第一次 `GET /api/me` 直接返回空体 401。该请求未到达服务端。随后重新登录无拦截替换。不读取表单值、请求体、响应体、头或浏览器存储。截图范围仅为提示。此次未提交错误凭据，[第十五轮](../../第十五轮/entry/README.md)的登录 401 属于 S01a。
- 每条 events 数组依次记录阶段、方法、白名单内的接口路径。第四项为收到的 HTTP 状态，三项表示发出请求。以看板首组进度出现为恢复检查点，随后关闭页面，不等待实时连接结束。
- 首次提交前开始用 MutationObserver 统计新增业务节点，表单和演示按钮恢复、字体就绪后再观察 500 毫秒。检查外壳、导航、任务队列、课程卡片、学生目录、表格和对话框，包含隐藏节点。提示位置在截图前测量。证据限于所列节点与接口，未验证服务端自然过期、已有工作区中途失效或实体手机。

## 核对与复采

在附件目录执行 `python -B -X utf8 verify.py`，只需标准库，核对记录中的摘要、请求顺序、状态、页面观测与提示图片。要核对实际 JAR 和夹具，在 backend 目录执行以下前四行。继续执行其余命令可用 Java 17、Python Playwright 和 Edge 在新目录独立复采。

~~~powershell
$dir = '../02-交付报告/2026-12-23-迭代验收/第十六轮/identity'
$jar = 'target/assessment/r16release/student-management-system-1.0.0.jar'
python -B -X utf8 "$dir/verify.py" $jar
if ($LASTEXITCODE -ne 0) { throw '原始记录核对失败' }
$out = New-Item -ItemType Directory -Path "target/identity-$([guid]::NewGuid())" -ErrorAction Stop
Copy-Item -LiteralPath "$dir/run.py","$dir/verify.py" -Destination $out.FullName
python -B -X utf8 "$($out.FullName)/run.py" $jar
if ($LASTEXITCODE -ne 0) { throw '请核对新目录内的运行记录' }
python -B -X utf8 "$($out.FullName)/verify.py" $jar
~~~
