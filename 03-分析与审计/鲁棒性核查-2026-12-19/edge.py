"""在一次性 H2 上用本机 Edge 重放旧页面操作，输出局部截图。"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd() / 'tools'))
from playwright.sync_api import sync_playwright, expect
from enterprise_ui_test import login
from local_test_server import test_server
from verify_mysql import api, check_jar


def run(base, browser, output):
    def call(method, path, data):
        status, result = api(base, method, '/api' + path, token=token, body=data)
        assert status == 200, (path, status)
        return result

    def open_page(user, name):
        page = browser.new_page(viewport={'width': 1440, 'height': 980})
        page.set_default_timeout(20000)
        page.goto(base + '/#/login')
        login(page, (user, '123456'))
        page.goto(base + '/#/campus/' + name)
        return page

    def edit(key, code, name):
        data = dict(code=code, name=name, revision=0, expectedTeacherId='t_01')
        assert call('PUT', '/campus/offerings/' + key, data)['revision'] == 1

    def create(code, name):
        return call('POST', '/campus/offerings', dict(
            termId=term['termId'], code=code, name=name, teacherId='t_01', credits=2, capacity=8))['courseId']

    token = None
    token = call('POST', '/auth/login', dict(loginName='admin01', password='123456'))['token']
    term = call('POST', '/campus/terms', dict(title='窗口核验', start='2020-01-01', end='2099-12-31'))
    key = create('QA-A1', '水彩入门')
    other = create('QA-B1', '计算机基础')
    student = open_page('s2026010101', 'enroll')
    row = student.locator(f'tr[data-course="{key}"]')
    expect(row).to_contain_text('水彩入门', timeout=15000)
    edit(key, 'QA-A2', '高等代数')
    expect(row).to_contain_text('QA-A1')
    row.screenshot(path=output / 'enroll-before.png')
    with student.expect_response('**/api/schedule/enroll/' + key) as res:
        row.get_by_role('button', name='选课', exact=True).click()
    print(json.dumps(dict(case='选课', http=res.value.status, result=res.value.json().get('status')), ensure_ascii=False))
    expect(row.get_by_role('button', name='退课', exact=True)).to_be_visible(timeout=15000)
    expect(row).to_contain_text('高等代数')
    row.screenshot(path=output / 'enroll-after.png')
    print('Edge 已回读 QA-A2 的退课按钮', flush=True)
    admin = open_page('admin01', 'transcript')
    admin.locator('[name=classId]').select_option('cls_01')
    select = admin.locator('[name=courseId]')
    select.select_option(other)
    edit(other, 'QA-B2', '统计学')
    expect(select.locator('option:checked')).to_contain_text('QA-B1')
    card = admin.locator('.rs-panel').filter(has=select)
    card.screenshot(path=output / 'require-before.png')
    with admin.expect_response(lambda r: r.url.endswith('/api/results/curriculum') and r.request.method == 'POST') as res:
        admin.get_by_role('button', name='列为必修', exact=True).click()
    print(json.dumps(dict(case='列为必修', http=res.value.status, assigned=res.value.json().get('assigned')), ensure_ascii=False))
    expect(admin.locator('.rs-requirements')).to_contain_text('QA-B2', timeout=15000)
    card.screenshot(path=output / 'require-after.png')
    print('Edge 已回读 QA-B2 的必修行', flush=True)


if __name__ == '__main__':
    jar = Path(sys.argv[1]).resolve(strict=True)
    check_jar(jar)
    output = Path(sys.argv[2])
    output.mkdir(parents=True, exist_ok=True)
    with test_server(verification_fixture=True, jar=jar) as base, sync_playwright() as p:
        browser = p.chromium.launch(channel='msedge')
        try:
            run(base, browser, output)
        finally:
            browser.close()
