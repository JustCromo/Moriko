"""Test di Moriko. All'import le cartelle XDG e HOME puntano a una cartella temporanea:
nessun test può toccare i file veri dell'utente, nemmeno per sbaglio."""

import atexit
import os
import shutil
import tempfile

_SANDBOX = tempfile.mkdtemp(prefix="moriko-tests-")
atexit.register(shutil.rmtree, _SANDBOX, ignore_errors=True)
for _var, _sub in (("HOME", "home"), ("XDG_DATA_HOME", "data"), ("XDG_CONFIG_HOME", "config")):
    os.environ[_var] = os.path.join(_SANDBOX, _sub)
    os.makedirs(os.environ[_var], exist_ok=True)
os.environ.pop("MORIKO_LANG", None)
for _var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES"):  # testi attesi in italiano, su ogni PC
    os.environ.pop(_var, None)
os.environ["LANG"] = "it_IT.UTF-8"
os.environ["MORIKO_NO_DISPLAY"] = "1"   # nessun test apre finestre sullo schermo
os.environ.pop("MORIKO_DEV", None)
