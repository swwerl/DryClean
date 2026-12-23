"""Run in a disposable copy with a freshly seeded demo database only."""
import sys, re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from offline import app, db, User, verify_log
from app import access
from app.models import Order
assert '--disposable' in sys.argv
app.testing=True
def post(c,url,**data):
    if 'csrf_token' not in data:
        with c.session_transaction() as s:
            guest = not s.get('_user_id')
        html=c.get('/login' if guest else '/cabinet').text
        data['csrf_token']=re.search(r'name="csrf_token"[^>]*value="([^"]+)"',html)[1]
    return c.post(url,data=data)
def login(email,pw='CleanDemo26'):
    c=app.test_client()
    assert post(c,'/login',email=email,password=pw).status_code==302
    return c
c=app.test_client()
assert c.get('/register').status_code==200
assert c.get('/reset').status_code==200
email='customer@example.org'
assert 'корректный' in post(c,'/register',email='bad@@x').text
def extract(resp):
    assert 'no-store' in resp.headers.get('Cache-Control','')
    return re.search(r'id="backup">([^<]+)',resp.text)[1]
form=dict(full_name='Иванов Иван',phone='+7 (900) 123-45-67',password='TestClient32',confirm='TestClient32',address='',email=email)
assert 'name="code"' not in c.get('/register').text
for k,v in [('full_name','123 test'),('phone','123abc789000'),('email','bad@@x')]:
    resp=post(c,'/register',**{**form,k:v})
    assert resp.status_code==200 and '.bat' not in resp.text and 'SMTP' not in resp.text
    with app.app_context(): assert not User.query.filter_by(email=email).first()
real_mx=access.has_mx
for answer,expected in [(False,'@gmail.com'),(None,'через минуту')]:
    access.has_mx=lambda addr: answer
    assert expected in post(c,'/register',**{**form,'email':'test@gmail.ru'}).text
    with app.app_context(): assert not User.query.filter_by(email='test@gmail.ru').first()
access.has_mx=lambda addr: True
code=extract(post(c,'/register',**form))
access.has_mx=real_mx
assert c.get('/reset/confirm').status_code==404
old=login(email,form['password'])
pw='NewPassword97'
def reset(code,pw=pw):
    return post(c,'/reset',email=email,backup=code,password=pw,confirm=pw)
assert 'Проверьте почту' in reset('0'*32).text
new=extract(reset(code))
assert new!=code and 'Проверьте почту' in reset(code).text
assert old.get('/cabinet').status_code==302
client=login(email,pw)
assert post(client,'/backup',password='bad').status_code==302
third=extract(post(client,'/backup',password=pw))
assert 'Проверьте почту' in reset(new).text
assert extract(reset(third,'ChangedAgain56'))!=third
print('registration, validation, reset, rotation, sessions OK',flush=True)
with app.app_context():
    o=Order.query.filter(Order.status=='cleaning',Order.courier_id!=None).first()
    url=f'/orders/{o.id}'
    old_email=o.courier.email
    target=User.query.filter(User.role=='courier',User.id!=o.courier_id).first()
    tid,login2=target.id,target.email
    closed=[Order.query.filter_by(status=st).first().id for st in ['cancelled','delivered']]
    closed.append(Order.query.filter_by(delivery_method='self',status='cleaning').first().id)
staff=login('staff1@demo.local')
assert extract(post(staff,'/backup',password='CleanDemo26'))
assert 'Сменить курьера' in staff.get(url).text
before=login(old_email)
after=login(login2)
assert before.get(url).status_code==200 and after.get(url).status_code==404
assert post(before,url+'/assign',courier_id=tid).status_code==403
assert post(staff,url+'/assign',courier_id=tid).status_code==302
assert before.get(url).status_code==404 and after.get(url).status_code==200
for i in closed:
    assert post(staff,f'/orders/{i}/assign',courier_id=tid).status_code==400
with app.app_context():
    assert db.session.get(Order,o.id).status=='cleaning'
    assert db.session.connection().exec_driver_sql('select count(*) from v_transfers').scalar()==1
    assert verify_log()[0]
print('couriers, ACL, movement chain OK')
