"""Safe online SQLite backup using sqlite3.Connection.backup() + integrity verification."""

import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


class Command(BaseCommand):
    help = 'Create a verified online SQLite backup using the SQLite backup API.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--output',
            type=str,
            default='',
            help='Destination backup file path (defaults to backups/db-<timestamp>.sqlite3).',
        )

    def handle(self, *args, **options):
        db_cfg = settings.DATABASES['default']
        if db_cfg['ENGINE'] != 'django.db.backends.sqlite3':
            raise CommandError('backup_sqlite only supports SQLite databases.')

        src_path = Path(db_cfg['NAME'])
        if not src_path.exists():
            raise CommandError(f'Source SQLite database not found: {src_path}')

        if options['output']:
            dst_path = Path(options['output'])
        else:
            stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
            dst_path = Path(settings.BASE_DIR) / 'backups' / f'db-{stamp}.sqlite3'
        dst_path.parent.mkdir(parents=True, exist_ok=True)

        src = sqlite3.connect(str(src_path), timeout=20)
        dst = sqlite3.connect(str(dst_path), timeout=20)
        try:
            src.backup(dst)
            check = dst.execute('PRAGMA integrity_check;').fetchone()
            if not check or check[0] != 'ok':
                raise CommandError(f'Backup integrity check failed: {check}')
        finally:
            dst.close()
            src.close()

        digest = _sha256(dst_path)
        checksum_path = dst_path.with_suffix(dst_path.suffix + '.sha256')
        checksum_path.write_text(f'{digest}  {dst_path.name}\n', encoding='utf-8')
        self.stdout.write(f'Backup OK: {dst_path} (sha256={digest})')
