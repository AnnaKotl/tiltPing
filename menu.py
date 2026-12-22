"""An optional single-owner Telegram menu. Never accept a destination from an update."""

import asyncio
import json
import os
import secrets
from datetime import datetime

import monitor
from searches import (MAX_RULES, PERIODS, budget, catalog, describe, imported,
                      portable, save, update, words)

HOME = ('‹ Мої пошуки', 'home')
SKIP = ('Пропустити', 'skip')
NO_LIMIT = ('Без ліміту', 'none')


COMMANDS = {
    'menu': 'Мої пошуки',
    'new': 'Створити пошук',
    'stats': 'Статистика перевірок',
    'settings': 'Налаштування й розклад',
    'help': 'Як користуватися ботом',
}


def help_text():
    commands = '\n'.join(f'/{name} — {label}' for name, label in COMMANDS.items())
    return (
        '📌 tiltPing · Швидкий старт\n\n' + commands +
        '\n\n🔎 Що продавали останнім часом?\n'
        'Відкрий /menu → обери пошук → «Разова перевірка» → 24 години, 7 або 14 днів. '
        'Можна перевірити й пошук на паузі.'
        '\n\n🔔 Як отримувати нові оголошення?\n'
        'Створи пошук через /new, введи слова й обери бюджет. '
        'Після збереження натисни «Увімкнути». Бюджет підсвічує збіги. '
        'Дорожчі пропозиції й оголошення без ціни теж з’являтимуться.'
        '\n\n🟢 Пошук активний   ·   ⏸ На паузі\n'
        'Telegram перевіряється щогодини на 17-й хвилині. Меню відповідає, поки Mac не спить. '
        'Сайти перевіряються окремо.'
    )


def owner_action(event, owner):
    query = event.get('callback_query', {})
    msg = query.get('message', {}) if query else event.get('message', {})
    chat = msg.get('chat', {})
    sender = (query or msg).get('from', {})
    if chat.get('type') != 'private' or chat.get('id') != owner or sender.get('id') != owner:
        return None
    if sender.get('is_bot') or msg.get('forward_origin'):
        return None
    return query.get('data') if query else msg.get('text')


class Menu:
    def __init__(self, root, state, owner):
        self.root, self.state, self.owner = root, state, owner
        self.step = self.current = self.draft = self.worker = None
        self.nonce = secrets.token_hex(5)
        self.allowed = set()
        self.pages = []
        self.cancelled = asyncio.Event()

    def rules(self):
        return catalog(self.root, self.state)

    def rule(self):
        return next(r for r in self.rules() if r['name'] == self.current)

    def view(self, text, *rows):
        self.nonce = secrets.token_hex(5)
        self.allowed = {action for row in rows for _, action in row}
        buttons = [[dict(text=label, callback_data=self.nonce + ':' + action)
                    for label, action in row] for row in rows]
        return dict(chat_id=self.owner, text=text, reply_markup={'inline_keyboard': buttons},
                    link_preview_options={'is_disabled': True})

    def home(self):
        self.step = self.current = self.draft = None
        rules = self.rules()
        rows = []
        for i, rule in enumerate(rules):
            prefix = '🟢' if rule.get('enabled', True) else '⏸'
            price = rule.get('budget_uah')
            label = f'{prefix} {rule["name"]}' + (f' · до {price:,} ₴'.replace(',', ' ') if price else '')
            rows.append([(label, f'open{i}')])
        if len(rules) < MAX_RULES:
            rows.append([('＋ Новий пошук', 'new'), ('Імпортувати', 'import')])
        if self.pages:
            rows.append([('Остання перевірка', 'page0')])
        rows.append([('Статистика', 'stats'), ('Налаштування', 'settings')])
        if self.worker and not self.worker.done() and not self.cancelled.is_set():
            rows.append([('Зупинити разову перевірку', 'cancel')])
        return self.view('tiltPing · Мої пошуки\nTelegram · щогодини на Mac\nОбери пошук для перегляду або зміни.', *rows)

    def detail(self):
        self.step = self.draft = None
        rule = self.rule()
        active = rule.get('enabled', True)
        return self.view(describe(rule) + '\n\nTelegram · ' + ('активний' if active else 'на паузі')
                         + '\nНалаштування сайтів окремі.',
                         [('🔎 Разова перевірка', 'period')],
                         [('Бюджет', 'price'), ('Слова', 'edit')],
                         [('⏸ Пауза' if active else '▶ Увімкнути', 'pause' if active else 'enable'),
                          ('Копія правила', 'copy')], [HOME])

    def amount(self):
        self.step = 'amount'
        return self.view('До якої суми підсвічувати збіги? Введи число в гривнях.\n'
                         'Дорожчі оголошення й дописи без ціни залишаться.', [NO_LIMIT], [HOME])

    def review(self):
        self.step = 'review'
        return self.view(describe(self.draft) + '\n\nЗміни стосуються тільки Telegram.',
                         [('Зберегти' if self.current else 'Зберегти на паузі', 'save')], [HOME])

    def input(self, value):
        if self.step == 'import':
            self.draft = imported(value)
            if any(r['name'].casefold() == self.draft['name'].casefold() for r in self.rules()):
                raise ValueError('Така назва вже є. Зміни назву в копії.')
            return self.review()
        if self.step == 'name':
            name = words(value)
            if len(name) != 1 or any(r['name'].casefold() == name[0].casefold() for r in self.rules()):
                raise ValueError('Введи одну нову назву без ком.')
            self.draft = dict(name=name[0], enabled=False)
            self.step = 'any'
            return self.view('За якими словами шукати? Введи варіанти через кому, наприклад Air65, Air 75.', [HOME])
        if self.step == 'any':
            self.draft['any'] = words(value)
            self.step = 'require'
            return self.view('Що ще має бути в дописі? Достатньо одного з додаткових слів.\n'
                             'Наприклад, для 18650 можна додати акум, батарея, cell.', [SKIP], [HOME])
        if self.step == 'require':
            self.draft['require'] = words(value)
            return self.amount()
        if self.step == 'amount':
            self.draft['budget_uah'] = budget(value)
            return self.review()
        return self.home()

    def page(self, index):
        if not 0 <= index < len(self.pages):
            return self.home()
        links = []
        if index:
            links.append(('‹ Назад', 'page' + str(index-1)))
        if index + 1 < len(self.pages):
            links.append(('Ще ›', 'page' + str(index+1)))
        return self.view(self.pages[index] + f'\n\n{index+1} / {len(self.pages)}',
                         *([links] if links else []), [HOME])

    def click(self, action):
        if action.startswith('open') and action[4:].isdigit():
            rules = self.rules()
            i = int(action[4:])
            if i < len(rules):
                self.current = rules[i]['name']
                return self.detail()
        if action == 'stats':
            rules = self.rules()
            count = sum(r.get('enabled', True) for r in rules)
            lines = [f'Активні пошуки · {count}/{len(rules)}']
            report = self.state / 'last-scan.json'
            if report.exists():
                stats = json.loads(report.read_text())
                when = datetime.fromtimestamp(stats['time']).strftime('%d.%m %H:%M')
                lines.extend([f'Остання перевірка · {when}',
                              f'Джерела · {stats["ok"]}/{stats["total"]}',
                              f'Нові сповіщення в черзі за цикл · {stats["added"]}'])
            else:
                lines.append('Статистика з’явиться після наступної перевірки.')
            return self.view('\n'.join(lines), [HOME])
        if action == 'settings':
            status = 'глобальна пауза' if (self.state / 'STOP').exists() else 'за розкладом'
            return self.view(f'Налаштування · {status}\nTelegram · папка на Mac, на 17-й хвилині кожної години.\n'
                             '🟢 активний пошук · ⏸ на паузі\n'
                             'Разова перевірка доступна й на паузі окремого правила.\n'
                             'Імпорт створює копію пошуку з тексту.\n'
                             'Сайти на Railway працюють окремо.', [HOME])
        if action in ('new', 'import') and len(self.rules()) < MAX_RULES:
            self.current = None
            self.step = 'name' if action == 'new' else 'import'
            return self.view('Як назвати пошук? Наприклад, Батки Molicel.' if action == 'new' else
                             'Встав текст із «Копія правила». Без файлів і посилань.', [HOME])
        if action in ('price', 'edit') and self.current:
            self.draft = self.rule().copy()
            if action == 'price':
                return self.amount()
            self.step = 'any'
            return self.view('Введи оновлений список через кому.\nЗараз · ' + ', '.join(self.draft['any']), [HOME])
        if action == 'skip' and self.step == 'require':
            self.draft['require'] = []
            return self.amount()
        if action == 'none' and self.step == 'amount':
            self.draft['budget_uah'] = None
            return self.review()
        if action == 'save' and self.step == 'review':
            self.current = self.draft['name']
            changes = {k: v for k, v in self.draft.items() if k in ('any', 'require', 'budget_uah', 'enabled')}
            update(self.root, self.state, self.current, changes)
            return self.detail()
        if action in ('pause', 'enable') and self.current:
            update(self.root, self.state, self.current, {'enabled': action == 'enable'})
            return self.detail()
        if action == 'copy' and self.current:
            return self.view(portable(self.rule()), [HOME])
        if action == 'period' and self.current:
            return self.view('Разовий пошук у Telegram · ' + self.current + '\nЯкий період перевірити?\n'
                             'Тривала перевірка може зайняти кілька хвилин.',
                             [(label, f'days{days}') for days, label in PERIODS.items()], [HOME])
        if action in ('days1', 'days7', 'days14') and self.current:
            if self.worker and not self.worker.done():
                return self.view('Уже перевіряю історію.', [('Зупинити', 'cancel')], [HOME])
            self.cancelled = asyncio.Event()
            self.worker = asyncio.create_task(self.run_preview(self.rule(), int(action[4:])))
            return self.view('Перевіряю історію. Можна закрити Telegram.', [('Зупинити', 'cancel')], [HOME])
        if action == 'cancel':
            self.cancelled.set()
        if action.startswith('page') and action[4:].isdigit():
            return self.page(int(action[4:]))
        return self.home()

    async def run_preview(self, rule, days):
        import history
        try:
            self.pages = await history.preview(rule, days, self.cancelled)
            result = None
        except history.PreviewStopped as exc:
            result = str(exc)
        except Exception as exc:
            print('History unavailable:', type(exc).__name__, flush=True)
            result = 'Не вдалося завершити перевірку. Перевір підключення й папку Telegram.'
        if self.step:
            reply = dict(chat_id=self.owner, text=result or
                         'Історія готова. Відкрий «Остання перевірка» в меню після редагування.')
        else:
            reply = self.view(result, [HOME]) if result else self.page(0)
        if not (self.state / 'STOP').exists():
            try:
                await asyncio.to_thread(monitor.api, 'sendMessage', reply)
            except Exception as exc:
                print('History delivery failed:', type(exc).__name__, flush=True)

    def handle(self, event):
        value = owner_action(event, self.owner)
        if not value:
            return None
        if 'callback_query' in event:
            token, _, action = value.partition(':')
            if token != self.nonce or action not in self.allowed:
                return self.home()
            return self.click(action)
        if value.startswith('/'):
            command = value.split()[0].split('@')[0][1:].lower()
            if command == 'help':
                return dict(chat_id=self.owner, text=help_text())
            if command in ('new', 'stats', 'settings'):
                self.step = self.current = self.draft = None
                return self.click(command)
            return self.home()
        try:
            return self.input(value.strip())
        except ValueError as exc:
            retry = {'amount': NO_LIMIT, 'require': SKIP}.get(self.step)
            return self.view(str(exc), *([[retry]] if retry else []), [HOME])


def load_owner(root):
    env = dict(l.split('=', 1) for l in (root / '.env').read_text().splitlines() if '=' in l)
    owner = int(env['CHAT_ID'])
    if owner <= 0:
        raise ValueError('Private chat required')
    os.environ.update(BOT_TOKEN=env['BOT_TOKEN'], CHAT_ID=str(owner), CHANNEL_ID='')
    return owner


async def dispatch(menu, event):
    query = event.get('callback_query')
    if query and owner_action(event, menu.owner):
        try:
            await asyncio.to_thread(monitor.api, 'answerCallbackQuery', {'callback_query_id': query['id']})
        except Exception:
            pass
    reply = menu.handle(event)
    if not reply:
        return
    message_id = query and query.get('message', {}).get('message_id')
    if message_id and not reply['text'].startswith('{') and not query['message'].get('text', '').startswith('{'):
        try:
            await asyncio.to_thread(monitor.api, 'editMessageText', dict(reply, message_id=message_id))
            return
        except Exception:
            pass
    delivered = await asyncio.to_thread(monitor.api, 'sendMessage', reply)
    if isinstance(delivered, dict):
        chat = delivered.get('chat', {})
        if chat.get('id') == menu.owner and chat.get('type') == 'private':
            buttons = delivered.get('reply_markup', {}).get('inline_keyboard', [])
            if buttons and buttons == reply.get('reply_markup', {}).get('inline_keyboard'):
                print('Private menu delivered, buttons:', sum(map(len, buttons)), flush=True)


async def poll():
    state = monitor.STATE
    owner = load_owner(monitor.ROOT)
    menu = Menu(monitor.ROOT, state, owner)
    marker = state / 'menu-offset.json'
    offset = json.loads(marker.read_text()) if marker.exists() else 0
    print('Menu started', flush=True)
    while True:
        try:
            if (state / 'STOP').exists():
                menu.cancelled.set()
                await asyncio.sleep(5)
                continue
            events = await asyncio.to_thread(monitor.api, 'getUpdates',
                                             dict(offset=offset, timeout=15, allowed_updates=['message', 'callback_query']))
            for event in events:
                if (state / 'STOP').exists():
                    break
                if event['update_id'] < offset:
                    continue
                await dispatch(menu, event)
                offset = event['update_id'] + 1
                save(marker, offset)
        except Exception as exc:
            print('Menu retry:', type(exc).__name__, flush=True)
            await asyncio.sleep(10)


if __name__ == '__main__':
    os.umask(0o077)
    asyncio.run(poll())
