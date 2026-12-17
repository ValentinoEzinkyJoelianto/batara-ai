"""rawlog.py: catat setiap request Locust ke CSV mentah.

Cara pakai: tambahkan SATU baris di bagian atas locustfile.py:
    import rawlog
Lalu jalankan dengan variabel CLIENT_ID (nama perangkat), misalnya laptop,
codespaces, atau colab. Hasilnya berkas raw_<CLIENT_ID>.csv di folder kerja.
"""
import csv
import os
import time

from locust import events

CLIENT = os.getenv("CLIENT_ID", "client")
_path = f"raw_{CLIENT}.csv"
_file = None
_writer = None


@events.test_start.add_listener
def _open(environment, **kwargs):
    global _file, _writer
    _file = open(_path, "w", newline="", encoding="utf8")
    _writer = csv.writer(_file)
    _writer.writerow(["client", "ts", "method", "name", "response_time_ms", "failed", "exception"])


@events.request.add_listener
def _log(request_type, name, response_time, exception=None, **kwargs):
    if _writer is None:
        return
    _writer.writerow([
        CLIENT,
        round(time.time(), 3),
        request_type,
        name,
        round(response_time, 1),
        1 if exception else 0,
        str(exception) if exception else "",
    ])
    _file.flush()


@events.test_stop.add_listener
def _close(environment, **kwargs):
    global _file, _writer
    if _file:
        _file.close()
    _file = None
    _writer = None
