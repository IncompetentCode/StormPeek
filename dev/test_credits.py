"""Regression checks for the credits banner and close button.

Run with the venv interpreter:
    .venv\\Scripts\\python.exe dev\\test_credits.py

The page is rendered directly. Local image and font requests are fulfilled
from the project assets, and no dashboard instance is started.
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import webui

failures = []
total_checks = [0]


def check(name, ok, detail=''):
    total_checks[0] += 1
    line = ('PASS  ' if ok else 'FAIL  ') + name
    if detail:
        line += '   [' + detail + ']'
    print(line)
    if not ok:
        failures.append(name)


def fulfill_asset(route):
    name = route.request.url.rsplit('/', 1)[-1]
    if name == 'appicon.png':
        path = os.path.join(ROOT, 'assets', 'app_icon.png')
        content_type = 'image/png'
    elif name == 'metronic-for-blizzard-bold.otf':
        path = os.path.join(ROOT, 'assets', 'fonts', name)
        content_type = 'font/otf'
    elif name == 'MyriadPro-Regular.ttf':
        path = os.path.join(ROOT, 'assets', 'fonts', name)
        content_type = 'font/ttf'
    else:
        route.continue_()
        return
    route.fulfill(path=path, content_type=content_type)


def test_credits():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={'width': 1266, 'height': 683})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.route('**/appicon.png', fulfill_asset)
        page.route('**/fonts/*', fulfill_asset)
        try:
            html = webui.PAGE.replace(
                '<head>', '<head><base href="http://127.0.0.1/">', 1)
            page.set_content(html.replace('poll();', ''))
            page.evaluate("openVignette('credits')")
            page.wait_for_timeout(300)
            result = page.evaluate("""() => {
              const panel = document.querySelector('#vignette .panel.credits');
              const icon = panel.querySelector('.cicon');
              const banner = panel.querySelector('.cbanner');
              const close = panel.querySelector('.close');
              const bannerStyle = getComputedStyle(banner);
              const closeStyle = getComputedStyle(close);
              const rect = panel.getBoundingClientRect();
              const tools = Array.from(panel.querySelectorAll('.ctools a'))
                .map(a => ({text: a.textContent, href: a.getAttribute('href')}));
              return {
                banner: banner.textContent,
                bannerFont: bannerStyle.fontFamily,
                bannerSize: parseFloat(bannerStyle.fontSize),
                bannerAfterIcon: banner.previousElementSibling === icon,
                iconLoaded: icon.complete && icon.naturalWidth > 0,
                fontLoaded: document.fonts.check(
                  '700 34px MetronicForBlizzard'),
                mistral: tools.find(t => t.text === 'Mistral 5 Nano'),
                pi: tools.find(t => t.text === 'Pi'),
                closeTag: close.tagName,
                closeText: close.textContent,
                closeSize: parseFloat(closeStyle.fontSize),
                closeWeight: closeStyle.fontWeight,
                closeBorder: closeStyle.borderTopWidth,
                closePadding: closeStyle.padding,
                panelFits: rect.top >= 0 && rect.bottom <= innerHeight,
                documentOverflow: document.documentElement.scrollWidth > innerWidth ||
                  document.documentElement.scrollHeight > innerHeight,
              };
            }""")
            check('StormPeek banner sits directly below the emoji',
                  result['banner'] == 'StormPeek' and
                  result['bannerAfterIcon'], repr(result))
            check('banner uses large Metronics font',
                  'MetronicForBlizzard' in result['bannerFont'] and
                  result['bannerSize'] >= 30,
                  result['bannerFont'] + ' ' + str(result['bannerSize']))
            check('credits icon and font load from bundled assets',
                  result['iconLoaded'] and result['fontLoaded'], repr(result))
            check('Mistral 5 Nano credit links to its model documentation',
                  result['mistral'] == {
                      'text': 'Mistral 5 Nano',
                      'href': 'https://docs.mistral.ai/models/mistral-5-nano'},
                  repr(result['mistral']))
            check('Pi credit links to the Pi website',
                  result['pi'] == {'text': 'Pi', 'href': 'https://pi.dev'},
                  repr(result['pi']))
            check('credits close is a prominent button',
                  result['closeTag'] == 'BUTTON' and
                  result['closeText'] == 'Close' and
                  result['closeSize'] >= 14 and
                  result['closeWeight'] == '700' and
                  result['closeBorder'] != '0px' and
                  result['closePadding'] != '0px', repr(result))
            check('credits panel fits the viewport',
                  result['panelFits'] and not result['documentOverflow'],
                  repr(result))
            page.click('#vignette .panel.credits .t.close')
            check('credits close button clears the vignette',
                  page.evaluate('vigMode') is None and
                  page.evaluate("document.getElementById('vignette').innerHTML") == '')
            check('credits browser has no script errors', not errors,
                  '; '.join(errors[:3]))
        finally:
            browser.close()


def main():
    test_credits()
    print('%d checks, %d failures' % (total_checks[0], len(failures)))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
