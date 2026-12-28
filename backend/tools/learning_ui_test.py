"""Folio 课程深化：独立种子运行，覆盖查询、整班粘贴和学生详情。"""
from uuid import uuid4

import pytest
from playwright.sync_api import expect
from e2e_test import BASE, STUDENT, TEACHER, browser as browser, hold_request, login, page as page


def open_student_courses(page):
    # Grades and the book list have the same search and sort controls.
    page.locator('.rail a[href="#/student/courses"]').click()
    expect(page.locator('.reading-desk #student-course-search')).to_be_visible()


def test_catalog_search_filter_sort_and_view_preserve_focus(page):
    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/courses')
    field = page.get_by_role('searchbox', name='搜索课程')
    expect(field).to_be_visible()
    jacket = page.locator('.course-card', has_text='Web 前端基础')
    expect(jacket.locator('header .etch')).to_be_visible()
    before = jacket.evaluate("e => e.style.getPropertyValue('--cloth')")
    assert before
    calls = []
    page.on('request', lambda r: calls.append(r.url) if '/api/teacher/courses' in r.url else None)
    field.fill('前端基础')
    page.select_option('#catalog-sort', 'name')
    expect(page.locator('.course-card')).to_have_count(1)
    assert jacket.evaluate("e => e.style.getPropertyValue('--cloth')") == before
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
    expect(page.locator('[data-catalog-filter=pending]')).to_have_attribute('aria-pressed', 'true')
    page.click('[data-catalog-filter=low]')
    expect(page.locator('#catalog-status')).to_have_value('low')
    page.click('[data-catalog-filter=low]')
    expect(page.locator('.course-card')).to_have_count(4)
    page.click('[data-catalog-filter=pending]')
    expect(page.locator('.course-card')).to_have_count(2)
    assert not calls
    # The entire jacket is a link. The separate delete button must stay outside it.
    jacket.locator('header').click(position={'x': 12, 'y': 12})
    expect(page.locator('#course-overview')).to_be_visible()


@pytest.mark.parametrize('width', [320, 375, 768, 1280])
def test_catalog_visible_course_statistics_including_zero(page, width):
    page.set_viewport_size({'width': width, 'height': 820})
    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/courses')
    labels = ['学生数', '未录入', '不及格']
    expected = [
        ('JavaWeb 应用开发', ['8', '2', '3']),
        ('Web 前端基础', ['4', '1', '2']),
        ('数据库应用', ['3', '0', '1']),
        ('Python 程序设计', ['0', '0', '0']),
    ]
    expect(page.locator('.course-card')).to_have_count(len(expected))
    for name, counts in expected:
        card = page.locator('.course-card', has_text=name)
        expect(card).to_be_visible()
        expect(card.locator('.course-stats dt')).to_have_text(labels)
        expect(card.locator('.course-stats dd')).to_have_text(counts)
        for cell in card.locator('.course-stats dt, .course-stats dd').all():
            expect(cell).to_be_visible()
            assert cell.evaluate("e => e.scrollWidth <= e.clientWidth + 1")
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    switch = page.get_by_role('button', name='列表视图')
    switch.focus()
    switch.press('Enter')
    table = page.locator('.course-list')
    expect(table.locator('tbody tr')).to_have_count(len(expected))
    page.keyboard.press('Tab')
    expect(table.locator('.row-link').first).to_be_focused()
    assert table.evaluate("e => e.parentElement.scrollWidth <= e.parentElement.clientWidth")
    expect(table.locator('th.num[scope=col]')).to_have_text(labels)
    for label in labels:
        expect(table.get_by_role('columnheader', name=label, exact=True)).to_have_count(1)
    for name, counts in expected:
        stat = table.locator('tbody tr', has_text=name).locator('td.num')
        expect(stat).to_have_text(counts)
        for label, cell in zip(labels, stat.all(), strict=True):
            expect(cell).to_be_visible()
            if width <= 960:
                assert cell.evaluate(
                    """e => getComputedStyle(e, '::before').content === JSON.stringify(e.dataset.label)"""
                ) and cell.get_attribute('data-label') == label
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def hold_opening_clock(page):
    """Stop the request deadline separately from the Web Animations timeline."""
    page.clock.install(time="2026-12-14T08:30:00Z")
    page.clock.pause_at("2026-12-14T08:30:01Z")


def test_shan_slow_overview_releases_cover_and_finishes_navigation(page):
    page.emulate_media(reduced_motion='no-preference')
    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/courses')
    card = page.locator('.course-card').filter(has_text='JavaWeb 应用开发').first
    expect(card).to_be_visible()
    hold_opening_clock(page)
    pending = []
    gradebook = BASE + '/api/teacher/gradebook'
    page.route(gradebook, lambda request: pending.append(request), times=1)
    with page.expect_request(gradebook):
        card.click()
    layer = page.locator('.course-flight')
    expect(layer).to_have_count(1)
    page.clock.run_for(221)
    expect(layer).to_have_count(0)
    pending[0].continue_()
    expect(page.locator('#course-overview .bound-heading h1')).to_have_text('JavaWeb 应用开发')
    expect(layer).to_have_count(0)


def hold_opening(page):
    """Inspect the real animation independently of frame rate and server latency."""
    hold_opening_clock(page)
    page.evaluate("""() => {
        window.openings = 0;
        new MutationObserver(records => {
            for (const record of records) for (const node of record.addedNodes) {
                if (!node.matches?.('.opening-cover')) continue;
                window.openings++;
                const host = node.closest('.course-flight,.book-reader');
                host?.getAnimations({subtree:true}).forEach(a => a.pause());
                if (host?.classList.contains('returning')) {
                    // Keep the destination jacket at the angle measured by Volumes.arrive.
                    const book = document.querySelector('#featured-book .volume-cover');
                    book?.getAnimations().find(a => a.animationName === 'select-jacket')?.pause();
                }
            }
        }).observe(document.body, {childList:true, subtree:true});
    }""")


def test_cover_tracks_pointer_and_resets_before_edit_actions(page):
    page.emulate_media(reduced_motion="no-preference")
    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/courses')
    card = page.locator('.course-card').first
    face = card.locator('header')
    face.hover(position={'x': 40, 'y': 33})
    page.wait_for_function("""() => {
        const art=document.querySelector('.course-card[data-lift] header .etch');
        return art && parseFloat(getComputedStyle(art).translate)<-1;
    }""")
    face.hover(position={'x': face.bounding_box()['width'] - 35, 'y': 80})
    page.wait_for_function("""() =>
        parseFloat(getComputedStyle(document.querySelector('.course-card .etch')).translate)>1""")
    # Translating an ancestor of the link can shrink its stretched hit area.
    assert face.evaluate("""header => {
        const r = header.getBoundingClientRect(), link = header.querySelector('h3 a');
        return [[12,12],[r.width/2,r.height/2],[r.width-24,60]].every(([x,y]) =>
            document.elementFromPoint(r.x+x,r.y+y)?.closest('a') === link);
    }""")
    card.locator('[data-catalog-delete]').hover()
    expect(card).not_to_have_attribute('data-lift', '')
    expect(card).to_have_css('rotate', 'none')
    face.hover()
    page.evaluate("FolioAtmosphere.setMotion('paused')")
    expect(card).not_to_have_attribute('data-lift', '')
    expect(card.locator('.etch')).to_have_css('translate', 'none')
    expect(card).to_have_css('rotate', 'none')


def test_shan_catalog_card_opening_preserves_native_navigation(page):
    page.emulate_media(reduced_motion='no-preference')
    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/courses')
    page.fill('#catalog-search', 'Web 前端基础')
    card = page.locator('.course-card')
    hold_opening(page)
    card.locator('[data-catalog-delete]').click()
    expect(page.get_by_role('dialog')).to_be_visible()
    page.keyboard.press('Escape')
    assert page.evaluate('window.openings') == 0
    # Body of the card and the named link should both follow the same URL.
    url = card.locator('h3 a').get_attribute('href')
    color = card.evaluate("e => e.style.getPropertyValue('--cloth')")
    card.click()
    expect(page).to_have_url(BASE + '/' + url)
    expect(page.locator('#course-overview')).to_be_visible()
    layer = page.locator('.course-flight')
    expect(layer).to_have_attribute('aria-hidden', 'true')
    expect(layer.locator('.opening-title strong')).to_have_text('Web 前端基础')
    assert layer.locator('.opening-cover').evaluate("e => e.style.getPropertyValue('--cloth')") == color
    # The jacket should expand into the actual header without a full-screen
    # overlay, a second zoom or a gap between the two title positions.
    assert layer.locator('.course-veil').count() == 0
    phases = layer.evaluate("""host => {
        const all = host.getAnimations({subtree:true});
        const end = Math.max(...host.getAnimations().map(a => a.effect.getComputedTiming().endTime));
        const target = document.querySelector('#course-overview .bound-heading').getBoundingClientRect();
        const heading = document.querySelector('#course-overview h1').getBoundingClientRect();
        return [0, .45, .81, 1].map(stage => {
            for (const a of all) a.currentTime = end * stage;
            const r = host.getBoundingClientRect();
            const text = host.querySelector('.opening-title strong').getBoundingClientRect();
            return [r.width, Math.abs(r.left-target.left)+Math.abs(r.top-target.top),
                    Math.abs(text.left-heading.left)+Math.abs(text.top-heading.top),
                    Number(getComputedStyle(host).opacity), target.width];
        });
    }""")
    assert phases[0][0] < phases[1][0] < phases[2][0]
    assert phases[2][0] == pytest.approx(phases[2][4], abs=1)
    assert phases[2][1] < 1 and phases[2][2] < 1
    assert phases[2][3] == 1 and phases[3][3] == 0
    page.go_back()
    expect(layer).to_have_count(0)
    expect(page.locator('#catalog-search')).to_have_value('Web 前端基础')
    page.emulate_media(reduced_motion='reduce')
    expect(page.locator('html')).to_have_attribute('data-motion', 'paused')
    card.locator('.course-open').press('Enter')
    expect(page).to_have_url(BASE + '/' + url)
    expect(page.locator('#course-overview')).to_be_visible()
    assert page.evaluate('window.openings') == 1


def test_shan_return_to_scrolled_sorted_jacket(page):
    page.emulate_media(reduced_motion='no-preference')
    page.set_viewport_size({'width': 390, 'height': 790})
    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/courses')
    page.select_option('#catalog-sort', 'name')
    card = page.locator('.course-card').last
    card.scroll_into_view_if_needed()
    top = page.locator('.body').evaluate('node => node.scrollTop')
    assert top > 0
    name = card.locator('h3').inner_text()
    card.click()
    expect(page.locator('.bound-heading h1')).to_have_text(name)
    expect(page.locator('.course-flight')).to_have_count(0)
    hold_opening(page)
    page.go_back()
    expect(page.locator('#catalog-sort')).to_have_value('name')
    expect(page.locator('.course-flight.returning strong')).to_have_text(name)
    assert page.locator('.body').evaluate('node => node.scrollTop') == pytest.approx(top, abs=2)
    page.keyboard.press('Escape')
    expect(page.locator('.course-flight')).to_have_count(0)
    expect(card).to_be_in_viewport()


def test_shan_board_turn_finishes_on_its_own(page):
    page.emulate_media(reduced_motion='no-preference')
    login(page, TEACHER)
    entry = page.locator('.board-queue a[href*="group=grp_01b"]')
    expect(entry).to_be_visible()
    page.evaluate("""() => {
        document.addEventListener('folio:route-start', () => {
            window.openingTitle = document.querySelector('.opening-title strong')?.textContent;
        }, {once:true});
    }""")
    entry.press('Enter')
    expect(page.locator('#group-select')).to_have_value('grp_01b')
    assert page.evaluate('window.openingTitle') == 'JavaWeb 应用开发'
    expect(page.locator('.course-flight')).to_have_count(0)


@pytest.mark.parametrize('width,touch', [(390, True), (1366, False)])
def test_shan_detail_link_stays_under_pointer_during_opening(browser, width, touch):
    page = browser.new_page(viewport={'width': width, 'height': 820},
                            has_touch=touch, reduced_motion='no-preference')
    try:
        login(page, STUDENT)
        open_student_courses(page)
        page.fill('#student-course-search', 'DB-201')
        hold_opening(page)
        page.locator('.volume-cover:visible').click()
        link = page.locator('.book-reader[open] .folio a')
        # Pin the early frame where finishing the transform would move the link.
        point = link.evaluate("""a => {
            const animations = a.closest('dialog').getAnimations({subtree:true});
            for (const player of animations) player.currentTime = 90;
            const rect = a.getBoundingClientRect();
            const x = rect.left + rect.width / 2, y = rect.top + rect.height / 2;
            return {x, y, hit: document.elementFromPoint(x, y) === a};
        }""")
        assert point['hit']
        if touch:
            page.touchscreen.tap(point['x'], point['y'])
        else:
            page.mouse.click(point['x'], point['y'])
        expect(page.locator('#detail-score')).to_have_text('42.0')
        expect(page.locator('.book-reader')).to_have_count(0)
    finally:
        page.close()


def test_shan_mobile_reader_can_be_interrupted(page):
    page.emulate_media(reduced_motion='no-preference')
    page.set_viewport_size({'width': 390, 'height': 844})
    login(page, STUDENT)
    open_student_courses(page)
    page.fill('#student-course-search', 'DB-201')
    hold_opening(page)
    page.locator('.volume-cover:visible').click()
    expect(page.locator('.book-reader .opening-cover')).to_contain_text('数据库应用')
    page.keyboard.press('Escape')
    expect(page.locator('.book-reader')).to_have_count(0)
    expect(page.locator('.volume-cover:visible')).to_be_focused()
    page.locator('.student-courses .row-link:visible').click()
    expect(page.locator('#detail-score')).to_have_text('42.0')
    expect(page.locator('.course-flight .opening-title')).to_contain_text('DB-201')
    page.keyboard.press('Escape')
    expect(page.locator('.course-flight')).to_have_count(0)
    assert page.evaluate('window.openings') == 2

    # The skeleton has no jacket. Inspect the actual reverse transform after the list arrives.
    page.go_back()
    link = page.locator('.student-courses .row-link:visible')
    expect(link).to_be_focused()
    expect(page.locator('#student-course-search')).to_have_value('DB-201')
    returning = page.locator('.course-flight.returning')
    expect(returning.locator('.opening-cover')).to_have_count(1)
    expect(returning.locator('.opening-title')).to_contain_text('DB-201')
    assert returning.evaluate("""layer => {
        const move = layer.getAnimations().find(a => a.effect.getKeyframes().some(k => k.transform));
        if (!move) return false;
        move.currentTime = move.effect.getComputedTiming().endTime;
        const r = layer.getBoundingClientRect();
        const book = document.querySelector('#featured-book .volume-cover').getBoundingClientRect();
        return ['top','left','width','height'].every(k => Math.abs(r[k] - book[k]) < 1);
    }""")
    page.emulate_media(reduced_motion='reduce')
    expect(returning).to_have_count(0)
    link.press('Enter')
    expect(page.locator('#detail-score')).to_have_text('42.0')
    page.go_back()
    expect(link).to_be_focused()
    expect(page.locator('.course-flight')).to_have_count(0)
    assert page.evaluate('window.openings') == 3


@pytest.mark.parametrize('role,width', [(TEACHER, 1366), (STUDENT, 390)])
def test_shan_each_binding_keeps_its_artwork_and_can_be_interrupted(page, role, width):
    page.emulate_media(reduced_motion='no-preference')
    page.set_viewport_size({'width': width, 'height': 844})
    login(page, role)
    if role == TEACHER:
        page.goto(BASE + '/#/teacher/courses')
    else:
        open_student_courses(page)
    card = '.course-card' if role == TEACHER else '.volume-cover'
    layer = page.locator('.course-flight' if role == TEACHER else '.book-reader[open]')
    hold_opening(page)
    for motif, gesture, binding in [
        ('java', 'stack', 'fold'), ('web', 'assemble', 'scroll'),
        ('database', 'query', 'leaf'), ('python', 'coil', 'wave'),
    ]:
        if role == STUDENT:
            index = ['java', 'web', 'database', 'python'].index(motif)
            choice = page.locator('[data-choose]').nth(index)
            if choice.get_attribute('aria-pressed') != 'true':
                choice.click()
        origin = page.locator(card, has=page.locator(f'.etch[data-motif="{motif}"]')).first
        cover = origin.locator('.etch').evaluate('el => el.outerHTML')
        origin.click()
        if role == TEACHER:
            expect(layer.locator('.opening-cover')).to_have_attribute('data-motif', motif)
            expect(page.locator('.bound-heading')).to_have_attribute('data-motif', motif)
            assert page.locator('.bound-heading .etch').evaluate('el => el.outerHTML') == cover
            expect(layer.locator('.binding-fold')).to_have_count(1)
        else:
            viewport = layer.locator('.opening-viewport')
            expect(viewport).to_have_attribute('data-motif', motif)
            expect(viewport).to_have_attribute('data-binding', binding)
            if binding == 'wave':
                expect(viewport.locator('.surf')).to_have_count(3)
            if binding == 'fold':
                expect(viewport.locator('.opening-paper i')).to_have_count(10)
        detail = layer.locator('.opening-cover .etch [data-part]').first
        assert detail.evaluate("""(e, gesture) =>
            e.getAnimations().some(a=>a.id==='illustration-'+gesture && a.effect.getKeyframes().length>=2)
        """, gesture)
        if role == TEACHER:
            expect(page.locator('#course-overview')).to_be_visible()
            page.go_back()
        else:
            page.keyboard.press('Escape')
            expect(origin).to_be_focused()
        expect(layer).to_have_count(0)
    assert page.evaluate('window.openings') == 4


def test_shan_grade_ink_distinguishes_empty_zero_and_invalid_scores(page):
    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/courses/crs_01?group=grp_01a')
    field = page.locator('.score-input').first
    for value, percent, invalid in [
        ('88.5', '88.5%', 'false'), ('101', '0%', 'true'),
        ('0', '0%', 'false'), ('', '0%', 'false'),
    ]:
        field.fill(value)
        expect(field).to_have_attribute('aria-invalid', invalid)
        assert field.evaluate("e => e.style.getPropertyValue('--amount')") == percent
        assert field.evaluate("e => e.classList.contains('hasvalue')") == bool(value)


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
    open_student_courses(page)
    page.get_by_role('link', name='查看JavaWeb 应用开发的课程详情 · 2026 秋季学期', exact=True).click()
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
    open_student_courses(page)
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
        const bulk='/api/teacher/courses/'+course.courseId+'/members:bulk';
        const review=await api('POST',bulk,{classId:clazz.classId,dryRun:true});
        await api('POST',bulk,{classId:clazz.classId,dryRun:false,preview:review.preview});
        const members=await api('GET','/api/teacher/courses/'+course.courseId+'/members');
        const group=members.groups[0].groupId;
        return {course:course.courseId,classId:clazz.classId,group,students,url:'/api/teacher/courses/'+course.courseId+'/scoresheets/'+group};
    }""", {'tag': uuid4().hex[:7].upper(), 'count': count})


def test_overview_dirty_guard_prompts_once_and_members_tab_still_works(page):
    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/courses/crs_01?group=grp_01a')
    page.get_by_label('张伟的成绩').fill('83')
    page.evaluate('''() => {
        window.decisions = [];
        new MutationObserver(records => records.forEach(r => r.addedNodes.forEach(n => {
            if (n.matches?.('.decision-dialog')) window.decisions.push(n.textContent);
        }))).observe(document.body, {childList:true});
    }''')
    page.locator('[data-tab="overview"]').click()
    expect(page.locator('.decision-dialog')).to_contain_text('未暂存')
    page.click('.decision-dialog [value=cancel]')
    expect(page).to_have_url(BASE + '/#/teacher/courses/crs_01?group=grp_01a')
    expect(page.get_by_label('张伟的成绩')).to_have_value('83')
    assert len(page.evaluate('window.decisions')) == 1
    page.locator('[data-tab="overview"]').click()
    page.click('.decision-dialog [value=accept]')
    expect(page.locator('#course-recorded')).to_be_visible()
    assert len(page.evaluate('window.decisions')) == 2
    page.locator('[data-tab="members"]').click()
    expect(page.locator('.member-table').first).to_be_visible()
    page.fill('#member-search', '2026010101')
    expect(page.locator('.member-table tbody tr:visible')).to_have_count(1)
    expect(page.locator('.member-table tbody tr:visible')).to_contain_text('张伟')
    page.fill('#member-search', '不存在的成员')
    expect(page.locator('#member-count')).to_contain_text('没有匹配')
    page.fill('#member-search', '')
    expect(page.locator('.member-table tbody tr:visible')).to_have_count(8)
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
        if not pending:
            pending.append(route)
        else:
            route.continue_()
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
        if not pending:
            pending.append(route)
        else:
            route.continue_()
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


def test_student_lists_do_not_wait_for_the_inbox(page):
    with page.expect_response('**/api/campus/notices?size=1'):
        login(page, STUDENT)
    pending = []
    page.route('**/api/campus/notices?size=1', lambda route: pending.append(route))
    for index, key in enumerate(('courses', 'grades'), start=1):
        with page.expect_request('**/api/campus/notices?size=1'):
            page.click(f'.rail a[href="#/student/{key}"]')
        expect(page.locator(f'[data-view="{key}"] .student-courses')).to_be_visible()
        page.fill('#student-course-search', 'DB-201')
        expect(page.locator('.student-courses tr[data-order]:visible')).to_have_count(1)
        pending.pop().fulfill(json={'unread': index, 'notices': []})
        expect(page.locator('.inbox b')).to_have_text(str(index))
        expect(page.locator('#student-course-search')).to_be_focused()


def test_student_course_selection_and_search_preserve_unaffected_rows(page):
    login(page, STUDENT)
    open_student_courses(page)
    rows = page.locator('.student-courses [data-choose]')
    expect(rows).to_have_count(4)
    page.evaluate("""() => {
        window.catalogChanges = {moved: 0, labels: 0};
        const changes = new MutationObserver(records => {
            for (const change of records) {
                if (change.type === 'childList') catalogChanges.moved++;
                if (change.attributeName === 'aria-label') catalogChanges.labels++;
            }
        });
        changes.observe(document.querySelector('.student-courses tbody'),
                        {childList:true, attributes:true, subtree:true});
    }""")
    rows.nth(1).click()
    expect(rows.nth(1)).to_have_attribute('aria-pressed', 'true')
    expect(rows.first).to_have_attribute('aria-pressed', 'false')
    assert page.evaluate('catalogChanges.labels') <= 2
    page.fill('#student-course-search', 'DB-201')
    expect(page.locator('.student-courses tbody tr:visible')).to_have_count(1)
    assert page.evaluate('catalogChanges.moved') == 0


def test_student_local_search_and_sort_do_not_refetch(page):
    login(page, STUDENT)
    open_student_courses(page)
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


def test_live_dashboard_waits_for_in_flight_grade_requests(page):
    login(page, TEACHER)
    page.evaluate("window.dispatchEvent(new Event('pagehide'))")
    fixture = create_course(page, 2)
    calendar = page.evaluate("async () => (await api('GET', '/api/live')).calendar")
    pending = []
    url = BASE + fixture['url']
    page.route(url, lambda route: pending.append(route), times=1)
    with page.expect_request(url):
        page.evaluate("""url => {
            window.sheetRead = api('GET', url).then(data => data.scores.length, error => error.name);
        }""", fixture['url'])
    # Acknowledgement of the new counter means the change has already been delivered.
    with page.expect_request(lambda r: '/api/live?' in r.url and r.url.endswith(f'calendar={calendar}')):
        page.evaluate("window.dispatchEvent(new Event('pageshow'))")
    with page.expect_response(BASE + '/api/teacher/gradebook') as board:
        pending[0].continue_()
        assert page.evaluate('window.sheetRead') == 2
    assert board.value.status == 200


def test_late_roster_update_keeps_grade_page_and_search(page):
    login(page, TEACHER)
    page.evaluate("window.dispatchEvent(new Event('pagehide'))")
    fixture = create_course(page, 53)
    page.goto(BASE + '/#/teacher/courses/' + fixture['course'] + '?group=' + fixture['group'])
    page.get_by_role('button', name='下一页', exact=True).click()
    expect(page.locator('.sheet-pages')).to_contain_text('第 2 / 2 页')
    last = fixture['students'][-1]['sno']
    page.fill('#score-search', last)
    page.locator('#score-search').blur()
    expect(page.locator('tr[data-row]:visible')).to_have_count(1)
    # Give the page a real change to apply, too. A skipped refresh must fail this test.
    page.evaluate("""async ({url,students})=>{
        const sheet=await api('GET',url);
        await api('PUT',url,{version:sheet.version,scores:[{studentId:students.at(-1).studentId,score:62.5}]});
    }""", fixture)
    # Deliver the delayed roster signal only after the teacher has moved on.
    with page.expect_response(lambda r: r.url.startswith(BASE + fixture['url'] + '?')
                              and r.request.headers.get('x-folio-background') == '1') as refresh:
        page.evaluate("window.dispatchEvent(new Event('pageshow'))")
    assert refresh.value.status == 200
    expect(page.locator('tr[data-row]:visible input.score-input')).to_have_value('62.5')
    expect(page.locator('.sheet-pages')).to_contain_text('第 2 / 2 页')
    expect(page.locator('#score-search')).to_have_value(last)
    expect(page.locator('tr[data-row]:visible')).to_have_count(1)
    page.get_by_role('button', name='上一页', exact=True).click()
    expect(page.locator('.sheet-pages')).to_contain_text('第 1 / 2 页')


def back_during_sheet_write(page, selector, url):
    previous = page.url
    held = hold_request(page, page.locator(selector).click, url)
    page.evaluate("""() => {
      const traversals = window.traversals = [];
      function record() {
        traversals.push(location.hash);
        if (traversals.length === 2) window.removeEventListener('hashchange', record);
      }
      window.addEventListener('hashchange', record);
      history.back();
    }""")
    page.wait_for_function('traversals.length === 2')
    start, restored = page.evaluate("traversals")
    assert start != restored and previous.endswith(restored) and restored.startswith('#/teacher/courses/')
    expect(page).to_have_url(previous)
    held.continue_()


def test_paste_saves_across_all_pages_without_touching_other_members(page):
    page.add_init_script("Object.defineProperty(window, 'navigation', {value: undefined})")
    login(page, TEACHER)
    fixture=create_course(page,121)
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
    expect(page.locator('#paste-preview')).to_contain_text('本班共 121 人')
    expect(page.locator('#paste-save')).to_be_enabled()
    assert calls
    back_during_sheet_write(page, '#paste-save', BASE + fixture['url'])
    expect(page.get_by_role('dialog')).to_have_count(0)
    # Closing the dialog starts an asynchronous re-render. Verify the committed value
    # in the new grid before making requests bound to that grid's lifetime.
    first = fixture['students'][0]['studentId']
    expect(page.locator(f'input.score-input[data-student="{first}"]')).to_have_value('0')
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
    assert sum(v is None for v in scores.values())==118

    # Leave one gap on the third visible page and locate it from the publish dialog.
    target = fixture['students'][119]
    field = open_paste(page, fixture['group'], fixture['course'])
    field.fill('\n'.join(s['sno'] + '\t80' for s in fixture['students']
                         if scores[s['studentId']] is None and s != target))
    page.click('#paste-review')
    # The write and the following page refresh have separate network lifetimes.
    sheet = BASE + fixture['url']
    with page.expect_response(sheet + '?page=1&pageSize=50') as refreshed:
        with page.expect_response(lambda r: r.url == sheet and r.request.method == 'PUT') as saved:
            page.click('#paste-save')
        assert saved.value.status == 200
        assert len(saved.value.request.post_data_json['scores']) == 117
    assert refreshed.value.status == 200
    expect(page.get_by_role('dialog')).to_have_count(0)
    expect(page.locator('[data-tally="all"] strong')).to_have_text('50 / 50')
    expect(page.locator('#class-progress')).to_have_text('120 / 121')
    page.fill('#score-search', target['sno'])
    page.select_option('#score-filter', 'missing')
    page.click('#search-class')
    expect(page.locator('#clear-class')).to_contain_text('1 人')
    expect(page.locator('tr[data-row]:visible')).to_have_count(1)
    expect(page.locator(f'input[data-student="{target["studentId"]}"]')).to_be_visible()
    expect(page.locator('#class-progress')).to_have_text('120 / 121')
    page.click('#clear-class')
    expect(page.locator('.sheet-pages')).to_contain_text('第 1 / 3 页')
    page.click('#next-unfilled')
    expect(page.locator('.sheet-pages')).to_contain_text('第 3 / 3 页')
    expect(page.locator(f'input.score-input[data-student="{target["studentId"]}"]')).to_be_focused()
    for expected in [2, 1]:
        page.get_by_role('button', name='上一页', exact=True).click()
        expect(page.locator('.sheet-pages')).to_contain_text(f'第 {expected} / 3 页')
    page.click('#ws-confirm')
    page.click('#publish-now')
    expect(page.locator('#fix-missing')).to_have_text('定位第 3 页空分')
    last = page.locator(f'input.score-input[data-student="{target["studentId"]}"]')

    # Compare the two available paths from the same rejected publication, without editing.
    next_page = page.get_by_role('button', name='下一页', exact=True)
    next_page.click()
    expect(page.locator('.sheet-pages')).to_contain_text('第 2 / 3 页')
    expect(page.locator('.score-input')).to_have_count(50)
    expect(last).to_have_count(0)
    next_page.click()
    expect(page.locator('.sheet-pages')).to_contain_text('第 3 / 3 页')
    expect(last).to_have_value('')
    last.click()
    expect(last).to_be_focused()

    page.goto(BASE + '/#/teacher/courses')
    expect(page.locator('.course-card').first).to_be_visible()
    page.goto(BASE + '/#/teacher/courses/' + fixture['course'] + '?group=' + fixture['group'])
    expect(page.locator('.sheet-pages')).to_contain_text('第 1 / 3 页')
    page.click('#ws-confirm')
    page.click('#publish-now')
    expect(page.locator('#fix-missing')).to_have_text('定位第 3 页空分')
    page.click('#fix-missing')
    expect(last).to_be_focused()
    expect(page.locator('.score-input')).to_have_count(21)
    last.fill('68.5')
    page.click('#ws-save')
    expect(page.locator('[data-tally="all"] strong')).to_have_text('21 / 21')
    expect(page.locator('#ws-save')).to_be_disabled()
    page.click('#ws-confirm')
    back_during_sheet_write(page, '#publish-now', BASE + fixture['url'] + '/confirm?version=*')
    expect(page.locator('.notice.neutral')).to_contain_text('原成绩单已锁定')
    page.reload()
    expect(page.locator('.score-table.is-locked')).to_be_visible()
    page.locator('[data-tab="overview"]').click()
    expect(page.locator('#course-recorded')).to_have_text('121 / 121')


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
    page.evaluate("async ({url})=>api('POST',url+'/confirm?version='+(await api('GET',url)).version)",fixture)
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


def test_shan_daylight_scrub_and_preferences_persist(page):
    page.goto(BASE + '/#/login')
    sky = page.locator('.login-left .folio-flight-scene')
    expect(sky.locator('.peak')).to_have_count(4)
    rect = sky.bounding_box()
    x, y = rect['x'] + rect['width']*.73, rect['y'] + rect['height']*.55
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x-210, y, steps=8)
    assert float(sky.evaluate("e=>e.style.getPropertyValue('--sky-mix')")) > .5
    page.mouse.up()
    expect(page.locator('html')).to_have_attribute('data-light','night')
    page.reload()
    expect(page.locator('.shan-switch')).to_have_accessible_name('切换到日景')
    page.click('.display-preferences')
    expect(page.locator('[data-light-mode=night]')).to_have_attribute('aria-pressed','true')
    page.click('[data-light-mode=day]')
    page.click('#display-done')
    expect(page.locator('html')).to_have_attribute('data-light','day')
    expect(page.locator('.shan-switch')).to_have_accessible_name('切换到月夜')


@pytest.mark.parametrize('width,motion',[(1440,'no-preference'),(390,'no-preference'),(320,'reduce')])
def test_shan_reader_turn_drag_filter_and_close(page, width, motion):
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.emulate_media(reduced_motion=motion)
    page.set_viewport_size({'width':width,'height':820})
    login(page, STUDENT)
    open_student_courses(page)
    if width <= 700:
        page.click('#study-toggle')
    page.select_option('#student-course-sort', 'score')
    page.get_by_role('button', name='翻阅成绩', exact=True).click()
    reader = page.locator('.book-reader[open]')
    expect(reader.locator('.points')).to_contain_text('42.0')
    page.wait_for_function("() => document.querySelector('.leaf.right').getAnimations().length===0")
    spread = reader.locator('.spread')
    box = spread.bounding_box()
    y = box['y'] + box['height']*.4
    page.mouse.move(box['x'] + box['width']*.8, y)
    page.mouse.down()
    page.mouse.move(box['x'] + box['width']*.22, y, steps=10)
    if motion != 'reduce':
        expect(spread.locator('.flip,.swipe')).to_have_count(1)
    page.mouse.up()
    expect(reader.locator('.turn span')).to_have_text('2 / 4')
    expect(reader.locator('.points')).to_contain_text('0.0')
    # Turning the page rebuilds the link. Keep repeated keyboard turns inside the dialog.
    details = reader.get_by_role('link', name='课程详情')
    details.focus()
    for key, number in [('ArrowRight', 3), ('ArrowRight', 4), ('ArrowLeft', 3)]:
        page.keyboard.press(key)
        expect(reader.locator('.turn span')).to_have_text(f'{number} / 4')
        expect(details).to_be_focused()
    expect(reader.locator('.points')).to_have_count(0)
    expect(reader.locator('.pending')).to_have_text('未公布')
    selected_course = reader.locator('h2').inner_text()
    page.keyboard.press('Escape')
    expect(reader).to_have_count(0)
    selected_jacket = page.locator('#featured-book .volume-cover')
    expect(selected_jacket).to_have_attribute('title', selected_course)
    expect(selected_jacket).to_be_focused()
    # Without another turn the original trigger still owns the focus.
    page.locator('#open-volume').click()
    expect(reader.locator('h2')).to_have_text(selected_course)
    page.keyboard.press('Escape')
    expect(page.locator('#open-volume')).to_be_focused()
    page.fill('#student-course-search','DB-201')
    page.locator('.volume-cover:visible').click()
    expect(reader.locator('.turn')).to_be_hidden()
    reader.get_by_role('link', name='课程详情').click()
    expect(page.locator('#detail-score')).to_have_text('42.0')
    expect(reader).to_have_count(0)
    assert not errors


def test_shan_reader_touch_swipe_cancel_and_vertical_scroll(browser):
    with browser.new_context(viewport={'width': 320, 'height': 568}, is_mobile=True,
                             has_touch=True, reduced_motion='no-preference') as context:
        page = context.new_page()
        login(page, STUDENT)
        open_student_courses(page)
        page.locator('#open-volume').tap()
        reader = page.locator('.book-reader[open]')
        count = reader.locator('.turn span')
        expect(count).to_have_text('1 / 4')
        expect(reader.locator('.opening-viewport')).to_have_count(0)
        session = context.new_cdp_session(page)

        # A mouse drag cannot detect cancellation by the browser's native touch scrolling.
        def gesture(dx, dy, cancel=False):
            rect = reader.locator('.leaf.right').bounding_box()
            x = rect['x'] + rect['width'] * .8
            y = rect['y'] + rect['height'] * .46
            for i in range(11):
                session.send('Input.dispatchTouchEvent', {
                    'type': 'touchMove' if i else 'touchStart',
                    'touchPoints': [{'x': x + dx*i/10, 'y': y + dy*i/10}],
                })
            session.send('Input.dispatchTouchEvent', {
                'type': 'touchCancel' if cancel else 'touchEnd', 'touchPoints': [],
            })
            expect(reader.locator('.swipe')).to_have_count(0)

        gesture(-180, 0)
        expect(count).to_have_text('2 / 4')
        gesture(-140, 0, cancel=True)
        expect(count).to_have_text('2 / 4')
        page.emulate_media(reduced_motion='reduce')
        gesture(-180, 0)
        expect(count).to_have_text('3 / 4')
        reader.locator('.leaf.right p').evaluate("p => p.textContent='一段很长的课程评语。'.repeat(100)")
        gesture(0, -130)
        page.wait_for_function("document.querySelector('.book-reader .leaf.right').scrollTop>0")
        expect(count).to_have_text('3 / 4')
        page.set_viewport_size({'width': 740, 'height': 360})
        for control in ('.shut', '.prev', '.next'):
            expect(reader.locator(control)).to_be_in_viewport(ratio=1)
        assert reader.locator('.leaf.right .folio a').bounding_box()['height'] >= 44
        assert reader.evaluate('el => el.scrollHeight <= el.clientHeight + 1')
        reader.locator('.next').tap()
        expect(count).to_have_text('4 / 4')

        # Keep the course identifiable even when the browser scrolls to the details link.
        page.set_viewport_size({'width': 568, 'height': 260})
        details = reader.get_by_role('link', name='课程详情')
        details.focus()
        for number in (1, 2):
            page.keyboard.press('ArrowRight')
            expect(count).to_have_text(f'{number} / 4')
            expect(details).to_be_focused()
            expect(details).to_be_in_viewport(ratio=1)
            name = reader.locator('h2').inner_text()
            label = reader.locator('.turn .current-course')
            expect(label).to_have_text(name)
            expect(label).to_be_in_viewport(ratio=1)
            expect(reader.locator('[aria-live=polite]')).to_have_text(f'{name}，第 {number} 门，共 4 门')


@pytest.mark.parametrize('length', [125, 240])
def test_long_feedback_keeps_the_course_visible(page, length):
    comment = ('请结合实例说明表间关系。' * 24)[:length]

    def long_review(route):
        response = route.fetch()
        data = response.json()
        course = next(item for item in data['items'] if item['code'] == 'DB-201')
        course['feedback'] = comment
        route.fulfill(response=response, json=data)

    page.route('**/api/student/courses', long_review)
    page.emulate_media(reduced_motion='reduce')
    page.set_viewport_size({'width': 320, 'height': 568})
    login(page, STUDENT)
    open_student_courses(page)
    page.locator('#open-volume').click()
    reader = page.locator('.book-reader[open]')
    details = reader.get_by_role('link', name='课程详情')
    details.focus()
    page.keyboard.press('ArrowRight')
    page.keyboard.press('ArrowRight')
    expect(reader.locator('.leaf.right p')).to_have_text(comment)
    expect(details).to_be_focused()
    expect(details).to_be_in_viewport(ratio=1)
    expect(reader.locator('.current-course')).to_have_text('数据库应用')
    expect(reader.locator('.current-course')).to_be_in_viewport(ratio=1)
    page.set_viewport_size({'width': 680, 'height': 750})
    page.keyboard.press('ArrowLeft')
    page.keyboard.press('ArrowRight')
    expect(details).to_be_focused()
    expect(details).to_be_in_viewport(ratio=1)
    assert details.evaluate('''link => link.closest(".leaf").getBoundingClientRect().bottom
                               - link.getBoundingClientRect().bottom >= 5''')
    page.keyboard.press('Escape')
    page.set_viewport_size({'width': 320, 'height': 568})
    page.fill('#student-course-search', 'DB-201')
    page.locator('.volume-cover:visible').click()
    expect(reader.locator('.turn')).to_be_hidden()
    details.focus()
    expect(reader.locator('.booktop span')).to_have_text('数据库应用')
    expect(reader.locator('.booktop span')).to_be_in_viewport(ratio=1)


def test_shan_page_turns_respect_input_and_motion_preferences(page):
    page.emulate_media(reduced_motion='no-preference')
    login(page, TEACHER)
    expect(page.locator('#resume-sheet')).to_be_visible()
    page.evaluate("""() => {
        const animate = Element.prototype.animate;
        window.arrivals = [];
        Element.prototype.animate = function(frames, options) {
            const a = animate.call(this, frames, options);
            if (options?.id?.startsWith('shan-')) {
                arrivals.push([options.id, this.className, frames[0]]);
                a.pause();
            }
            return a;
        };
    }""")
    page.click('[data-nav="#/teacher/courses"]')
    page.wait_for_function("arrivals.some(([k,c]) => k==='shan-courses' && c.includes('course-card'))")
    page.keyboard.press('Escape')
    assert page.evaluate("!document.getAnimations().some(a=>a.id.startsWith('shan-'))")
    page.goto(BASE + '/#/campus/timetable')
    page.wait_for_function("arrivals.some(([k,c])=>k==='shan-timetable' && c==='date-slip')")
    frames = page.evaluate("arrivals.filter(([,c])=>c.includes('course-card')||c==='date-slip')")
    assert frames[0][2] != frames[-1][2]
    page.emulate_media(reduced_motion='reduce')
    page.wait_for_function("!document.getAnimations().some(a=>a.id.startsWith('shan-'))")
    page.goto(BASE + '/#/teacher/classes')
    expect(page.locator('#stu-search')).to_be_visible()
    assert not page.evaluate("arrivals.some(([k]) => k==='shan-classes')")
    assert not page.locator('.turning-page, .leaving-sheet').count()


def new_course_preview(page):
    # The picker has a separate preview until its asynchronous close event removes it.
    return page.get_by_role('dialog', name='新建课程', exact=True).locator('.course-preview .etch')


def test_shan_new_course_keeps_its_cover_between_teacher_and_student(page, browser):
    def binding(locator):
        return locator.evaluate("""el => [
            el.style.getPropertyValue('--cloth'),
            el.querySelector('.etch').dataset.motif
        ]""")

    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/courses')
    previous = page.locator('.course-card', has_text='Web 前端基础')
    original = binding(previous)
    code = 'ART-' + uuid4().hex[:8].upper()
    name = '山水写生 ' + code
    page.click('#new-course')
    page.fill('#c-code', code)
    page.fill('#c-name', '微积分')
    preview = new_course_preview(page)
    expect(preview).to_have_attribute('data-motif', 'calculus')
    page.fill('#c-name', name)
    expect(preview).to_have_attribute('data-motif', 'art')
    proof = preview.evaluate('el => el.outerHTML')
    page.click('#c-submit')
    card = page.locator('.course-card', has_text=name)
    expect(card).to_be_visible()
    course_id = card.locator('[data-catalog-delete]').get_attribute('data-catalog-delete')
    page.evaluate("""id => api('POST', '/api/teacher/courses/'+id+'/members',
        {studentId:'stu_0101'})""", course_id)
    page.reload()
    page.select_option('#catalog-sort', 'name')
    assert binding(previous) == original
    art = binding(card)
    assert art[0] and art[1] == 'art'
    assert card.locator('.etch').evaluate('el => el.outerHTML') == proof
    page.fill('#catalog-search', code)
    card.locator('h3 a').click()
    expect(page.locator('.bound-heading')).to_contain_text(name)
    assert binding(page.locator('.bound-heading')) == art

    student = browser.new_page()
    try:
        login(student, STUDENT)
        open_student_courses(student)
        student.select_option('#student-course-sort', 'score')
        row = student.locator('.student-courses tbody tr', has_text=name)
        student.fill('#student-course-search', code)
        featured = student.locator('#featured-book')
        assert binding(featured.locator('.cover')) == art
        label = featured.locator('.spine').inner_text().split('/')[0].strip()
        featured.locator('.volume-cover').click()
        reader = student.locator('.book-reader[open]')
        expect(reader.locator('.leaf.left .spine')).to_contain_text(label)
        expect(reader.locator('.leaf.right .folio span')).to_have_text(label)
        expect(reader.locator('.turn')).to_be_hidden()
        student.keyboard.press('Escape')
        row.locator('.row-link').click()
        expect(student.locator('.bound-heading')).to_contain_text(name)
        assert binding(student.locator('.bound-heading')) == art
    finally:
        student.close()


def test_cover_picker_combines_persists_and_rejects_stale_edits(page, browser):
    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/courses')
    page.click('#new-course')
    code = 'PAIR-' + uuid4().hex[:8].upper()
    page.fill('#c-code', code)
    page.fill('#c-name', '人工智能与法律')
    preview = new_course_preview(page)
    expect(preview).to_have_attribute('data-motif', 'ai')
    expect(preview.locator('[data-secondary]')).to_have_attribute('data-secondary', 'law')
    page.click('[data-choose]')
    dialog = page.locator('.cover-dialog')
    expect(dialog.locator('[data-design]')).to_have_count(46)
    dialog.locator('[data-design=tea]').click()
    dialog.locator('[data-combine]').click()
    dialog.locator('[data-design=music]').click()
    dialog.locator('[data-save]').click()
    expect(dialog).to_have_count(0)
    expect(preview).to_have_attribute('data-motif', 'tea')
    expect(preview.locator('[data-secondary]')).to_have_attribute('data-secondary', 'music')
    page.click('#c-submit')
    card = page.locator('.course-card', has_text=code)
    expect(card.locator('.etch')).to_have_attribute('data-motif', 'tea')
    course_id = card.locator('[data-edit-cover]').get_attribute('data-edit-cover')
    page.reload()
    page.fill('#catalog-search', code)
    expect(card.locator('[data-secondary=music]')).to_have_count(1)
    page.evaluate("""id => api('POST','/api/teacher/courses/'+id+'/members',{studentId:'stu_0101'})""", course_id)
    student = browser.new_page()
    try:
        login(student, STUDENT)
        open_student_courses(student)
        student.fill('#student-course-search', code)
        book = student.locator('.volume-cover', has_text=code)
        expect(book.locator('[data-secondary=music]')).to_have_count(1)
        book.click()
        expect(student.locator('.book-reader .leaf.left [data-secondary=music]')).to_be_visible()
    finally:
        student.close()

    card.locator('[data-edit-cover]').click()
    dialog.locator('[data-design=air]').click()
    page.evaluate("""id => api('PUT','/api/teacher/courses/'+id+'/cover',
        {coverKey:'v1.clay',coverRevision:0})""", course_id)
    dialog.locator('[data-save]').click()
    expect(dialog.locator('[role=alert]')).to_contain_text('已被修改')
    dialog.locator('[data-save]').click()
    expect(dialog).to_have_count(0)
    expect(card.locator('.etch')).to_have_attribute('data-motif', 'clay')
    card.locator('[data-edit-cover]').click()
    dialog.locator('[data-design=air]').click()
    dialog.locator('[data-save]').click()
    expect(dialog).to_have_count(0)
    expect(card.locator('.etch')).to_have_attribute('data-motif', 'air')
    shortcut = page.locator(f'[data-course-shortcut][href*="/{course_id}?"] .cover-mini')
    expect(shortcut).to_have_attribute('data-motif', 'air')
    page.reload()
    expect(card.locator('.etch')).to_have_attribute('data-motif', 'air')
    page.click('[data-catalog-view=list]')
    row = page.locator('[data-list-index]', has_text=code)
    expect(row.locator('.cover-mini')).to_have_attribute('data-motif', 'air')
    row.locator('a').click()
    expect(page.locator('.bound-heading')).to_have_attribute('data-motif', 'air')
    page.go_back()
    expect(row.locator('.cover-mini')).to_have_attribute('data-motif', 'air')


def test_cover_offline_late_lookup_and_small_screen(page):
    page.set_viewport_size({'width': 320, 'height': 700})
    page.emulate_media(reduced_motion='reduce')
    login(page, TEACHER)
    page.goto(BASE + '/#/teacher/courses')
    page.click('#new-course')
    page.evaluate("""() => {
        const original = window.fetch;
        window.fetch=(url,...args)=> String(url).endsWith('/api/course-covers/suggest')
            ? new Promise(resolve=>{ window.returnLate=()=>resolve(new Response(JSON.stringify({
                    available:true,matches:[{motif:'tea',score:.91},{motif:'bean',score:.32}]
                }))) }) : original(url,...args);
    }""")
    page.fill('#c-name', '拉坯与施釉')
    page.wait_for_function('!!window.returnLate')
    page.fill('#c-name', '意式拉花')
    preview = new_course_preview(page)
    expect(preview).to_have_attribute('data-motif', 'bean')
    page.evaluate('window.returnLate()')
    page.click('[data-choose]')
    dialog = page.locator('.cover-dialog')
    expect(dialog.locator('.course-preview .etch')).to_have_attribute('data-motif', 'bean')
    assert dialog.evaluate("e=>e.scrollWidth<=e.clientWidth+1 && !e.getAnimations({subtree:true}).some(a=>a.id.startsWith('illustration-'))")
    page.keyboard.press('Escape')
    expect(dialog).to_have_count(0)
    page.evaluate("""() => {
        window.fetch = () => {
            window.offlineAttempted = true;
            return Promise.reject(new TypeError('offline'));
        };
    }""")
    page.fill('#c-name', '专题研讨 2026')
    page.wait_for_function('!!window.offlineAttempted')
    expect(page.locator('.cover-tools')).to_contain_text('专属纹样')
    assert preview.get_attribute('data-motif') in {'cosmos', 'atlas', 'lattice', 'brocade'}
    expect(page.locator('#c-submit')).to_be_enabled()


def test_every_cover_choice_draws_and_animates(page):
    login(page, TEACHER)
    invalid = page.evaluate("""() => CourseArt.choices.flatMap(({id})=>{
        const art=CourseArt.jacketArt({name:'课程名称',coverKey:'v1.'+id});
        const host=document.createElement('div');
        host.innerHTML=art.print;
        document.body.append(host);
        const svg=host.firstElementChild;
        const players=[];
        CourseArt.animate(svg,(el,frames)=>{
            const a=el.animate(frames,300);
            players.push(a);
            return a;
        });
        const ok=art.motif===id && svg.getBBox().width>45 && !/NaN|undefined|Infinity/.test(art.print)
            && players.some(a=>a.id==='illustration-'+art.gesture);
        players.forEach(a=>a.cancel());
        host.remove();
        return ok?[]:[id];
    })""")
    assert not invalid
    assert page.evaluate("""() => {
        const art=CourseArt;
        const names=Array.from({length:32},(_,i)=>'专题研讨 '+i);
        return new Set(names.map(n=>art.automatic(n))).size===4 &&
          art.automatic('艺术体操')==='v1.sport' &&
          art.automatic('茶艺与音乐')==='v1.tea.music' &&
          art.automatic('无人机飞行实训')==='v1.air' &&
          art.automatic('意式拉花')==='v1.bean' &&
          art.automatic(' ＪａｖａＳｃｒｉｐｔ ')===art.automatic('javascript');
    }""")


def test_course_art_uses_the_title_and_never_inserts_it_into_svg(page):
    login(page, TEACHER)
    cases = {
        '数据库原理与 SQL': 'database', '计算机网络': 'network', '机器学习': 'ai',
        '数据结构与算法': 'tree', '概率统计': 'stats', 'Ｐｙｔｈｏｎ 程序设计': 'python',
        'JavaWeb 应用开发': 'java', 'JavaScript': 'web', '操作系统': 'chip',
        'C++ 程序设计': 'code', '线性代数': 'matrix', '解析几何': 'geometry',
        '高等数学': 'calculus', '天文学': 'space', '大学物理': 'physics',
        '有机化学': 'chemistry', '分子生物学': 'biology', '临床医学': 'health',
        '世界地理': 'geography', '海洋学': 'sea', '植物学': 'nature',
        '建筑设计': 'architecture', '机器人实训': 'machine', '音乐鉴赏': 'music',
        '摄影构图': 'photo', '山水写生': 'art', '大学英语': 'language', '中国历史': 'history',
        '古典文学': 'literature', '刑法': 'law', '经济学': 'finance',
        '教育心理学': 'mind', '篮球训练': 'sport', '专题研讨 2026': 'atlas'
    }
    results = page.evaluate("""names => names.map(name => {
        const a = CourseArt.jacketArt({name,courseId:'same'});
        const b = CourseArt.jacketArt({name,courseId:'other'});
        const host = document.createElement('div');
        host.innerHTML = a.print;
        document.body.append(host);
        const svg = host.firstElementChild;
        const players = [];
        CourseArt.animate(svg, (el,frames)=>{
            const animation = el.animate(frames, 500);
            players.push(animation);
            return animation;
        });
        const result = [a.motif, a.print===b.print && a.color===b.color,
            !/NaN|undefined|Infinity/.test(a.print) && svg.getBBox().width>40,
            players.some(p=>p.id==='illustration-'+a.gesture)];
        players.forEach(a=>a.cancel());
        host.remove();
        return result;
    })""", list(cases))
    for (name, motif), record in zip(cases.items(), results):
        assert record == [motif, True, True, True], name
    assert page.evaluate("""() => {
        const art = name => CourseArt.jacketArt({name}).print;
        return art('Python 编程') !== art('Python 编程提高') &&
            art('专题研讨甲') !== art('专题研讨乙') &&
            !art('<svg onload="invalid">').includes('onload');
    }""")
