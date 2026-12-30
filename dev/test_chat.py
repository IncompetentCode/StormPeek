"""Regression checks for selecting replay chat text with a mouse."""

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


def test_chat_selection():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={'width': 1266, 'height': 683})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        try:
            page.set_content(webui.PAGE.replace('poll();', ''),
                             wait_until='domcontentloaded')
            page.evaluate("""() => {
              document.getElementById('chat').innerHTML =
                '<div class="msg">selectable-chat-marker</div>';
            }""")
            style = page.locator('#chat').evaluate("""el => ({
              userSelect: getComputedStyle(el).userSelect,
              webkitUserSelect: getComputedStyle(el).webkitUserSelect
            })""")
            check('chat explicitly allows text selection',
                  style['userSelect'] == 'text' and
                  style['webkitUserSelect'] == 'text', repr(style))
            box = page.locator('#chat').bounding_box()
            if not box:
                check('chat has a selectable layout box', False)
                return
            page.mouse.move(box['x'] + 12, box['y'] + 14)
            page.mouse.down()
            page.mouse.move(box['x'] + box['width'] - 12,
                            box['y'] + 14, steps=20)
            page.mouse.up()
            selected = page.evaluate('window.getSelection().toString()')
            check('mouse drag selects replay chat text',
                  'selectable-chat-marker' in selected, repr(selected))
            check('chat selection has no script errors', not errors,
                  '; '.join(errors[:3]))
        finally:
            browser.close()


def main():
    test_chat_selection()
    print('%d checks, %d failures' % (total_checks[0], len(failures)))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
