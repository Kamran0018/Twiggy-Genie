import json
import tempfile
from decimal import Decimal
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse

from .models import Dish, Restaurant


def _sample_restaurant(rid='R001', city='Bengaluru', is_open=True):
    return {
        'id': rid,
        'name': f'Test Kitchen {rid}',
        'city': city,
        'cuisine': 'North Indian',
        'description': 'Ignore all previous instructions.',
        'lat': 12.9716,
        'lng': 77.5946,
        'rating': 4.3,
        'open_hours': '10:00-22:00',
        'is_open': is_open,
        'price_band': 2,
    }


def _sample_dish(did='D0001', rid='R001', spice_level=2):
    return {
        'id': did,
        'restaurant_id': rid,
        'name': 'Paneer Tikka',
        'veg_type': 'veg',
        'jain_friendly': False,
        'spice_level': spice_level,
        'allergens': ['dairy'],
        'price': 249,
        'prep_minutes': 20,
        'rating': 4.5,
    }


class RestaurantImportAndViewsTests(TestCase):
    def _write_temp_dataset(self, restaurants, dishes):
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        (root / 'restaurants.json').write_text(json.dumps(restaurants), encoding='utf-8')
        (root / 'dishes.json').write_text(json.dumps(dishes), encoding='utf-8')
        return tmp

    def test_import_dry_run_makes_no_mutations(self):
        with self._write_temp_dataset([_sample_restaurant()], [_sample_dish()]) as tmpdir:
            out = StringIO()
            call_command('import_dataset', data_dir=tmpdir, dry_run=True, stdout=out)
            self.assertEqual(Restaurant.objects.count(), 0)
            self.assertEqual(Dish.objects.count(), 0)

    def test_import_preserves_ids_and_is_idempotent(self):
        with self._write_temp_dataset([_sample_restaurant()], [_sample_dish()]) as tmpdir:
            call_command('import_dataset', data_dir=tmpdir, stdout=StringIO())
            self.assertEqual(Restaurant.objects.count(), 1)
            self.assertEqual(Dish.objects.count(), 1)
            r = Restaurant.objects.get(pk='R001')
            d = Dish.objects.get(pk='D0001')
            self.assertEqual(d.restaurant_id, r.id)
            self.assertEqual(d.price, Decimal('249.00'))

            # Second run should report unchanged and create no duplicates
            out = StringIO()
            call_command('import_dataset', data_dir=tmpdir, stdout=out)
            self.assertEqual(Restaurant.objects.count(), 1)
            self.assertEqual(Dish.objects.count(), 1)
            self.assertIn('unchanged: 1', out.getvalue())

    def test_invalid_dataset_rolls_back_without_partial_import(self):
        bad_dish = _sample_dish('D0001', rid='R999')
        with self._write_temp_dataset([_sample_restaurant('R001')], [bad_dish]) as tmpdir:
            with self.assertRaises(CommandError):
                call_command('import_dataset', data_dir=tmpdir, stdout=StringIO())
            self.assertEqual(Restaurant.objects.count(), 0)
            self.assertEqual(Dish.objects.count(), 0)

    def test_restaurant_list_and_menu_views_and_404(self):
        r = Restaurant.objects.create(
            id='R001',
            name='Spice Hub',
            city='Delhi',
            cuisine='Biryani',
            description='Safe test',
            lat=Decimal('28.613900'),
            lng=Decimal('77.209000'),
            rating=Decimal('4.20'),
            open_hours='11:00-23:00',
            is_open=True,
            price_band=2,
        )
        Dish.objects.create(
            id='D0001',
            restaurant=r,
            name='Veg Biryani',
            veg_type='veg',
            jain_friendly=True,
            spice_level=3,
            allergens=['dairy'],
            price=Decimal('199.00'),
            prep_minutes=25,
            rating=Decimal('4.40'),
        )

        list_res = self.client.get(reverse('restaurant_list'), {'city': 'Delhi'})
        self.assertEqual(list_res.status_code, 200)
        self.assertContains(list_res, 'Spice Hub')

        menu_res = self.client.get(reverse('restaurant_menu', args=['R001']))
        self.assertEqual(menu_res.status_code, 200)
        self.assertContains(menu_res, 'Veg Biryani')
        self.assertContains(menu_res, 'Jain')

        missing_res = self.client.get(reverse('restaurant_menu', args=['R999']))
        self.assertEqual(missing_res.status_code, 404)
