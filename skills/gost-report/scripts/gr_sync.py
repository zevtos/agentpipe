#!/usr/bin/env python3
"""gr: обратный проход (правки отчёта из Word → build-скрипт), сборка и
проверка. Запускается лаунчером gr (cli.py) через ensure_env.py в venv скилла:

    python3 ensure_env.py gr_sync.py [--dry|--no-sync] build.py [аргументы]
"""
import sys

from gost_report_sync.sync import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
