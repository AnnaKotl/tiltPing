"""Personal search settings layered over the installed Telegram rules."""

import json
import os
import re
import tempfile

from monitor import GENERATIONS, PROTOCOLS, RADIOS, norm

PERIODS = {1: '24 години', 7: '7 днів', 14: '14 днів'}
MAX_RULES = 24


def words(value):
    parts = [s.strip() for s in value.split(',')]
    if not 1 <= len(parts) <= 12 or any(
        not 2 <= len(norm(s)) <= 48 or not re.fullmatch(r"[\w +()'’.-]{2,48}", s)
        or re.search(r'\.[^\W\d_]{2,}', s) for s in parts
    ):
        raise ValueError('Введи до 12 фраз через кому. Від 2 до 48 символів у кожній, без посилань.')
    return list(dict.fromkeys(parts))


def budget(value):
    amount = re.sub(r'\s+', '', value)
    if not re.fullmatch('[1-9][0-9]{0,6}', amount):
        raise ValueError('Введи суму в гривнях від 1 до 9 999 999 або пропусти цей крок.')
    return int(amount)


def save(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode='w', delete=False) as file:
        json.dump(data, file, ensure_ascii=False)
    os.replace(file.name, path)


def catalog(root, state):
    base = json.loads((root / 'watch.json').read_text())['searches']
    path = state / 'searches.json'
    overlay = json.loads(path.read_text()) if path.exists() else {}
    rules = {rule['name']: rule for rule in base}
    for rule in base:
        if rule.get('photo_price_groups') and rule.get('budget_uah'):
            rule.setdefault('photo_max_uah', rule['budget_uah'])
    for name, changes in overlay.items():
        if name not in rules and 'any' not in changes:
            continue
        rules[name] = {**rules.get(name, {}), **changes, 'name': name}
    return list(rules.values())


def update(root, state, name, changes):
    path = state / 'searches.json'
    overlay = json.loads(path.read_text()) if path.exists() else {}
    overlay[name] = {**overlay.get(name, {}), **changes}
    save(path, overlay)


def active(root, state):
    return [r for r in catalog(root, state) if r.get('enabled', True)]


def describe(rule):
    text = [rule['name'], 'Будь-яке слово · ' + ', '.join(rule['any'])]
    if radio := rule.get('radio'):
        text = [f"Пульт · {radio['model']}", 'Покоління · ' + (radio['generation'] or 'будь-яке'),
                'Модуль · ' + (radio['protocol'] or 'будь-який'),
                'Неповні та інші версії покажу з приміткою.']
    if rule.get('require'):
        text.append('Також одне з · ' + ', '.join(rule['require']))
    if rule.get('exclude'):
        text.append('Виключення · ' + ', '.join(rule['exclude']))
    amount = rule.get('budget_uah')
    text.append(('Підсвітити до ' + f'{amount:,}'.replace(',', ' ') + ' ₴') if amount else 'Без бюджету')
    if amount:
        text.append('Дорожчі й без ціни теж показую.')
    if rule.get('photo_price_groups') and rule.get('photo_max_uah'):
        text.append(f"Фото без назви · {rule.get('photo_min_uah', 1)}–{rule['photo_max_uah']} ₴")
    return '\n'.join(text)


def portable(rule):
    data = {'name': rule['name'], 'any': rule['any']}
    if rule.get('require'):
        data['require'] = rule['require']
    if rule.get('budget_uah'):
        data['budget_uah'] = rule['budget_uah']
    if rule.get('radio'):
        data['radio'] = rule['radio']
    return json.dumps(data, ensure_ascii=False)


def imported(text):
    try:
        obj = json.loads(text)
        if not isinstance(obj, dict) or set(obj) - {'name', 'any', 'require', 'budget_uah', 'radio'}:
            raise ValueError
        name = words(obj['name'])
        if len(name) != 1:
            raise ValueError
        result = {'name': name[0], 'enabled': False}
        for key in ('any', 'require'):
            if key == 'require' and key not in obj:
                continue
            if not isinstance(obj[key], list) or not obj[key]:
                raise ValueError
            result[key] = words(','.join(obj[key]))
        if 'radio' in obj:
            radio = obj['radio']
            if (not isinstance(radio, dict) or set(radio) != {'model', 'generation', 'protocol'}
                    or radio['generation'] not in GENERATIONS or radio['protocol'] not in PROTOCOLS
                    or radio['model'] not in RADIOS or 'require' in result
                    or not {norm(w) for w in result['any']} <= {norm(w) for w in RADIOS[radio['model']]}):
                raise ValueError
            result['radio'] = radio
        if 'budget_uah' in obj:
            result['budget_uah'] = budget(str(obj['budget_uah']))
        return result
    except (KeyError, ValueError, TypeError, AttributeError, RecursionError):
        raise ValueError('Надішли один шаблон tiltPing як текст. Файли й посилання не підтримуються.') from None
