# D06 登录页同视口复测

2026 年 12 月 23 日，按交接表「开发时间线」第 47 行复查 12 月 15 日的改动。Git 显示 [14baa72](https://github.com/hjtxsgbbx/student-management-system/commit/14baa722b95ff0ec78c7b7ccafbfe23178491af8) 是 [993e0fd](https://github.com/hjtxsgbbx/student-management-system/commit/993e0fdbb0febfda02b452236bcde80c113be6ad) 的直接父提交。后者删掉标题上方的中英文字样和左下角图注，同时更新样式与资源版本。两次重放均能复现这项改动。

| 视口（CSS 像素） | 修改前 | 修改后 | 实际变化 |
|---|---|---|---|
| 1366 × 870 | [旧版桌面](results/before-1366.png) | [新版桌面](results/after-1366.png) | 两处装饰都消失。标题顶边从 184.59 移到 163.59，上移 21 |
| 390 × 844 | [旧版窄屏](results/before-390.png) | [新版窄屏](results/after-390.png) | 图注原本已隐藏，只能看到上方字样消失。标题顶边仍为 113.52 |

两种宽度下登录名、口令和登录按钮的位置与尺寸均保持不变。桌面按钮为 365 × 48，窄屏为 342 × 48。四个画面均无横向滚动。每个画面分别在空表单和只填写登录名时按回车，8 次都提示对应字段、聚焦并设置 `aria-invalid`，没有发送登录请求。

## 复查条件

[测量记录](results/measurements.json)保留提交及资源树标识、控件坐标、拦截结果与图片摘要。第一次重放的图片原样归档。第二次重放的布局、可见性和空值校验结果一致，旧版窄屏图片的文件摘要有差异。摘要可核对归档文件，跨运行比较以元素和坐标为准。

[重放脚本](replay.py)从两个版本的 `backend/src/main/resources/static/` 直接读取资源。采用 Windows、Edge 159.0.4402.72 无头模式、Playwright 1.65.1、浅色、减少动态效果、1 倍像素比。浏览器请求在本地拦截，登录选项使用同一组模拟响应，关闭演示与自助注册。未使用生产服务、真实账号或真实移动设备。

在包含这两个提交的仓库根目录，准备好 Git、Python、Playwright 和 Edge 后运行以下命令。脚本只接受新输出目录。

~~~powershell
$script = (Get-ChildItem -Path '02-交付报告' -Recurse -File -Filter replay.py | Where-Object { $_.Directory.Name -eq 'D06' } | Select-Object -First 1).FullName
python -B -X utf8 $script "backend/target/d06-$([Guid]::NewGuid())"
~~~

这次 AI 技术复测只补充 D06 的页面交付证据。实验一图 4 的五项个人原型记录仍单独保留。这里只核对了与原型必填校验和窄屏显示相似的行为，无法认定后续实现者、同学的视觉偏好或审批意见。登录成功与会话处理也超出本次范围。
