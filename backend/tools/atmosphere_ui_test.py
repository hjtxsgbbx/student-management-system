"""Folio atmosphere browser checks; all assets/API are local mocks, no live server."""
import mimetypes
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest
from playwright.sync_api import expect

from e2e_test import browser  # noqa: F401

STATIC = Path(__file__).resolve().parents[1] / 'src/main/resources/static'
ORIGIN = 'http://folio-atmosphere.test'
HTML = '''<!doctype html><html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="app.css"><link rel="stylesheet" href="screens.css"><link rel="stylesheet" href="gradebook.css">
<link rel="stylesheet" href="learning.css"><link rel="stylesheet" href="interactions.css"><link rel="stylesheet" href="atmosphere.css">
<link rel="stylesheet" href="chapters.css">
</head><body><div id="app"></div><script src="chapters.js"></script><script src="workspace.js"></script><script src="display-preferences.js"></script><script src="atmosphere-fixture.js"></script><script src="atmosphere.js"></script></body></html>'''
FIXTURE = '''
const app = document.getElementById('app');
function esc(s) { return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
window.showSurface = kind => {
  if (kind === 'login') app.innerHTML = authLayout('<h2>教师登录</h2><label for="login-name">登录名</label><input id="login-name" class="input"><button id="login-submit">登录</button>');
  if (kind === 'teacher') app.innerHTML = '<main id="grade-board"><div class="intro-line">' + pageIntro('教学概览','欢迎回来，教师') + '<div id="board-scope"><select aria-label="筛选课程"><option>全部课程</option></select></div></div><section id="business-content"><label>成绩<input id="score" value="60"></label><button id="save-score">保存成绩</button></section></main>';
  if (kind === 'student') app.innerHTML = '<main><section class="student-strip">' + pageIntro('山河学卷','我的课程与成绩') + '<dl class="folio-stats"><dt>已公布课程</dt><dd>4</dd></dl></section><button id="open-course">打开课程</button></main>';
  if (kind === 'cards') app.innerHTML = '<main class="course-grid">' + [1,2].map(i=>'<article class="course-card"><header>COURSE '+i+'</header><h3><a href="#/course/'+i+'">课程标题</a></h3><footer><button id="card-button-'+i+'">打开课程</button></footer></article>').join('') + '</main>';
  app.querySelectorAll('button').forEach(b => b.addEventListener('click', () => window.businessClicks = (window.businessClicks || 0) + 1));
};
showSurface('login');
'''


@pytest.fixture()
def atmosphere_page(browser, request):
    options = getattr(request, 'param', {})
    context = browser.new_context(viewport={'width':1440, 'height':1000}, device_scale_factor=options.get('dpr', 1),
                                  has_touch=options.get('touch', False), is_mobile=options.get('touch', False),
                                  reduced_motion=options.get('reduced', 'no-preference'))
    try:
        page = context.new_page()
        page.set_default_timeout(5000)
        errors, network = [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('request', lambda req: network.append(req.url))
        if options.get('drop_media_events'):
            page.add_init_script("const mediaQuery = window.matchMedia.bind(window); window.matchMedia = query => { const m = mediaQuery(query); if (query.includes('reduced-motion')) { m.addEventListener = () => {}; m.addListener = () => {}; } return m; };")
        if options.get('controlled_intersection'):
            page.add_init_script("""window.sceneIntersections = [];
              window.IntersectionObserver = class {
                constructor(callback) { this.callback = callback; }
                observe(target) { window.sceneIntersections.push({target, callback:this.callback}); }
                disconnect() {}
              };""")
        if options.get('storage_blocked'):
            page.add_init_script("Storage.prototype.getItem = Storage.prototype.setItem = () => { throw new DOMException('blocked', 'SecurityError'); }")
        if options.get('no_canvas'):
            page.add_init_script('HTMLCanvasElement.prototype.getContext = () => null;')
        if options.get('canvas_throws'):
            page.add_init_script("HTMLCanvasElement.prototype.getContext = () => { throw new Error('No context'); };")
        if options.get('bad_sprite'):
            page.add_init_script("""const original = HTMLCanvasElement.prototype.getContext;
              HTMLCanvasElement.prototype.getContext = function(...args) {
                if (this.width === 192 && this.height === 192) {
                  window.spriteAttempts = (window.spriteAttempts || 0) + 1;
                  if (""" + ('true' if options['bad_sprite'] == 'throw' else 'false') + """) throw new Error('Sprite allocation failed');
                  return null;
                }
                return original.apply(this, args);
              };""")

        def serve(route):
            path = unquote(urlsplit(route.request.url).path).lstrip('/')
            if path == '':
                route.fulfill(body=HTML, content_type='text/html')
            elif path == 'atmosphere-fixture.js':
                route.fulfill(body=FIXTURE, content_type='text/javascript')
            else:
                target = (STATIC / path).resolve()
                if target.is_relative_to(STATIC.resolve()) and target.is_file():
                    route.fulfill(path=str(target), content_type=mimetypes.guess_type(str(target))[0] or 'application/octet-stream')
                else:
                    route.fulfill(status=404, body='Unexpected asset')

        context.route('**/*', serve)
        page.goto(ORIGIN + '/#/login')
        yield page
        assert not errors, errors
        assert all(url.startswith(ORIGIN + '/') for url in network), network
        assert not any('/api/' in url for url in network), network
    finally:
        context.close()


def ready(page, kind='login'):
    assert page.evaluate("typeof FolioAtmosphere === 'object'"), 'FolioAtmosphere must initialize independently'
    expect(page.locator(f'.folio-flight-scene[data-kind="{kind}"]')).to_have_count(1)


def choose_motion(page, value):
    page.click('.display-preferences')
    page.check(f'input[name="display-motion"][value="{value}"]')
    page.click('#display-done')
    expect(page.locator('.display-dialog')).to_have_count(0)


def test_login_has_drawn_depth_scene_without_replacing_text_or_campus(atmosphere_page):
    page = atmosphere_page
    ready(page)
    expect(page.locator('.login-left .campus-plate')).to_have_count(1)
    expect(page.get_by_role('heading', name='学序成绩册')).to_be_visible()
    expect(page.get_by_role('button', name='显示偏好', exact=True)).to_be_visible()
    expect(page.locator('.folio-flight-scene button')).to_have_count(0)
    assert page.locator('.folio-flight-back').get_attribute('aria-hidden') == 'true'
    page.wait_for_function('FolioAtmosphere.getState().frames > 2')
    assert page.locator('.folio-flight-back').evaluate('el => el.getContext("2d").getImageData(0,0,el.width,el.height).data.some((v,i)=>i%4===3 && v>0)')
    assert page.locator('.login-left').evaluate("el => getComputedStyle(el).backgroundColor") != 'rgb(226, 239, 229)'
    page.fill('#login-name', 'teacher')
    page.click('#login-submit')
    assert page.evaluate('businessClicks') == 1


@pytest.mark.parametrize('kind', ['teacher', 'student'])
def test_compact_hero_is_separate_from_real_content_and_idempotent(atmosphere_page, kind):
    page = atmosphere_page
    page.evaluate('kind => showSurface(kind)', kind)
    ready(page, kind)
    page.evaluate('FolioAtmosphere.refresh(); FolioAtmosphere.refresh()')
    assert page.locator('.folio-flight-scene').count() == 1
    hero = page.locator('.folio-flight-scene').bounding_box()
    assert 150 <= hero['height'] <= 210
    if kind == 'teacher':
        page.fill('#score', '72')
        page.click('#save-score')
        assert page.evaluate('businessClicks') == 1
        score = page.locator('#score').bounding_box()
        assert score['y'] >= hero['y'] + hero['height']
    else:
        expect(page.get_by_role('heading', name='我的课程与成绩')).to_be_visible()
        page.click('#open-course')
        assert page.evaluate('businessClicks') == 1


def test_pause_persists_only_one_motion_setting_and_static_frame(atmosphere_page):
    page = atmosphere_page
    ready(page)
    page.wait_for_function('FolioAtmosphere.getState().frames > 2')
    choose_motion(page, 'paused')
    expect(page.locator('.folio-flight-scene')).to_have_attribute('data-state', 'paused')
    frames = page.evaluate('FolioAtmosphere.getState().frames')
    page.wait_for_timeout(140)
    assert page.evaluate('FolioAtmosphere.getState().frames') == frames
    assert not page.evaluate('FolioAtmosphere.getState().raf')
    assert page.evaluate('Object.keys(localStorage)') == ['folio.atmosphere.motion']
    page.reload()
    page.click('.display-preferences')
    expect(page.locator('input[name="display-motion"][value="paused"]')).to_be_checked()
    page.click('#display-done')
    expect(page.locator('.folio-flight-scene')).to_have_attribute('data-state', 'paused')
    choose_motion(page, 'auto')
    page.wait_for_function('FolioAtmosphere.getState().raf')


@pytest.mark.parametrize('atmosphere_page', [{'drop_media_events':True}], indirect=True)
def test_live_reduced_motion_wins_over_manual_enable(atmosphere_page):
    page = atmosphere_page
    ready(page)
    page.emulate_media(reduced_motion='reduce')
    expect(page.locator('.folio-flight-scene')).to_have_attribute('data-state', 'reduced')
    assert not page.evaluate('FolioAtmosphere.getState().raf')
    page.evaluate("FolioAtmosphere.setMotion('auto')")
    assert not page.evaluate('FolioAtmosphere.getState().raf')
    expect(page.locator('.folio-flight-scene')).to_have_attribute('data-state', 'reduced')
    page.click('.display-preferences')
    expect(page.locator('#display-system-note')).to_contain_text('系统已开启减少动态效果')
    page.click('#display-done')
    before = page.locator('.folio-flight-back').evaluate('el => el.toDataURL()')
    frames = page.evaluate('FolioAtmosphere.getState().frames')
    page.wait_for_timeout(650)
    assert page.locator('.folio-flight-back').evaluate('el => el.toDataURL()') == before
    assert page.evaluate('FolioAtmosphere.getState().frames') == frames
    page.evaluate("document.querySelector('.login-left').style.marginTop = '5000px'")
    page.wait_for_function('!FolioAtmosphere.getState().policyTimer')
    page.evaluate("document.querySelector('.login-left').style.marginTop = ''")
    page.wait_for_function('FolioAtmosphere.getState().policyTimer')
    page.evaluate("Object.defineProperty(document, 'hidden', {configurable:true, value:true}); document.dispatchEvent(new Event('visibilitychange'))")
    assert not page.evaluate('FolioAtmosphere.getState().policyTimer')
    page.evaluate("Object.defineProperty(document, 'hidden', {configurable:true, value:false}); document.dispatchEvent(new Event('visibilitychange'))")
    page.emulate_media(reduced_motion='no-preference')
    page.wait_for_function('FolioAtmosphere.getState().raf')
    assert not page.evaluate('FolioAtmosphere.getState().policyTimer')


@pytest.mark.parametrize('atmosphere_page', [{'drop_media_events':True}], indirect=True)
def test_paused_surface_updates_system_policy_without_resuming(atmosphere_page):
    page = atmosphere_page
    ready(page)
    choose_motion(page, 'paused')
    page.emulate_media(reduced_motion='reduce')
    expect(page.locator('.folio-flight-scene')).to_have_attribute('data-state', 'reduced')
    page.click('.display-preferences')
    expect(page.locator('#display-system-note')).to_contain_text('系统已开启减少动态效果')
    page.click('#display-done')
    frames = page.evaluate('FolioAtmosphere.getState().frames')
    page.wait_for_timeout(650)
    assert page.evaluate('FolioAtmosphere.getState().frames') == frames
    page.emulate_media(reduced_motion='no-preference')
    expect(page.locator('.folio-flight-scene')).to_have_attribute('data-state','paused')
    expect(page.locator('.display-preferences')).to_be_enabled()
    assert not page.evaluate('FolioAtmosphere.getState().raf')
    page.evaluate('FolioAtmosphere.destroy()')
    assert not page.evaluate('FolioAtmosphere.getState().policyTimer')


@pytest.mark.parametrize('atmosphere_page', [{'storage_blocked':True}, {'no_canvas':True}, {'canvas_throws':True}], indirect=True, ids=['blocked-storage','no-canvas','context-throws'])
def test_capability_fallback_keeps_page_operable(atmosphere_page):
    page = atmosphere_page
    ready(page)
    page.fill('#login-name', 'teacher')
    page.click('#login-submit')
    assert page.evaluate('businessClicks') == 1
    if page.locator('.folio-flight-scene').get_attribute('data-state') == 'fallback':
        expect(page.locator('.folio-flight-fallback')).to_be_visible()
        assert not page.evaluate('FolioAtmosphere.getState().raf')
    else:
        choose_motion(page, 'paused')
        assert not page.evaluate('FolioAtmosphere.getState().raf')


def test_hidden_and_out_of_view_stop_all_scene_frames(atmosphere_page):
    page = atmosphere_page
    ready(page)
    page.wait_for_function('FolioAtmosphere.getState().frames > 2')
    page.evaluate("Object.defineProperty(document, 'hidden', {configurable:true, value:true}); document.dispatchEvent(new Event('visibilitychange'))")
    assert not page.evaluate('FolioAtmosphere.getState().raf')
    frame = page.evaluate('FolioAtmosphere.getState().frames')
    page.wait_for_timeout(100)
    assert page.evaluate('FolioAtmosphere.getState().frames') == frame
    page.evaluate("Object.defineProperty(document, 'hidden', {configurable:true, value:false}); document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_function('FolioAtmosphere.getState().raf')
    page.evaluate("document.querySelector('.login-left').style.marginTop = '5000px'")
    page.wait_for_function('!FolioAtmosphere.getState().raf')
    page.evaluate("document.querySelector('.login-left').style.marginTop = ''")
    page.wait_for_function('FolioAtmosphere.getState().raf')


def test_route_and_same_route_repaints_dispose_previous_instances(atmosphere_page):
    page = atmosphere_page
    ready(page)
    for kind in ['teacher','student','login','cards','teacher']:
        page.evaluate('kind => showSurface(kind)', kind)
        expected = 0 if kind == 'cards' else 1
        page.wait_for_function('(n) => FolioAtmosphere.getState().scenes === n', arg=expected)
        assert page.locator('.folio-flight-scene').count() == expected
    page.evaluate("document.dispatchEvent(new Event('folio:route-start')); app.replaceChildren()")
    page.wait_for_function('FolioAtmosphere.getState().scenes === 0')
    assert not page.evaluate('FolioAtmosphere.getState().raf')
    page.evaluate("showSurface('student')")
    ready(page, 'student')
    page.evaluate('FolioAtmosphere.destroy()')
    assert page.locator('.folio-flight-scene').count() == 0
    assert not page.evaluate('FolioAtmosphere.getState().raf')
    page.evaluate('FolioAtmosphere.refresh()')
    ready(page, 'student')


def test_cards_use_individual_rotate_and_return_to_rest_without_click_interference(atmosphere_page):
    page = atmosphere_page
    page.evaluate("showSurface('cards')")
    card = page.locator('.course-card').first
    page.wait_for_function('FolioAtmosphere.getState().cards === 2')
    card.hover(position={'x':30, 'y':30})
    page.wait_for_function("getComputedStyle(document.querySelector('.course-card')).rotate !== 'none' && getComputedStyle(document.querySelector('.course-card')).rotate !== '1 0 0 0deg'")
    page.click('#card-button-1')
    assert page.evaluate('businessClicks') == 1
    expect(page.locator('#card-button-1')).to_be_focused()
    assert card.evaluate("el => getComputedStyle(el).rotate") in ['none','1 0 0 0deg']
    page.mouse.move(1400, 950)
    page.locator('#card-button-1').blur()
    page.wait_for_function('!FolioAtmosphere.getState().raf')
    assert card.locator('.folio-card-light').evaluate("el => getComputedStyle(el).pointerEvents") == 'none'


@pytest.mark.parametrize('width', [320,390,1440])
def test_resize_and_mobile_scene_stay_inside_viewport(atmosphere_page, width):
    page = atmosphere_page
    page.set_viewport_size({'width':width,'height':880})
    ready(page)
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.evaluate("showSurface('teacher')")
    ready(page,'teacher')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    expect(page.locator('.folio-flight-scene button')).to_have_count(0)
    assert page.locator('.folio-flight-scene').evaluate("el => getComputedStyle(el).pointerEvents") == 'none'


@pytest.mark.parametrize('atmosphere_page', [{'dpr':4,'touch':True}], indirect=True)
def test_touch_has_low_intensity_no_follow_and_capped_dpr(atmosphere_page):
    page = atmosphere_page
    ready(page)
    canvas = page.locator('.folio-flight-back')
    assert canvas.evaluate('el => el.width / el.getBoundingClientRect().width') <= 1.8
    assert page.evaluate('FolioAtmosphere.getState().finePointer') is False
    page.evaluate("showSurface('cards')")
    page.wait_for_function('FolioAtmosphere.getState().cards === 2')
    page.locator('.course-card').first.dispatch_event('pointermove', {'clientX':30,'clientY':30,'pointerType':'touch'})
    assert not page.evaluate('FolioAtmosphere.getState().raf')


def test_atmosphere_javascript_syntax_and_headless_motion_policy():
    """No browser process: syntax, optional storage and immutable system policy."""
    import subprocess
    module = STATIC / 'atmosphere.js'
    subprocess.run(['node', '--check', str(module)], check=True, capture_output=True)
    program = r"""
      const fs = require('fs'), vm = require('vm'), assert = require('assert');
      const code = fs.readFileSync(process.argv[1], 'utf8');
      for (const blocked of [false, true]) {
        const media = {matches:true, addEventListener(){}, removeEventListener(){}};
        let reads = 0, writes = 0;
        const context = {
          window:{matchMedia:query => query.includes('reduced') ? media : {matches:false}},
          document:{readyState:'complete', getElementById:()=>null, hidden:false},
          localStorage:{getItem:key=>{ reads++; assert.equal(key,'folio.atmosphere.motion'); if(blocked) throw Error('blocked'); return null; },
            setItem:(key,value)=>{ writes++; assert.equal(key,'folio.atmosphere.motion'); assert(['auto','paused'].includes(value)); if(blocked) throw Error('blocked'); }},
          requestAnimationFrame:()=>{ throw Error('Unexpected frame'); }, cancelAnimationFrame(){},
        };
        vm.runInNewContext(code,context);
        const module = context.window.FolioAtmosphere;
        assert.equal(module.getState().motion,false);
        module.setMotion('auto');
        assert.equal(module.getState().motion,false);
        media.matches = false;
        assert.equal(module.getState().motion,true);
        module.setMotion('paused');
        assert.equal(module.getState().motion,false);
        module.destroy(); module.refresh();
        assert.equal(reads,1); assert.equal(writes,2);
      }
    """
    subprocess.run(['node', '-e', program, str(module)], check=True, capture_output=True)


def test_mock_preview_screenshots(atmosphere_page):
    """Rendered local mock previews; the main agent captures the real package."""
    page = atmosphere_page
    output = STATIC.parents[3] / 'target/ux-audit'
    output.mkdir(parents=True, exist_ok=True)
    for width, kind in [(1440, 'login'), (1440, 'teacher'), (320, 'login'), (320, 'teacher')]:
        page.set_viewport_size({'width':width, 'height':1000 if width > 600 else 880})
        page.evaluate('kind => showSurface(kind)', kind)
        ready(page, kind)
        previous = page.evaluate('FolioAtmosphere.getState().frames')
        page.wait_for_function('(n) => FolioAtmosphere.getState().frames > n + 12', arg=previous)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.screenshot(path=str(output / f'atmosphere-mock-{kind}-{width}.png'), full_page=True)


def test_context_loss_falls_back_and_restores_without_duplicate_loops(atmosphere_page):
    page = atmosphere_page
    ready(page)
    page.wait_for_function('FolioAtmosphere.getState().frames > 2')
    back = page.locator('.folio-flight-back')
    front = page.locator('.folio-flight-front')
    back.dispatch_event('contextlost')
    front.dispatch_event('contextlost')
    expect(page.locator('.folio-flight-scene')).to_have_attribute('data-state','fallback')
    assert not page.evaluate('FolioAtmosphere.getState().raf')
    page.fill('#login-name','still-usable')
    page.click('#login-submit')
    assert page.evaluate('businessClicks') == 1
    frames = page.evaluate('FolioAtmosphere.getState().frames')
    page.wait_for_timeout(100)
    assert page.evaluate('FolioAtmosphere.getState().frames') == frames
    back.dispatch_event('contextrestored')
    assert not page.evaluate('FolioAtmosphere.getState().raf')
    front.dispatch_event('contextrestored')
    page.wait_for_function('FolioAtmosphere.getState().raf')
    expect(page.locator('.folio-flight-scene')).to_have_attribute('data-state','running')
    front.dispatch_event('contextrestored')
    assert page.locator('.folio-flight-scene').count() == 1
    choose_motion(page, 'paused')
    back.dispatch_event('contextlost')
    back.dispatch_event('contextrestored')
    assert not page.evaluate('FolioAtmosphere.getState().raf')
    expect(page.locator('.folio-flight-scene')).to_have_attribute('data-state','paused')


@pytest.mark.parametrize('atmosphere_page', [{'bad_sprite':'null'}, {'bad_sprite':'throw'}], indirect=True)
def test_sprite_failure_falls_back_once_and_keeps_login_operable(atmosphere_page):
    page = atmosphere_page
    ready(page)
    expect(page.locator('.folio-flight-scene')).to_have_attribute('data-state','fallback')
    assert not page.evaluate('FolioAtmosphere.getState().raf')
    attempts = page.evaluate('window.spriteAttempts')
    assert 1 <= attempts <= 2
    page.wait_for_timeout(150)
    assert page.evaluate('window.spriteAttempts') == attempts
    page.fill('#login-name','usable-after-sprite-failure')
    page.click('#login-submit')
    assert page.evaluate('businessClicks') == 1


@pytest.mark.parametrize('atmosphere_page', [{'controlled_intersection':True}], indirect=True)
def test_context_restore_keeps_observer_clipped_scene_stopped(atmosphere_page):
    page = atmosphere_page
    ready(page)
    page.wait_for_function('FolioAtmosphere.getState().frames > 2')
    page.evaluate("sceneIntersections.forEach(item => item.callback([{target:item.target,isIntersecting:false}]))")
    expect(page.locator('.folio-flight-scene')).to_have_attribute('data-state','offscreen')
    page.locator('.folio-flight-back').dispatch_event('contextlost')
    page.locator('.folio-flight-back').dispatch_event('contextrestored')
    page.evaluate('FolioAtmosphere.refresh()')
    expect(page.locator('.folio-flight-scene')).to_have_attribute('data-state','offscreen')
    assert not page.evaluate('FolioAtmosphere.getState().raf')
    frames = page.evaluate('FolioAtmosphere.getState().frames')
    page.wait_for_timeout(100)
    assert page.evaluate('FolioAtmosphere.getState().frames') == frames
    page.evaluate("sceneIntersections.forEach(item => item.callback([{target:item.target,isIntersecting:true}]))")
    page.wait_for_function('FolioAtmosphere.getState().raf')
    expect(page.locator('.folio-flight-scene')).to_have_attribute('data-state','running')
