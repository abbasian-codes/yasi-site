#!/usr/bin/env python3
"""Packs the dashboard for the server:  python3 admin/build.py yasi-admin.zip"""
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PARTS = ["install.sh", "webserver.py", "seed-content.json", "seed-manifest.json", "app", "static"]

with zipfile.ZipFile(sys.argv[1], "w", zipfile.ZIP_DEFLATED) as out:
    for part in PARTS:
        full = os.path.join(HERE, part)
        names = [part] if os.path.isfile(full) else sorted(part + "/" + n for n in os.listdir(full) if n != "__pycache__")
        for name in names:
            out.write(os.path.join(HERE, name), name)
