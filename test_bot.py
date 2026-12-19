import asyncio
from unittest.mock import AsyncMock
import pytest
from aiogram import Bot
from aiogram.types import Update
from bot import dp, screen
from shop import init, query, steps


@pytest.fixture(autouse=True)
def db(tmp_path, monkeypatch):
    monkeypatch.delenv('DATABASE_URL', raising=False)
    monkeypatch.delenv('RAILWAY_ENVIRONMENT_ID', raising=False)
    monkeypatch.setenv('SQLITE_PATH', str(tmp_path / 'test.db'))
    init()
    init()


@pytest.mark.parametrize('cover,card,country', [(0, 1, 0), (1, 0, 1), (2, 0, 0)])
def test_order(cover, card, country):
    s = {}
    screen(s, 'buy:diary')
    result = screen(s, 'step')
    for i in [cover] + ([3] if cover == 2 else []) + [1, 0, 2, card] + (
            [0] if card == 0 else []) + [country, 0]:
        result = screen(s, result[1][i][1])
    screen(s, 'step:0')
    result = screen(s, 'fill')
    assert ('Kaspi' if not country else 'РФ') in result[0]
    assert ('Винный' in result[0]) == (cover == 2)
    assert ('С днём' in result[0]) == (card == 0)
    screen(s, 'confirm')
    screen(s, 'confirm')
    assert len(query('SELECT * FROM orders')) == 1
    screen({}, 'status:' + s['order'] + ':1', True)
    assert query('SELECT * FROM orders')[0]['status'] == 'В работе'


def test_access():
    assert screen({}, 'toggle:diary')[0] == 'Доступ закрыт'
    assert len(screen({}, 'catalog')[1]) == 3


def test_price_change():
    s = {}
    screen(s, 'buy:card')
    screen(s, 'step:0')
    screen(s, 'step:1')
    screen(s, 'fill')
    a = {}
    screen(a, 'price:card', True)
    screen(a, 'save', True, '5000')
    screen(s, 'confirm')
    assert not query('SELECT * FROM orders')


def test_draft():
    s = {}
    screen(s, 'add', True)
    screen(s, 'save', True, 'Ремень')
    assert len(screen({}, 'catalog')[1]) == 3
    assert '9999999' in screen(s, 'save', True, '-3')[0]
    buttons = screen(s, 'save', True, '6000')[1]
    screen(s, buttons[3][1], True)
    assert len(screen({}, 'catalog')[1]) == 4


def test_back():
    s = {}
    screen(s, 'buy:diary')
    screen(s, 'step:2')
    screen(s, 'back')
    assert 'Подвеска' in screen(s, 'step:0')[0]


@pytest.mark.parametrize('route,expected', [('0','Пункт СДЭК'), ('1','Адрес'), ('post','Индекс')])
def test_delivery(route, expected):
    s = {}
    screen(s, 'buy:card')
    screen(s, 'step:0')
    screen(s, 'step:1' if route == 'post' else 'step:0')
    if route != 'post':
        screen(s, 'step:' + route)
    assert expected in screen(s, 'fill')[0]
    screen(s, 'choose:0:1')
    assert 'Примерова' in screen(s, 'review')[0]
    screen(s, 'confirm')
    k = s['order']
    query("UPDATE products SET price=10 WHERE id='card'")
    a = {}
    screen(a, 'fee:' + k, True)
    assert 'Введите' in screen(a, 'save', True, '-1')[0]
    assert 'Итого — 9800' in screen(a, 'save', True, '900')[0]
    screen(a, 'fee:' + k, True)
    assert 'Итого — 8900' in screen(a, 'save', True, '0')[0]
    assert 'DEMO-1-' in screen(a, 'assign:' + k + ':1', True)[0]
    assert 'Доступ закрыт' in screen({}, 'fee:' + k)[0]
    screen(s, 'route')
    assert not s['recipient']


def test_legacy():
    query("INSERT INTO orders(id,summary,status) VALUES(?,?,?)", 'old',
          'Изделие — 200 ₸\\nДоставка отдельно, расчёт вручную', 'Новый')
    a = {}
    screen(a, 'fee:old', True)
    assert 'Итого — 250' in screen(a, 'save', True, '50')[0]


def test_order_list():
    for k, status, detail in [('a', 'Новый', 'Город — Астана'), ('b', 'В работе', 'Страна — Россия')]:
        query('INSERT INTO orders(id,summary,status) VALUES(?,?,?)', k,
              'Портмоне\n' + detail + '\nИзделие — 15900 ₸', status)
    buttons = dict(screen({}, 'orders:0', True)[1])
    assert buttons['Новый · Портмоне · Астана'] == 'order:a'
    assert buttons['В работе · Портмоне'] == 'order:b'
    assert '№a' in screen({}, buttons['Новый · Портмоне · Астана'], True)[0]


def test_dispatch():
    async def run():
        bot = Bot('123456:fake')
        bot.session.make_request = AsyncMock(return_value=True)
        msg = {'message_id': 1, 'date': 1, 'chat': {'id': 55, 'type': 'private'},
               'from': {'id': 55, 'is_bot': False, 'first_name': 'Demo'}, 'text': '/start'}
        await dp.feed_update(bot, Update(update_id=1, message=msg), admins=set())
        method = bot.session.make_request.call_args.args[1]
        button = next(row[0] for row in method.reply_markup.inline_keyboard if 'Ежедневник' in row[0].text)
        cb = {'id': 'a', 'from': msg['from'], 'message': msg, 'chat_instance': 'demo',
              'data': button.callback_data}
        await dp.feed_update(bot, Update(update_id=2, callback_query=cb), admins=set())
        assert 'Ежедневник' in bot.session.make_request.call_args.args[1].caption
        await bot.session.close()
    asyncio.run(run())
