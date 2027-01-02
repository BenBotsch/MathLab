# Lizenzinventar

Lizenzen aller eingesetzten Werkzeuge, Bibliotheken, Modellgewichte und Datensätze mit Vermerk zur Weitergabe (ARCH §17.3, §21; F-00.07). Stand 2026-12-24.

Das Inventar ist eine technische Bestandsaufnahme und keine Rechtsberatung. Vor einer Veröffentlichung oder kommerziellen Nutzung wird jede Komponente einzeln geprüft (ARCH §17.3).

## Regel

Wer eine Abhängigkeit, ein Werkzeug-Image, ein Modell oder einen Datensatz hinzufügt oder die Version wechselt, ergänzt dieses Inventar im selben Commit (siehe [AGENTS.md](../AGENTS.md)). `tests/test_license_inventory.py` prüft, dass jedes Paket aus `uv.lock` und jede direkte Abhängigkeit aus `web/package.json` hier mit ihrer Version steht.

Spalte „Einsatz“: **Laufzeit** wird mit MathLab ausgeführt oder ausgeliefert, **Entwicklung** dient nur Tests, Linting und Build, **Werkzeug** läuft getrennt als Programm oder Container, **Tracking** gehört zur optionalen Gruppe für MLflow und DVC.

## Projekt

MathLab steht unter der [MIT-Lizenz](../LICENSE), so hat es der Eigentümer am 2026-12-25 entschieden (F-00.19). Sie gilt für den eigenen Code, die eigene Dokumentation und die eigenen Daten. Die übernommenen Datensätze und die daraus abgeleiteten Daten unter `benchmarks/` behalten ihre Lizenz aus dem Abschnitt [Datensätze](#datensätze). Abhängigkeiten, Images und Modelle sind nicht Teil des Repositorys und stehen unter ihren eigenen Lizenzen.

## Python-Pakete

Quelle: `uv.lock`, Lizenz aus den Paketmetadaten (`License-Expression` bzw. Classifier).

| Paket | Version | Lizenz | Einsatz | Quelle |
| --- | --- | --- | --- | --- |
| `aiohappyeyeballs` | 2.7.1 | PSF-2.0 | Tracking | [PyPI](https://pypi.org/project/aiohappyeyeballs/) |
| `aiohttp` | 3.14.5 | Apache-2.0 AND MIT | Tracking | [PyPI](https://pypi.org/project/aiohttp/) |
| `aiohttp-retry` | 2.9.1 | MIT | Tracking | [PyPI](https://pypi.org/project/aiohttp-retry/) |
| `aiosignal` | 1.4.0 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/aiosignal/) |
| `alembic` | 1.20.1 | MIT | Tracking | [PyPI](https://pypi.org/project/alembic/) |
| `amqp` | 5.4.2 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/amqp/) |
| `annotated-doc` | 0.0.7 | MIT | Laufzeit | [PyPI](https://pypi.org/project/annotated-doc/) |
| `annotated-types` | 0.8.0 | MIT | Laufzeit | [PyPI](https://pypi.org/project/annotated-types/) |
| `antlr4-python3-runtime` | 4.9.3 | BSD | Tracking | [PyPI](https://pypi.org/project/antlr4-python3-runtime/) |
| `anyio` | 4.16.0 | MIT | Laufzeit | [PyPI](https://pypi.org/project/anyio/) |
| `appdirs` | 1.4.4 | MIT | Tracking | [PyPI](https://pypi.org/project/appdirs/) |
| `ast-serialize` | 0.13.1 | MIT | Entwicklung | [PyPI](https://pypi.org/project/ast-serialize/) |
| `asyncssh` | 2.25.0 | EPL-2.0 OR GPL-2.0-or-later | Tracking | [PyPI](https://pypi.org/project/asyncssh/) |
| `atpublic` | 9.0.0 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/atpublic/) |
| `attrs` | 26.1.0 | MIT | Tracking | [PyPI](https://pypi.org/project/attrs/) |
| `billiard` | 4.3.2 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/billiard/) |
| `cachetools` | 8.0.5 | MIT | Tracking | [PyPI](https://pypi.org/project/cachetools/) |
| `celery` | 5.7.0 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/celery/) |
| `certifi` | 2026.11.20 | MPL-2.0 | Tracking | [PyPI](https://pypi.org/project/certifi/) |
| `cffi` | 2.1.1 | MIT-0 | Tracking | [PyPI](https://pypi.org/project/cffi/) |
| `charset-normalizer` | 3.5.3 | MIT | Tracking | [PyPI](https://pypi.org/project/charset-normalizer/) |
| `click` | 8.5.1 | BSD-3-Clause | Laufzeit | [PyPI](https://pypi.org/project/click/) |
| `click-didyoumean` | 0.3.1 | MIT | Tracking | [PyPI](https://pypi.org/project/click-didyoumean/) |
| `click-plugins` | 1.1.1.2 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/click-plugins/) |
| `click-repl` | 0.4.1 | MIT | Tracking | [PyPI](https://pypi.org/project/click-repl/) |
| `cloudpickle` | 3.1.3 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/cloudpickle/) |
| `colorama` | 0.4.6 | BSD-3-Clause | Laufzeit | [PyPI](https://pypi.org/project/colorama/) |
| `configobj` | 5.0.9 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/configobj/) |
| `contourpy` | 1.4.0 | BSD-3-Clause | Laufzeit | [PyPI](https://pypi.org/project/contourpy/) |
| `coverage` | 7.18.0 | Apache-2.0 | Entwicklung | [PyPI](https://pypi.org/project/coverage/) |
| `cryptography` | 51.0.1 | Apache-2.0 OR BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/cryptography/) |
| `cycler` | 0.12.1 | BSD-3-Clause | Laufzeit | [PyPI](https://pypi.org/project/cycler/) |
| `databricks-sdk` | 0.180.0 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/databricks-sdk/) |
| `dictdiffer` | 0.10.0 | MIT | Tracking | [PyPI](https://pypi.org/project/dictdiffer/) |
| `diskcache` | 5.6.4 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/diskcache/) |
| `distro` | 1.9.0 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/distro/) |
| `dpath` | 2.2.0 | MIT | Tracking | [PyPI](https://pypi.org/project/dpath/) |
| `dulwich` | 1.2.22 | Apache-2.0 OR GPL-2.0-or-later | Tracking | [PyPI](https://pypi.org/project/dulwich/) |
| `dvc` | 3.67.1 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/dvc/) |
| `dvc-data` | 3.18.4 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/dvc-data/) |
| `dvc-http` | 2.32.0 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/dvc-http/) |
| `dvc-objects` | 5.3.1 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/dvc-objects/) |
| `dvc-render` | 1.0.2 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/dvc-render/) |
| `dvc-studio-client` | 0.24.0 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/dvc-studio-client/) |
| `dvc-task` | 0.40.2 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/dvc-task/) |
| `entrypoints` | 0.4.2 | MIT | Tracking | [PyPI](https://pypi.org/project/entrypoints/) |
| `fastapi` | 0.165.0 | MIT | Laufzeit | [PyPI](https://pypi.org/project/fastapi/) |
| `figurekit` | 1.7.0 | MIT (Schriften: OFL-1.1) | Laufzeit | [PyPI](https://pypi.org/project/figurekit/) |
| `filelock` | 4.7.0 | MIT | Tracking | [PyPI](https://pypi.org/project/filelock/) |
| `flatten-dict` | 0.6.0 | MIT | Tracking | [PyPI](https://pypi.org/project/flatten-dict/) |
| `flufl-lock` | 9.2.0 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/flufl-lock/) |
| `fonttools` | 4.69.1 | MIT | Laufzeit | [PyPI](https://pypi.org/project/fonttools/) |
| `frozenlist` | 1.8.0 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/frozenlist/) |
| `fsspec` | 2026.9.0 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/fsspec/) |
| `funcy` | 2.1 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/funcy/) |
| `gitdb` | 4.0.12 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/gitdb/) |
| `gitpython` | 3.2.1 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/gitpython/) |
| `google-auth` | 2.63.7 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/google-auth/) |
| `grandalf` | 0.8 | GPL-2.0-only OR EPL-1.0 | Tracking | [PyPI](https://pypi.org/project/grandalf/) |
| `grimp` | 3.21 | BSD-2-Clause | Entwicklung | [PyPI](https://pypi.org/project/grimp/) |
| `gto` | 1.10.1 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/gto/) |
| `h11` | 0.16.0 | MIT | Laufzeit | [PyPI](https://pypi.org/project/h11/) |
| `httpcore2` | 2.18.1 | BSD-3-Clause | Entwicklung | [PyPI](https://pypi.org/project/httpcore2/) |
| `httpx2` | 2.18.1 | BSD-3-Clause | Entwicklung | [PyPI](https://pypi.org/project/httpx2/) |
| `httpx2-jsfetch` | 1.0 | BSD-3-Clause | Entwicklung | [PyPI](https://pypi.org/project/httpx2-jsfetch/) |
| `hydra-core` | 1.3.8 | MIT | Tracking | [PyPI](https://pypi.org/project/hydra-core/) |
| `hypothesis` | 6.170.17 | MPL-2.0 | Entwicklung | [PyPI](https://pypi.org/project/hypothesis/) |
| `idna` | 3.20 | BSD-3-Clause | Laufzeit | [PyPI](https://pypi.org/project/idna/) |
| `import-linter` | 2.17 | BSD-2-Clause | Entwicklung | [PyPI](https://pypi.org/project/import-linter/) |
| `iniconfig` | 2.3.1 | MIT | Entwicklung | [PyPI](https://pypi.org/project/iniconfig/) |
| `iterative-telemetry` | 0.0.10 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/iterative-telemetry/) |
| `kiwisolver` | 1.5.1 | BSD-3-Clause | Laufzeit | [PyPI](https://pypi.org/project/kiwisolver/) |
| `kombu` | 5.7.0 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/kombu/) |
| `librt` | 0.17.0 | MIT | Entwicklung | [PyPI](https://pypi.org/project/librt/) |
| `mako` | 1.4.3 | MIT | Tracking | [PyPI](https://pypi.org/project/mako/) |
| `markdown-it-py` | 4.4.0 | MIT | Entwicklung | [PyPI](https://pypi.org/project/markdown-it-py/) |
| `markupsafe` | 3.0.4 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/markupsafe/) |
| `matplotlib` | 3.11.2 | Matplotlib-Lizenz (PSF-basiert) | Laufzeit | [PyPI](https://pypi.org/project/matplotlib/) |
| `mdurl` | 0.1.2 | MIT | Entwicklung | [PyPI](https://pypi.org/project/mdurl/) |
| `meteorjson` | 3.13.0 | MPL-2.0 AND (Apache-2.0 OR MIT) | Tracking | [PyPI](https://pypi.org/project/meteorjson/) |
| `mlflow-skinny` | 3.19.0 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/mlflow-skinny/) |
| `multidict` | 7.3.0 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/multidict/) |
| `mypy` | 2.4.1 | MIT | Entwicklung | [PyPI](https://pypi.org/project/mypy/) |
| `mypy-extensions` | 1.2.0 | MIT | Entwicklung | [PyPI](https://pypi.org/project/mypy-extensions/) |
| `networkx` | 3.7 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/networkx/) |
| `numpy` | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | Laufzeit | [PyPI](https://pypi.org/project/numpy/) |
| `omegaconf` | 2.3.1 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/omegaconf/) |
| `opentelemetry-api` | 1.45.2 | Apache-2.0 | Laufzeit | [PyPI](https://pypi.org/project/opentelemetry-api/) |
| `opentelemetry-proto` | 1.46.2 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/opentelemetry-proto/) |
| `opentelemetry-sdk` | 1.45.2 | Apache-2.0 | Laufzeit | [PyPI](https://pypi.org/project/opentelemetry-sdk/) |
| `opentelemetry-semantic-conventions` | 0.66b2 | Apache-2.0 | Laufzeit | [PyPI](https://pypi.org/project/opentelemetry-semantic-conventions/) |
| `packaging` | 26.3 | Apache-2.0 OR BSD-2-Clause | Entwicklung | [PyPI](https://pypi.org/project/packaging/) |
| `pathspec` | 1.1.1 | MPL-2.0 | Entwicklung | [PyPI](https://pypi.org/project/pathspec/) |
| `pillow` | 13.1.0 | MIT-CMU | Laufzeit | [PyPI](https://pypi.org/project/pillow/) |
| `platformdirs` | 4.16.0 | MIT | Tracking | [PyPI](https://pypi.org/project/platformdirs/) |
| `pluggy` | 1.7.0 | MIT | Entwicklung | [PyPI](https://pypi.org/project/pluggy/) |
| `prompt-toolkit` | 3.0.53 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/prompt-toolkit/) |
| `propcache` | 0.5.4 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/propcache/) |
| `protobuf` | 7.37.1 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/protobuf/) |
| `psutil` | 7.2.2 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/psutil/) |
| `psycopg` | 3.3.9 | LGPL-3.0-only | Laufzeit | [PyPI](https://pypi.org/project/psycopg/) |
| `psycopg-binary` | 3.3.9 | LGPL-3.0-only | Laufzeit | [PyPI](https://pypi.org/project/psycopg-binary/) |
| `psycopg-pool` | 3.3.4 | LGPL-3.0-only | Laufzeit | [PyPI](https://pypi.org/project/psycopg-pool/) |
| `pyasn1` | 0.6.5 | BSD-2-Clause | Tracking | [PyPI](https://pypi.org/project/pyasn1/) |
| `pyasn1-modules` | 0.4.2 | BSD-2-Clause | Tracking | [PyPI](https://pypi.org/project/pyasn1-modules/) |
| `pycparser` | 3.12 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/pycparser/) |
| `pydantic` | 2.14.4 | MIT | Laufzeit | [PyPI](https://pypi.org/project/pydantic/) |
| `pydantic-core` | 2.50.5 | MIT | Laufzeit | [PyPI](https://pypi.org/project/pydantic-core/) |
| `pydantic-settings` | 2.16.4 | MIT | Tracking | [PyPI](https://pypi.org/project/pydantic-settings/) |
| `pydot` | 4.0.1 | MIT | Tracking | [PyPI](https://pypi.org/project/pydot/) |
| `pygit2` | 1.21.1 | GPL-2.0-only mit Linking-Ausnahme | Tracking | [PyPI](https://pypi.org/project/pygit2/) |
| `pygments` | 2.21.0 | BSD-2-Clause | Entwicklung | [PyPI](https://pypi.org/project/pygments/) |
| `pygtrie` | 2.6.2 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/pygtrie/) |
| `pyparsing` | 3.3.4 | MIT | Laufzeit | [PyPI](https://pypi.org/project/pyparsing/) |
| `pytest` | 9.2.0 | MIT | Entwicklung | [PyPI](https://pypi.org/project/pytest/) |
| `python-dateutil` | 4.0.0 | BSD-3-Clause | Laufzeit | [PyPI](https://pypi.org/project/python-dateutil/) |
| `python-dotenv` | 1.2.4 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/python-dotenv/) |
| `python-multipart` | 0.0.37 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/python-multipart/) |
| `pywin32` | 312 | PSF-2.0 | Tracking | [PyPI](https://pypi.org/project/pywin32/) |
| `pyyaml` | 6.0.4 | MIT | Laufzeit | [PyPI](https://pypi.org/project/pyyaml/) |
| `requests` | 2.34.2 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/requests/) |
| `rich` | 15.0.0 | MIT | Entwicklung | [PyPI](https://pypi.org/project/rich/) |
| `ruamel-yaml` | 0.19.1 | MIT | Tracking | [PyPI](https://pypi.org/project/ruamel-yaml/) |
| `ruff` | 0.17.6 | MIT | Entwicklung | [PyPI](https://pypi.org/project/ruff/) |
| `scmrepo` | 3.6.2 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/scmrepo/) |
| `semver` | 3.2.2 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/semver/) |
| `shortuuid` | 1.0.13 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/shortuuid/) |
| `shtab` | 1.14.2 | MPL-2.0 | Tracking | [PyPI](https://pypi.org/project/shtab/) |
| `smmap` | 5.0.3 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/smmap/) |
| `sortedcontainers` | 2.4.0 | Apache-2.0 | Entwicklung | [PyPI](https://pypi.org/project/sortedcontainers/) |
| `sqlalchemy` | 2.1.10 | MIT | Tracking | [PyPI](https://pypi.org/project/sqlalchemy/) |
| `sqlparse` | 0.6.1 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/sqlparse/) |
| `sqltrie` | 0.13.0 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/sqltrie/) |
| `starlette` | 1.10.0 | BSD-3-Clause | Laufzeit | [PyPI](https://pypi.org/project/starlette/) |
| `tabulate` | 0.10.0 | MIT | Tracking | [PyPI](https://pypi.org/project/tabulate/) |
| `tomlkit` | 0.15.3 | MIT | Tracking | [PyPI](https://pypi.org/project/tomlkit/) |
| `tqdm` | 4.70.2 | MPL-2.0 AND MIT | Tracking | [PyPI](https://pypi.org/project/tqdm/) |
| `truststore` | 0.10.5 | MIT | Entwicklung | [PyPI](https://pypi.org/project/truststore/) |
| `types-pyyaml` | 6.0.12.20261122 | Apache-2.0 | Entwicklung | [PyPI](https://pypi.org/project/types-pyyaml/) |
| `typing-extensions` | 4.16.0 | PSF-2.0 | Laufzeit | [PyPI](https://pypi.org/project/typing-extensions/) |
| `typing-inspection` | 0.4.5 | MIT | Laufzeit | [PyPI](https://pypi.org/project/typing-inspection/) |
| `tzdata` | 2026.6 | Apache-2.0 | Laufzeit | [PyPI](https://pypi.org/project/tzdata/) |
| `tzlocal` | 5.4.5 | MIT | Tracking | [PyPI](https://pypi.org/project/tzlocal/) |
| `urllib3` | 2.8.1 | MIT | Tracking | [PyPI](https://pypi.org/project/urllib3/) |
| `uvicorn` | 0.55.0 | BSD-3-Clause | Laufzeit | [PyPI](https://pypi.org/project/uvicorn/) |
| `vine` | 5.1.0 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/vine/) |
| `voluptuous` | 0.16.0 | BSD-3-Clause | Tracking | [PyPI](https://pypi.org/project/voluptuous/) |
| `wcwidth` | 0.9.6 | MIT | Tracking | [PyPI](https://pypi.org/project/wcwidth/) |
| `yarl` | 1.25.1 | Apache-2.0 | Tracking | [PyPI](https://pypi.org/project/yarl/) |
| `zc-lockfile` | 4.1 | ZPL-2.1 | Tracking | [PyPI](https://pypi.org/project/zc-lockfile/) |

Vermerke zur Weitergabe:

- `psycopg`, `psycopg-binary` und `psycopg-pool` stehen unter LGPL-3.0. Die Nutzung als eigenständig installierte Bibliothek ist unkritisch. Wird ein Image oder Paket mit diesen Bibliotheken weitergegeben, gehören der Lizenztext und die Möglichkeit, die Bibliothek auszutauschen, dazu.
- `hypothesis` und `pathspec` stehen unter MPL-2.0, einem Copyleft auf Dateiebene. Offenzulegen wären nur Änderungen an deren Dateien; beide sind reine Entwicklungsabhängigkeiten.
- `figurekit` (F-21.18) bringt die Schriften Bricolage Grotesque und JetBrains Mono unter der SIL Open Font License 1.1 mit, `matplotlib` eigene Schriften (DejaVu, STIX). Die erzeugten SVG enthalten Text als Pfade; die OFL erlaubt das. Wird ein Image weitergegeben, gehören die Lizenztexte der Schriften dazu.
- Die Pakete mit dem Einsatz „Tracking“ (F-12.14) gehören zur optionalen Gruppe `tracking` mit MLflow (`mlflow-skinny`) und DVC (`dvc`), beide Apache-2.0. Sie werden nur lokal installiert und fehlen in den Images. Über DVC kommen Copyleft-Pakete dazu: `pygit2` (GPL-2.0 mit Linking-Ausnahme), `grandalf` (GPL-2.0 oder EPL-1.0), `asyncssh` (EPL-2.0 oder GPL-2.0-or-later) sowie unter MPL-2.0 `certifi`, `shtab`, `tqdm` und `meteorjson`. MathLab ruft DVC als eigenen Prozess auf. Vor einer Weitergabe dieser Gruppe ist das gesondert zu prüfen.
- Die Oberfläche von MLflow (`mlflow` 3.19.0, Apache-2.0) wird bei Bedarf mit `uvx` als getrenntes Werkzeug gestartet und steht nicht in `uv.lock`.
- Alle übrigen Pakete sind permissiv (MIT, MIT-0, MIT-CMU, BSD, 0BSD, Zlib, CC0-1.0, Apache-2.0, PSF-2.0, ZPL-2.1 und die Matplotlib-Lizenz). Bei Weitergabe werden Copyright- und Lizenzhinweise beigelegt.

## Web-Pakete

Quelle: `web/package.json` und `pnpm licenses list`. Laufzeitpakete gehen in das ausgelieferte Bundle der Oberfläche ein.

| Paket | Version | Lizenz | Einsatz | Quelle |
| --- | --- | --- | --- | --- |
| `@xyflow/react` | 12.12.1 | MIT | Laufzeit | [npm](https://www.npmjs.com/package/@xyflow/react) |
| `katex` | 0.19.1 | MIT | Laufzeit | [npm](https://www.npmjs.com/package/katex) |
| `react` | 19.1.0 | MIT | Laufzeit | [npm](https://www.npmjs.com/package/react) |
| `react-dom` | 19.1.0 | MIT | Laufzeit | [npm](https://www.npmjs.com/package/react-dom) |
| `@eslint/js` | 10.0.1 | MIT | Entwicklung | [npm](https://www.npmjs.com/package/@eslint/js) |
| `@playwright/test` | 1.65.2 | Apache-2.0 | Entwicklung | [npm](https://www.npmjs.com/package/@playwright/test) |
| `@testing-library/dom` | 10.4.0 | MIT | Entwicklung | [npm](https://www.npmjs.com/package/@testing-library/dom) |
| `@testing-library/react` | 16.3.0 | MIT | Entwicklung | [npm](https://www.npmjs.com/package/@testing-library/react) |
| `@types/node` | 22.15.30 | MIT | Entwicklung | [npm](https://www.npmjs.com/package/@types/node) |
| `@types/react` | 19.1.8 | MIT | Entwicklung | [npm](https://www.npmjs.com/package/@types/react) |
| `@types/react-dom` | 19.1.6 | MIT | Entwicklung | [npm](https://www.npmjs.com/package/@types/react-dom) |
| `@vitejs/plugin-react` | 4.5.2 | MIT | Entwicklung | [npm](https://www.npmjs.com/package/@vitejs/plugin-react) |
| `eslint` | 10.17.0 | MIT | Entwicklung | [npm](https://www.npmjs.com/package/eslint) |
| `eslint-plugin-import-x` | 4.20.3 | MIT | Entwicklung | [npm](https://www.npmjs.com/package/eslint-plugin-import-x) |
| `eslint-plugin-jsx-a11y` | 6.10.2 | MIT | Entwicklung | [npm](https://www.npmjs.com/package/eslint-plugin-jsx-a11y) |
| `eslint-plugin-react-hooks` | 7.1.1 | MIT | Entwicklung | [npm](https://www.npmjs.com/package/eslint-plugin-react-hooks) |
| `globals` | 17.15.0 | MIT | Entwicklung | [npm](https://www.npmjs.com/package/globals) |
| `jsdom` | 31.1.0 | MIT | Entwicklung | [npm](https://www.npmjs.com/package/jsdom) |
| `openapi-typescript` | 7.13.0 | MIT | Entwicklung | [npm](https://www.npmjs.com/package/openapi-typescript) |
| `prettier` | 3.5.3 | MIT | Entwicklung | [npm](https://www.npmjs.com/package/prettier) |
| `typescript` | 5.8.3 | Apache-2.0 | Entwicklung | [npm](https://www.npmjs.com/package/typescript) |
| `typescript-eslint` | 8.76.0 | MIT | Entwicklung | [npm](https://www.npmjs.com/package/typescript-eslint) |
| `vite` | 6.4.6 | MIT | Entwicklung | [npm](https://www.npmjs.com/package/vite) |
| `vitest` | 4.1.12 | MIT | Entwicklung | [npm](https://www.npmjs.com/package/vitest) |

Transitive Laufzeitpakete im Bundle: `@xyflow/system`, `classcat`, `commander`, `scheduler`, `use-sync-external-store`, `zustand` und die `@types/d3-*`-Typen unter MIT, `d3-color`, `d3-dispatch`, `d3-drag`, `d3-interpolate`, `d3-selection`, `d3-timer`, `d3-transition` und `d3-zoom` unter ISC sowie `d3-ease` unter BSD-3-Clause.

Transitive Entwicklungspakete sind nicht im Bundle. `pnpm licenses list` zählte am 2026-12-22 (F-24.14) 396 Pakete: 334 MIT, 21 ISC, 21 Apache-2.0, 8 BSD-2-Clause, 4 BSD-3-Clause, 3 BlueOak-1.0.0, 1 MPL-2.0, 1 CC0-1.0, 1 CC-BY-4.0 (`caniuse-lite`, Browserdaten für den Build), 1 Python-2.0 (`argparse`) und 1 MIT OR CC0-1.0 (`type-fest`). Die vollständige Liste liefert derselbe Befehl in `web/`.

Vermerke zu den Werkzeugen von ESLint (F-26.13), alle nur zur Entwicklung und nicht im Bundle:

- `axe-core` (Regelwerk von `eslint-plugin-jsx-a11y`) steht unter MPL-2.0, einem Copyleft auf Dateiebene. Offenzulegen wären nur Änderungen an dessen Dateien.
- `language-subtag-registry` steht unter CC0-1.0 (Verzicht auf Rechte), `lru-cache`, `minimatch` und `@isaacs/nonrecursive-glob-match` unter der permissiven BlueOak-1.0.0.

Vermerk zum Typgenerator `openapi-typescript` (F-26.12), nur zur Entwicklung und nicht im Bundle: Er erzeugt aus `docs/reference/openapi-v1.json` die Datei `web/src/generated/api-schema.ts`. Seine 21 neuen transitiven Pakete sind permissiv (MIT, ISC, Apache-2.0); `argparse` steht unter der Python-2.0-Lizenz (PSF), `type-fest` wahlweise unter MIT oder CC0-1.0. Die erzeugte Datei enthält nur Typdeklarationen.

Vermerk zu den Browsertests (F-26.24), nur zur Entwicklung: `@playwright/test` bringt `playwright` und `playwright-core` (Apache-2.0) mit. `playwright install chromium` lädt zusätzlich Chrome for Testing 159 (Chromium, BSD-3-Clause mit Bestandteilen unter weiteren Lizenzen) und FFmpeg (LGPL-2.1) in den Cache des Benutzers. Beides wird nicht weitergegeben.

Vermerk zur Weitergabe: Alle Laufzeitpakete sind permissiv. Das Bundle braucht eine Datei mit den Copyright- und Lizenzhinweisen dieser Pakete. KaTeX liefert seine Schriften unter derselben MIT-Lizenz mit.

## Lean und Mathlib

Quelle: `lean/lean-toolchain`, `lean/lake-manifest.json` und die Lizenzdateien im Image `mathlab-lean`.

| Komponente | Version | Lizenz | Einsatz | Quelle |
| --- | --- | --- | --- | --- |
| Lean 4 | v4.36.0 | Apache-2.0 | Werkzeug | [leanprover/lean4](https://github.com/leanprover/lean4) |
| elan | beim Image-Bau aktuell | Apache-2.0 oder MIT | Werkzeug | [leanprover/elan](https://github.com/leanprover/elan) |
| Mathlib | v4.36.0 (`fc4f59e5`) | Apache-2.0 | Werkzeug | [leanprover-community/mathlib4](https://github.com/leanprover-community/mathlib4) |
| batteries | `b4b25a38` | Apache-2.0 | Werkzeug | [leanprover-community/batteries](https://github.com/leanprover-community/batteries) |
| aesop | `66ff77cf` | Apache-2.0 | Werkzeug | [leanprover-community/aesop](https://github.com/leanprover-community/aesop) |
| Qq | `ff055a2f` | Apache-2.0 | Werkzeug | [leanprover-community/quote4](https://github.com/leanprover-community/quote4) |
| proofwidgets | `2f0f3520` | Apache-2.0 | Werkzeug | [leanprover-community/ProofWidgets4](https://github.com/leanprover-community/ProofWidgets4) |
| plausible | `054b228c` | Apache-2.0 | Werkzeug | [leanprover-community/plausible](https://github.com/leanprover-community/plausible) |
| LeanSearchClient | `4fb58e74` | Apache-2.0 | Werkzeug | [leanprover-community/LeanSearchClient](https://github.com/leanprover-community/LeanSearchClient) |
| importGraph | `8370c640` | Apache-2.0 | Werkzeug | [leanprover-community/import-graph](https://github.com/leanprover-community/import-graph) |
| Cli | `50810f72` | MIT | Werkzeug | [leanprover/lean4-cli](https://github.com/leanprover/lean4-cli) |
| nanoda (`nanoda_bin`) | 0.4.17, Teil der Toolchain v4.36.0 | Apache-2.0 | Werkzeug, unabhängiger Kernel-Checker (F-04.13, ADR-0010) | [ammkrn/nanoda_lib](https://github.com/ammkrn/nanoda_lib) |
| lean4export (`leanexport`) | 3.1.0, Teil der Toolchain v4.36.0 | Apache-2.0 | Werkzeug, Export für den unabhängigen Kernel-Checker | [leanprover/lean4export](https://github.com/leanprover/lean4export) |

Vermerk zur Weitergabe: permissiv. Wird das Image `mathlab-lean` weitergegeben, gehören die Lizenzdateien der Pakete dazu. Sie liegen im Image bereits neben den Quellen.

## Container-Images und Werkzeuge

| Komponente | Version | Lizenz | Einsatz | Quelle |
| --- | --- | --- | --- | --- |
| Python | 3.12.12 (`python:3.12.12-slim-bookworm`) | PSF-2.0 | Laufzeit | [python.org](https://www.python.org/) |
| Debian | bookworm (`debian:bookworm-20251208-slim`) | gemischt, GPL und permissiv | Werkzeug | [debian.org](https://www.debian.org/legal/licenses/) |
| uv | 0.11.28 | MIT oder Apache-2.0 | Entwicklung | [astral-sh/uv](https://github.com/astral-sh/uv) |
| PostgreSQL | 17.8, im Image von pgvector | PostgreSQL License | Werkzeug | [postgresql.org](https://www.postgresql.org/about/licence/) |
| pgvector | 0.8.1 (`pgvector/pgvector:0.8.1-pg17`) | PostgreSQL License | Werkzeug, Vektoren des semantischen Retrievals (F-10.19) | [pgvector/pgvector](https://github.com/pgvector/pgvector) |
| SymPy | 1.13.3 | BSD-3-Clause | Werkzeug | [sympy/sympy](https://github.com/sympy/sympy) |
| mpmath | 1.3.0 | BSD-3-Clause | Werkzeug | [mpmath/mpmath](https://github.com/mpmath/mpmath) |
| Z3 (`z3-solver`) | 4.15.4.0 | MIT | Werkzeug | [Z3Prover/z3](https://github.com/Z3Prover/z3) |
| cvc5 | 1.3.1 | BSD-3-Clause | Werkzeug | [cvc5/cvc5](https://github.com/cvc5/cvc5) |
| NumPy | 2.3.4 | BSD-3-Clause | Werkzeug | [numpy/numpy](https://github.com/numpy/numpy) |
| SciPy | 1.16.3 | BSD-3-Clause | Werkzeug | [scipy/scipy](https://github.com/scipy/scipy) |
| Node.js | 22 (Build-Stufe des Backend-Images `node:22.24.0-bookworm-slim`) | MIT | Entwicklung | [nodejs.org](https://nodejs.org/) |
| Claude Code CLI | 2.1.341 (`@anthropic-ai/claude-code`) | proprietär, Nutzungsbedingungen von Anthropic | Laufzeit im Image von `backend` (F-14.23) | [anthropics/claude-code](https://github.com/anthropics/claude-code) |
| Docker CLI | 29.8.0 (`docker:29.8.0-cli`) | Apache-2.0 | Laufzeit im Image von `runner` (F-14.23) | [docker/cli](https://github.com/docker/cli) |
| pnpm | 12.16.1 | MIT | Entwicklung, auch in der Build-Stufe des Backend-Images | [pnpm/pnpm](https://github.com/pnpm/pnpm) |
| Ollama | 0.40.16 | MIT | Werkzeug | [ollama/ollama](https://github.com/ollama/ollama) |
| pip-audit | 2.10.1 | Apache-2.0 | Entwicklung | [pypa/pip-audit](https://github.com/pypa/pip-audit) |

Vermerk zur Weitergabe: Die Images werden nur lokal gebaut und nicht verteilt, die proprietäre Claude-Code-CLI im Image von `backend` darf nicht weitergegeben werden. Das Image von `backend` enthält außerdem das Bundle der Oberfläche mit ihren Laufzeitpaketen (F-14.31). Wer ein Debian-basiertes Image weitergibt, übernimmt die Pflichten der enthaltenen GPL-Pakete, etwa das Angebot der Quellen. Grundlage sind die Dateien `/usr/share/doc/*/copyright` im Image.

## Modellgewichte

Quelle: Lizenztext in den Ollama-Metadaten (`/api/show`). Die Modelle laufen lokal über Ollama und werden nicht mit MathLab ausgeliefert. Messwerte stehen im [Benchmark lokaler Modelle](reference/local-model-benchmark.md) (F-12.10).

| Modell | Quantisierung | Lizenz | Einsatz | Quelle |
| --- | --- | --- | --- | --- |
| `qwen3:8b` | Q4_K_M | Apache-2.0 | Werkzeug | [ollama.com/library/qwen3](https://ollama.com/library/qwen3) |
| `qwen3.8:27b` | Q4_K_M | Apache-2.0 | Werkzeug | Ollama, Metadaten `/api/show` |
| `llama3:latest` (8B) | Q4_0 | Meta Llama 3 Community License | Werkzeug | [ollama.com/library/llama3](https://ollama.com/library/llama3) |
| `bge-m3:latest` (`790764642607`) | F16 | MIT | Nur Vergleichsmessung | [ollama.com/library/bge-m3](https://ollama.com/library/bge-m3) |
| `embeddinggemma:latest` (`85462619ee72`) | BF16 | Gemma Terms of Use | Nur Vergleichsmessung | [ollama.com/library/embeddinggemma](https://ollama.com/library/embeddinggemma) |
| `qwen3-embedding:0.6b` (`ac6da0dfba84`) | Q8_0 | Apache-2.0 | Werkzeug, gewählt für das semantische Retrieval | [ollama.com/library/qwen3-embedding](https://ollama.com/library/qwen3-embedding) |
| `nomic-embed-text:latest` (`0a109f422b47`) | F16 | Apache-2.0 | Nur Vergleichsmessung | [ollama.com/library/nomic-embed-text](https://ollama.com/library/nomic-embed-text) |
| `mxbai-embed-large:latest` (`468836162de7`) | F16 | Apache-2.0 | Nur Vergleichsmessung | [ollama.com/library/mxbai-embed-large](https://ollama.com/library/mxbai-embed-large) |

Vermerke:

- Apache-2.0 erlaubt Nutzung, Änderung und Weitergabe mit Lizenztext und Hinweisen.
- Die Meta Llama 3 Community License verlangt bei Weitergabe den Lizenztext und den sichtbaren Hinweis „Built with Meta Llama 3“. Sie bindet an die Acceptable Use Policy und verlangt ab 700 Millionen monatlich aktiven Nutzern eine eigene Lizenz von Meta.
- Die fünf Embedding-Modelle hat F-10.19 verglichen, siehe [Benchmark der semantischen Retrieval-Stufe](reference/retrieval-benchmark.md). In Klammern steht der Anfang des Digests der Gewichte. Die Ollama-Metadaten von `qwen3-embedding` nennen keine Lizenz, die Angabe stammt aus der [Modellkarte](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B) (abgerufen am 2026-12-15).
- Die Gemma Terms of Use sind keine Open-Source-Lizenz. Sie verlangen bei Weitergabe den Lizenztext und binden die Nutzung an die Gemma Prohibited Use Policy.
- **Wichtig für E12:** Abschnitt 1.b.v der Llama-3-Lizenz verbietet, Ausgaben von Llama 3 zum Verbessern anderer großer Sprachmodelle zu verwenden. Beweise, die llama3 vorgeschlagen hat, dürfen deshalb nicht in Trainings- oder Fine-Tuning-Daten für andere Modelle fließen (ARCH §17.3 Punkt 6).
- Externe Provider wie Claude über die Claude-CLI (F-07.01) laufen unter den Nutzungsbedingungen des Anbieters. Sie sind keine eingesetzten Gewichte.

## Datensätze

| Datensatz | Version | Lizenz | Einsatz | Quelle |
| --- | --- | --- | --- | --- |
| Golden List M1 | v1 | own-work | Laufzeit | `benchmarks/golden/m1/`, [ADR-0007](decisions/adr-0007-golden-problemliste-m1.md) |
| Formalization Tasks | v1 | own-work | Laufzeit | `benchmarks/formalization/tasks-v1.json`, F-03.04 |
| Special Tests | v1 | own-work | Test | `benchmarks/special/v1/tasks.json`, F-11.05 |
| Tree Search Problems | v1 | own-work | Test | Aus Seeds erzeugt durch `src/mathlab/benchmarks/tree_search_comparison.py`, F-08.09 |
| Policy Training Data | v1 | Apache-2.0 | Test | `benchmarks/reports/policy-baseline-m4/dataset/`, Aussagen aus miniF2F, Taktiken eigene Prüfläufe, F-12.02 |
| Policy Held-out Data | v1 | Apache-2.0 | Test | `benchmarks/reports/gate-testset-m4/dataset/`, Aussagen aus miniF2F (`valid` und `test`), Taktiken eigene Prüfläufe, F-12.18 |
| Stage Comparison Data | v1 | Apache-2.0 | Test | `benchmarks/reports/stage-comparison-m4/dataset/`, Aussagen aus miniF2F, Taktiken und Feedback eigene Prüfläufe, F-12.21 |
| Strategy Policy Outcomes | v1 | own-work | Test | `benchmarks/reports/strategy-policy-m4/`, eigene Prüfläufe, enthält nur Aufgaben-IDs aus miniF2F, Urteile und Gewichte, F-06.07 |
| Failed Proofs Pilot | v1 | Apache-2.0 | Test | `benchmarks/reports/failed-proofs-pilot-m6/`, Aufgaben-IDs aus miniF2F, Beweise der Modelle und Lean-Meldungen, die Teile der Aussagen zitieren können, F-25.13 |
| miniF2F, Lean-4-Port | v1, Commit `f0a20e14` | Apache-2.0 | Test | `benchmarks/minif2f/v1/`, https://github.com/google-deepmind/miniF2F |
| ProofNet-Verified | v1, Commit `57c4e005` | Apache-2.0 | Test | `benchmarks/proofnet/v1/`, https://github.com/marcusm117/ProofNet-Verified |
| PutnamBench, Lean-Teil | v1, Commit `5fb50bbc` | Apache-2.0 | Test | `benchmarks/putnambench/v1/`, https://github.com/trishullab/PutnamBench |
| Retrieval-Datensatz aus Lean und Mathlib | v1, Mathlib v4.36.0 (`fc4f59e5`) | Apache-2.0 | Test | `benchmarks/retrieval/v1/`, https://github.com/leanprover-community/mathlib4, https://github.com/leanprover/lean4, https://github.com/leanprover-community/batteries |

Vermerke:

- Golden List, Formalization Tasks und Special Tests sind eigene Formulierungen mathematischer Standardresultate.
- Bei miniF2F, ProofNet-Verified und PutnamBench (F-11.06) liegt der Lizenztext neben den Daten, die README nennt Herkunft und Änderungen. Übernommen sind nur formale Aussagen und bei PutnamBench die Antworten. Die natürlichen Aufgabentexte stammen aus Lehrbüchern und Wettbewerben. Ihre Rechte sind nicht geklärt, deshalb enthält das Repository nur ihre Hashes.
- Der Retrieval-Datensatz (F-10.19) enthält Aussagen und Docstrings aus den Quelldateien. Der Lizenztext liegt daneben, die README nennt Auswahl und Änderungen.
- ProofNet-Verified baut auf ProofNet und ProofNet# auf, beide MIT.
