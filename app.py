import base64, hashlib, hmac, html, json, os, sqlite3, time
from urllib.parse import parse_qsl
import requests
from flask import Flask, request, jsonify, send_from_directory, abort

TOKEN  = '9075146435:AAEv7WfUp3qzMjErMrjTmcH9yXJlNI1c268'
ADMIN  = 8906194733
URL    = 'https://dating-bot-2-62h6.onrender.com'
SECRET = 'sparkBotSecret8492xyz'

DIR = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 400_000

def db(q, *a):
    c = sqlite3.connect(DIR + '/dating.db')
    c.row_factory = sqlite3.Row
    with c:
        rows = c.execute(q, a).fetchall()
    c.close()
    return rows

db('create table if not exists u(id integer primary key,username,name,age integer,country,about,tags,photo,v integer default 0,paid integer default 0,banned integer default 0)')
db('create table if not exists r(a integer,b integer,l integer,primary key(a,b))')

def tg(method, **data):
    return requests.post(f'https://api.telegram.org/bot{TOKEN}/{method}', json=data, timeout=15).json()

def auth(s):
    d = dict(parse_qsl(s))
    h = d.pop('hash', '')
    check = '\n'.join(f'{k}={d[k]}' for k in sorted(d))
    key = hmac.new(b'WebAppData', TOKEN.encode(), hashlib.sha256).digest()
    good = hmac.new(key, check.encode(), hashlib.sha256).hexdigest()

    ok_hash = hmac.compare_digest(good.encode(), h.encode())
    age = time.time() - int(d.get('auth_date', 0))
    print('AUTH_DEBUG hash_ok=', ok_hash, 'age=', age, 'init_len=', len(s))
    print('AUTH_DEBUG first200=', s[:200])

    if not ok_hash or age > 86400:
        abort(403)
    return json.loads(d['user'])

def pub(r):
    d = {k: r[k] for k in ('id', 'name', 'age', 'country', 'about', 'photo', 'v', 'paid')}
    d['tags'] = json.loads(r['tags'])
    return d

def code(i):
    return i % 9000 + 1000

def link(r):
    return f'<a href="tg://user?id={r["id"]}">{html.escape(r["name"])}</a>'

@app.get('/')
def index():
    return send_from_directory(DIR, 'index.html')

@app.post('/api')
def api():
    j = request.get_json()
    print('API_DO=', j.get('do') if j else None)
    me = auth(j.get('init', ''))
    i, do = me['id'], j.get('do')
    row = db('select * from u where id=?', i)
    if row and row[0]['banned']:
        abort(403)

    if do == 'me':
        return jsonify(pub(row[0]) if row else None)

    if do == 'save':
        p = j['p']
        name, age = str(p['name']).strip()[:30], int(p['age'])
        photo = str(p.get('photo') or '')
        if not name or not 18 <= age <= 99 or (photo and not photo.startswith(('https://', 'data:image/jpeg;base64,'))):
            abort(400)
        db('''insert into u(id,username,name,age,country,about,tags,photo) values(?,?,?,?,?,?,?,?)
              on conflict(id) do update set username=excluded.username,name=excluded.name,age=excluded.age,
              country=excluded.country,about=excluded.about,tags=excluded.tags,photo=excluded.photo,
              v=case when u.photo=excluded.photo then u.v else 0 end''',
           i, me.get('username'), name, age, str(p['country'])[:2], str(p['about'])[:300],
           json.dumps([int(x) for x in p['tags']][:12]), photo)
        return jsonify(pub(db('select * from u where id=?', i)[0]))

    if not row:
        abort(403)

    if do == 'feed':
        rows = db('select * from u where id!=? and banned=0 and id not in (select b from r where a=?) order by v desc,paid desc,random() limit 10', i, i)
        return jsonify([pub(r) for r in rows])

    if do in ('react', 'report'):
        b = int(j['id'])
        like = int(do == 'react' and bool(j.get('like')))
        old = db('select l from r where a=? and b=?', i, b)
        db('insert or replace into r values(?,?,?)', i, b, like)
        other = db('select * from u where id=? and banned=0', b)

        if do == 'report' and other:
            tg('sendMessage', chat_id=ADMIN, text=f'🚩 Жалоба: {other[0]["name"]}\n{other[0]["about"]}\nЗабанить: /ban {b}')

        if like and other and not (old and old[0]['l']) and db('select 1 from r where a=? and b=? and l=1', b, i):
            for x, y in ((row[0], other[0]), (other[0], row[0])):
                tg('sendMessage', chat_id=x['id'], text='💘 Взаимная симпатия: ' + link(y), parse_mode='HTML')
            return jsonify(match={'username': other[0]['username']})
        return jsonify(match=None)

    if do == 'matches':
        rows = db('select * from u where banned=0 and id in (select b from r where a=? and l=1) and id in (select a from r where b=? and l=1)', i, i)
        return jsonify([dict(pub(r), username=r['username']) for r in rows])

    if do == 'video':
        tg('sendMessage', chat_id=i, text=f'Запишите сюда кружок: лицо хорошо видно, назовите код {code(i)}.')
        return jsonify(ok=True)

    if do == 'pay':
        r = tg('createInvoiceLink', title='⭐ Значок поддержки', description='Значок ⭐ в вашей анкете',
               payload=str(i), currency='XTR', prices=[{'label': 'Значок', 'amount': 100}])
        return jsonify(url=r['result'])

    if do == 'del':
        db('delete from u where id=?', i)
        db('delete from r where a=? or b=?', i, i)
        return jsonify(ok=True)

    abort(400)

def to_admin(p, caption, kb):
    photo = p['photo']
    res = {}
    if photo.startswith('data:'):
        res = requests.post(f'https://api.telegram.org/bot{TOKEN}/sendPhoto', timeout=15,
                            data={'chat_id': ADMIN, 'caption': caption, 'reply_markup': json.dumps(kb)},
                            files={'photo': base64.b64decode(photo.split(',')[1])}).json()
    elif photo:
        res = tg('sendPhoto', chat_id=ADMIN, photo=photo, caption=caption, reply_markup=kb)
    if not res.get('ok'):
        tg('sendMessage', chat_id=ADMIN, text=f'{caption}\nФото: {photo[:200] or "нет"}', reply_markup=kb)

@app.post('/hook')
def hook():
    if request.headers.get('X-Telegram-Bot-Api-Secret-Token') != SECRET:
        print('HOOK_BAD_SECRET', request.headers.get('X-Telegram-Bot-Api-Secret-Token'))
        abort(403)
    u = request.get_json()

    if q := u.get('pre_checkout_query'):
        tg('answerPreCheckoutQuery', pre_checkout_query_id=q['id'], ok=True)

    if (c := u.get('callback_query')) and c['from']['id'] == ADMIN:
        a, i = c['data'].split(':')
        if a == 'ok':
            db('update u set v=1 where id=?', int(i))
        tg('sendMessage', chat_id=int(i), text='✅ Анкета подтверждена' if a == 'ok' else '❌ Проверка не пройдена, попробуйте ещё раз')
        tg('answerCallbackQuery', callback_query_id=c['id'], text='Готово')

    m = u.get('message')
    if not m or m['chat']['type'] != 'private':
        return 'ok'

    i, text = m['from']['id'], m.get('text', '')

    if m.get('successful_payment'):
        db('update u set paid=1 where id=?', i)
        tg('sendMessage', chat_id=i, text='⭐ Спасибо! Значок добавлен.')

    elif 'video_note' in m:
        row = db('select * from u where id=?', i)
        if not row or 'forward_origin' in m:
            tg('sendMessage', chat_id=i, text='Сначала создайте анкету и запишите кружок сами (не пересылайте).')
        else:
            tg('forwardMessage', chat_id=ADMIN, from_chat_id=i, message_id=m['message_id'])
            kb = {'inline_keyboard': [[{'text': '✅', 'callback_data': f'ok:{i}'}, {'text': '❌', 'callback_data': f'no:{i}'}]]}
            to_admin(row[0], f'{row[0]["name"]}, {row[0]["age"]}. Код: {code(i)}', kb)
            tg('sendMessage', chat_id=i, text='Кружок отправлен на проверку.')

    elif text.startswith('/start'):
        tg('sendMessage', chat_id=i, text='Искра 💘 Знакомства 18+',
           reply_markup={'inline_keyboard': [[{'text': 'Открыть / Open', 'web_app': {'url': URL}}]]})

    elif text.startswith('/paysupport'):
        tg('sendMessage', chat_id=i, parse_mode='HTML', text=f'Вопросы по оплате: <a href="tg://user?id={ADMIN}">админ</a>')

    elif text.startswith('/ban ') and i == ADMIN and text[5:].strip().isdigit():
        db('update u set banned=1 where id=?', int(text[5:]))
        tg('sendMessage', chat_id=i, text='Забанен')

    return 'ok'

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 8080)))
