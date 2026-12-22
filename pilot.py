"""Invite-only private bot. Call handle() inside a single transaction per update."""

import json
import os
import re
import secrets
import time

import menu
import monitor
import searches
import subscriptions as sub
from menu import HOME

COMMANDS = {
    "menu": "Мої пошуки",
    "new": "Створити пошук",
    "stats": "Стан перевірок",
    "settings": "Налаштування й джерела",
    "help": "Як користуватися",
    "restart": "Скинути діалог без втрати пошуків",
}
PRESETS = [
    {
        "name": "TX16S",
        "any": ["TX16S", "TX16С"],
        "olx": ["tx16s", "tx-16s"],
        "prom": ["Radiomaster-tx16s"],
        "shafa": ["radiomaster"],
    },
    {
        "name": "ELRS",
        "any": ["ELRS", "ExpressLRS", "ЕЛРС"],
        "require": ["модул", "module", "Ranger", "Nomad"],
    },
    {"name": "Акумулятори", "any": ["18650", "21700"]},
    {
        "name": "TinyWhoop",
        "any": [
            "Air65",
            "Air75",
            "Meteor65",
            "Meteor75",
            "Mobula6",
            "Mobula7",
            "whoop",
        ],
    },
]
MAX_GUESTS = 3


def setup(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS dialogs(uid INTEGER PRIMARY KEY, data TEXT);
        CREATE TABLE IF NOT EXISTS tickets(token TEXT PRIMARY KEY, kind TEXT, data TEXT, expires INTEGER);
        CREATE TABLE IF NOT EXISTS updates(id INTEGER PRIMARY KEY, ts INTEGER);
        CREATE TABLE IF NOT EXISTS history_jobs(id INTEGER PRIMARY KEY AUTOINCREMENT, sid INTEGER, days INTEGER, expires INTEGER);
    """)


def help_text(admin):
    return (
        "👋 tiltPing шукає FPV-обладнання та сповіщає про нові оголошення й зниження цін.\n\n"
        + "\n".join(f"/{k} — {v}" for k, v in COMMANDS.items())
        + ("\n/admin — Запрошення й доступ" if admin else "")
        + "\n\nОбери шаблон або введи свої слова. Задай бюджет і частоту, потім увімкни пошук. "
        "У шаблоні «Пульти» обери модель, покоління й модуль. Інші версії отримають примітку. "
        "Бюджет підсвічує вигідні збіги. Дорожчі й без ціни також видно. "
        "Перевіряю першу сторінку сайтів. Наявність уточнюй у продавця."
        "\nЗ 01:00 до 08:00 за Києвом збираю сповіщення в ранкове зведення. Команди доступні цілодобово."
        "\n\n📍 Збіг за описом із ціною\n▫️ Варто уточнити ціну, товар або стан\n🕓 Збережена видача при збої сайту"
        + ("\nОсобиста папка доступна тільки власниці на її Mac." if admin else "")
    )


def actor(event):
    query = event.get("callback_query", {})
    msg = query.get("message", {}) if query else event.get("message", {})
    sender = (query or msg).get("from", {})
    uid = sender.get("id")
    if type(uid) is not int or uid <= 0 or not menu.owner_action(event, uid):
        return None, None
    username = sender.get("username", "")
    label = (
        "@" + username
        if re.fullmatch(r"\w{4,32}", username)
        else " ".join(re.findall(r"[\w’'-]+", sender.get("first_name", "")))[:48]
    )
    return uid, f"{label} · ID {uid}"


def notify(db, uid, text):
    db.execute("INSERT INTO deliveries(uid,payload) VALUES(?,?)", (uid, text))


def ticket(db, kind, data, now):
    token = secrets.token_urlsafe(18)
    db.execute(
        "INSERT INTO tickets VALUES(?,?,?,?)",
        (token, kind, json.dumps(data), now + 86400),
    )
    return "https://t.me/" + os.environ["BOT_USERNAME"] + "?start=" + token


def revoke(db, uid):
    for (sid,) in db.execute("SELECT id FROM subs WHERE uid=?", (uid,)).fetchall():
        for table in ("seen", "initialized"):
            db.execute(f"DELETE FROM {table} WHERE rule=?", (f"guest/{uid}/{sid}",))
    for table in ("subs", "dialogs", "deliveries", "replies", "members"):
        db.execute(f"DELETE FROM {table} WHERE uid=?", (uid,))


class Pilot(menu.Menu):
    def __init__(self, db, uid, admin, label, now):
        super().__init__(None, None, uid)
        self.db, self.admin, self.label, self.now = db, admin, label, now
        self.personal = uid == admin
        self.fields = ("step", "current", "draft", "nonce", "allowed")
        row = db.execute("SELECT data FROM dialogs WHERE uid=?", (uid,)).fetchone()
        if row:
            for k, v in json.loads(row[0]).items():
                if k in self.fields:
                    setattr(self, k, v)

    def remember(self):
        data = {k: getattr(self, k) for k in self.fields}
        data["allowed"] = list(self.allowed)
        self.db.execute(
            "INSERT OR REPLACE INTO dialogs VALUES(?,?)", (self.owner, json.dumps(data))
        )

    def rules(self):
        return sub.rules_for(self.db, self.owner)

    def home(self):
        self.step = self.current = self.draft = None
        rows = []
        for r in self.rules():
            state = "🟢" if r.get("enabled", True) and sub.available(r) else "⏸"
            cost = (
                f" · {r['budget_uah']:,} ₴".replace(",", " ")
                if r.get("budget_uah")
                else ""
            )
            rows.append(
                [
                    (
                        f"{state} {r['name']}{cost} · {sub.INTERVALS[r['interval']]}",
                        f"rule{r['id']}",
                    )
                ]
            )
        if len(rows) < (24 if self.personal else sub.LIMIT):
            rows.append([("＋ Новий пошук", "new"), ("Імпорт", "import")])
        rows.extend(
            [
                [("Стан перевірок", "stats"), ("Налаштування", "settings")],
                [("💡 Запропонувати шаблон", "suggest")],
            ]
        )
        if self.personal:
            rows.append([("Доступ і запрошення", "admin")])
        paused = (
            "⏸ Перевірки призупинено"
            if sub.settings(self.db, "stop")
            else "Обери пошук або створи новий."
        )
        return self.view(
            "tiltPing · Мої пошуки\n"
            + paused
            + "\n/help · довідка   /restart · скинути діалог",
            *rows,
        )

    def summary(self, r):
        sources = [sub.SITES.get(k, "Особистий Telegram") for k in sub.available(r)]
        if not sources:
            sources = ["Shafa на паузі. Обери інше джерело"]
        return (
            searches.describe(r)
            + "\n"
            + ", ".join(sources)
            + " · "
            + sub.INTERVALS[r["interval"]]
        )

    def detail(self):
        self.step = self.draft = None
        r = self.rule()
        active = r.get("enabled", True) and bool(sub.available(r))
        rows = [[("🔎 Перевірити сайти", "now"), ("Результати", "result0")]]
        if self.personal:
            rows.append([("Історія Telegram", "period")])
        if monitor.radio_search(r) and not r.get("require"):
            rows.append([("Покоління й модуль", "versions")])
        rows += [
            [("Бюджет", "price"), ("Слова", "edit")],
            [("Частота", "freq"), ("Джерела", "sources")],
            [
                (
                    "⏸ Пауза" if active else "▶ Увімкнути",
                    "pause" if active else "enable",
                ),
                ("Поділитися", "share"),
            ],
            [("Видалити", "delete"), HOME],
        ]
        return self.view(
            self.summary(r) + ("\n🟢 Активний" if active else "\n⏸ На паузі"), *rows
        )

    def review(self):
        if "interval" not in self.draft:
            self.draft["sources"] = list(sub.SITES) + (["tg"] if self.personal else [])
            return self.frequency()
        self.step = "review"
        rows = [[("Частота", "freq"), ("Джерела", "sources")]]
        if not self.current:
            rows.append([("🚀 Увімкнути всюди", "activate")])
        rows.extend(
            [[("Зберегти" if self.current else "Зберегти на паузі", "save")], [HOME]]
        )
        return self.view(self.summary(self.draft) + "\nПеревір налаштування.", *rows)

    def frequency(self):
        self.step = "freq"
        return self.view(
            "Як часто перевіряти?",
            *[[(text, "every" + str(n))] for n, text in sub.INTERVALS.items()],
            [HOME],
        )

    def sources(self):
        self.step = "sources"
        options = dict(sub.SITES)
        if self.personal:
            options["tg"] = "Особистий Telegram"
        rows = [
            [(("✅ " if k in self.draft["sources"] else "▫️ ") + label, "source_" + k)]
            for k, label in options.items()
        ]
        return self.view("Де шукати?", *rows, [("Готово", "review")], [HOME])

    def input(self, value):
        if self.step == "suggest":
            if not 3 <= len(value) <= 240 or re.search(r"[:/@]|\.\w{2,}", value):
                raise ValueError("Введи 3–240 символів без адрес і посилань.")
            if not sub.quota(self.db, "suggest/" + str(self.owner), 3, 86400, self.now):
                raise ValueError("Сьогодні вже є три пропозиції.")
            self.step = None
            notify(
                self.db,
                self.admin,
                "💡 Запит на шаблон\n" + self.label + "\n" + " ".join(value.split()),
            )
            return self.view("Дякую! Пропозицію додано в чергу.", [HOME])
        reply = super().input(value)
        if self.step == "any":
            reply["text"] += (
                "\nДля запиту на сайтах беру перші два варіанти. Усі слова працюють як фільтр."
            )
        return reply

    def admin_panel(self):
        rows = [[("Створити запрошення", "invite")]]
        for uid, label, role in self.db.execute(
            "SELECT uid,label,role FROM members WHERE role!='owner'"
        ):
            if role == "pending":
                rows.append(
                    [
                        ("✅ " + label, "approve" + str(uid)),
                        ("Відхилити", "remove" + str(uid)),
                    ]
                )
            else:
                rows.append([("Забрати доступ · " + label, "remove" + str(uid))])
        rows += [
            [
                (
                    "Відновити перевірки"
                    if sub.settings(self.db, "stop")
                    else "Пауза всіх перевірок",
                    "stop",
                )
            ],
            [HOME],
        ]
        return self.view("Закрита бета · до 3 гостей. Запрошення діє добу.", *rows)

    def admin_click(self, a):
        if a == "admin":
            return self.admin_panel()
        if a == "invite":
            if not sub.quota(self.db, "invite", 10, 86400, self.now):
                raise ValueError("Ліміт запрошень за добу.")
            return self.view(
                "Одноразове запрошення · 24 год\n"
                + ticket(self.db, "invite", {}, self.now),
                [HOME],
            )
        if a == "stop":
            if sub.settings(self.db, "stop"):
                self.db.execute("DELETE FROM settings WHERE k='stop'")
            else:
                self.db.execute("INSERT INTO settings VALUES('stop','1')")
            return self.admin_panel()
        match = re.fullmatch(r"(approve|remove|confirm)(\d+)", a)
        if match and int(match[2]) != self.admin:
            uid = int(match[2])
            if match[1] == "approve":
                if self.db.execute(
                    "UPDATE members SET role='member' WHERE uid=? AND role='pending'",
                    (uid,),
                ).rowcount:
                    notify(self.db, uid, "Доступ до tiltPing відкрито. Натисни /menu.")
            elif match[1] == "remove":
                return self.view(
                    "Видалити доступ і пошуки цього гостя?",
                    [("Так, видалити", "confirm" + str(uid))],
                    [HOME],
                )
            else:
                revoke(self.db, uid)
            return self.admin_panel()
        return self.home()

    def click(self, a):
        if a.startswith("rule"):
            self.current = next(
                r["name"] for r in self.rules() if r["id"] == int(a[4:])
            )
            return self.detail()
        if a == "new":
            self.step = self.current = self.draft = None
            rows = [[("🎮 Пульти", "radios")]]
            rows.extend(
                [[(r["name"], "preset" + str(i))] for i, r in enumerate(PRESETS) if i]
            )
            return self.view(
                "Що шукаємо?", *rows, [("✏️ Власний пошук", "custom")], [HOME]
            )
        if a == "radios":
            buttons = [(name, "model_" + name) for name in monitor.RADIOS]
            return self.view(
                "Який пульт шукаємо? Для кількох моделей створи окремі пошуки.",
                buttons[:3],
                buttons[3:],
                [("Інша модель або деталь", "custom")],
                [HOME],
            )
        if a.startswith("model_") or a == "versions":
            if a == "versions":
                self.draft = self.rule().copy()
                model = (self.draft.get("radio") or {}).get("model", "TX16S")
            else:
                model = a[6:]
                existing = next(
                    (
                        r
                        for r in self.rules()
                        if r["name"].casefold() == model.casefold()
                    ),
                    None,
                )
                if existing:
                    if not monitor.radio_search(existing):
                        raise ValueError(
                            "Ця назва вже зайнята. Створи власний пошук під іншою назвою."
                        )
                    self.current = existing["name"]
                    return self.detail()
                self.draft = dict(name=model, any=monitor.RADIOS[model], enabled=False)
                if model == "TX16S":
                    self.draft.update(PRESETS[0])
            self.draft.setdefault(
                "radio", {"model": model, "generation": "", "protocol": ""}
            )
            current = self.draft["radio"]["generation"]
            self.step = "generation"
            return self.view(
                f"{model} · Яке покоління в пріоритеті?\nЯкщо версію не вказано, оголошення залишиться з приміткою.",
                [
                    (
                        ("✓ " if self.current and label == current else "")
                        + (label or "Будь-яке"),
                        f"gen{i}",
                    )
                    for i, label in enumerate(monitor.GENERATIONS)
                ],
                [HOME],
            )
        if a.startswith("gen"):
            radio = self.draft["radio"]
            radio["generation"] = monitor.GENERATIONS[int(a[3:])]
            self.step = "protocol"
            buttons = [
                (
                    ("✓ " if self.current and label == radio["protocol"] else "")
                    + (label or "Будь-який"),
                    f"proto{i}",
                )
                for i, label in enumerate(monitor.PROTOCOLS)
            ]
            return self.view(
                f"{radio['model']} · Який модуль у пріоритеті?\nБез ELRS — якщо про це сказано прямо або вказано 4-in-1.",
                buttons[:2],
                buttons[2:],
                [HOME],
            )
        if a.startswith("proto"):
            self.draft["radio"]["protocol"] = monitor.PROTOCOLS[int(a[5:])]
            return self.review() if self.current else self.amount()
        if a == "custom":
            return super().click("new")
        if a.startswith("preset"):
            self.draft = dict(PRESETS[int(a[6:])], enabled=False)
            if any(
                r["name"].casefold() == self.draft["name"].casefold()
                for r in self.rules()
            ):
                self.current = next(
                    r["name"]
                    for r in self.rules()
                    if r["name"].casefold() == self.draft["name"].casefold()
                )
                return self.detail()
            return self.amount()
        if a == "edit":
            self.draft = self.rule().copy()
            hint = (
                "Зміна слів замінить шаблон пульта на власний пошук.\n"
                if self.draft.pop("radio", None)
                else ""
            )
            self.step = "any"
            return self.view(
                hint
                + "Введи слова через кому. Найточнішу модель вкажи першою. Для запитів беру до двох варіантів. Усі слова працюють як фільтр.\nЗараз · "
                + ", ".join(self.draft["any"]),
                [HOME],
            )
        if a == "suggest":
            self.step = "suggest"
            return self.view(
                "Який шаблон додати? Разом із текстом власниця отримає твоє ім’я або @username та ID.",
                [HOME],
            )
        if a == "retry":
            self.db.execute(
                "UPDATE deliveries SET attempts=0 WHERE uid=? AND attempts>0",
                (self.owner,),
            )
            return self.view("Повертаю сповіщення до черги.", [HOME])
        if a == "stats":
            count, failed = self.db.execute(
                "SELECT count(*),coalesce(sum(attempts>0),0) FROM deliveries WHERE uid=?",
                (self.owner,),
            ).fetchone()
            lines = [
                f"Сповіщень у черзі · {count}   З помилкою · {failed}",
                "Останні перевірки сайтів · UTC",
            ]
            for name, checked, report, preview in self.db.execute(
                "SELECT name,checked,report,preview FROM subs WHERE uid=? ORDER BY id",
                (self.owner,),
            ):
                when = (
                    time.strftime("%d.%m %H:%M", time.gmtime(checked))
                    if checked
                    else "—"
                )
                lines.append(
                    (report or name) + " · " + ("у черзі" if preview else when)
                )
            if self.personal:
                lines.append(
                    "Остання синхронізація Mac · "
                    + (sub.settings(self.db, "reader") or "очікую")
                )
            rows = [[("Повторити доставку", "retry")]] if failed else []
            return self.view("\n\n".join(lines)[:3900], *rows, [HOME])
        if a == "settings":
            info = "Обери пошук у /menu, щоб змінити частоту, бюджет або джерела."
            if self.personal:
                info += "\nОсобиста папка синхронізується, коли Mac працює. Перевіряю запити на 18-й і 48-й хвилині."
            rec = [
                v
                for v in os.getenv("RECOMMENDED", "").split(",")
                if re.fullmatch("[a-zA-Z][a-zA-Z0-9_]{3,31}", v)
            ]
            if rec:
                info += (
                    "\n\nРекомендовані барахолки для самостійного перегляду\n"
                    + "\n".join("https://t.me/" + v for v in rec[:10])
                )
            return self.view(
                info, [("Довідка", "help"), ("Скинути діалог", "home")], [HOME]
            )
        if a == "help":
            return self.view(help_text(self.personal), [HOME])
        if a in ("freq", "sources"):
            if not self.draft:
                self.draft = self.rule().copy()
            return self.frequency() if a == "freq" else self.sources()
        if a.startswith("source_"):
            key = a[7:]
            chosen = self.draft["sources"]
            if key not in sub.SITES and not (key == "tg" and self.personal):
                return self.sources()
            if key in chosen:
                if len(sub.available(self.draft)) > 1:
                    chosen.remove(key)
            else:
                chosen.append(key)
            return self.sources()
        if a.startswith("every"):
            self.draft["interval"] = int(a[5:])
            return self.review()
        if a == "review":
            return self.review()
        if a in ("activate", "save", "pause", "enable", "now"):
            cfg = self.draft if a in ("activate", "save") else self.rule()
            if a in ("activate", "pause", "enable"):
                cfg["enabled"] = a != "pause"
            if a == "now" and not set(cfg["sources"]) & set(sub.SITES):
                raise ValueError("Спочатку обери сайт у джерелах.")
            if a == "save" and self.current and cfg["any"] != self.rule()["any"]:
                for site in sub.LABELS:
                    cfg.pop(site, None)
            sid = sub.save_rule(self.db, self.owner, cfg, self.now, manual=a == "now")
            self.current = cfg["name"]
            if a == "pause" or "tg" not in cfg["sources"]:
                self.db.execute("DELETE FROM history_jobs WHERE sid=?", (sid,))
            if self.personal and "tg" in cfg["sources"] and a in ("activate", "enable"):
                self.request_history(sid, 1, automatic=True)
            reply = self.detail()
            if self.personal and "tg" in cfg["sources"] and a in ("activate", "enable"):
                reply["text"] += "\nTelegram · синхронізація на Mac о :18 або :48."
            if set(cfg["sources"]) & set(sub.SITES) and a in (
                "activate",
                "now",
                "enable",
            ):
                reply["text"] += (
                    "\nПідсумок сайтів з’явиться після першої перевірки."
                    if a != "enable"
                    else "\nПеревірка за розкладом."
                )
            return reply
        if a.startswith("result"):
            index = int(a[6:])
            report, raw = self.db.execute(
                "SELECT report,results FROM subs WHERE uid=? AND name=?",
                (self.owner, self.current),
            ).fetchone()
            items = json.loads(raw)
            links = []
            if index:
                links.append(("‹ Назад", "result" + str(index - 1)))
            if len(items) > (index + 1) * 5:
                links.append(("Ще ›", "result" + str(index + 1)))
            return self.view(
                sub.results_page(report or "Ще немає перевірок.", items, index),
                *([links] if links else []),
                [HOME],
            )
        if a == "share":
            if not sub.quota(self.db, "share/" + str(self.owner), 10, 86400, self.now):
                raise ValueError("Ліміт копій за добу.")
            link = ticket(self.db, "rule", searches.portable(self.rule()), self.now)
            return self.view(
                "Копія для учасника бети · 24 год, одне використання. Не надає доступу до акаунта.\n"
                + link,
                [("Копія текстом", "copy")],
                [HOME],
            )
        if a == "delete":
            return self.view(
                "Видалити пошук «" + self.current + "»?",
                [("Видалити", "erase")],
                [HOME],
            )
        if a == "erase":
            sid = self.rule()["id"]
            self.db.execute(
                "DELETE FROM deliveries WHERE uid=? AND sub=?", (self.owner, sid)
            )
            identity = self.current if self.personal else f"guest/{self.owner}/{sid}"
            for table in ("seen", "initialized"):
                self.db.execute(f"DELETE FROM {table} WHERE rule=?", (identity,))
            self.db.execute("DELETE FROM settings WHERE k=?", ("failed/" + str(sid),))
            self.db.execute("DELETE FROM subs WHERE uid=? AND id=?", (self.owner, sid))
            self.db.execute("DELETE FROM history_jobs WHERE sid=?", (sid,))
            return self.home()
        if self.personal and a.startswith("days"):
            self.request_history(self.rule()["id"], int(a[4:]))
            return self.view(
                "Запит для особистого читача збережено на 24 год. Наступна синхронізація на Mac · :18 або :48.",
                [HOME],
            )
        if a in ("skip", "none", "import", "price", "edit", "copy", "home") or (
            self.personal and a == "period"
        ):
            return super().click(a)
        return self.admin_click(a) if self.personal else self.home()

    def request_history(self, sid, days, automatic=False):
        self.db.execute("DELETE FROM history_jobs WHERE expires<=?", (self.now,))
        if self.db.execute("SELECT 1 FROM history_jobs").fetchone():
            if automatic:
                return
            raise ValueError("Уже є запит для Mac. Зачекай до наступної синхронізації.")
        self.db.execute(
            "INSERT INTO history_jobs(sid,days,expires) VALUES(?,?,?)",
            (sid, days, self.now + 86400),
        )


def handle(db, event, admin, now=None):
    now = int(time.time()) if now is None else now
    uid, label = actor(event)
    if not uid:
        return
    text = menu.owner_action(event, uid)
    callback = "callback_query" in event
    member = db.execute("SELECT role FROM members WHERE uid=?", (uid,)).fetchone()
    start = re.fullmatch(r"/start ([\w-]{24})", text) if not callback else None
    db.execute("DELETE FROM tickets WHERE expires<=?", (now,))
    token = start[1] if start else ""
    entry = db.execute(
        "SELECT kind,data FROM tickets WHERE token=?", (token,)
    ).fetchone()
    if not member and not (entry and entry[0] == "invite"):
        return
    db.execute("DELETE FROM updates WHERE ts<?", (now - 172800,))
    if not db.execute(
        "INSERT OR IGNORE INTO updates VALUES(?,?)", (event["update_id"], now)
    ).rowcount:
        return
    if not member:
        if (
            db.execute("SELECT count(*) FROM members WHERE role!='owner'").fetchone()[0]
            >= MAX_GUESTS
        ):
            return {"chat_id": uid, "text": "Поки немає вільних місць."}
        db.execute("INSERT INTO members VALUES(?,?,?)", (uid, label, "pending"))
        db.execute("DELETE FROM tickets WHERE token=?", (token,))
        notify(db, admin, "Запит на доступ · " + label + "\n/admin для підтвердження.")
        return {
            "chat_id": uid,
            "text": "Запит надіслано. Очікуй підтвердження власниці.",
        }
    if member[0] == "pending":
        return
    bot = Pilot(db, uid, admin, label, now)
    try:
        if callback:
            nonce, _, action = text.partition(":")
            if nonce != bot.nonce or action not in bot.allowed:
                return {"chat_id": uid, "text": "Меню застаріло. Відкрий /menu."}
            reply = bot.click(action)
        elif start and entry and entry[0] == "rule":
            bot.current = None
            bot.step = "import"
            reply = bot.input(json.loads(entry[1]))
            db.execute("DELETE FROM tickets WHERE token=?", (token,))
        elif text.startswith("/"):
            cmd = text.split()[0][1:].split("@")[0]
            if cmd == "help":
                return {"chat_id": uid, "text": help_text(bot.personal)}
            bot.step = bot.current = bot.draft = None
            reply = (
                bot.click(cmd)
                if cmd in ("new", "stats", "settings", "admin")
                else bot.home()
            )
        else:
            reply = bot.input(text.strip())
    except (StopIteration, ValueError) as exc:
        retry = {"amount": menu.NO_LIMIT, "require": menu.SKIP}.get(bot.step)
        reply = bot.view(
            str(exc) or "Відкрий меню ще раз.", *([[retry]] if retry else []), [HOME]
        )
    bot.remember()
    return reply
