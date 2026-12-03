import os
import re
import unittest

os.environ.setdefault('GROUP_PRECEDENCE', '{}')  # 他のテストの設定を上書きしない
os.environ.update(COGNITO_DOMAIN_URL='https://login.example.com/', CLIENT_ID='client-123',
                  REDIRECT_URI='https://api.example.com/v1/ui')

import ui  # noqa: E402


class UiTest(unittest.TestCase):
    def setUp(self):
        self.response = ui.ui_handler({}, None)
        self.headers = self.response['headers']
        self.body = self.response['body']

    def test_HTMLを返す(self):
        self.assertEqual(self.response['statusCode'], 200)
        self.assertIn('text/html', self.headers['Content-Type'])
        self.assertIn('申告・承認', self.body)

    def test_設定が埋め込まれて置き換え忘れがない(self):
        self.assertIn('client-123', self.body)
        self.assertIn('https://login.example.com/oauth2/authorize', self.body)
        self.assertNotIn('__CONFIG__', self.body)
        self.assertNotIn('__NONCE__', self.body)

    def test_CSPのnonceがスクリプトとスタイルに付く(self):
        nonce = re.search(r"script-src 'nonce-([^']+)'", self.headers['Content-Security-Policy']).group(1)
        self.assertIn(f'<script nonce="{nonce}">', self.body)
        self.assertIn(f'<style nonce="{nonce}">', self.body)

    def test_リクエストごとにnonceが変わる(self):
        other = ui.ui_handler({}, None)['headers']['Content-Security-Policy']
        self.assertNotEqual(self.headers['Content-Security-Policy'], other)

    def test_外部への通信は自分とCognitoだけに限る(self):
        csp = self.headers['Content-Security-Policy']
        self.assertIn("default-src 'none'", csp)
        self.assertIn("connect-src 'self' https://login.example.com", csp)
        self.assertIn("frame-ancestors 'none'", csp)

    def test_ログイン後のURLを外に漏らさない設定(self):
        self.assertEqual(self.headers['Referrer-Policy'], 'no-referrer')
        self.assertEqual(self.headers['Cache-Control'], 'no-store')

    def test_画面のコードは外から来た文字をHTMLとして扱わない(self):
        # 検知の内容や理由は、外から来た文字。textContent で入れる決まりにして、HTMLとして解釈する書き方を使わない
        template = ui.load_template()
        for forbidden in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write', 'eval(', 'new Function'):
            self.assertNotIn(forbidden, template)

    def test_ボタンはサーバーの判定に従って出す(self):
        # 申告者本人に、承認のボタンを出さないため。画面が自分で判断せず、サーバーが返した viewer を使う
        template = ui.load_template()
        for needle in ("v.can_attest", "v.can_approve", "item.viewer", "mine-reason"):
            self.assertIn(needle, template)
        self.assertNotIn("item.status === 'ATTESTED'", template)

    def test_style属性を使わない(self):
        # CSP は <style> 要素だけを許可する。直接書いた style 属性は効かないため、クラスで書く
        self.assertNotIn('style="', ui.load_template())

    def test_ログインのカードは中央寄せ(self):
        template = ui.load_template()
        self.assertRegex(template, r'<section id="login" class="card center"')
        self.assertIn('.center { text-align:center; }', template)

    def test_ログインでprofileスコープを要求する(self):
        # profile がないと、IDトークンに custom:iam_arn が入らず、申告の本人確認ができない
        self.assertIn("scope: 'openid email profile'", ui.load_template())

    def test_設定の値にHTMLの記号があっても属性を壊さない(self):
        os.environ['CLIENT_ID'] = 'a"><script>alert(1)</script>'
        try:
            body = ui.ui_handler({}, None)['body']
        finally:
            os.environ['CLIENT_ID'] = 'client-123'
        self.assertNotIn('<script>alert(1)</script>', body)


def luminance(hex_color):
    h = hex_color.lstrip('#')
    if len(h) == 3:
        h = ''.join(c * 2 for c in h)
    r, g, b = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def color_variables(template):
    # CSS の変数を、明るい配色と暗い配色に分けて取り出す
    light_block = re.search(r':root \{(.*?)\}', template, re.S).group(1)
    dark_block = re.search(r'prefers-color-scheme: dark\) \{ :root \{(.*?)\} \}', template, re.S).group(1)
    read = lambda block: dict(re.findall(r'--([a-z-]+):\s*(#[0-9a-fA-F]{3,6})', block))
    light = read(light_block)
    dark = {**light, **read(dark_block)}
    return {'明るい配色': light, '暗い配色': dark}


class AccessibilityTest(unittest.TestCase):
    def setUp(self):
        self.template = ui.load_template()

    def test_ボタンの文字は背景との比が4_5以上(self):
        # WCAG 1.4.3。暗い配色で、白文字だと 2.5:1 しかなかった
        for name, v in color_variables(self.template).items():
            self.assertGreaterEqual(contrast(v['on-accent'], v['accent']), 4.5, name)

    def test_入力欄の枠線は背景との比が3以上(self):
        # WCAG 1.4.11。入力欄の背景は --bg
        for name, v in color_variables(self.template).items():
            self.assertGreaterEqual(contrast(v['field-line'], v['bg']), 3.0, name)

    def test_ログイン画面を日本語で開く(self):
        # マネージドログインは、認可のURLの lang=ja で日本語になる
        self.assertIn("lang: 'ja'", self.template)

    def test_ログイン前の画面は明るい背景にする(self):
        # 暗い配色の設定でも、Cognito のサインイン画面と同じ雰囲気にそろえる
        self.assertIn('body.login-view', self.template)
        self.assertIn("classList.toggle('login-view'", self.template)
        self.assertIn('class="bg-shapes" aria-hidden="true"', self.template)

    def test_ログイン前の画面の文字と背景の比が4_5以上(self):
        block = re.search(r'body\.login-view \{([^}]*)\}', self.template, re.S).group(1)
        v = dict(re.findall(r'--([a-z-]+):(#[0-9a-fA-F]{3,6})', block))
        self.assertGreaterEqual(contrast(v['text'], v['card']), 4.5)
        self.assertGreaterEqual(contrast(v['on-accent'], v['accent']), 4.5)

    def test_メッセージ欄は最初から置いて読み上げられる(self):
        self.assertRegex(self.template, r'<div id="message"[^>]*role="status"')
        self.assertRegex(self.template, r'<p id="fatal"[^>]*role="alert"')
        # hidden で出し入れすると、読み上げられないことがある
        self.assertNotRegex(self.template, r'<div id="message"[^>]*hidden')

    def test_入力欄にlabelがある(self):
        for field in ('event-input', 'reason'):
            self.assertIn(f'<label for="{field}">', self.template)

    def test_画面を切り替えたときのフォーカスの移動先がある(self):
        for heading in ('list-title', 'event-title'):
            self.assertRegex(self.template, rf'<h2 id="{heading}"[^>]*tabindex="-1"')
        self.assertIn('document.title', self.template)

    def test_エラーの文言に直し方がある(self):
        for hint in ('もう一度お試しください', '36文字', 'コピーして入力してください', '理由を入力してください'):
            self.assertIn(hint, self.template)


if __name__ == '__main__':
    unittest.main()
