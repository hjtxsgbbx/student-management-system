"""Check same-role login responses with mismatched identifiers. Run from backend."""
import json
import sys
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

sys.dont_write_bytecode = True
sys.path.insert(0, 'tools')
from enterprise_ui_test import client_page, mock_identity, auth_options
from playwright.sync_api import expect, sync_playwright


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def observe(browser, role, width):
    origin = 'http://folio.test'
    fixture = client_page.__wrapped__(browser, origin)
    page = next(fixture)
    page.set_viewport_size({'width': width, 'height': 920})
    page.set_default_timeout(15000)
    try:
        mock = mock_identity(page, role)
        page.route('**/api/auth/options', lambda route: route.fulfill(json=auth_options()))
        if role == 'STUDENT':
            profile = dict(studentId=mock['userId'], name=mock['name'], sno='20260001',
                           classId=None, className=None, classLabel='未分班')
            page.route('**/api/student/me', lambda route: route.fulfill(json=profile))
            page.route('**/api/student/courses', lambda route: route.fulfill(
                json={'items': [], 'total': 0, 'passLine': 60}))
        page.route('**/api/auth/login', lambda route: route.fulfill(
            json={'user': {**mock, 'userId': 'other-same-role'}}), times=1)
        page.goto(origin + '/#/login')
        for mismatch in (True, False):
            page.fill('#loginName', 'sample-user')
            page.fill('#password', 'mocked-password')
            with page.expect_response('**/api/auth/login') as login, page.expect_response('**/api/me') as me:
                page.click('#login-btn')
            actual, session = login.value.json()['user'], me.value.json()
            assert actual['role'] == session['role'] == role
            assert (actual['userId'] != session['userId']) == mismatch
            if mismatch:
                expect(page.get_by_text('登录账号已改变，请刷新页面。', exact=True)).to_be_visible()
                expect(page).to_have_url(origin + '/#/login')
                expect(page.locator('.rail')).to_have_count(0)
                assert page.evaluate('Store.me===null && Store.token===null && Store.csrf===null')
            else:
                path = '/teacher/dashboard' if role == 'TEACHER' else '/student/grades'
                expect(page).to_have_url(origin + '/#' + path)
                expect(page.locator('.rail')).to_be_visible()
                assert page.evaluate('Store.me.userId') == session['userId']
        assert next(fixture, None) is None
        return dict(role=role, width=width, mismatchRejected=True, cleared=True, normalLogin=True)
    finally:
        fixture.close()


def main(jar, output):
    assert not output.exists()
    with ZipFile(jar) as app:
        for asset in Path('src/main/resources/static').rglob('*'):
            if asset.is_file():
                name = asset.relative_to('src/main/resources').as_posix()
                assert asset.read_bytes() == app.read('BOOT-INF/classes/' + name)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge')
        result = dict(utc=datetime.now(timezone.utc).isoformat(), jar=digest(jar),
                      browser=browser.version, script=digest(Path(__file__)),
                      fixture=digest(Path('tools/enterprise_ui_test.py')),
                      cases=[observe(browser, role, width) for role in ('TEACHER','STUDENT')
                             for width in (320,1280)])
        browser.close()
    output.write_text(json.dumps(result, indent=2) + '\n', 'utf8', newline='\n')
    print('PASS 4 mismatches rejected, session cleared and 4 matching logins')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Use Python without optimization')
    main(*map(Path, sys.argv[1:]))
