"""Exercise office data and navigation through Edge on a disposable, seeded H2 JVM."""
from unittest.mock import patch

import pytest
from playwright.sync_api import expect

from enterprise_ui_test import browser as browser, login
import local_test_server as server


@pytest.fixture(scope='module')
def office_base(tmp_path_factory):
    # Extend the teaching seed in pytest's private directory. Keep fixture-mode
    # environment isolation, random H2 database, loopback port and all real HTTP routes.
    sql = tmp_path_factory.mktemp('office') / 'office.sql'
    sql.write_text(server.FIXTURE.read_text(encoding='utf-8') + """
        UPDATE campus_term SET ends_on='2199-01-01' WHERE term_id='term_autumn';
        UPDATE campus_offering SET capacity=8 WHERE course_id='crs_01';
        UPDATE score SET score=NULL WHERE scoresheet_id='sh_03a' AND student_id='stu_0105';
        INSERT INTO result_change(change_id,scoresheet_id,student_id,kind,proposed_score,reason,
                                  requested_by,requested_at,open_slot,status)
        VALUES ('supplement','sh_03a','stu_0105','SUPPLEMENT',90.5,'补录核验','t_01',NOW(),1,'PENDING'),
               ('historical','sh_05a','stu_0101','CORRECTION',82,'历史课程更正','t_02',NOW(),1,'PENDING');
        INSERT INTO campus_term VALUES ('paged','翻页测试','2100-01-01','2100-06-30');
        INSERT INTO course(course_id,code,name,owner_teacher_id,created_at)
          SELECT CONCAT('P',X),CONCAT('P',X),CONCAT('翻页课程',X),'t_02','2026-01-01'
          FROM SYSTEM_RANGE(100,150);
        INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity)
          SELECT code,'paged',code,2,10 FROM course WHERE course_id LIKE 'P%';
        INSERT INTO campus_log
          SELECT CONCAT('audit',X),'教务','测试',CONCAT('核查',X),
            CASE WHEN X=1000 THEN '2026-01-01 23:59:59.999999' ELSE '2026-01-02 00:00:00' END
          FROM SYSTEM_RANGE(1000,1150);
        INSERT INTO campus_transfer
          SELECT event_id,'gone','甲','乙',details,'教务','2026-01-01',created_at FROM campus_log
          WHERE event_id<='audit1100';
    """, encoding='utf-8')
    with patch.object(server, 'FIXTURE', sql), server.test_server(verification_fixture=True) as base:
        yield base


@pytest.fixture
def office(browser, office_base):
    errors = []
    with browser.new_context(viewport={'width': 1366, 'height': 850}) as context:
        page = context.new_page()
        page.set_default_timeout(10_000)
        page.on('pageerror', lambda exc: errors.append(str(exc)))
        page.goto(office_base + '/#/login')
        login(page, ('admin01', '123456'))
        expect(page.locator('.edu-hero')).to_contain_text('教务概览')
        yield page
        assert not errors, errors


def test_term_paging_keeps_global_counts_and_limits_the_directory(office):
    page = office
    page.select_option('[data-office-term]', 'paged')
    expect(page.locator('.edu-metrics a[href*="terms?termId=paged"] strong')).to_have_text('51')
    expect(page.locator('.capacity-rows details')).to_have_count(50)
    page.locator('.office-filters [data-list-page="2"]').click()
    expect(page.locator('.capacity-rows details')).to_have_count(1)
    expect(page.locator('.capacity-rows')).to_contain_text('翻页课程150')
    expect(page.locator('.office-occupancy')).to_contain_text('510')
    page.locator('.edu-metrics a[href*="terms?termId=paged"]').click()
    expect(page.locator('[data-office-term]')).to_have_value('paged')
    expect(page.locator('[data-edit-offering]')).to_have_count(50)
    page.locator('.office-filters [data-list-page="2"]').click()
    expect(page.locator('[data-edit-offering]')).to_have_count(1)
    expect(page.locator('[data-edit-offering=P150]')).to_be_visible()
    form = page.locator('[data-office=offering]')
    form.locator('[name=mode]').select_option('repeat')
    form.locator('[name=ref]').select_option('P150')
    form.locator('[name=capacity]').fill('32')
    for term in ('unassigned', 'paged'):
        page.select_option('[data-office-term]', term)
        expect(page.locator('[data-edit-offering=P150]')).to_have_count(0)
        expect(page.locator('[data-office-term]')).to_be_focused()
        expect(form.locator('[name=ref]')).to_have_value('P150')
        expect(form.locator('[name=code]')).to_have_value('P150')
        expect(form.locator('[name=capacity]')).to_have_value('32')
        form.locator('[name=ref]').select_option('P150')
        expect(form.locator('[name=capacity]')).to_have_value('10')
        form.locator('[name=capacity]').fill('32')


def test_scoped_alerts_open_the_correct_editors_and_clear_after_action(office):
    page = office
    page.select_option('[data-office-term]', 'unassigned')
    page.locator('.office-tasks a[href*="reviews?status=todo&termId=unassigned"]').click()
    expect(page.locator('[data-pending]')).to_contain_text('待我审批 1')
    expect(page.locator('.rs-record:visible')).to_contain_text('PY-301')
    page.go_back()
    page.select_option('[data-office-term]', 'term_autumn')
    page.locator('.office-tasks a[href*="reviews?status=todo&termId=term_autumn"]').click()
    expect(page.locator('[data-pending]')).to_contain_text('待我审批 1')
    expect(page.locator('.rs-record:visible')).to_contain_text('DB-201')
    page.go_back()
    alerts = page.locator('.edu-metrics a[href*="alerts?termId=term_autumn"]')
    expect(alerts.locator('strong')).to_have_text('3')
    alerts.click()
    expect(page.locator('[data-office-term]')).to_have_value('term_autumn')
    expect(page.locator('[data-kind=setup]')).to_contain_text('开课未完成 0')
    page.click('[data-kind=full]')
    page.get_by_role('link', name='查看容量').click()
    editor = page.locator('[data-course=crs_01][data-office=edit-offering]')
    expect(editor.locator('[name=capacity]')).to_have_value('8')
    editor.locator('[name=capacity]').fill('10')
    with page.expect_response('**/api/campus/offerings/crs_01') as saved:
        editor.locator('button[type=submit]').click()
    assert saved.value.ok
    expect(page.locator('tr', has_text='JAVA2026A')).to_contain_text('8 / 10')
    page.go_back()
    expect(page.locator('[data-kind=full]')).to_have_text('名额已满 0')
    expect(page.locator('[data-kind=full]')).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('[data-office-term]')).to_have_value('term_autumn')
    expect(page.locator('#campus-view')).to_contain_text('当前范围暂无待处理事项')
    for kind, link in [('missing', '查看成绩'), ('pending', '去审批')]:
        page.click(f'[data-kind={kind}]')
        page.get_by_role('link', name=link, exact=True).click()
        record = page.locator('.rs-record[open]')
        expect(record.locator('summary')).to_contain_text('2026010105')
        expect(record.locator('summary')).to_contain_text('DB-201')
        if kind == 'pending':
            record.locator('[name=decision]').fill('已核对原始成绩')
            record.locator('[value=approve]').click()
            expect(page.locator('[data-pending]')).to_contain_text('待我审批 0')
            assert 'termId=term_autumn' in page.url and 'status=todo' in page.url
            assert 'sheet=' not in page.url and 'student=' not in page.url
            expect(page.get_by_text('该记录已更新，请重新核对。')).to_have_count(0)
        page.go_back()
    expect(page.locator('[data-kind=pending]')).to_have_text('待审批 0')
    expect(page.locator('[data-kind=missing]')).to_have_text('公布后缺分 0')
    expect(page.locator('[data-kind=""]')).to_have_text('全部 0')
    expect(page.locator('#campus-view')).to_contain_text('当前范围暂无待处理事项')
    page.select_option('[data-office-term]', 'unassigned')
    expect(page.locator('[data-kind=setup]')).to_have_text('开课未完成 2')
    page.click('[data-kind=setup]')
    page.locator('tr', has_text='PY-101').get_by_role('link', name='归入学期').click()
    form = page.locator('[data-office=offering]')
    expect(form.locator('[name=mode]')).to_have_value('archive')
    expect(form.locator('[name=ref]')).to_have_value('crs_04')
    form.locator('[name=termId]').select_option('term_autumn')
    with page.expect_response('**/api/campus/offerings') as saved:
        form.locator('button[type=submit]').click()
    assert saved.value.ok
    page.go_back()
    expect(page.locator('[data-kind=setup]')).to_have_text('开课未完成 1')
    tasks = page.get_by_role('region', name='事项列表')
    expect(tasks.locator('tr', has_text='PY-301')).to_have_count(1)
    expect(tasks.locator('tr', has_text='PY-101')).to_have_count(0)
    expect(page.locator('[data-history=log]')).to_contain_text('PY-101')


@pytest.mark.parametrize('tab,kind,total', [('alerts', 'log', 151), ('directory', 'transfers', 101)])
def test_history_by_date_and_keyword_reaches_oldest(office, office_base, tab, kind, total):
    office.goto(office_base + '/#/campus/' + tab)
    host = office.locator(f'[data-history={kind}]')
    records = host.locator('[data-records]')
    host.locator('[name=q]').fill('核查')
    host.locator('[name=start]').fill('2026-01-01')
    host.locator('[name=end]').fill('2026-01-02')
    with office.expect_response(lambda r: '/api/campus/history?' in r.url and 'start=2026-01-01' in r.url):
        host.locator('button[type=submit]').click()
    pages = total // 25 + 1
    expected = [f'核查{1000+i}' for i in reversed(range(total))]
    for page in range(1, pages + 1):
        expect(records).to_contain_text(f'共 {total} 条 · 第 {page} / {pages} 页')
        column = 4 if kind == 'log' else 6
        expect(records.locator(f'tbody td:nth-child({column})')).to_have_text(expected[25*(page-1):25*page])
        if page < pages:
            records.get_by_role('button', name='下一页').click()
    expect(records).to_contain_text('核查1000')
    host.locator('[name=end]').fill('2026-01-01')
    host.locator('button[type=submit]').click()
    expect(records).to_contain_text('共 1 条 · 第 1 / 1 页')
    expect(records).to_contain_text('核查1000')
