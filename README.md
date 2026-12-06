# Лабораторная работа № 3. Генератор кода по UML-классам

Технологии разработки программных средств. Вариант 2.
Прототип реализует Т1 (импорт), Т2 (проверка), Т3 (генерация и скачивание ZIP).

## Демонстрация через Docker Compose

Из каталога исходников с открытым Docker Desktop:

```powershell
docker compose config --quiet
docker compose up --build --wait
docker compose ps
python scripts/probe.py http://127.0.0.1:8083 generated
javac generated/Item.java generated/Book.java
docker compose down
```

[Swagger UI](http://127.0.0.1:8083/docs) открывается после запуска API.
Для ручной проверки выполните POST /projects с JSON {"name":"Library"}. Подставьте
идентификатор проекта в POST /projects/{project_id}/models и передайте имя,
формат plantuml или xmi и содержимое примера из examples в поле source. Далее
выполните POST /models/{model_id}/validate и POST /models/{model_id}/export
с JSON {"language":"python"} или {"language":"java"}. Для POST validate тело
не требуется. Контрольный запрос export до validate возвращает 409.

Том db-data сохраняется при обычном docker compose down. Учебные реквизиты
Compose предназначены для локальной базы внутри сети Compose.

## Локальный запуск без Compose

Установите Python 3.12 и запустите PostgreSQL. Укажите строку подключения
к собственной учебной базе. При старте применяется create_all для пустой схемы.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
$env:DATABASE_URL = 'postgresql+psycopg://user:password@localhost:5432/uml'
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8083
```

Если PostgreSQL недоступен, для проверки API можно использовать
`$env:DATABASE_URL = 'sqlite:///./demo.db'`. См. отчёт для информации
о выполненных проверках и их ограничениях.

## Границы прототипа

PlantUML поддерживает объявления классов, одиночное наследование
`Родитель <|-- Потомок`, поля `name: Type` и методы `name(): Type`.
XMI поддерживает классы, их ownedAttribute, ownedOperation с одним
возвращаемым значением и generalization. Примеры двух форматов эквивалентны.
Допустимые примитивы String, Integer, Boolean, Real. Для метода возможен void.
Java и Python получают заготовки методов. Настройка шаблонов, сложные связи,
пакеты, обратное проектирование и хранение ZIP входят за пределы прототипа.
Изменение исходника выполняется новым импортом с новым идентификатором.

## Git и GitHub Actions

В поставке с архивом есть история проекта. Для восстановления истории
выполните `git clone -b main history.bundle uml2` из каталога, где лежит bundle.
После размещения в собственном репозитории результат workflow **Variant 2 CI**
доступен во вкладке **Actions**. Workflow проверяет стиль, запускает тесты
с PostgreSQL и поднимает контейнеры с HTTP-прогоном и компиляцией Java.
