"""Offline checks: no API calls and no changes to the real ski database."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from ski_poc.backend import config, database
from ski_poc.backend.main import app
from ski_poc.backend.mcp_server import list_lost_skis


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = patch.object(config, 'DB_PATH', Path(self.tmp.name) / 'test.sqlite3')
        self.path.start()
        self.client = TestClient(app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.path.stop()
        self.tmp.cleanup()

    FINDER = {'full_name': 'Jane Example', 'phone': '555-0000', 'email': 'jane@example.com', 'lift_ticket': 'AB12'}

    def add_lost(self, name='Blue skis', item_type='ski'):
        result = self.client.post('/api/inventory', json={'items': [
            {'item_type': item_type, 'name': name, 'description': name + ' with black bindings'}]})
        self.assertEqual(result.status_code, 200)
        return next(item for item in database.list_public() if item['name'] == name)

    def release(self, ski_id, finder=None):
        proposal = database.make_proposal('update', ski_id, {'status': 'found'})
        response = self.client.post('/api/proposals/' + proposal['proposal_id'] + '/confirm',
                                    json={'finder': finder or self.FINDER})
        self.assertEqual(response.status_code, 200)

    def test_intake_is_always_lost_and_supports_three_gear_types(self):
        bad_type = self.client.post('/api/inventory', json={'items': [
            {'item_type': 'helmet', 'name': 'Helmet', 'description': 'Black'}]})
        self.assertEqual(bad_type.status_code, 422)
        # A status or pickup sent with intake is ignored: new gear is always held as lost.
        result = self.client.post('/api/inventory', json={'items': [
            {'item_type': 'snowboard', 'name': 'Green board', 'description': 'Green', 'status': 'found', 'finder': self.FINDER},
            {'item_type': 'poles', 'name': 'Red poles', 'description': 'Red pair'}]})
        self.assertEqual(result.status_code, 200)
        items = database.list_private()
        self.assertEqual({i['item_type'] for i in items}, {'snowboard', 'poles'})
        self.assertTrue(all(i['status'] == 'lost' and i['finder_name'] is None for i in items))

    def test_agent_add_is_always_lost(self):
        proposal = database.make_proposal('add', None, {'item_type': 'poles', 'name': 'Poles', 'description': 'Silver',
                                                        'status': 'found'})
        self.assertFalse(proposal['requires_finder'])
        self.assertEqual(self.client.post('/api/proposals/' + proposal['proposal_id'] + '/confirm', json={}).status_code, 200)
        self.assertEqual(database.list_public()[0]['status'], 'lost')

    def test_mcp_shows_only_lost_gear_without_pickups(self):
        self.release(self.add_lost('Red skis')['id'])
        self.add_lost('Blue board', 'snowboard')
        public = list_lost_skis()['items']
        self.assertEqual([item['name'] for item in public], ['Blue board'])
        self.assertEqual(set(public[0]), {'item_type', 'name', 'description', 'logged_at'})
        for private in ('Red skis', 'Jane Example', '555-0000', 'jane@example.com', 'AB12'):
            self.assertNotIn(private, str(public))

    def test_staff_records_keep_who_picked_up_an_item(self):
        ski = self.add_lost('Red skis')
        self.release(ski['id'])
        self.assertEqual(database.list_private()[0]['finder_name'], 'Jane Example')
        events = database.history(ski['id'])
        self.assertEqual(events[-1]['details']['pickup']['full_name'], 'Jane Example')

    def test_proposal_requires_confirmation_and_is_idempotent(self):
        ski = self.add_lost()
        proposal = database.make_proposal('update', ski['id'], {'status': 'found'})
        self.assertEqual(database.list_public()[0]['status'], 'lost')
        url = '/api/proposals/' + proposal['proposal_id'] + '/confirm'
        self.assertEqual(self.client.post(url, json={}).status_code, 409)
        finder = {'full_name': 'A Person', 'phone': '123', 'email': 'a@example.com', 'lift_ticket': 'T1'}
        self.assertEqual(self.client.post(url, json={'finder': finder}).json()['status'], 'applied')
        self.assertEqual(self.client.post(url, json={'finder': finder}).json()['status'], 'already_applied')
        self.assertEqual(database.list_private()[0]['finder_name'], 'A Person')
        self.assertNotIn('finder_name', database.list_public()[0])

    def test_stale_update_cannot_overwrite_newer_one(self):
        ski = self.add_lost()
        first = database.make_proposal('update', ski['id'], {'name': 'First'})
        stale = database.make_proposal('update', ski['id'], {'name': 'Stale'})
        self.assertEqual(self.client.post('/api/proposals/' + first['proposal_id'] + '/confirm', json={}).status_code, 200)
        self.assertEqual(self.client.post('/api/proposals/' + stale['proposal_id'] + '/confirm', json={}).status_code, 409)
        self.assertEqual(database.list_public()[0]['name'], 'First')

    def test_return_to_lost_keeps_pickup_in_history(self):
        ski = self.add_lost()
        finder = {'full_name': 'A Person', 'phone': '123', 'email': 'a@example.com', 'lift_ticket': 'T1'}
        found = database.make_proposal('update', ski['id'], {'status': 'found'})
        self.client.post('/api/proposals/' + found['proposal_id'] + '/confirm', json={'finder': finder})
        self.assertIsNotNone(database.list_public()[0]['released_at'])
        lost = database.make_proposal('update', ski['id'], {'status': 'lost'})
        self.client.post('/api/proposals/' + lost['proposal_id'] + '/confirm', json={})
        current = database.list_private()[0]
        self.assertIsNone(current['finder_name'])
        self.assertIsNone(current['released_at'])
        events = self.client.get('/api/skis/' + ski['id'] + '/history').json()['events']
        self.assertEqual([e['event'] for e in events], ['created', 'released', 'returned_to_lost'])
        self.assertEqual(events[1]['details']['pickup']['full_name'], 'A Person')
        self.assertTrue(all(e['at'] for e in events))

    def test_pickup_details_are_not_stored_on_a_lost_ski(self):
        proposal = database.make_proposal('add', None, {'item_type': 'ski', 'name': 'Red', 'description': 'Red pair'})
        finder = {'full_name': 'A Person', 'phone': '123', 'email': 'a@example.com', 'lift_ticket': 'T1'}
        self.client.post('/api/proposals/' + proposal['proposal_id'] + '/confirm', json={'finder': finder})
        self.assertIsNone(database.list_private()[0]['finder_name'])

    def test_bad_upload_does_not_call_model(self):
        response = self.client.post('/api/scan', files={'file': ('fake.jpg', b'not an image', 'image/jpeg')})
        self.assertEqual(response.status_code, 400)

if __name__ == '__main__':
    unittest.main()
