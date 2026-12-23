import os,sys,json,secrets,webbrowser,threading
from pathlib import Path
from cryptography.fernet import Fernet
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
personal='--personal' in sys.argv
if __name__ == '__main__' and not {'--check', '--init'}.intersection(sys.argv):
    import http.client
    port = 5056 if personal else 5055
    probe = http.client.HTTPConnection('127.0.0.1', port, timeout=2)
    try:
        probe.request('GET', '/login')
        if b'DryClean' in probe.getresponse().read(8192):
            print('DryClean уже запущен.')
            if '--silent' not in sys.argv:
                webbrowser.open(f'http://127.0.0.1:{port}/login')
            sys.exit(0)
    except (OSError, http.client.HTTPException):
        pass
    finally:
        probe.close()
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

env_file = root / ".env"
if not env_file.is_file():
    sys.exit("Нет project/.env. Восстановите файл настроек из .env.example.")
settings = dotenv_values(env_file, encoding="utf-8-sig", interpolate=False)

def sqlite_path(name):
    value = settings.get(name)
    if not value or not value.startswith("sqlite:///"):
        sys.exit(f"Проверьте {name} в project/.env. Нужен путь sqlite:/// к файлу SQLite.")
    url = make_url(value)
    if not url.database or url.query or url.database == ":memory:":
        sys.exit(f"Для {name} нужен путь к файлу SQLite без параметров.")
    return (root / url.database).resolve()

demo_db = sqlite_path("DATABASE_URL")
personal_db = sqlite_path("PERSONAL_DATABASE_URL")
if demo_db.parent == personal_db.parent:
    sys.exit("Для DEMO и PERSONAL нужны разные каталоги баз и ключей.")
database = personal_db if personal else demo_db
folder = database.parent
keyfile = folder / "keys.json"
if not database.is_file():
    initial = root.parent / "DryClean_Offline" / ("personal" if personal else "demo") / "orders.db"
    if keyfile.exists() or initial.exists() or database != initial.resolve():
        sys.exit(f"База не найдена: {database}. Проверьте project/.env. Новая база не создана.")
folder.mkdir(exist_ok=True,parents=True)
if not keyfile.exists():
    if database.exists():raise RuntimeError('Восстановите keys.json из резервной копии')
    with keyfile.open('x') as out:
        json.dump(dict(SECRET_KEY=secrets.token_hex(32),FERNET_KEY=Fernet.generate_key().decode(),BLIND_INDEX_KEY=secrets.token_hex(32),LOG_HMAC_KEY=secrets.token_hex(32)),out)
os.environ.update(json.loads(keyfile.read_text()),DATABASE_URL='sqlite:///'+database.as_posix(),COOKIE_SECURE='0')
from app import create_app
from app.extensions import db
from app.models import User,Service
from app.movement import verify_log
from sqlalchemy import event
import seed
app=create_app()
with app.app_context():
    @event.listens_for(db.engine,'connect')
    def connect(conn,_):
        conn.execute('PRAGMA foreign_keys=ON')
    db.create_all()
    if not Service.query.first():
        print('Подготовка базы DryClean. Подождите...',flush=True)
        if personal:
            for c,n,p,d in seed.SERVICES:db.session.add(Service(category=c,name=n,price=p,days=d,description=n))
            for role in ['staff','courier','admin']:
                u=User(email=role+'@demo.local',role=role,full_name={'staff':'Сотрудник','courier':'Курьер','admin':'Администратор'}[role])
                u.set_password('CleanDemo26')
                db.session.add(u)
            extra=User(email="courier2@demo.local",role="courier",full_name="Курьер 2")
            extra.set_password("CleanDemo26")
            db.session.add(extra)
            db.session.commit()
        else:seed.main('CleanDemo26')
    for sql in (root/"views.sql").read_text("utf8").split(";"):
        if sql.strip():
            db.session.connection().exec_driver_sql(sql)
    for table in ('movement_log','audit_log'):
        for op in ('UPDATE','DELETE'):
            db.session.connection().exec_driver_sql(f"CREATE TRIGGER IF NOT EXISTS deny_{op}_{table} BEFORE {op} ON {table} BEGIN SELECT RAISE(ABORT,'append only'); END")
    db.session.commit()
    if '--init' in sys.argv:
        print(database)
        if "--browser" in sys.argv:
            import subprocess
            exe = Path(os.environ["ProgramFiles"]) / "DB Browser for SQLite" / "DB Browser for SQLite.exe"
            if not exe.is_file():
                sys.exit("DB Browser не найден. Откройте указанный выше файл вручную.")
            subprocess.Popen([str(exe), "-R", str(database)])
        sys.exit()
    if '--check' in sys.argv:
        print(verify_log())
        import runpy
        t=runpy.run_path(str(root/'tests/test_core.py'))
        for name,f in t.items():
            if name.startswith('test_'):f();print(name,'OK')
        sys.exit()
if __name__=='__main__':
    from werkzeug.serving import make_server
    port=5056 if personal else 5055
    with make_server('127.0.0.1',port,app,threaded=False) as server:
        url=f'http://127.0.0.1:{port}/login'
        print(url,'   Пароль CleanDemo26    Ctrl+C для остановки',flush=True)
        if '--silent' not in sys.argv:threading.Timer(0.7,webbrowser.open,args=[url]).start()
        server.serve_forever()

