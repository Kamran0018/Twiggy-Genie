"""Safe SQLite restore using sqlite3.Connection.backup() with pre/post integrity checks."""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connections


class Command(BaseCommand):
    help = 'Restore the SQLite database from a verified backup file.'

    def add_arguments(self, parser):
        parser.add_argument('backup_path', type=str, help='Path to the source SQLite backup file.')
        parser.add_argument(
            '--yes',
            action='store_true',
            help='Confirm overwriting the current database file (a safety copy is created first).',
        )

    def handle(self, *args, **options):
        if not options['yes']:
            raise CommandError('Pass --yes to confirm restoring over the active SQLite database.')

        db_cfg = settings.DATABASES['default']
        if db_cfg['ENGINE'] != 'django.db.backends.sqlite3':
            raise CommandError('restore_sqlite only supports SQLite databases.')

        backup_path = Path(options['backup_path'])
        if not backup_path.exists():
            raise CommandError(f'Backup file not found: {backup_path}')

        dst_path = Path(db_cfg['NAME'])
        dst_path.parent.mkdir(parents=True, exist_ok=True)

        # Verify source backup integrity before touching the live DB.
        src = sqlite3.connect(str(backup_path), timeout=20)
        try:
            src_check = src.execute('PRAGMA integrity_check;').fetchone()
            if not src_check or src_check[0] != 'ok':
                raise CommandError(f'Source backup integrity check failed: {src_check}')

            # Close Django pooled connections before restoring.
            connections.close_all()

            safety_copy = None
            if dst_path.exists():
                stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
                safety_copy = dst_path.parent / 'backups' / f'pre-restore-{stamp}.sqlite3'
                safety_copy.parent.mkdir(parents=True, exist_ok=True)
                cur = sqlite3.connect(str(dst_path), timeout=20)
                saf = sqlite3.connect(str(safety_copy), timeout=20)
                try:
                    cur.backup(saf)
                finally:
                    saf.close()
                    cur.close()

            dst = sqlite3.connect(str(dst_path), timeout=20)
            try:
                src.backup(dst)
                dst_check = dst.execute('PRAGMA integrity_check;').fetchone()
                if not dst_check or dst_check[0] != 'ok':
                    raise CommandError(f'Restored database integrity check failed: {dst_check}')
            finally:
                dst.close()
        finally:
            src.close()

        msg = f'Restore OK: {dst_path} restored from {backup_path}.'
        if safety_copy:
            msg += f' Safety copy saved to {safety_copy}.'
        self.stdout.write(msg)
