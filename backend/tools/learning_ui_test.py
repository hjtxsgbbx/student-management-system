"""Folio 课程深化：独立种子运行，覆盖查询、整班粘贴和学生详情。"""
from uuid import uuid4

import pytest
from playwright.sync_api import expect
from e2e_test import BASE, STUDENT, TEACHER, browser, login, page  # noqa: F401


def test_catalog_search_filter_sort_and_view_preserve_focus(page):
    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/courses')
    field = page.get_by_role('searchbox', name='搜索课程')
    expect(field).to_be_visible()
    calls = []
    page.on('request', lambda r: calls.append(r.url) if '/api/teacher/courses' in r.url else None)
    field.fill('JavaWeb')
    expect(field).to_be_focused()
    expect(page.locator('.course-card')).to_have_count(1)
    page.get_by_role('button', name='列表视图').click()
    expect(page.locator('.course-list tbody tr')).to_have_count(1)
    field.fill('没有这门课')
    expect(page.get_by_text('没有匹配的课程', exact=True)).to_be_visible()
    page.get_by_role('button', name='清除条件').click()
    page.get_by_role('button', name='卡片视图').click()
    expect(page.locator('.course-card')).to_have_count(4)
    page.select_option('#catalog-status', 'pending')
    expect(page.locator('.course-card')).to_have_count(2)
    assert not calls


def test_course_overview_scopes_statistics_and_links(page):
    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/courses/crs_01?view=overview')
    expect(page.locator('#course-recorded')).to_have_text('6 / 8')
    expect(page.locator('#course-groups [data-overview-group]')).to_have_count(2)
    page.get_by_role('button', name='仅已公布').click()
    expect(page.locator('#course-distribution')).to_contain_text('暂无已公布分数')
    page.locator('[data-overview-group="grp_01b"]').click()
    expect(page.locator('#group-select')).to_have_value('grp_01b')
    expect(page.locator('input[data-student="stu_0201"]')).to_be_visible()


def open_paste(page, group='grp_01a', course='crs_01'):
    page.goto(BASE + '/#/teacher/courses/' + course + '?group=' + group)
    page.get_by_role('button', name='粘贴录分', exact=True).click()
    expect(page.get_by_role('dialog', name='粘贴录分')).to_be_visible()
    return page.get_by_role('textbox', name='表格数据')


def test_paste_validation_blocks_all_writes_and_keeps_zero(page):
    login(page, TEACHER)
    field = open_paste(page)
    writes = []
    page.on('request', lambda r: writes.append(r.url) if r.method == 'PUT' else None)
    field.fill('学号\t成绩\n2026010101\t0\n2026010102\t101\n2026010102\t78\n9999999999\t80')
    page.get_by_role('button', name='预览变更').click()
    expect(page.locator('#paste-preview')).to_contain_text('重复学号')
    expect(page.locator('#paste-preview')).to_contain_text('不在本班')
    expect(page.locator('#paste-save')).to_be_disabled()
    field.fill('学号,姓名,成绩\n2026010101,张伟,0\n2026010102,李静,')
    page.get_by_role('button', name='预览变更').click()
    expect(page.locator('#paste-preview')).to_contain_text('跳过 1')
    expect(page.locator('#paste-save')).to_be_enabled()
    page.keyboard.press('Escape')
    expect(page.get_by_role('dialog')).to_have_count(0)
    expect(page.get_by_role('button', name='粘贴录分', exact=True)).to_be_focused()
    assert not writes


def test_paste_preview_invalidates_when_text_changes(page):
    login(page, TEACHER)
    field = open_paste(page)
    field.fill('2026010101\t79')
    page.get_by_role('button', name='预览变更').click()
    expect(page.locator('#paste-save')).to_be_enabled()
    field.fill('2026010101\t88')
    expect(page.locator('#paste-save')).to_be_disabled()
    expect(page.locator('#paste-preview')).to_contain_text('重新预览')


def test_student_course_detail_unpublished_and_zero(page):
    login(page, STUDENT)
    page.get_by_role('link', name='JavaWeb 应用开发', exact=True).click()
    expect(page.locator('#student-course-detail')).to_contain_text('成绩尚未公布')
    expect(page.locator('#detail-score')).to_have_count(0)
    page.goto(BASE + '/#/student/courses/crs_05')
    expect(page.locator('#detail-score')).to_have_text('0.0')
    expect(page.locator('#student-course-detail')).to_contain_text('未通过')
    page.goto(BASE + '/#/student/courses/crs_03')
    expect(page.locator('#student-course-detail')).to_contain_text('主键和外键')
    page.reload()
    expect(page.locator('#detail-score')).to_have_text('42.0')


def test_student_course_detail_mobile_and_unknown_course(page):
    page.set_viewport_size({'width': 360, 'height': 780})
    login(page, STUDENT)
    page.goto(BASE + '/#/student/courses/crs_03')
    expect(page.locator('#detail-score')).to_be_visible()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.goto(BASE + '/#/student/courses/not-owned')
    expect(page.get_by_text('未找到这门课程', exact=True)).to_be_visible()
    expect(page.locator('#detail-score')).to_have_count(0)



def create_course(page, count=6):
    """Only touches the suite's isolated seed; gives each write test its own class."""
    return page.evaluate("""async ({tag, count}) => {
        const course = await api('POST', '/api/teacher/courses', {code:'UI-'+tag, name:'录分验收 '+tag});
        const clazz = await api('POST', '/api/classes', {name:'Folio 验收班 '+tag});
        const students=[];
        for(let i=0;i<count;i++) {
            const sno=String(parseInt(tag,16)).padStart(9,'0')+String(i).padStart(3,'0');
            const row=await api('POST','/api/student-accounts',{name:'验收学生'+i,sno,classId:clazz.classId,dryRun:false});
            students.push({studentId:row.studentId,sno:row.sno});
        }
        await api('POST','/api/teacher/courses/'+course.courseId+'/members:bulk',{classId:clazz.classId,dryRun:false});
        const members=await api('GET','/api/teacher/courses/'+course.courseId+'/members');
        const group=members.groups[0].groupId;
        return {course:course.courseId,classId:clazz.classId,group,students,url:'/api/teacher/courses/'+course.courseId+'/scoresheets/'+group};
    }""", {'tag': uuid4().hex[:7].upper(), 'count': count})


def test_overview_dirty_guard_prompts_once_and_members_tab_still_works(page):
    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/courses/crs_01?group=grp_01a')
    page.get_by_label('张伟的成绩').fill('83')
    prompts=[]
    def dismiss(dialog):
        prompts.append(dialog.message)
        dialog.dismiss()
    page.on('dialog', dismiss)
    # The click changes the hash; wait for its guard before checking the old form.
    with page.expect_event('dialog'):
        page.locator('[data-tab="overview"]').click()
    expect(page).to_have_url(BASE + '/#/teacher/courses/crs_01?group=grp_01a')
    expect(page.get_by_label('张伟的成绩')).to_have_value('83')
    assert len(prompts)==1
    page.remove_listener('dialog', dismiss)
    def accept(dialog):
        prompts.append(dialog.message)
        dialog.accept()
    page.on('dialog', accept)
    page.locator('[data-tab="overview"]').click()
    expect(page.locator('#course-recorded')).to_be_visible()
    assert len(prompts)==2
    page.locator('[data-tab="members"]').click()
    expect(page.locator('.member-table').first).to_be_visible()
    page.locator('[data-tab="scores"]').click()
    expect(page.locator('.score-input').first).to_be_visible()


def test_paste_name_and_csv_syntax_errors_keep_input(page):
    login(page, TEACHER)
    field=open_paste(page)
    field.fill('学号,姓名,成绩\n2026010101,错误姓名,80')
    page.click('#paste-review')
    expect(page.locator('#paste-preview')).to_contain_text('姓名应为 张伟')
    expect(page.locator('#paste-save')).to_be_disabled()
    field.fill('2026010101,"78')
    page.click('#paste-review')
    expect(page.locator('#paste-preview')).to_contain_text('引号没有闭合')
    expect(field).to_have_value('2026010101,"78')


def test_editing_during_preview_does_not_restore_old_save(page):
    login(page, TEACHER)
    field=open_paste(page)
    field.fill('2026010101\t81')
    pending=[]
    def hold_first(route):
        if not pending: pending.append(route)
        else: route.continue_()
    page.route('**/scoresheets/**',hold_first)
    page.click('#paste-review')
    field.fill('2026010101\t93')
    assert len(pending)==1
    response=pending[0].fetch()
    pending[0].fulfill(response=response)
    expect(page.locator('#paste-review')).to_be_enabled()
    expect(page.locator('#paste-preview')).to_contain_text('重新预览')
    expect(page.locator('#paste-save')).to_be_disabled()


def test_cancelled_preview_does_not_populate_reopened_dialog(page):
    login(page, TEACHER)
    field=open_paste(page)
    field.fill('2026010101\t81')
    pending=[]
    def hold_first(route):
        if not pending: pending.append(route)
        else: route.continue_()
    page.route('**/scoresheets/**',hold_first)
    page.click('#paste-review')
    page.keyboard.press('Escape')
    page.click('#paste-scores')
    expect(page.locator('#paste-data')).to_have_value('')
    assert len(pending)==1
    response=pending[0].fetch()
    with page.expect_response(lambda r:'/scoresheets/' in r.url):
        pending[0].fulfill(response=response)
    expect(page.locator('#paste-preview')).to_contain_text('预览只核对数据')
    expect(page.locator('#paste-save')).to_be_disabled()


def test_student_local_search_and_sort_do_not_refetch(page):
    login(page, STUDENT)
    field=page.get_by_role('searchbox', name='搜索我的课程')
    expect(field).to_be_visible()
    calls=[]
    page.on('request',lambda r:calls.append(r.url) if '/api/student/' in r.url else None)
    field.fill('DB-201')
    expect(field).to_be_focused()
    expect(page.locator('.student-courses tbody tr:visible')).to_have_count(1)
    expect(page.locator('#student-match-count')).to_have_text('1 / 4 门')
    field.fill('无匹配')
    expect(page.locator('#student-search-empty')).to_be_visible()
    page.click('#student-clear-search')
    page.select_option('#student-course-sort','score')
    expect(page.locator('.student-courses tbody tr').first).to_contain_text('42.0')
    assert not calls


@pytest.mark.parametrize('width',[320,390,768])
def test_new_surfaces_fit_narrow_screens_and_paste_controls_reachable(page,width):
    page.set_viewport_size({'width':width,'height':844})
    login(page, TEACHER)
    for route, selector in [('teacher/courses','#catalog-results'),('teacher/courses/crs_01?view=overview','#course-overview'),('teacher/courses/crs_01?group=grp_01a','#paste-scores')]:
        page.goto(BASE+'/#/'+route)
        expect(page.locator(selector)).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),route
    page.click('#paste-scores')
    page.fill('#paste-data','2026010101\t81')
    page.click('#paste-review')
    expect(page.locator('#paste-save')).to_be_enabled()
    save=page.locator('#paste-save')
    save.scroll_into_view_if_needed()
    assert save.evaluate('e=>{const r=e.getBoundingClientRect();return e.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2))}')
    assert page.locator('.paste-dialog').evaluate('e=>e.scrollWidth<=e.clientWidth')


def test_paste_saves_across_all_pages_without_touching_other_members(page):
    login(page, TEACHER)
    fixture=create_course(page,103)
    # Keep one unrelated saved value to prove that import is a partial update.
    page.evaluate("""async ({url, students})=>{
        const sheet=await api('GET',url);
        await api('PUT',url,{version:sheet.version,scores:[{studentId:students[50].studentId,score:56.2}]});
    }""",fixture)
    field=open_paste(page,fixture['group'],fixture['course'])
    text=fixture['students'][0]['sno']+'\t0\n'+fixture['students'][-1]['sno']+'\t88.5'
    field.fill(text)
    calls=[]
    page.on('request',lambda r:calls.append(r.url) if 'page=2&pageSize=100' in r.url else None)
    page.click('#paste-review')
    expect(page.locator('#paste-preview')).to_contain_text('本班共 103 人')
    expect(page.locator('#paste-save')).to_be_enabled()
    assert calls
    page.click('#paste-save')
    expect(page.get_by_role('dialog')).to_have_count(0)
    result=page.evaluate("""async ({url})=>{
        const a=await api('GET',url+'?pageSize=100');
        const b=await api('GET',url+'?page=2&pageSize=100');
        return {locked:a.locked,scores:[...a.scores,...b.scores]};
    }""",fixture)
    scores={r['studentId']:r['score'] for r in result['scores']}
    assert result['locked'] is False
    assert scores[fixture['students'][0]['studentId']]==0
    assert scores[fixture['students'][-1]['studentId']]==88.5
    assert scores[fixture['students'][50]['studentId']]==56.2
    assert sum(v is None for v in scores.values())==100


def test_paste_stale_version_preserves_text_and_never_overwrites(page):
    login(page, TEACHER)
    fixture=create_course(page,2)
    field=open_paste(page,fixture['group'],fixture['course'])
    text=fixture['students'][0]['sno']+'\t72'
    field.fill(text)
    page.click('#paste-review')
    expect(page.locator('#paste-save')).to_be_enabled()
    page.evaluate("""async ({url, students})=>{
        const sheet=await api('GET',url);
        await api('PUT',url,{version:sheet.version,scores:[{studentId:students[0].studentId,score:91}]});
    }""",fixture)
    page.click('#paste-save')
    expect(page.locator('#paste-preview')).to_contain_text('另一窗口更新')
    expect(field).to_have_value(text)
    expect(page.locator('#paste-save')).to_be_disabled()
    latest=page.evaluate("async ({url})=>(await api('GET',url)).scores[0].score",fixture)
    assert latest==91
    page.click('#paste-review')
    expect(page.locator('#paste-preview')).to_contain_text('91')
    expect(page.locator('#paste-save')).to_be_enabled()


def test_paste_publication_race_reports_locked_and_preserves_text(page):
    login(page, TEACHER)
    fixture=create_course(page,1)
    page.evaluate("""async ({url, students})=>{
        const sheet=await api('GET',url);
        await api('PUT',url,{version:sheet.version,scores:[{studentId:students[0].studentId,score:70}]});
    }""",fixture)
    field=open_paste(page,fixture['group'],fixture['course'])
    text=fixture['students'][0]['sno']+'\t75'
    field.fill(text)
    page.click('#paste-review')
    expect(page.locator('#paste-save')).to_be_enabled()
    page.evaluate("async ({url})=>api('POST',url+'/confirm')",fixture)
    page.click('#paste-save')
    expect(page.locator('#paste-preview')).to_contain_text('另一窗口公布')
    expect(field).to_have_value(text)
    expect(page.locator('#paste-save')).to_be_disabled()
    latest=page.evaluate("async ({url})=>api('GET',url)",fixture)
    assert latest['locked'] is True
    assert latest['scores'][0]['score']==70



def test_paste_rejects_membership_change_during_paginated_read(page):
    login(page, TEACHER)
    fixture=create_course(page,101)
    field=open_paste(page,fixture['group'],fixture['course'])
    field.fill(fixture['students'][0]['sno']+'\t78')
    pending=[]
    def hold_first_page_two(route):
        if not pending:
            pending.append(route)
        else:
            route.continue_()
    page.route(lambda url:'/scoresheets/' in url and 'page=2&pageSize=100' in url,hold_first_page_two)
    with page.expect_request(lambda r:'/scoresheets/' in r.url and 'page=2&pageSize=100' in r.url):
        page.click('#paste-review')
    page.evaluate('true')
    assert len(pending)==1
    page.evaluate("""async ({course,classId,tag,students})=>{
        const sno=tag.slice(0,8);
        const created=await api('POST','/api/student-accounts',{name:'并发替换学生',sno,classId,dryRun:false});
        await api('DELETE','/api/teacher/courses/'+course+'/members/'+students[0].studentId);
        await api('POST','/api/teacher/courses/'+course+'/members',{studentId:created.studentId});
    }""",{**fixture,'tag':fixture['students'][0]['sno'][:-3]})
    # Delete the first observed blank member and add a lower-sorting replacement;
    # the total remains 101 while the second page shifts.
    response=pending[0].fetch()
    pending[0].fulfill(response=response)
    expect(page.locator('#paste-preview')).to_contain_text('班级成员在读取期间发生了变化')
    expect(page.locator('#paste-save')).to_be_disabled()
    assert field.input_value().endswith('78')
