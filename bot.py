import asyncio
import os
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import SimpleEventIsolation
from aiogram.types import CallbackQuery, FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup, Message
from dotenv import load_dotenv

from shop import STATUSES, delivery, init, key, place, query, receipt, steps

dp = Dispatcher(events_isolation=SimpleEventIsolation())
HOME = ('В каталог', 'catalog')
ADMIN = ('В админку', 'admin')
EDIT = {'name': 'Название', 'photo': 'Фото изделия', 'price': 'Цена в ₸'}
NOTICE = 'Демо • не отправляйте личные данные или деньги.'


def order_label(order):
    name, *details = order['summary'].splitlines()
    city = next((line.removeprefix('Город — ').strip() for line in details
                 if line.startswith('Город — ')), '')
    return ' · '.join(filter(None, (order['status'], name, city)))


def screen(s, action, admin=False, value='', photo=None):
    cmd, _, arg = action.partition(':')
    if cmd == 'catalog':
        s.clear()
        rows = query('SELECT * FROM products WHERE active=1 ORDER BY id DESC')
        return 'LeatherBot • Каталог\n' + NOTICE, [
            (f"{p['name']} · {p['price']} ₸", 'buy:' + p['id']) for p in rows] or [HOME]
    if cmd == 'buy':
        rows = query('SELECT * FROM products WHERE id=? AND active=1', arg)
        if not rows:
            return 'Товар скрыт', [HOME]
        s.update(product=rows[0], answers={}, order=key(), recipient={})
        p = rows[0]
        return f"{p['name']} • {p['price']} ₸\n{NOTICE}", [
            ('Настроить' if arg == 'diary' else 'Оформить', 'step'), HOME], p['photo']
    if cmd in ('fill', 'fields', 'pick', 'choose', 'review', 'route'):
        a, r = s['answers'], s['recipient']
        fields = delivery(a)
        if cmd == 'route':
            for k in ('Получение', 'Доставка', 'Страна'):
                a.pop(k, None)
            r.clear()
            return screen(s, 'step')
        if cmd == 'fill':
            r.update({k: v[0] for k, v in fields.items()})
        if cmd == 'choose':
            index, option = map(int, arg.split(':'))
            k = list(fields)[index]
            r[k] = fields[k][option]
            cmd = 'fields'
        if cmd == 'pick':
            k = list(fields)[int(arg)]
            return k + ' • только тестовые варианты', [
                (v, f'choose:{arg}:{j}') for j, v in enumerate(fields[k])] + [('← Назад', 'fields')]
        if cmd == 'fields':
            return 'Получатель • выберите поле для изменения', [
                (f'{k} · {r.get(k, "Выбрать")}', f'pick:{i}') for i,k in enumerate(fields)] + (
                [('Проверить заказ', 'review')] if r.keys() == fields.keys() else []) + [
                ('Изменить страну или доставку', 'route'), HOME]
        return receipt(s['product'], a, r), [('Подтвердить тестовый заказ', 'confirm'),
            ('Изменить получателя', 'fields'), ('Изменить страну или доставку', 'route'),
            ('← Назад', 'back'), HOME]
    if cmd in ('step', 'back', 'confirm'):
        p, a = s['product'], s['answers']
        if cmd == 'confirm':
            if place(p, a, s['order'], s['recipient']):
                return f"Тестовый заказ №{s['order']} создан.\n{receipt(p,a,s['recipient'])}", [HOME]
            return 'Заказ уже принят или товар изменился. Обновите каталог.', [HOME]
        if cmd == 'back':
            a.popitem()
            s['recipient'].clear()
        if arg:
            title, options = steps(p['id'], a)[len(a)]
            a[title] = options[int(arg)]
        path = steps(p['id'], a)
        nav = ([('← Назад', 'back')] if a else []) + [HOME]
        if len(a) == len(path):
            return 'Получатель • демо\nНе вводите реальные данные. Используйте готовые примеры.', [
                ('Заполнить тестовыми данными', 'fill'), ('Выбрать по полям', 'fields')] + nav
        title, options = path[len(a)]
        return f'{len(a)+1} • {title}', [(v, f'step:{i}') for i, v in enumerate(options)] + nav
    if not admin:
        return 'Доступ закрыт', [HOME]
    if cmd == 'fee':
        s['input'] = action
        return 'Стоимость доставки в ₸ • от 0 до 9999999, только цифры', [ADMIN]
    if cmd == 'save' and s.get('input', '').startswith('fee:'):
        arg = s['input'].split(':')[1]
        if not (value.isascii() and value.isdigit() and len(value) <= 7):
            return 'Введите целое число от 0 до 9999999', [ADMIN]
        query('''INSERT INTO shipping(order_id,fee) VALUES(?,?)
                 ON CONFLICT(order_id) DO UPDATE SET fee=excluded.fee''', arg, int(value))
        s.pop('input')
        cmd = 'order'
    if cmd == 'admin':
        s.clear()
        return 'Мастерская • /admin\n' + NOTICE, [
            ('Товары и цены', 'products'), ('Добавить товар', 'add'), ('Заказы', 'orders:0'), HOME]
    if cmd == 'products':
        rows = query('SELECT * FROM products ORDER BY id')
        return 'Ассортимент', [
            (f"{'●' if p['active'] else '○'} {p['name']} · {p['price']} ₸", 'edit:' + p['id'])
            for p in rows] + [ADMIN]
    if cmd in ('add', 'name', 'price', 'photo'):
        s['input'] = action
        hint = 'Название нового товара' if cmd == 'add' else EDIT[cmd]
        return hint + ' • отправьте одним сообщением\n' + NOTICE, [ADMIN]
    if cmd == 'save':
        field, _, arg = s['input'].partition(':')
        if field == 'photo':
            if not photo:
                return 'Пришлите фото товара без людей и личных данных.', [ADMIN]
            value = photo
        elif field == 'price':
            if not (value.isascii() and value.isdigit() and 1 <= len(value) <= 7 and int(value)):
                return 'Цена от 1 до 9999999, только цифры', [ADMIN]
            value = int(value)
        elif not 1 <= len(value) <= 40 or not value.isprintable():
            return 'Название до 40 символов в одну строку', [ADMIN]
        if field == 'add':
            arg = key()
            query('INSERT INTO products(id,name,price,active) VALUES(?,?,1,0)', arg, value)
            s['input'] = 'price:' + arg
            return 'Черновик скрыт. Укажите цену в тенге.', [ADMIN]
        if field in EDIT:
            query(f'UPDATE products SET {field}=?,rev=rev+1 WHERE id=?', value, arg)
        s.pop('input')
        cmd = 'edit'
    if cmd in ('toggle', 'edit'):
        if cmd == 'toggle':
            query('UPDATE products SET active=1-active,rev=rev+1 WHERE id=?', arg)
        p = query('SELECT * FROM products WHERE id=?', arg)[0]
        return f"{p['name']} · {p['price']} ₸", [
            (label, field + ':' + arg) for field, label in EDIT.items()] + [
            ('Скрыть' if p['active'] else 'Опубликовать', 'toggle:' + arg),
            ('Все товары', 'products'), ADMIN], p['photo']
    if cmd == 'orders':
        offset = int(arg)
        rows = query('SELECT * FROM orders ORDER BY created DESC LIMIT 11 OFFSET ?', offset)
        buttons = [(order_label(o), 'order:' + o['id']) for o in rows[:10]]
        if len(rows) > 10:
            buttons.append(('Далее →', f'orders:{offset+10}'))
        return 'Тестовые заказы' if rows else 'Заказов пока нет', buttons + [ADMIN]
    if cmd == 'status':
        arg, index = arg.split(':')
        query('UPDATE orders SET status=? WHERE id=?', STATUSES[int(index)], arg)
    if cmd == 'paid':
        query('UPDATE orders SET paid=1-paid WHERE id=?', arg)
    if cmd == 'track':
        return 'Выберите тестовый трек без реальной отправки', [
            (f'DEMO-{n}-{arg}', f'assign:{arg}:{n}') for n in (1, 2)] + [('← Назад', 'order:' + arg)]
    if cmd == 'assign':
        arg, n = arg.split(':')
        query('UPDATE orders SET track=? WHERE id=?', f'DEMO-{n}-{arg}', arg)
    o = query('SELECT * FROM orders WHERE id=?', arg)[0]
    fees = query('SELECT fee FROM shipping WHERE order_id=?', arg)
    if fees:
        fee = fees[0]['fee']
        base = int(o['summary'].rsplit('Изделие — ', 1)[1].split(' ₸')[0])
        o['summary'] = o['summary'].replace('Доставка отдельно, расчёт вручную',
                                           f'Доставка — {fee} ₸\nИтого — {base + fee} ₸')
    return (f"№{arg} · {o['status']}\n{o['summary']}\nТрек: {o['track'] or '—'}\n"
            f"Демо-оплата: {'да' if o['paid'] else 'нет'}"), [
        (v, f'status:{arg}:{i}') for i, v in enumerate(STATUSES) if v != o['status']] + [
        ('Стоимость доставки', 'fee:' + arg),
        ('Изменить отметку оплаты', 'paid:' + arg), ('Тестовый трек', 'track:' + arg),
        ('К заказам', 'orders:0'), ADMIN]


@dp.message(F.chat.type == 'private')
@dp.callback_query(F.message.chat.type == 'private')
async def handle(event: Message | CallbackQuery, state: FSMContext, admins: set):
    s = await state.get_data()
    admin = event.from_user.id in admins
    value, photo = '', None
    if isinstance(event, CallbackQuery):
        m = event.message
        action = s.get('buttons', {}).get(event.data)
        if not action:
            return await event.answer('Откройте последнее меню или /start')
        await event.answer()
    else:
        m = event
        value = (m.text or '').strip()
        if value in ('/start', '/cancel', '/admin'):
            action = 'admin' if value == '/admin' else 'catalog'
        elif admin and s.get('input'):
            action = 'save'
            photo = m.photo[-1].file_id if m.photo else None
        else:
            return await m.answer(NOTICE + '\nОткрыть каталог /start')
    text, buttons, *picture = await asyncio.to_thread(screen, s, action, admin, value, photo)
    s['buttons'] = {}
    rows = []
    for label, target in buttons:
        token = key()
        s['buttons'][token] = target
        rows.append([InlineKeyboardButton(text=label, callback_data=token)])
    markup = InlineKeyboardMarkup(inline_keyboard=rows)
    if picture and picture[0]:
        src = picture[0]
        if src in ('0.png', '1.png', '2.png'):
            src = FSInputFile(Path(__file__).parent / 'assets' / src)
        await m.answer_photo(src, caption=text, reply_markup=markup)
    else:
        await m.answer(text, reply_markup=markup)
    await state.set_data(s)


async def main():
    load_dotenv()
    admins = {int(i) for i in os.getenv('ADMIN_IDS', '').split(',') if i.strip()}
    if not os.getenv('BOT_TOKEN'):
        raise SystemExit('Задайте BOT_TOKEN в окружении')
    init()
    async with Bot(os.environ['BOT_TOKEN']) as bot:
        await bot.delete_webhook(drop_pending_updates=False)
        await dp.start_polling(bot, admins=admins, close_bot_session=False)


if __name__ == '__main__':
    asyncio.run(main())
