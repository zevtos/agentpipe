# Audio, Video & Speech-to-Text (`--tier transcribe`)

Полная спецификация извлечения аудио/видео (`extract_media.py`), субтитров (`extract_subtitles.py`) и opt-in тира распознавания речи (`--tier transcribe`), вынесенная из `SKILL.md`.

## Аудио и видео — `ffmpeg` и форматы

**Аудио и видео — `ffmpeg`** (`brew install ffmpeg` / `apt install ffmpeg` / `winget install ffmpeg`): `ffprobe` классифицирует запись, `ffmpeg` декодирует её — а это ≈400 контейнеров и кодеков (mp3, m4a/m4b, aac, wav, flac, ogg/opus, wma, aiff, caf, ac3, amr, ape/wv/tta, mp4, mov, mkv, webm, avi, wmv, flv, mpeg-ts/m2ts, mpg/vob, 3gp, mxf, rm…), поэтому «какие форматы поддержаны» = «что открывает ffprobe»: расширение/MIME только выдвигают кандидата, решают потоки. Текст берётся из **субтитров**, если они есть (дорожка внутри контейнера или файл рядом — `lecture.ru.srt`; лёгкий путь, секунды), иначе — **распознаванием речи** через opt-in тир `transcribe` (без него такие файлы уходят в `needs_install`, ничего не ставится молча). Опционально `brew install whisper-cpp` — лучший базовый движок (Metal, `-mc 0` без зацикливаний).

### Формат медиа-документа (`extract_media.py`)

Документ — `# <имя файла>`, строка-пометка, как получен текст, и абзацы `[mm:ss] …` (от часа — `[h:mm:ss]`) в секциях `## <глава> (mm:ss–mm:ss)` (главы контейнера: m4b-аудиокниги, mkv/mp4 с chapters) или `## 05:00–10:00` (окна по 5 минут) — поэтому цитата поиска (`файл › 10:00–15:00`) сразу даёт место в записи, а `--shard` режет длинную лекцию по этим секциям.

Источник текста по приоритету:
1. **Субтитры, которые и есть расшифровка речи** — сайдкар-файл (scout сам связывает `lecture.srt`/`lecture.ru.vtt`/`lecture_en.srt` с `lecture.mp4` в той же папке: он извлекается внутрь медиа-дока, а не отдельно) или текстовая дорожка контейнера (SRT/ASS/WebVTT/mov_text…); дорожка на другом языке, чем звук, — перевод, не расшифровка, и используется только если распознавание недоступно; forced-дорожки не считаются; неиспользованные сайдкары дописываются в конец дока секциями `## Subtitles: <файл>` — ничего не теряется.
2. **Распознавание речи** тиром `transcribe`.

Битмап-субтитры (PGS/VobSub) не OCR'ятся — warning. Видео без звука и субтитров scout отправляет в `unsupported_format`. Медиа-задачи идут последовательно после лёгких, таймаут растёт с длительностью: `max(--timeout, 2 × длительность + 15 мин)` (`DOC2KB_MEDIA_TIMEOUT_FACTOR`). Язык — автоопределение (`DOC2KB_TRANSCRIBE_LANG=ru` фиксирует его для всего корпуса; per-file — блок `media` в `_overrides.json`: `{"lang": "ru", "engines": "whisper,gigaam", "subtitles": "ignore"}`). Warnings с префиксом `media:` информационные (спорные места распознавания + путь к `review.md`, пропущенные битмап-субтитры, перевод вместо расшифровки) — в frontmatter и INDEX, в `unclassified_warnings` не эхаются.

## Optional heavy tier — `transcribe` (speech-to-text)

```bash
brew install ffmpeg whisper-cpp                                   # ffmpeg обязателен, whisper-cpp — лучший движок
python3 <skill_dir>/scripts/ensure_env.py --tier transcribe       # один раз: свой venv + закреплённые модели
# уже есть ggml-модель? не качать 3 ГБ заново:
DOC2KB_WHISPER_MODEL=/path/ggml-large-v3.bin python3 <skill_dir>/scripts/ensure_env.py --tier transcribe
```

Веса GigaAM v3 e2e `setup` берёт с официального зеркала на Hugging Face (`ai-sage/GigaAM-v3`, ветка `e2e_rnnt`; коммит и sha256 закреплены в `_asr.py`, 449 МБ в `<state>/transcribe/models/gigaam/`) и собирает из state dict модель самого пакета `gigaam` — без transformers и remote code. Собственный загрузчик GigaAM ходит на CDN Сбера, у которого 2026-11-04 истёк TLS-сертификат; уже скачанный им `~/.cache/gigaam/v3_e2e_rnnt.ckpt` используется как есть, второй раз веса не качаются. Не скачалось — `setup` и `run` пишут об этом и идут без русского филлера, база (whisper) работает.

Тир живёт в **собственном venv** (`<state>/transcribe/venv`, Python 3.12): GigaAM пинит onnx/onnxruntime ниже, чем нужно PyMuPDF 2.x, а torch отстаёт от свежего CPython — общий venv поломал бы mineru. `ensure_env.py --tier transcribe` ставит `requirements-transcribe.txt` и вызывает `_asr.py setup`, который качает модели по закреплённой ревизии HF с проверкой sha256 (whisper.cpp `ggml-large-v3` 3.1 ГБ + VAD, если есть `whisper-cli`; иначе веса mlx-whisper / faster-whisper; GigaAM v3 e2e 449 МБ; Parakeet v3 int8 670 МБ — только там, где `auto` даёт `fast`, то есть на CPU-only машине). После установки scout/extract подхватывают тир сами (`isolated_ready`), без флагов. Parakeet на машине с GPU (для `DOC2KB_ASR_PROFILE=fast`) докачивается отдельно: `DOC2KB_ASR_PROFILE=fast <state>/transcribe/venv/bin/python <skill_dir>/scripts/_asr.py setup --models-dir <state>/transcribe/models`; без него `fast` ведёт нерусскую речь базой whisper. Экспорт Parakeet в ONNX — `istupakov/parakeet-tdt-0.6b-v3-onnx` (автор `onnx-asr`; NVIDIA публикует только `.nemo`), ревизия и sha256 каждого файла закреплены в `_asr.py`.

Пайплайн — порт локального `transcribe`, проверенного на 30-минутной записи из зала, где обычный whisper 19 минут из 30 крутил «Дай Бог.» по кругу:
- **база** — whisper.cpp large-v3 по сырому аудио, `-mc 0` (без переноса текстового контекста между окнами — именно это убивает петли) + silero VAD → текст с пунктуацией. Без `whisper-cli`: mlx-whisper (Apple Silicon) → faster-whisper (везде), оба с `condition_on_previous_text=False`;
- **филлер** — GigaAM v3 e2e (Сбер, только русский: не зацикливается, полнее на плохом звуке, с пунктуацией) по EQ-копии (срез гула, подъём 2–3 кГц, loudnorm), чанки VAD ≤ 25 с. Включается, только если речь русская;
- **merge** — текст базы; петли/мусор и тишина базы ≥ 6 с заменяются текстом филлера (`⟨gigaam⟩` в абзаце); сильные расхождения — в `<kb_dir>/_media/<id>/review.md`. Ноль LLM-вызовов.

### Профиль под железо — `DOC2KB_ASR_PROFILE`

Whisper large-v3 быстр только на GPU: на четырёх быстрых ядрах CPU он идёт 1.9× реального времени, на слабом ноутбуке — медленнее реального и упирается в таймаут. GigaAM на одном потоке CPU — 44×. Поэтому:
- `quality` — база whisper + филлер GigaAM, как описано выше. База и филлер идут **одновременно** (whisper.cpp декодирует на GPU, GigaAM занимает один поток CPU): 10 минут лекции на M5 Pro — 41 с вместо 71 с, текст побайтно тот же;
- `fast` — один движок на запись: русскую речь целиком ведёт GigaAM (с пунктуацией, без петель; 10 минут — 20 с, из них 7 с EQ); ещё 24 европейских языка (bg cs da de el en es et fi fr hr hu it lt lv mt nl pl pt ro sk sl sv uk) — **Parakeet TDT v3** (NVIDIA, CC-BY-4.0; int8 на onnxruntime, с пунктуацией и регистром; 6.5 минут английской речи на 4 ядрах Linux — 29 с против 144 с у базы whisper, 90 % слов совпадают с whisper large-v3); остальные языки — база whisper без филлера. Цена: английские термины GigaAM пишет кириллицей, Parakeet хуже whisper слышит имена собственные в беглом перечислении, сверки двух движков и `review.md` нет, абзацы по чанкам VAD (≤ 25 с);
- `auto` (по умолчанию) — `quality`, если есть GPU (Apple Silicon, CUDA), `fast` на CPU-only машине. При `--lang auto` в `fast` язык сначала определяет база whisper по первым 30 с речи (один проход энкодера); GigaAM или Parakeet получают запись, только если язык определён с вероятностью ≥ 0.7. `DOC2KB_TRANSCRIBE_LANG=ru` (или `en`, …) снимает и этот шаг.

faster-whisper на CPU: веса int8 (large-v3 хранится в float16, на CPU CTranslate2 разворачивал его в float32), все физические ядра вместо четырёх потоков по умолчанию, батч-декодирование по VAD-чанкам (`DOC2KB_FW_BATCH`, 8 на CPU / 16 на CUDA; `1` — прежний последовательный режим) — 1.8× к прежнему запуску на тех же ядрах. CUDA без cuBLAS/cuDNN — автоматический повтор на CPU. `whisper-cli` без GPU получает `-t <физические ядра>`. `large-v3-turbo` по умолчанию нигде не включён: в whisper.cpp с VAD он вернул ту же лекцию строчными буквами и без пунктуации.

**Не** подсовывайте whisper `--prompt` (галлюцинирует подсказку) и **не** шумодавьте заранее (afftdn/DeepFilterNet съедают речь — EQ и есть лечение). Спорные места полируйте, только если пользователь просит точную расшифровку: читайте лишь `review.md` и правьте эти места в доке, имена/термины — заменой по глоссарию пользователя, а не перезапуском.

### Переменные окружения

- `DOC2KB_TRANSCRIBE_LANG` (`auto`)
- `DOC2KB_ASR_PROFILE` (`auto` | `quality` | `fast`)
- `DOC2KB_ASR_ENGINES` (`auto` | `whisper,gigaam` | `mlx` | `faster-whisper` | `parakeet` | …; явный список важнее профиля)
- `DOC2KB_ASR_THREADS` (потоки CPU-движка; по умолчанию физические ядра, максимум 8)
- `DOC2KB_MEDIA_SUBTITLES` (`prefer` | `ignore`)
- `DOC2KB_WHISPER_MODEL` / `DOC2KB_WHISPER_MODEL_NAME` (`large-v3` | `large-v3-turbo` | `medium` …), `DOC2KB_WHISPER_BIN`
- `DOC2KB_GIGAAM_MODEL` (`v3_e2e_rnnt`), `DOC2KB_GIGAAM_DEVICE` (`cpu`; `mps` / `cuda` — батчи по 16 чанков)
- `DOC2KB_MLX_MODEL`
- `DOC2KB_FW_MODEL` / `DOC2KB_FW_DEVICE` (`auto`) / `DOC2KB_FW_COMPUTE` (`int8` на CPU) / `DOC2KB_FW_BATCH`
- `DOC2KB_MEDIA_TIMEOUT_FACTOR` (`2.0`), `DOC2KB_MEDIA_KEEP_WAV`

Без диаризации (спикеры не размечены). Intel Mac: у torch ≥ 2.6 нет x86_64-колёс — тир не ставится, субтитры работают и без него.
