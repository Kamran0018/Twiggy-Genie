import hashlib
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.constants import VALID_CITIES, normalize_allergens
from restaurants.models import Dish, Restaurant

RESTAURANT_REQUIRED_FIELDS = {
    'id', 'name', 'city', 'cuisine', 'description',
    'lat', 'lng', 'rating', 'open_hours', 'is_open', 'price_band',
}

DISH_REQUIRED_FIELDS = {
    'id', 'restaurant_id', 'name', 'veg_type', 'jain_friendly',
    'spice_level', 'allergens', 'price', 'prep_minutes', 'rating',
}

VALID_VEG_TYPES = {'veg', 'egg', 'nonveg'}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(8192), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _to_decimal(value, field_name: str, record_id: str) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise CommandError(f'Invalid decimal for {field_name} in {record_id}: {value!r}') from exc


class Command(BaseCommand):
    help = 'Validate and idempotently import restaurants.json and dishes.json into the database.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--data-dir',
            type=str,
            default=None,
            help='Path to the directory containing restaurants.json and dishes.json.',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Validate the dataset and report counts without modifying the database.',
        )

    def _locate_data_dir(self, provided: str | None) -> Path:
        if provided:
            data_dir = Path(provided)
            if not data_dir.is_dir():
                raise CommandError(f'Dataset directory does not exist: {data_dir}')
            return data_dir

        candidates = [
            Path(settings.BASE_DIR) / 'dataset',
            Path(settings.BASE_DIR).parent / 'dataset',
            Path.cwd() / 'dataset',
        ]
        for candidate in candidates:
            if (candidate / 'restaurants.json').is_file() and (candidate / 'dishes.json').is_file():
                return candidate
        raise CommandError('Could not automatically locate dataset/. Pass --data-dir explicitly.')

    def _validate_restaurants(self, rows: list) -> list[dict]:
        if not isinstance(rows, list):
            raise CommandError('restaurants.json must contain a JSON array.')
        seen_ids: set[str] = set()
        validated: list[dict] = []
        for idx, row in enumerate(rows):
            if not isinstance(row, dict):
                raise CommandError(f'Restaurant entry at index {idx} must be an object.')
            missing = RESTAURANT_REQUIRED_FIELDS - row.keys()
            if missing:
                raise CommandError(f'Restaurant entry at index {idx} missing fields: {sorted(missing)}')
            rid = str(row['id']).strip()
            if not rid or rid in seen_ids:
                raise CommandError(f'Invalid or duplicate restaurant ID: {row.get("id")!r}')
            seen_ids.add(rid)

            city = str(row['city']).strip()
            if city not in VALID_CITIES:
                raise CommandError(f'Restaurant {rid} has invalid city: {city!r}')
            if not isinstance(row['is_open'], bool):
                raise CommandError(f'Restaurant {rid} field is_open must be a boolean.')

            lat = _to_decimal(row['lat'], 'lat', rid)
            lng = _to_decimal(row['lng'], 'lng', rid)
            rating = _to_decimal(row['rating'], 'rating', rid)
            if not (Decimal('-90') <= lat <= Decimal('90')):
                raise CommandError(f'Restaurant {rid} lat out of range: {lat}')
            if not (Decimal('-180') <= lng <= Decimal('180')):
                raise CommandError(f'Restaurant {rid} lng out of range: {lng}')
            if not (Decimal('0') <= rating <= Decimal('5')):
                raise CommandError(f'Restaurant {rid} rating out of range: {rating}')

            price_band = row['price_band']
            if not isinstance(price_band, int) or not (1 <= price_band <= 4):
                raise CommandError(f'Restaurant {rid} price_band out of range: {price_band!r}')

            validated.append({
                'id': rid,
                'name': str(row['name']).strip(),
                'city': city,
                'cuisine': str(row['cuisine']).strip(),
                'description': str(row['description']),
                'lat': lat,
                'lng': lng,
                'rating': rating,
                'open_hours': str(row['open_hours']).strip(),
                'is_open': row['is_open'],
                'price_band': price_band,
            })
        return validated

    def _validate_dishes(self, rows: list, restaurant_ids: set[str]) -> list[dict]:
        if not isinstance(rows, list):
            raise CommandError('dishes.json must contain a JSON array.')
        seen_ids: set[str] = set()
        validated: list[dict] = []
        for idx, row in enumerate(rows):
            if not isinstance(row, dict):
                raise CommandError(f'Dish entry at index {idx} must be an object.')
            missing = DISH_REQUIRED_FIELDS - row.keys()
            if missing:
                raise CommandError(f'Dish entry at index {idx} missing fields: {sorted(missing)}')
            did = str(row['id']).strip()
            if not did or did in seen_ids:
                raise CommandError(f'Invalid or duplicate dish ID: {row.get("id")!r}')
            seen_ids.add(did)

            rid = str(row['restaurant_id']).strip()
            if rid not in restaurant_ids:
                raise CommandError(f'Dish {did} references unknown restaurant_id: {rid!r}')

            veg_type = str(row['veg_type']).strip().lower()
            if veg_type not in VALID_VEG_TYPES:
                raise CommandError(f'Dish {did} has invalid veg_type: {veg_type!r}')
            if not isinstance(row['jain_friendly'], bool):
                raise CommandError(f'Dish {did} field jain_friendly must be a boolean.')

            spice_level = row['spice_level']
            if not isinstance(spice_level, int) or not (0 <= spice_level <= 5):
                raise CommandError(f'Dish {did} spice_level out of range (0-5): {spice_level!r}')

            try:
                allergens = normalize_allergens(row['allergens'])
            except ValueError as exc:
                raise CommandError(f'Dish {did} allergen error: {exc}') from exc

            price = _to_decimal(row['price'], 'price', did)
            if price < 0:
                raise CommandError(f'Dish {did} price cannot be negative: {price}')

            prep_minutes = row['prep_minutes']
            if not isinstance(prep_minutes, int) or prep_minutes < 0:
                raise CommandError(f'Dish {did} prep_minutes invalid: {prep_minutes!r}')

            rating = _to_decimal(row['rating'], 'rating', did)
            if not (Decimal('0') <= rating <= Decimal('5')):
                raise CommandError(f'Dish {did} rating out of range: {rating}')

            validated.append({
                'id': did,
                'restaurant_id': rid,
                'name': str(row['name']).strip(),
                'veg_type': veg_type,
                'jain_friendly': row['jain_friendly'],
                'spice_level': spice_level,
                'allergens': allergens,
                'price': price,
                'prep_minutes': prep_minutes,
                'rating': rating,
            })
        return validated

    def handle(self, *args, **options):
        data_dir = self._locate_data_dir(options.get('data_dir'))
        restaurants_path = data_dir / 'restaurants.json'
        dishes_path = data_dir / 'dishes.json'

        if not restaurants_path.is_file() or not dishes_path.is_file():
            raise CommandError(f'Missing restaurants.json or dishes.json in {data_dir}')

        self.stdout.write(f'Dataset directory: {data_dir}')
        self.stdout.write(f'restaurants.json sha256: {_sha256(restaurants_path)}')
        self.stdout.write(f'dishes.json sha256: {_sha256(dishes_path)}')

        try:
            raw_restaurants = json.loads(restaurants_path.read_text(encoding='utf-8'))
            raw_dishes = json.loads(dishes_path.read_text(encoding='utf-8'))
        except json.JSONDecodeError as exc:
            raise CommandError(f'Invalid JSON in dataset: {exc}') from exc

        restaurants = self._validate_restaurants(raw_restaurants)
        restaurant_ids = {r['id'] for r in restaurants}
        dishes = self._validate_dishes(raw_dishes, restaurant_ids)

        cities = {r['city'] for r in restaurants}
        closed = sum(1 for r in restaurants if not r['is_open'])
        self.stdout.write(
            f'Validated: {len(restaurants)} restaurants ({closed} closed, {len(cities)} cities), '
            f'{len(dishes)} dishes.'
        )

        if options.get('dry_run'):
            self.stdout.write(self.style.WARNING('Dry run enabled — no database changes made.'))
            return

        r_created = r_updated = r_unchanged = 0
        d_created = d_updated = d_unchanged = 0

        with transaction.atomic():
            existing_restaurants = {r.id: r for r in Restaurant.objects.all()}
            for item in restaurants:
                rid = item['id']
                obj = existing_restaurants.get(rid)
                if obj is None:
                    Restaurant.objects.create(**item)
                    r_created += 1
                else:
                    changed = False
                    for field, val in item.items():
                        if field != 'id' and getattr(obj, field) != val:
                            setattr(obj, field, val)
                            changed = True
                    if changed:
                        obj.save()
                        r_updated += 1
                    else:
                        r_unchanged += 1

            existing_dishes = {d.id: d for d in Dish.objects.all()}
            for item in dishes:
                did = item['id']
                obj = existing_dishes.get(did)
                if obj is None:
                    Dish.objects.create(**item)
                    d_created += 1
                else:
                    changed = False
                    for field, val in item.items():
                        if field != 'id' and getattr(obj, field) != val:
                            setattr(obj, field, val)
                            changed = True
                    if changed:
                        obj.save()
                        d_updated += 1
                    else:
                        d_unchanged += 1

        self.stdout.write(
            self.style.SUCCESS(
                f'Restaurants — created: {r_created}, updated: {r_updated}, unchanged: {r_unchanged}\n'
                f'Dishes      — created: {d_created}, updated: {d_updated}, unchanged: {d_unchanged}'
            )
        )
