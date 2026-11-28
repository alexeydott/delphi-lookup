# Инструкции для агентов

## Локальная установка и использование во всех Delphi-проектах

Использовать delphi-lookup при работе с любым Delphi/Pascal-проектом: для поиска
объявлений, перегрузок и API RTL/VCL/FMX перед изменением кода. Найденные объявления
проверять в исходном файле; индекс не заменяет чтение актуального кода и компиляцию.
Для текстового поиска и проверки ссылок использовать также `rg`.

- Исходники инструмента: `D:\tools\delphi-lookup`.
- RAD Studio 12: `D:\Embarcadero RAD Studio\23.0`.
- Установка Win64: `D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup`.
- Общая база: `delphi_symbols.db` рядом с установленными EXE; библиотеки Delphi,
  выбранные externals (`third_party`) и исходники Mappl/mappl_transport (`user`).
- Утилиты: `delphi-lookup.exe`, `delphi-indexer.exe`, `delphi-lsp-server.exe`.
- `sqlite3.dll` и `vec0.dll` находятся рядом с EXE. Режим по умолчанию — FTS5,
  без внешнего сервиса embeddings.
- Папка установки добавлена в пользовательский PATH; уже открытый терминал
  может потребовать перезапуска. Надёжный способ вызова — полный путь.

### Поиск библиотечного API (PowerShell)

```powershell
$lookupHome = 'D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup'
& "$lookupHome\delphi-lookup.exe" 'TStringList' --category stdlib -n 5
& "$lookupHome\delphi-lookup.exe" 'TControl' --category stdlib --framework VCL -n 5
& "$lookupHome\delphi-indexer.exe" --list-folders
```

### Работа с текущим проектом

Для каждого проекта создавать отдельную локальную базу вне Git. Не смешивать
одноимённые символы разных проектов и worktree в общей библиотечной базе.
Подставлять реальный корень текущего checkout и уникальный путь базы:

```powershell
$lookupHome = 'D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup'
$projectRoot = 'D:\Projects\MyProject'
$projectDb = Join-Path $env:LOCALAPPDATA 'delphi-lookup\MyProject\symbols.db'
New-Item -ItemType Directory -Path (Split-Path $projectDb) -Force | Out-Null
& "$lookupHome\delphi-indexer.exe" $projectRoot --database $projectDb --category user
& "$lookupHome\delphi-lookup.exe" 'TMyClass' --database $projectDb -n 10
```

Повторять индексацию после существенных изменений или переключения ветки:
обычный запуск обновляет индекс инкрементально; `--force` применять только при
необходимости полной переиндексации. Для сторонних библиотек использовать
`--category third_party` и ту же проектную базу. Для API Delphi обращаться
к общей базе отдельно, без `--database $projectDb`.

### Обновление общей базы RAD Studio

```powershell
$lookupHome = 'D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup'
& "$lookupHome\delphi-indexer.exe" 'D:\Embarcadero RAD Studio\23.0\source' --category stdlib
& "$lookupHome\delphi-lookup.exe" 'TStringList' --category stdlib --with-timing
```

Не запускать несколько индексаторов одновременно для одной базы. Если поиск
пустой или устарел, проверить `--list-folders`, путь базы и актуальность исходников.
LSP-сервер собран и установлен; подключение к конкретному клиенту настраивается
отдельно по `claude-code/SETUP.md`.

### Выбранные локальные библиотеки и Mappl

Глобальные инструкции: `C:\Users\atemu\.codex\AGENTS.md`.
Обновление выбранных папок выполняет
`python D:\tools\delphi-lookup\Tools\index-local-sources.py`.
Для полной переиндексации добавить `--force`; для проверки состава без запуска
индексатора — `--inventory-only`.

Скрипт исключает вложенные повторные корни, резервные и служебные папки,
бэкапы файлов и точные копии по SHA-256. Для DevExpress совпадающие имена
Pascal-модулей берутся из **dxvcl23**, из dxvcl25 — только уникальные модули.
Одноимённые, но различающиеся исходники других проектов не удаляются.

Состояние и отчёты: `<папка установки>\local-index\progress.json`,
`inventory.json`, `excluded.json`, `selected-files.txt` и журналы по папкам.
Обновление выполняется в копии базы; действующая база заменяется только
после успешного завершения и проверки, предыдущая версия сохраняется.
Не запускать одновременно несколько обновлений.

Индексатор поддерживает переменную окружения `DELPHI_LOOKUP_FILE_LIST`:
путь к UTF-8 файлу с абсолютными путями разрешённых исходников, по одному
на строку. Скрипт устанавливает её только для дочерних индексаторов.
Без переменной поведение сканирования остаётся прежним.

Файлы, для которых AST не извлёк символов, скрипт сохраняет целиком для
полнотекстового поиска как записи типа `file`, без вымышленных объявлений.
Их список находится в `coverage.json` (`fallback_files`). Перед заменой базы
скрипт перестраивает FTS5 и проверяет его согласованность с таблицей символов.

AST-индексация учитывает `resourcestring`, объявления в `implementation`,
компиляторные defines и include-файлы. Пустой модуль имеет запись `unit`;
SQL-присваивания в отдельном фрагменте — записи `reference`, не объявления.
При синтаксически повреждённом `implementation` сохраняется AST интерфейса.
Для шаблонов классов допускается разбор отдельных деклараций без изменения
исходников; координаты и текст остаются из оригинального файла.
После изменений include-файлов или компиляторных defines выполнять обновление
с `--force`: обычная инкрементальная проверка отслеживает изменения самих `.pas`.

### Сборка форка

Основной remote: https://github.com/alexeydott/delphi-lookup.
DelphiAST подключён как закреплённый submodule из
https://github.com/alexeydott/DelphiAST; перед сборкой выполнять
`git submodule update --init --recursive`.

Сборка всех трёх утилит и ASTCoverage на Delphi 23.0 Win64 Release:
`powershell -File Tools\build-local.ps1`.
Для установки с резервной копией EXE/DLL добавить `-Install`.
Пути меняются параметрами `-DelphiRoot` и `-InstallDir`.
Базы при установке не заменяются. Проверка установленной копии:
`python Tests\test-tools-smoke.py --bin-dir "D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup"`.
`DELPHI_LOOKUP_HOME` задаёт другую установку для index-local-sources.py.
