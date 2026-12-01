"""途中保存の回帰確認。DB連携試験は専用PostgreSQL DBを指定して手動実行する。"""
import importlib.util
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch
import uuid
from datetime import date

from flask import Flask, template_rendered
from sqlalchemy import event, inspect, text
from alembic.migration import MigrationContext
from alembic.operations import Operations

TEST_DATABASE_URI = os.environ.get('TOURING_TEST_DATABASE_URI') or os.environ.get('LAP_IMPORT_TEST_DATABASE_URI')
if TEST_DATABASE_URI:
    os.environ['DATABASE_URI'] = TEST_DATABASE_URI

from motopuppu import create_app, db, limiter
from motopuppu.forms import TouringLogForm
from motopuppu.models import User, Motorcycle, TouringLog, TouringSpot, TouringScrapbookEntry


class TouringFormTests(unittest.TestCase):
    def test_invalid_child_data_is_rejected(self):
        app = Flask(__name__)
        app.config.update(SECRET_KEY='test', WTF_CSRF_ENABLED=False)
        cases = [
            ('spots_data', '{'), ('spots_data', '{}'), ('spots_data', '[null]'),
            ('spots_data', '[{"spot_name": 123}]'),
            ('spots_data', json.dumps([{'spot_name': 'x' * 151}])),
            ('spots_data', '[{"memo": "名前を後から入力"}]'),
            ('scrapbook_note_ids', 'null'), ('scrapbook_note_ids', '[123]'),
            ('scrapbook_note_ids', '[""]'),
            ('scrapbook_note_ids', json.dumps(['x' * 33])),
        ]
        for field, value in cases:
            with self.subTest(field=field, value=value), app.test_request_context(method='POST', data={
                'title': '途中保存', 'touring_date': '2026-12-01', field: value,
            }):
                form = TouringLogForm()
                self.assertFalse(form.validate())
                self.assertTrue(getattr(form, field).errors)


@unittest.skipUnless(TEST_DATABASE_URI, '専用のPostgreSQLテストDBが未指定')
class TouringDraftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
        limiter.enabled = False
        with cls.app.app_context():
            db.create_all()

    def setUp(self):
        with self.app.app_context():
            owner = User(misskey_user_id=uuid.uuid4().hex, completed_tutorials={'initial_setup': True},
                         dashboard_layout=[])
            other = User(misskey_user_id=uuid.uuid4().hex)
            db.session.add_all([owner, other])
            db.session.flush()
            bike = Motorcycle(user_id=owner.id, name='途中保存のバイク')
            db.session.add(bike)
            db.session.commit()
            self.owner_id, self.other_id, self.bike_id = owner.id, other.id, bike.id
        self.client = self.client_for(self.owner_id)

    def tearDown(self):
        with self.app.app_context():
            for log in TouringLog.query.filter(TouringLog.user_id.in_([self.owner_id, self.other_id])).all():
                db.session.delete(log)
            db.session.flush()
            for user_id in (self.owner_id, self.other_id):
                db.session.delete(db.session.get(User, user_id))
            db.session.commit()

    def client_for(self, user_id):
        client = self.app.test_client()
        if user_id is not None:
            with client.session_transaction() as state:
                state['_user_id'] = str(user_id)
                state['_fresh'] = True
        return client

    def payload(self, **overrides):
        data = {
            'title': '休憩中のツーリング', 'touring_date': '2026-12-01', 'memo': 'ここまでの思い出',
            'spots_data': json.dumps([
                {'spot_name': '道の駅', 'memo': '休憩', 'photo_link_url': 'https://example.com/photo'},
                {'spot_name': '展望台'},
            ]),
            'scrapbook_note_ids': '["note-b", "note-a", "note-b"]',
            'save_draft': '途中保存する',
        }
        data.update(overrides)
        return data

    def create_draft(self, **overrides):
        response = self.client.post(f'/touring/{self.bike_id}/create', data=self.payload(**overrides))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.location.endswith('/dashboard'))
        with self.app.app_context():
            return TouringLog.query.filter_by(user_id=self.owner_id).order_by(TouringLog.id.desc()).first().id

    def test_save_resume_complete_and_reopen_in_both_uis(self):
        for beta in (False, True):
            with self.subTest(beta=beta):
                with self.app.app_context():
                    db.session.get(User, self.owner_id).use_beta_ui = beta
                    db.session.commit()
                log_id = self.create_draft()
                edit_url = f'/touring/{log_id}/edit'
                response = self.client.get(edit_url)
                self.assertEqual(response.status_code, 200)
                html = response.get_data(as_text=True)
                self.assertIn('name="save_draft"', html)
                self.assertIn('記録を完了する', html)
                self.assertIn('記録途中', html)
                with self.app.app_context():
                    log = db.session.get(TouringLog, log_id)
                    self.assertTrue(log.is_draft)
                    self.assertEqual([spot.spot_name for spot in log.spots], ['道の駅', '展望台'])
                    self.assertEqual([spot.order for spot in log.spots], [0, 1])
                    self.assertEqual({entry.misskey_note_id for entry in log.scrapbook_entries}, {'note-a', 'note-b'})
                updated = self.payload(memo='追記したメモ',
                                       spots_data='[{"spot_name": "展望台"}, {"spot_name": "道の駅"}]',
                                       scrapbook_note_ids='["note-c"]')
                self.assertEqual(self.client.post(edit_url, data=updated).status_code, 302)
                restored = {}

                def capture(sender, template, context, **extra):
                    form = context['form']
                    restored.update(memo=form.memo.data, spots=json.loads(form.spots_data.data),
                                    notes=json.loads(form.scrapbook_note_ids.data))

                with template_rendered.connected_to(capture, self.app):
                    self.assertEqual(self.client.get(edit_url).status_code, 200)
                self.assertEqual(restored['memo'], '追記したメモ')
                self.assertEqual([spot['spot_name'] for spot in restored['spots']], ['展望台', '道の駅'])
                self.assertEqual(restored['notes'], ['note-c'])
                response = self.client.post(edit_url, data=dict(updated, save_draft='', submit='記録を完了する'))
                self.assertTrue(response.location.endswith(f'/touring/{log_id}/detail'))
                self.assertNotIn('pending-touring-title', self.client.get('/dashboard').get_data(as_text=True))
                self.assertEqual(self.client.get(response.location).status_code, 200)
                with self.app.app_context():
                    self.assertFalse(db.session.get(TouringLog, log_id).is_draft)
                self.assertEqual(self.client.get(f'/touring/{self.bike_id}').status_code, 200)
                self.assertEqual(self.client.post(edit_url, data=self.payload()).status_code, 302)
                self.assertIn(f'href="{edit_url}"', self.client.get('/dashboard').get_data(as_text=True))
                self.client.post(f'/touring/{log_id}/delete')

    def test_minimal_draft_and_explicit_completion(self):
        log_id = self.create_draft(memo='', spots_data='', scrapbook_note_ids='')
        with self.app.app_context():
            log = db.session.get(TouringLog, log_id)
            self.assertEqual(log.spots, [])
            self.assertEqual(log.scrapbook_entries, [])
        # ボタン情報のない更新でも、既存の途中保存状態を勝手に完了しない。
        self.client.post(f'/touring/{log_id}/edit', data=self.payload(save_draft=''))
        with self.app.app_context():
            self.assertTrue(db.session.get(TouringLog, log_id).is_draft)
        response = self.client.post(f'/touring/{self.bike_id}/create', data=self.payload(title=''))
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            self.assertEqual(TouringLog.query.filter_by(user_id=self.owner_id).count(), 1)

    def test_all_dashboard_modes_show_all_drafts_regardless_of_filters_and_layout(self):
        ids = [self.create_draft(title=f'記録途中{i}') for i in range(7)]
        with self.app.app_context():
            # アーカイブ済みの車両に属していても再開できる。
            db.session.get(Motorcycle, self.bike_id).is_archived = True
            db.session.add(TouringLog(user_id=self.owner_id, motorcycle_id=self.bike_id,
                                     title='完了した記録', touring_date=date(2026, 12, 1)))
            db.session.commit()
        for beta, url in ((False, '/dashboard'), (True, '/dashboard'), (False, '/dashboard/lite')):
            with self.subTest(beta=beta, url=url):
                with self.app.app_context():
                    db.session.get(User, self.owner_id).use_beta_ui = beta
                    db.session.commit()
                response = self.client.get(url, query_string={'period': 'custom', 'start_date': '2000-01-01',
                                                              'end_date': '2000-01-02', 'timeline_vehicle_id': '99999'})
                self.assertEqual(response.status_code, 200)
                html = response.get_data(as_text=True)
                for log_id in ids:
                    self.assertIn(f'href="/touring/{log_id}/edit"', html)
                self.assertNotIn('完了した記録', html)
        with self.app.app_context():
            db.session.get(User, self.owner_id).use_lite_dashboard = True
            db.session.commit()
        self.assertIn('pending-touring-title', self.client.get('/dashboard', follow_redirects=True).get_data(as_text=True))

    def test_ownership_and_login_are_required(self):
        log_id = self.create_draft()
        other = self.client_for(self.other_id)
        self.assertNotIn('休憩中のツーリング', other.get('/dashboard/lite').get_data(as_text=True))
        for path in (f'/touring/{log_id}/edit', f'/touring/{log_id}/detail', f'/touring/{self.bike_id}'):
            self.assertEqual(other.get(path).status_code, 404)
        for path in (f'/touring/{log_id}/edit', f'/touring/{log_id}/delete', f'/touring/{self.bike_id}/create'):
            self.assertEqual(other.post(path, data=self.payload()).status_code, 404)
        self.assertEqual(self.client_for(None).get('/dashboard').status_code, 302)

    def test_invalid_payload_preserves_the_previous_save(self):
        log_id = self.create_draft()
        for field in ('spots_data', 'scrapbook_note_ids'):
            response = self.client.post(f'/touring/{log_id}/edit', data=self.payload(
                title='保存されない変更', save_draft='', submit='記録を完了する', **{field: '{'}))
            self.assertEqual(response.status_code, 200)
            self.assertIn('読み取れませんでした', response.get_data(as_text=True))
            with self.app.app_context():
                log = db.session.get(TouringLog, log_id)
                self.assertEqual(log.title, '休憩中のツーリング')
                self.assertTrue(log.is_draft)
                self.assertEqual(len(log.spots), 2)
                self.assertEqual(len(log.scrapbook_entries), 2)

    def test_failed_edit_and_create_roll_back_the_entire_save(self):
        log_id = self.create_draft()

        def fail_insert(*args):
            raise RuntimeError('保存失敗の再現')

        event.listen(TouringScrapbookEntry, 'before_insert', fail_insert)
        try:
            for url in (f'/touring/{log_id}/edit', f'/touring/{self.bike_id}/create'):
                with patch.object(self.app.logger, 'error'):
                    response = self.client.post(url, data=self.payload(
                        title='保存されない変更', save_draft='', submit='記録を完了する',
                        spots_data='[{"spot_name": "上書きされない"}]'))
                self.assertEqual(response.status_code, 200)
        finally:
            event.remove(TouringScrapbookEntry, 'before_insert', fail_insert)
        with self.app.app_context():
            self.assertEqual(TouringLog.query.filter_by(user_id=self.owner_id).count(), 1)
            log = db.session.get(TouringLog, log_id)
            self.assertEqual(log.title, '休憩中のツーリング')
            self.assertTrue(log.is_draft)
            self.assertEqual([spot.spot_name for spot in log.spots], ['道の駅', '展望台'])
            self.assertEqual({entry.misskey_note_id for entry in log.scrapbook_entries}, {'note-a', 'note-b'})

    def test_migration_keeps_existing_logs_complete_and_can_be_reversed(self):
        path = Path(__file__).resolve().parents[1] / 'migrations/versions/1d8b6f02a4c9_add_touring_log_draft_state.py'
        spec = importlib.util.spec_from_file_location('touring_draft_migration', path)
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        schema = 'touring_test_' + uuid.uuid4().hex
        with self.app.app_context(), db.engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA {schema}'))
            connection.execute(text(f'SET LOCAL search_path TO {schema}'))
            connection.execute(text('CREATE TABLE touring_logs (id INTEGER PRIMARY KEY, user_id INTEGER, updated_at TIMESTAMP)'))
            connection.execute(text('INSERT INTO touring_logs (id, user_id) VALUES (1, 1)'))
            try:
                with Operations.context(MigrationContext.configure(connection)):
                    migration.upgrade()
                    self.assertFalse(connection.execute(text('SELECT is_draft FROM touring_logs WHERE id=1')).scalar_one())
                    connection.execute(text('INSERT INTO touring_logs (id, user_id) VALUES (2, 1)'))
                    self.assertFalse(connection.execute(text('SELECT is_draft FROM touring_logs WHERE id=2')).scalar_one())
                    self.assertIn('ix_touring_logs_user_draft_updated',
                                  [index['name'] for index in inspect(connection).get_indexes('touring_logs', schema=schema)])
                    migration.downgrade()
                    self.assertNotIn('is_draft', [column['name'] for column in inspect(connection).get_columns('touring_logs', schema=schema)])
            finally:
                connection.execute(text('SET LOCAL search_path TO public'))
                connection.execute(text(f'DROP SCHEMA {schema} CASCADE'))


if __name__ == '__main__':
    unittest.main()
