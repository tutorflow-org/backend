"""Полная проверка с одноразовой PostgreSQL и циклом миграций."""

import argparse
import os
import secrets
import subprocess
import sys
from http.client import HTTPConnection
from pathlib import Path
from time import sleep

import psycopg


def docker(*args: str, password: str = "") -> str:
    return subprocess.check_output(
        ["docker", *args],
        env={**os.environ, "POSTGRES_PASSWORD": password},
        text=True,
    ).strip()


def _migration_check(env: dict[str, str]) -> None:
    def migrate(*args: str) -> None:
        subprocess.run(["alembic", *args], check=True, env=env)


    migrate("upgrade", "0001")

    url = env["DATABASE_URL"].replace("postgresql+psycopg:", "postgresql:")

    with psycopg.connect(url) as conn:
        conn.execute(
            "INSERT INTO accounts (id,email,password_hash,role,name) VALUES (gen_random_uuid(),'test@example.org','test','tutor','Ира')"
        )
        conn.execute(
            "INSERT INTO sessions (id,account_id,remember,expires_at) SELECT 'test',id,true,now()+interval '1 day' FROM accounts"
        )
        conn.execute(
            "INSERT INTO registrations (id,email,pending_id,password_hash,failures) VALUES (gen_random_uuid(),'pending@example.org',gen_random_uuid(),'hash',2)"
        )
        conn.execute("INSERT INTO login_attempts (email,count) VALUES ('test@example.org',2)")

    migrate("upgrade", "0005")

    with psycopg.connect(url) as conn:
        conn.execute(
            "INSERT INTO students (id,tutor_id,name) SELECT gen_random_uuid(),id,'Иван' FROM accounts"
        )
        conn.execute(
            "INSERT INTO lessons (id,tutor_id,student_id,starts_at,ends_at,price,status) "
            "SELECT gen_random_uuid(),tutor_id,id,date_trunc('minute',now()),date_trunc('minute',now())+interval '1 hour',900,'planned' FROM students"
        )
        conn.execute(
            "INSERT INTO lesson_payments (lesson_id,tutor_id,paid_on,version) "
            "SELECT id,tutor_id,current_date,gen_random_uuid() FROM lessons"
        )

    migrate("upgrade", "0006")

    with psycopg.connect(url) as conn:
        conn.execute(
            "WITH series AS (SELECT gen_random_uuid() AS id) "
            "INSERT INTO lessons (id,tutor_id,student_id,starts_at,ends_at,price,status,"
            "series_id,series_index,series_timezone) "
            "SELECT gen_random_uuid(),l.tutor_id,l.student_id,l.starts_at + n * interval '7 days',"
            "l.ends_at + n * interval '7 days',l.price,'planned',series.id,n-1,'Asia/Krasnoyarsk' "
            "FROM lessons l CROSS JOIN series CROSS JOIN generate_series(1,3) AS n"
        )

        conn.execute(
            "UPDATE lessons SET starts_at = starts_at + interval '1 day', "
            "ends_at = ends_at + interval '1 day' WHERE series_index = 1"
        )

    migrate("upgrade", "head")
    migrate("check")

    with psycopg.connect(url) as conn:
        if conn.execute(
            "SELECT a.name, l.count, s.id FROM accounts a JOIN login_attempts l USING(email) JOIN sessions s ON s.account_id=a.id WHERE l.updated_at IS NOT NULL"
        ).fetchone() != ("Ира", 2, "test"):
            raise RuntimeError("При обновлении потеряны данные аккаунта")

        if conn.execute(
            "SELECT failures, target_hash FROM registrations WHERE id=target_id AND pending_id IS NOT NULL AND retry_at IS NOT NULL"
        ).fetchone() != (2, "hash"):
            raise RuntimeError("При обновлении потеряна ожидающая отправка")

        if conn.execute(
            "SELECT l.price,l.series_id,l.series_index,l.series_timezone "
            "FROM lessons l JOIN lesson_payments p ON (l.tutor_id,l.id)=(p.tutor_id,p.lesson_id)"
        ).fetchall() != [(900, None, None, None)]:
            raise RuntimeError("При обновлении изменилось разовое занятие или его оплата")

        if conn.execute(
            "SELECT count(*), count(*) FILTER (WHERE l.is_exception), "
            "bool_and(l.series_date = t.starts_on + l.series_index * 7), "
            "bool_and(t.generated_until = t.starts_on + 14 AND t.next_index = 3 "
            "AND t.duration = 60 AND t.price = 900 AND json_array_length(t.days) = 1) "
            "FROM lessons l JOIN lesson_series t ON (t.tutor_id,t.id)=(l.tutor_id,l.series_id)"
        ).fetchone() != (3, 1, True, True):
            raise RuntimeError("При обновлении изменились позиции старой серии или разовый перенос")

    before = _recovery_snapshot(url, "postgres")

    migrate("downgrade", "0008")
    migrate("upgrade", "head")

    if _recovery_snapshot(url, "postgres") != before:
        raise RuntimeError("Повтор миграции изменил занятия или платежи")

    print(
        "0001 → 0005 → 0006 → head → 0008 → head · accounts, delivery, series and payment OK",
        flush=True,
    )


def _recovery_snapshot(url: str, database: str) -> list[tuple[object, ...]]:
    with psycopg.connect(
        url.replace("postgresql+psycopg:", "postgresql:"), dbname=database
    ) as conn:
        return conn.execute(
            "SELECT a.name, s.name, l.id, l.tutor_id, l.student_id, l.starts_at, l.ends_at, "
            "l.series_id, l.series_index, l.series_timezone, l.price, l.status, p.paid_on, p.version, "
            "l.series_date, l.is_exception, l.hidden_at, t.days::text, t.until, t.starts_on, t.next_index "
            "FROM accounts a JOIN students s ON s.tutor_id=a.id "
            "JOIN lessons l ON l.student_id=s.id AND l.tutor_id=a.id "
            "LEFT JOIN lesson_series t ON t.id=l.series_id AND t.tutor_id=a.id "
            "LEFT JOIN lesson_payments p ON p.lesson_id=l.id AND p.tutor_id=a.id "
            "WHERE a.email='test@example.org' ORDER BY l.id"
        ).fetchall()


def _image_check(image: str, container: str, password: str) -> None:
    settings = {
        "DATABASE_URL": f"postgresql+psycopg://postgres:{password}@127.0.0.1:5432/postgres",
        "STUDENT_DATA_KEY": secrets.token_hex(32),
        "CODE_SECRET": secrets.token_hex(32),
        "WEB_ORIGIN": "https://example.org",
        "SMTP_HOST": "smtp.invalid",
        "SMTP_USERNAME": "test",
        "SMTP_SENDER": "mail@example.org",
        "SMTP_PASSWORD": secrets.token_hex(24),
    }
    options = ["docker", "run", "--rm", "--network", f"container:{container}"]

    for key in settings:
        options.extend(["-e", key])

    env = {**os.environ, **settings}

    subprocess.run(
        [*options, image, "python", "-m", "alembic", "upgrade", "head"], env=env, check=True
    )

    app = subprocess.check_output([*options, "-d", image], env=env, text=True).strip()

    try:
        port = int(docker("port", container, "8767/tcp").rsplit(":", 1)[1])

        for _ in range(60):
            client = HTTPConnection("127.0.0.1", port, timeout=2)

            try:
                client.request("GET", "/health/ready", headers={"Host": "example.org"})

                if client.getresponse().status == 204:
                    print("production container ready = 204")

                    return
            except OSError:
                pass
            finally:
                client.close()

            sleep(0.25)

        raise TimeoutError("Образ не прошёл проверку готовности")
    finally:
        docker("stop", "--time", "5", app)


def check(image: str | None, reports: Path | None) -> None:
    password = secrets.token_hex(24)
    container = docker(
        "run",
        "--rm",
        "-d",
        "--tmpfs",
        "/var/lib/postgresql/data",
        "-p",
        "127.0.0.1::5432",
        *(["-p", "127.0.0.1::8767"] if image else []),
        "-e",
        "POSTGRES_PASSWORD",
        "postgres:17-alpine",
        password=password,
    )

    try:
        for _ in range(120):
            result = subprocess.run(
                ["docker", "exec", container, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"],
                stdout=subprocess.DEVNULL,
            )

            if result.returncode == 0:
                break

            sleep(0.25)
        else:
            raise TimeoutError("Не удалось запустить PostgreSQL")

        port = docker("port", container, "5432/tcp").rsplit(":", 1)[1]
        url = f"postgresql+psycopg://postgres:{password}@127.0.0.1:{port}/postgres"
        env = {
            **os.environ,
            "DATABASE_URL": url,
            "TEST_DATABASE_URL": url,
            "TEST_DISPOSABLE_DATABASE": "1",
        }

        if image:
            _image_check(image, container, password)

            return

        _migration_check(env)
        docker("exec", container, "createdb", "-U", "postgres", "restore_check")
        docker(
            "exec",
            container,
            "pg_dump",
            "-U",
            "postgres",
            "-Fc",
            "-f",
            "/tmp/backup.dump",
            "postgres",
        )
        docker(
            "exec",
            container,
            "pg_restore",
            "-U",
            "postgres",
            "--exit-on-error",
            "-d",
            "restore_check",
            "/tmp/backup.dump",
        )

        expected = _recovery_snapshot(url, "postgres")

        if len(expected) != 4 or _recovery_snapshot(url, "restore_check") != expected:
            raise RuntimeError("При восстановлении изменились данные занятий, серии или оплаты")

        print("pg_dump → pg_restore: profile, student, lessons, series and payment OK", flush=True)

        for args in (("downgrade", "base"), ("upgrade", "head")):
            subprocess.run(["alembic", *args], check=True, env=env)

        command = [sys.executable, "-m"]

        if reports:
            command.extend(["coverage", "run", "--append", "-m"])

        command.extend(["pytest", "tests/integration"])

        if reports:
            command.extend(["--junitxml", str(reports / "integration.xml"), "--durations=5"])

        subprocess.run(command, check=True, env=env)
    finally:
        docker("stop", "--time", "2", container)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument("--image")
    parser.add_argument("--reports", type=Path)

    options = parser.parse_args()

    check(options.image, options.reports)
