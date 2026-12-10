"""Development-only factory. All data paths are supplied by the temporary launcher."""
import os
from pathlib import Path
from .app import create_app as application


def create_app():
    root=Path(os.environ['MHC_DEV_ROOT'])
    if not root.is_absolute() or root.is_symlink() or not root.is_dir() or Path('/tmp') not in root.resolve().parents:
        raise RuntimeError('Invalid isolated development directory')
    return application({'STATUS_PATH':str(root/'status.json'),'HISTORY_PATH':str(root/'history.sqlite3'),
        'AUTH_DB':str(root/'auth.sqlite3'),'PASSKEY_ENABLED':False,
        'AUTH_TOKEN':os.environ['MHC_AUTH_TOKEN'],'SECRET_KEY':os.environ['MHC_SESSION_KEY'],
        'TRUSTED_HOSTS':['localhost','127.0.0.1'],'SESSION_COOKIE_SECURE':False})
