"""Teacher and student use independent browser sessions on a private teaching database."""
import os
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import expect

from campus_test_server import campus_engine as campus_engine, campus_server
from e2e_test import browser as browser
from enterprise_ui_test import login


def test_long_revision_switch_keeps_passage_and_cancels_obsolete_work(browser, campus_engine):
    with campus_server(campus_engine) as base, browser.new_context(viewport={'width':320,'height':720}) as ctx:
        page = ctx.new_page()
        page.emulate_media(reduced_motion='no-preference')
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(base + '/#/login')
        login(page, ('teacher01', '123456'))
        page.goto(base + '/#/lessons/crs_01?session=class_01')
        expect(page.locator('#lesson-editor')).to_be_visible()
        page.evaluate("""() => {
            window.changedMarks=[];
            const play=Element.prototype.animate;
            Element.prototype.animate=function(...args) {
                const a=play.apply(this,args);
                if (a.id==='folio-revision') window.changedMarks.push([this.localName,this.textContent.length]);
                return a;
            };
            const host=document.createElement('div');
            host.id='revision-test';
            host.innerHTML=Revisions.controls();
            document.querySelector('#lessons').append(host);
            const versions=['甲乙丙丁戊己庚辛壬癸','甲乙丙丁戊己庚辛壬子','甲新丙丁戊己庚辛壬子'];
            Revisions.show(host.querySelector('button'),[
                ...versions.map((text,i)=>({turn:5-i,text})),
                {turn:2,text:'草'.repeat(4000)}, {turn:1,text:'稿'.repeat(4000)}]);
        }""")
        box = page.locator('#revision-test')
        before = box.locator('[data-before]')
        after = box.locator('[data-after]')
        expect(box.locator('del')).to_have_text('子')
        expect(box.locator('del')).not_to_be_in_viewport()
        assert page.evaluate('changedMarks') == []
        before.select_option('2')
        expect(box.locator('del')).to_have_text('子')
        expect(box.get_by_role('status')).to_contain_text('第 2/2')
        box.get_by_label('只看修改处').check()
        before.select_option('4')
        after.select_option('3')
        expect(box.get_by_role('status')).to_contain_text('删去 4000 字，新增 4000 字')
        # A long change cannot fit into its own pane, even when the pane is fully visible.
        for tag in ('del', 'ins'):
            box.locator(tag).evaluate("mark => mark.parentElement.scrollIntoView({block:'center',behavior:'instant'})")
            page.wait_for_function('tag => changedMarks.some(([name,n]) => name===tag && n===4000)', arg=tag)
        after.select_option('0')
        before.select_option('1')
        expect(box.locator('del')).to_have_text('子')
        after.select_option('0')
        before.select_option('4')
        page.evaluate("""() => {
            const host=document.querySelector('#revision-test');
            host.querySelector('[data-after]').value='3';
            host.querySelector('[data-after]').dispatchEvent(new Event('change'));
            Revisions.close(host.querySelector('button'));
        }""")
        expect(box.locator('.ls-compare')).to_be_empty()
        assert not errors


def test_lesson_cycle(browser, campus_engine):
    with campus_server(campus_engine) as base, ExitStack() as stack:
        errors = []

        def signed(account, width):
            page = browser.new_page(viewport={'width': width, 'height': 910}, timezone_id='UTC')
            page.clock.set_fixed_time(datetime(2026, 12, 14, 8, 30, tzinfo=timezone.utc))
            stack.callback(page.close)
            page.set_default_timeout(10000)
            page.on('pageerror', lambda exc: errors.append(str(exc)))
            page.goto(base + '/#/login')
            login(page, (account, '123456'))
            return page

        def check_page(page, name):
            folder = os.environ.get('SMS_LESSON_SHOTS')
            if folder:
                Path(folder).mkdir(parents=True, exist_ok=True)
                page.screenshot(path=Path(folder)/(name + '.png'))
            overflow = page.evaluate('''() => [document.documentElement,...document.querySelectorAll('#lessons,#lessons *,#growth,#growth *')]
                .filter(e=>e.clientWidth && e.scrollWidth>e.clientWidth+1 && !e.matches('option,input,textarea,select'))
                .map(e=>[e.id||e.className||e.tagName,e.scrollWidth,e.clientWidth]).slice(0,10)''')
            assert not overflow, (name, overflow)

        def button(page, name):
            return page.get_by_role('button', name=name, exact=True)

        def previous_by_drag(page):
            banner = page.locator('.ls-panorama.can-pan')
            banner.scroll_into_view_if_needed()
            box = banner.bounding_box()
            x, y = box['x'] + 45, box['y'] + box['height'] * .75
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x + 130, y, steps=6)
            page.mouse.up()

        teacher = signed('teacher01', 1360)
        student = signed('s2026010101', 390)
        student.locator('.rail a[href="#/student/today"]').click()
        button(student, '翻开课程').click()
        expect(student.locator('dialog.book-reader')).to_be_visible()
        button(student, '合上成绩册').click()
        teacher.goto(base + '/#/teacher/courses/crs_01?view=overview')
        teacher.get_by_role('link', name='课次学习', exact=True).click()
        button(teacher, '填入示例').click()
        teacher.locator('[name=goal]').fill('把没选课的同学找回来')
        teacher.locator('#lesson-editor summary').click()
        teacher.locator('[name=assignment]').fill('解释林山为什么没有消失')
        teacher.locator('[name=rubric]').fill('说清完整保留的表')
        button(teacher, '保存草稿').click()
        expect(teacher.locator('#lesson-status')).to_contain_text('草稿已保存')
        teacher.reload()
        expect(teacher.locator('[name=goal]')).to_have_value('把没选课的同学找回来')
        check_page(teacher, 'teacher')
        student.goto(base + '/#/student/courses/crs_01')
        student.get_by_role('link', name='课次学习', exact=True).click()
        expect(student.locator('#lessons')).to_contain_text('暂无已发布')
        expect(student.locator('#lessons')).not_to_contain_text('把没选课的同学找回来')
        button(teacher, '发布本课').click()
        expect(teacher.locator('#lesson-status')).to_contain_text('已发布')
        expect(student.locator('[data-question="1"]')).to_be_visible(timeout=10000)
        student.route('**/api/student/courses', lambda route: route.abort(), times=1)
        student.goto(base + '/#/student/today')
        expect(student.locator('#retry-letter')).to_be_visible()
        button(student, '翻开课程').click()
        lesson_url = base + '/#/lessons/crs_01?session=class_01'
        expect(student).to_have_url(lesson_url)
        student.get_by_role('link', name='查看课表', exact=True).click()
        student.locator('a[href="#/lessons/crs_01?session=class_01"]').first.click()
        expect(student).to_have_url(lesson_url)
        first = student.locator('[data-question="1"]')
        expect(first).to_be_visible()
        expect(student.locator('.ls-panorama h1')).to_have_text('把没选课的同学找回来')
        expect(student.locator('.ls-landscape .river-boat')).to_be_visible()
        check_page(student, 'student')
        button(student, '课后作业').click()
        expect(student.locator('#lesson-work')).to_be_focused()
        student.locator('[name=work]').fill('暂时没有写完')
        button(student, '自测').click()
        expect(student.locator('#lesson-questions')).to_be_focused()
        student.route('**/api/lessons/class_01/study', lambda r: r.abort(), times=1)
        first.locator('[data-choice=A]').click()
        expect(student.locator('#lesson-status')).to_contain_text('网络')
        expect(student.locator('#lesson-announcer')).to_contain_text('网络')
        expect(first.locator('.ls-feedback')).to_have_count(0)
        first.locator('[data-choice=A]').click()
        expect(first).to_contain_text('再试')
        expect(first.locator('.ls-stamp')).to_have_count(0)
        expect(student.locator('[name=work]')).to_have_value('暂时没有写完')
        first.locator('[data-choice=B]').focus()
        student.keyboard.press('Enter')
        expect(first).to_contain_text('答对')
        expect(first.locator('.ls-correct .ls-stamp')).to_be_visible()
        first.locator('[data-fold]').click()
        expect(first.locator('[data-fold]')).to_have_attribute('aria-pressed', 'true')
        expect(first.locator('.ls-fold')).to_have_css('opacity', '1')
        student.locator('[data-question="2"] [data-choice=A]').click()
        expect(student.locator('[data-question="2"]')).to_contain_text('答对')
        button(student, '暂存作业').click()
        expect(student.locator('#lesson-status')).to_contain_text('作业已暂存')
        expect(student.locator('#lesson-submit #lesson-status')).to_be_in_viewport()
        expect(student.locator('#lesson-announcer')).to_contain_text('作业已暂存')
        expect(student.locator('#toast-host .toast')).to_have_count(0)
        student.reload()
        expect(student.locator('[name=work]')).to_have_value('暂时没有写完')
        expect(first.locator('[data-fold]')).to_have_attribute('aria-pressed', 'true')
        student.locator('[name=work]').fill('第一稿 <em>普通文本</em>')
        button(student, '提交作业').click()
        expect(student.locator('#lesson-work')).to_contain_text('待批改')
        peer = signed('s2026010102', 1100)
        peer.goto(lesson_url)
        peer.locator('[name=work]').fill('同桌的答案')
        button(peer, '提交作业').click()
        expect(peer.locator('#lesson-work')).to_contain_text('待批改')
        expect(teacher.locator('#lesson-summary')).to_contain_text('1 / 8', timeout=10000)
        expect(teacher.locator('#lesson-inbox')).to_contain_text('待批改 2', timeout=10000)
        teacher.locator('[data-plan="1"] summary').click()
        plan = teacher.locator('[data-plan="1"]')
        plan.locator('[name=nextPrompt1]').fill('列出没被借过的书，左边选哪张表？')
        plan.locator('[name=nextA1]').fill('借阅记录')
        plan.locator('[name=nextB1]').fill('图书')
        plan.locator('[name=nextAnswer1]').select_option('B')
        plan.locator('[name=nextExplanation1]').fill('需要保留全部图书。')
        plan.locator('[name=nextDays1]').fill('0')
        teacher.locator('[name=reply]').fill('下节课开头一起找林山')
        button(teacher, '发布回应').click()
        expect(teacher.locator('#lesson-status')).to_contain_text('回应已发布')
        note = first.locator('.ls-margin-note')
        expect(note).to_have_text('老师已回应，见页边笔记', timeout=10000)
        expect(note).not_to_be_in_viewport()
        note.scroll_into_view_if_needed()
        expect(note).to_be_in_viewport(ratio=1)
        expect(teacher.locator('[data-panel=inbox]')).to_contain_text('待批改')
        peer_row = teacher.locator('[data-review]').filter(has_text='同桌的答案')
        peer_row.locator('[name=feedback]').fill('同桌的反馈')
        row = teacher.locator('[data-review]').filter(has_text='第一稿 <em>普通文本</em>')
        expect(row).to_contain_text('第一稿 <em>普通文本</em>')
        expect(row.locator('em')).to_have_count(0)
        row.locator('[name=feedback]').fill('换一张表再试一次')
        button(row, '退回修订').click()
        expect(teacher.locator('#lesson-status')).to_contain_text('批改已保存')
        expect(peer_row.locator('[name=feedback]')).to_have_value('同桌的反馈')
        button(peer_row, '通过').click()
        expect(peer_row).to_contain_text('已通过')
        expect(first).to_contain_text('列出没被借过的书', timeout=10000)
        expect(first).not_to_contain_text('需要保留全部图书')
        expect(student.locator('#lesson-work')).not_to_contain_text('同桌的反馈')
        expect(student.locator('#lessons')).to_contain_text('下节课开头一起找林山')
        expect(student.locator('#lesson-work')).to_contain_text('换一张表再试一次', timeout=10000)
        student.locator('[name=work]').fill('第二稿保留全部学生')
        button(student, '提交作业').click()
        expect(student.locator('#lesson-work')).to_contain_text('第 2 稿')
        # Leave the old document first so its live inbox refresh cannot consume the one-shot route.
        teacher.goto('about:blank')
        # Simulate an old, empty inbox arriving after a new list and a typed review.
        delayed = []
        teacher.route('**/api/lessons/class_01/work?*', lambda route: delayed.append(route), times=1)
        with teacher.expect_request('**/api/lessons/class_01/work?*'):
            teacher.goto(lesson_url)
        button(teacher, '发布本课').click()
        row = teacher.locator('[data-review]').filter(has_text='第二稿保留全部学生')
        expect(row).to_contain_text('第二稿保留全部学生')
        row.locator('[name=feedback]').fill('这次说清楚了')
        assert teacher.evaluate('Enterprise.hasPending()')
        delayed[0].fulfill(json={'total': 0, 'waiting': 0, 'page': 1, 'items': []})
        teacher.wait_for_function('!Enterprise.hasPending()')
        expect(row.locator('[name=feedback]')).to_have_value('这次说清楚了')
        button(row, '通过').click()
        expect(teacher.locator('#lesson-status')).to_contain_text('批改已保存')
        expect(student.locator('#lesson-work')).to_contain_text('这次说清楚了', timeout=10000)
        expect(student.locator('#lesson-work')).to_contain_text('第一稿')
        # A later class event remounts the page. Preserve this teacher's save receipt.
        peer.reload()
        peer.locator('[data-question="1"] [data-choice=B]').click()
        expect(teacher.locator('#lesson-summary')).to_contain_text('2 / 8', timeout=10000)
        expect(teacher.locator('#lesson-status')).to_contain_text('批改已保存')
        button(row, '对比修订').click()
        expect(row.locator('.ls-compare del')).not_to_have_count(0)
        expect(row.locator('.ls-compare')).to_contain_text('换一张表再试一次')
        button(student, '对比修订').click()
        diff = student.locator('.ls-compare')
        expect(diff.locator('ins')).not_to_have_count(0)
        expect(diff.locator('em')).to_have_count(0)
        expect(diff).to_contain_text('<em>普通文本</em>')
        expect(diff.locator('[data-current-change]')).to_have_count(2)
        diff.get_by_label('只看修改处').check()
        if button(diff, '下一处').is_enabled():
            button(diff, '下一处').click()
            expect(diff.get_by_role('status')).to_contain_text('第 2/')
            button(diff, '上一处').click()
            expect(diff.get_by_role('status')).to_contain_text('第 1/')
        diff.get_by_label('只看修改处').uncheck()
        check_page(student, 'feedback')
        student.set_viewport_size({'width': 320, 'height': 750})
        check_page(student, 'student-small')
        teacher.set_viewport_size({'width': 390, 'height': 844})
        check_page(teacher, 'teacher-small')
        original = teacher.locator('[name=prompt1]').input_value()
        teacher.locator('[name=prompt1]').fill('草稿里换了一道题')
        button(teacher, '保存草稿').click()
        expect(teacher.locator('#lesson-status')).to_contain_text('草稿已保存')
        button(teacher, '撤回本课').click()
        button(teacher, '确认').click()
        expect(teacher.locator('#lesson-status')).to_contain_text('已撤回')
        teacher.reload()
        expect(teacher.locator('[name=prompt1]')).to_have_value('草稿里换了一道题')
        button(teacher, '发布本课').click()
        expect(teacher.locator('#lesson-status')).to_contain_text('已有学习记录')
        button(teacher, '载入上次发布版').click()
        expect(teacher.locator('[name=prompt1]')).to_have_value(original)
        button(teacher, '发布本课').click()
        expect(teacher.locator('#lesson-status')).to_contain_text('本课已发布')
        student.reload()
        expect(student.locator('#lesson-work')).to_contain_text('这次说清楚了')
        slots = [{'courseId': 'crs_01', 'roomId': 'rm_a', 'date': f'2026-12-{day}',
                  'start': '09:00', 'end': '10:30'} for day in (16, 17, 18)]
        saved = teacher.request.post(base + '/api/schedule/sessions', headers=teacher.evaluate('Store.headers()'),
                                     data={'kind': 'CLASS', 'rows': slots})
        assert saved.ok, saved.status
        second_url = base + '/#/lessons/crs_01?session=' + saved.json()['saved'][0]
        teacher.goto(second_url)
        button(teacher, '复用内容').click()
        expect(teacher.locator('[name=prompt1]')).to_have_value(original)
        teacher.locator('[name=goal]').fill('继续练习连表')
        teacher.locator('[name=catchUp]').fill('请先读上节课的例子')
        button(teacher, '保存草稿').click()
        expect(teacher.locator('#lesson-status')).to_contain_text('草稿已保存')
        teacher.goto(lesson_url)
        teacher.locator('#lesson-query').fill('继续练习')
        expect(teacher.locator('#lesson-select option')).to_have_count(2)
        teacher.locator('#lesson-select').select_option(saved.json()['saved'][0])
        expect(teacher).to_have_url(second_url)
        expect(teacher.locator('[name=goal]')).to_have_value('继续练习连表')
        teacher.locator('[name=goal]').fill('取消后保留')
        teacher.locator('.ls-switcher a', has_text='上一课').click()
        button(teacher.locator('.decision-dialog'), '取消').click()
        expect(teacher).to_have_url(second_url)
        expect(teacher.locator('[name=goal]')).to_have_value('取消后保留')
        teacher.go_back()
        button(teacher.locator('.decision-dialog'), '取消').click()
        expect(teacher).to_have_url(second_url)
        expect(teacher.locator('[name=goal]')).to_have_value('取消后保留')
        teacher.go_back()
        button(teacher.locator('.decision-dialog'), '确认').click()
        expect(teacher).to_have_url(lesson_url)
        teacher.go_forward()
        expect(teacher.locator('[name=goal]')).to_have_value('继续练习连表')
        button(teacher, '发布本课').click()
        expect(teacher.locator('#lesson-status')).to_contain_text('本课已发布')
        student.goto(second_url)
        expect(student.locator('#lessons')).to_contain_text('请先读上节课的例子')
        expect(student.locator('#lesson-work')).not_to_contain_text('第二稿保留全部学生')
        # A swipe must respect the same unsaved-work guard as the selector.
        work = student.locator('[name=work]')
        work.fill('滑动后保留')
        previous_by_drag(student)
        button(student.locator('.decision-dialog'), '取消').click()
        expect(student).to_have_url(second_url)
        expect(work).to_have_value('滑动后保留')
        previous_by_drag(student)
        button(student.locator('.decision-dialog'), '确认').click()
        expect(student).to_have_url(lesson_url)
        expect(student.locator('#lesson-select')).to_have_value('class_01')
        student.emulate_media(reduced_motion='reduce')
        student.locator('.ls-switcher a').filter(has_text='下一课').click()
        expect(student).to_have_url(second_url)
        expect(student.locator('.ls-panorama h1')).to_have_text('继续练习连表')
        assert not student.locator('.ls-panorama').evaluate('el => el.getAnimations({subtree:true}).length')
        student.emulate_media(reduced_motion='no-preference')
        expect(student.locator('[data-question="1"] [data-fold]')).to_have_attribute('aria-pressed', 'false')
        student.get_by_role('link', name='看看老师对上次折角的回应', exact=False).click()
        expect(student).to_have_url(lesson_url)
        expect(student.locator('#lessons')).to_contain_text('下节课开头一起找林山')
        first.locator('[data-revisit=A]').click()
        expect(first).to_contain_text('需要保留全部图书')
        expect(first.locator('[data-smooth]')).to_have_count(0)
        first.locator('[data-revisit=B]').click()
        first.locator('[data-smooth]').click()
        expect(first).to_contain_text('折角已抚平')
        expect(first.locator('[data-fold]')).to_have_count(0)
        student.get_by_role('link', name='学期成长档案', exact=True).click()
        archive = student.locator('#growth')
        expect(archive).to_contain_text('下节课开头一起找林山')
        expect(archive).to_contain_text('抚平折角')
        expect(archive).to_contain_text('这次说清楚了')
        expect(archive).not_to_contain_text('同桌的反馈')
        check_page(student, 'growth-mobile')
        archive.get_by_role('link', name='回看这节课').first.click()
        expect(first).to_contain_text('折角已抚平')
        assert not errors, errors


def test_background_refresh_keeps_lesson_search_and_reuse_source(browser, campus_engine):
    with campus_server(campus_engine) as base, ExitStack() as stack:
        teacher = browser.new_page(reduced_motion='reduce')
        stack.callback(teacher.close)
        teacher.goto(base + '/#/login')
        login(teacher, ('teacher01', '123456'))
        headers = teacher.evaluate('Store.headers()')
        slots = [{'courseId': 'crs_01', 'roomId': 'rm_a', 'date': f'2026-12-{day}',
                  'start': '09:00', 'end': '10:30'} for day in (16, 17, 18)]
        saved = teacher.request.post(base + '/api/schedule/sessions', headers=headers,
                                     data={'kind': 'CLASS', 'rows': slots})
        assert saved.ok, saved.status
        first, second, _ = saved.json()['saved']
        lesson = base + '/#/lessons/crs_01?session='
        for session, title in [(first, '数据库基础'), (second, '连表专题')]:
            teacher.goto(lesson + session)
            teacher.locator('[data-do=example]').click()
            teacher.locator('[name=goal]').fill(title)
            teacher.locator('[data-do=save]').click()
            expect(teacher.locator('#lesson-status')).to_contain_text('草稿已保存')
        teacher.goto(lesson + 'class_01')
        expect(teacher.locator('#lesson-select')).to_have_value('class_01')
        query = teacher.locator('#lesson-query')
        source = teacher.locator('#lesson-source')
        query.fill('专题')
        source.select_option(second)
        teacher.locator('[data-panel=prep]').click()
        # A timetable change remounts the lesson while the teacher has no field focused.
        moved = teacher.request.put(base + '/api/schedule/sessions/class_01', headers=headers,
                                    data={'version': 1, 'slot': {**slots[0], 'date': '2026-12-19'}})
        assert moved.ok, moved.status
        expect(teacher.locator('#lesson-select option:checked')).to_contain_text('2026-12-19', timeout=10000)
        expect(query).to_have_value('专题')
        expect(teacher.locator('#lesson-select option')).to_have_count(2)
        expect(source).to_have_value(second)
        original = query.element_handle()
        teacher.locator('[data-do=refresh]').click()
        original.wait_for_element_state('hidden')
        expect(query).to_have_value('专题')
        expect(source).to_have_value(second)
        teacher.locator('[data-do=reuse]').click()
        expect(teacher.locator('[name=goal]')).to_have_value('连表专题')


def test_second_device_recovers_without_discarding_a_form(browser, campus_engine):
    """One student account in two cookie jars, plus a separate teacher."""
    with campus_server(campus_engine) as base, ExitStack() as stack:
        errors = []
        lesson = base + '/#/lessons/crs_01?session=class_01'

        def signed(name):
            page = browser.new_page(reduced_motion='reduce')
            stack.callback(page.close)
            page.set_default_timeout(12000)
            page.on('pageerror', lambda exc: errors.append(str(exc)))
            page.goto(base + '/#/login')
            login(page, (name, '123456'))
            page.goto(lesson)
            return page

        teacher = signed('teacher01')
        teacher.locator('[data-do=example]').click()
        teacher.locator('#lesson-editor summary').click()
        teacher.locator('[name=assignment]').fill('写下你的解释')
        teacher.locator('[name=rubric]').fill('请举例')
        teacher.locator('[data-do=publish]').click()
        expect(teacher.locator('#lesson-status')).to_contain_text('已发布')
        first = signed('s2026010101')
        second = signed('s2026010101')
        text = second.locator('[name=work]')
        expect(text).to_be_visible()
        first.locator('[data-question="1"] [data-choice=B]').click()
        expect(second.locator('[data-question="1"]')).to_contain_text('答对了', timeout=10000)

        # A response arrives while the second device is editing. A later save must not consume it unseen.
        text.fill('保留本机正在输入的文字')
        teacher.locator('[name=reply]').fill('先找出左表')
        teacher.locator('[data-do=reply]').click()
        expect(second.locator('#lesson-live')).to_contain_text('当前输入已保留', timeout=10000)
        expect(text).to_have_value('保留本机正在输入的文字')
        second.locator('[data-do=draft-work]').click()
        expect(second.locator('#lessons')).to_contain_text('先找出左表', timeout=10000)
        expect(first.locator('[name=work]')).to_have_value('保留本机正在输入的文字', timeout=10000)

        # Resume a background tab after missing a change. Keep the old cursor on every failed request.
        second.evaluate("window.dispatchEvent(new Event('pagehide'))")
        second.context.set_offline(True)
        first.locator('[data-question="1"] [data-fold]').click()
        expect(first.locator('[data-fold]').first).to_have_attribute('aria-pressed', 'true')
        second.evaluate("window.dispatchEvent(new Event('pageshow'))")
        expect(second.locator('[data-fold]').first).to_have_attribute('aria-pressed', 'false')
        second.context.set_offline(False)
        expect(second.locator('[data-fold]').first).to_have_attribute('aria-pressed', 'true', timeout=10000)

        text.fill('第二台未保存的文字')
        first.locator('[name=work]').fill('第一台已更新的文字')
        first.locator('[data-do=draft-work]').click()
        expect(second.locator('#lesson-live')).to_contain_text('当前输入已保留', timeout=10000)
        second.locator('[data-do=draft-work]').click()
        expect(second.locator('#lesson-status')).to_contain_text('进度已变化')
        expect(text).to_have_value('第二台未保存的文字')
        second.locator('[data-do=refresh]').click()
        second.locator('.decision-dialog [value=accept]').click()
        expect(text).to_have_value('第一台已更新的文字')
        expect(teacher.locator('#lesson-inbox')).to_contain_text('暂无正式提交')
        # Three submitted turns, with an in-progress note on the third while the teacher compares it.
        for turn in (1, 2, 3):
            first.locator('[name=work]').fill(f'第 {turn} 稿作答')
            first.locator('[data-do=submit]').click()
            latest = teacher.locator('[data-review]').filter(has_text=f'第 {turn} 稿作答')
            expect(latest).to_be_visible(timeout=10000)
            if turn < 3:
                latest.locator('[name=feedback]').fill('再想想')
                latest.locator('[data-do=return]').click()
                expect(first.locator('[name=work]')).to_be_visible(timeout=10000)
        latest.locator('[name=feedback]').fill('自己的批注')
        latest.locator('[data-do=compare]').click()
        latest.locator('[data-before]').select_option('2')
        expect(latest.locator('.ls-compare')).to_contain_text('第 1 稿作答')
        # Publish the same lesson to force a queue redraw. The selector value must not replace the note.
        teacher.locator('[data-do=publish]').click()
        expect(teacher.locator('#lesson-status')).to_contain_text('本课已发布')
        expect(latest.locator('[name=feedback]')).to_have_value('自己的批注')
        latest.locator('[data-do=accept]').click()
        expect(second.locator('#lesson-work')).to_contain_text('自己的批注', timeout=10000)
        moved = teacher.request.put(base + '/api/schedule/sessions/class_01', headers=teacher.evaluate('Store.headers()'),
                                    data={'version': 1, 'slot': {'courseId': 'crs_01', 'roomId': 'rm_a',
                                          'date': '2026-12-17', 'start': '09:00', 'end': '10:30'}})
        assert moved.ok, moved.status
        expect(first.locator('#lesson-select option:checked')).to_contain_text('2026-12-17', timeout=10000)
        removed = teacher.request.delete(base + '/api/teacher/courses/crs_01/members/stu_0101?expectedRosterVersion=0',
                                         headers=teacher.evaluate('Store.headers()'))
        assert removed.ok, removed.status
        expect(second.locator('#lesson-work')).to_have_count(0, timeout=10000)
        expect(second.locator('#lessons')).not_to_contain_text('自己的批注')
        assert not errors, errors
