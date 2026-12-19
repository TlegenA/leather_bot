import os
import sqlite3
import uuid
from contextlib import contextmanager
from time import time_ns

SEED = [('diary', 'Ежедневник', 24900, '0.png'),
        ('wallet', 'Портмоне', 15900, '1.png'),
        ('card', 'Кардхолдер', 8900, '2.png')]
STATUSES = ['Новый', 'В работе', 'Готов', 'Отправлен', 'Завершён', 'Отменён']
LEATHER = 'Натуральная кожа'


def steps(product, answers):
    result = []
    if product == 'diary':
        result.append(('Обложка', ['Леопард (ворс)', 'Бэмби (мех)', LEATHER]))
        if answers.get('Обложка') == LEATHER:
            result.append(('Цвет', ['Пыльная роза', 'Пудровый', 'Красная помада',
                                    'Винный', 'Тиффани', 'Синий космос', 'Шоколад', 'Чёрный']))
        result.extend([
            ('Подвеска', ['Жемчуг', 'Золотое солнце', 'Клевер']),
            ('Подарки • 5 шармиков, зажим и открытка', ['Забрать подарки']),
            ('Шармики', ['Золото', 'Серебро', 'Микс золото/серебро']),
            ('Подписать открытку?', ['Да', 'Нет'])])
        if answers.get('Подписать открытку?') == 'Да':
            result.append(('Подпись', ['С днём рождения!', 'С любовью', 'Для тебя']))
    result.extend([('Страна', ['Казахстан', 'Россия']),
                   ('Доставка', ['СДЭК', 'Казпочта'])])
    if answers.get('Доставка') == 'СДЭК':
        result.append(('Получение', ['Пункт выдачи', 'Курьер']))
    return result


def delivery(a):
    kz = a['Страна'] == 'Казахстан'
    fields = {
        'ФИО': ['Демов Алексей Тестович', 'Примерова Анна Тестовна'],
        'Телефон': ['+7 (000) 000-00-01', '+7 (000) 000-00-02'],
        'Город': ['Астана', 'Алматы'] if kz else ['Москва', 'Казань'],
    }
    if a['Доставка'] == 'Казпочта':
        fields['Индекс'] = ['000000', '000001']
    if a.get('Получение') == 'Пункт выдачи':
        fields['Пункт СДЭК'] = ['DEMO-01 · ул. Примерная, 1', 'DEMO-02 · ул. Учебная, 2']
    else:
        fields['Адрес'] = ['ул. Примерная, д. 1, кв. 10', 'ул. Учебная, д. 2, кв. 20']
    return fields


def receipt(p, answers, recipient=None):
    route = 'Kaspi' if answers['Страна'] == 'Казахстан' else 'РФ'
    return '\n'.join([p['name'], *(f'{k} — {v}' for k, v in answers.items()),
                      'Получатель • тестовые данные',
                      *(f'{k} — {v}' for k, v in (recipient or {}).items()),
                      f"Изделие — {p['price']} ₸", 'Доставка отдельно, расчёт вручную',
                      f'{route} • демо, платить не нужно'])


@contextmanager
def database():
    url = os.getenv('DATABASE_URL')
    if url:
        import psycopg
        from psycopg.rows import dict_row
        db = psycopg.connect(url, row_factory=dict_row, connect_timeout=10)
    else:
        if os.getenv('RAILWAY_ENVIRONMENT_ID'):
            raise RuntimeError('Railway requires DATABASE_URL')
        db = sqlite3.connect(os.getenv('SQLITE_PATH', 'demo.db'))
        db.row_factory = sqlite3.Row
    try:
        with db:
            yield lambda sql, args=(): db.execute(sql.replace('?', '%s') if url else sql, args)
    finally:
        db.close()


def init():
    with database() as q:
        q('''CREATE TABLE IF NOT EXISTS products(
            id TEXT PRIMARY KEY, name TEXT NOT NULL, price INTEGER CHECK(price BETWEEN 1 AND 9999999),
            photo TEXT, active INTEGER DEFAULT 1, rev INTEGER DEFAULT 0)''')
        q('''CREATE TABLE IF NOT EXISTS orders(
            id TEXT PRIMARY KEY, created BIGINT, summary TEXT, status TEXT,
            paid INTEGER DEFAULT 0, track TEXT DEFAULT '')''')
        q('''CREATE TABLE IF NOT EXISTS shipping(
            order_id TEXT PRIMARY KEY REFERENCES orders(id), fee INTEGER CHECK(fee BETWEEN 0 AND 9999999))''')
        for row in SEED:
            q('INSERT INTO products(id,name,price,photo) VALUES(?,?,?,?) ON CONFLICT(id) DO NOTHING', row)


def query(sql, *args):
    with database() as q:
        cursor = q(sql, args)
        return [dict(r) for r in cursor.fetchall()] if cursor.description else []


def place(p, answers, key, recipient):
    if list(answers) != [k for k, _ in steps(p['id'], answers)] or any(
            answers[k] not in choices for k, choices in steps(p['id'], answers)):
        raise ValueError('Некорректная комплектация')
    fields = delivery(answers)
    if recipient.keys() != fields.keys() or any(recipient[k] not in v for k,v in fields.items()):
        raise ValueError('Только тестовые данные')
    with database() as q:
        return q('''INSERT INTO orders(id,created,summary,status)
                    SELECT ?,?,?,? FROM products WHERE id=? AND active=1 AND rev=?
                    ON CONFLICT(id) DO NOTHING''',
                 (key, time_ns(), receipt(p, answers, recipient), STATUSES[0], p['id'], p['rev'])).rowcount == 1


def key():
    return uuid.uuid4().hex[:12]
