"""Scans, damage reviews and deletions reach the activity log for signed-in users."""
import unittest
from unittest.mock import patch

from flask import Flask, jsonify

from auth_routes import auth_bp
from scan_activity import describe_scan, scan_activity_bp

USER = {'id': 2, 'full_name': 'Uma User', 'email': 'uma@example.com', 'role': 'user',
        'email_verified': True, 'must_change_password': False}
RESULT = {'fabric_type': 'cotton', 'fabric_confidence': 91.23, 'fabric_model': 'MobileNetV2',
          'fabric': {'review_required': False}, 'damages': [{}, {}]}


class ScanActivityTests(unittest.TestCase):
    def setUp(self):
        self.answer = (RESULT, 200)
        app = Flask(__name__)
        app.register_blueprint(auth_bp)
        app.register_blueprint(scan_activity_bp)
        for path in ('/predict/hybrid', '/analyze', '/review-damage', '/quality'):
            app.add_url_rule(path, path, lambda: (jsonify(self.answer[0]), self.answer[1]), methods=['POST'])
        self.client = app.test_client()

    def post(self, path, user=USER, signed_in=True, lookup_error=None, **kwargs):
        headers = {'Authorization': 'Bearer tok'} if signed_in else {}
        with patch('auth_routes._lookup_auth_user', return_value=(user, 'tok'), side_effect=lookup_error) as lookup, \
                patch('scan_activity.log_activity') as record:
            response = self.client.post(path, headers=headers, **kwargs)
        self.lookups = lookup.call_count
        return response, record

    def test_scan_is_logged_with_its_result(self):
        for path in ('/predict/hybrid', '/analyze'):
            response, record = self.post(path)
            self.assertEqual(response.get_json(), RESULT)
            record.assert_called_once_with(
                USER, 'scan_garment', 'Scanning',
                'Identified cotton (91.2%) with MobileNetV2; 2 possible damage findings.', 'success')

    def test_rejected_scan_is_logged_as_failed(self):
        self.answer = ({'error': 'Retake the photo.'}, 422)
        response, record = self.post('/predict/hybrid')
        self.assertEqual(response.status_code, 422)
        self.assertEqual(record.call_args.args[3:], ('Retake the photo.', 'failed'))

    def test_unconfirmed_fabric_is_not_reported_as_identified(self):
        self.assertEqual(describe_scan({**RESULT, 'fabric': {'review_required': True}, 'damages': [{}]}),
                         'Fabric not confirmed; best guess cotton (91.2%) with MobileNetV2; 1 possible damage finding.')
        self.assertTrue(describe_scan({'fabric_type': 'uncertain'}).startswith('Could not identify the fabric;'))

    def test_damage_review_counts_decisions(self):
        _, record = self.post('/review-damage', json={'fabric_type': 'silk', 'findings': [
            {'confirmed': True}, {'confirmed': False}, {'confirmed': None}]})
        self.assertEqual(record.call_args.args[1:4], (
            'review_damage', 'Scanning', 'Reviewed damage on a silk garment: 1 confirmed, 1 dismissed.'))

    def test_signed_out_and_quality_checks_are_not_logged(self):
        self.post('/predict/hybrid', signed_in=False)[1].assert_not_called()
        self.post('/predict/hybrid', user=None)[1].assert_not_called()
        self.post('/quality')[1].assert_not_called()

    def test_database_down_still_answers_without_a_second_lookup(self):
        response, record = self.post('/predict/hybrid', lookup_error=RuntimeError('down'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.lookups, 1)
        record.assert_not_called()

    def test_unexpected_result_never_breaks_the_scan(self):
        self.answer = (['odd'], 200)
        self.assertEqual(self.post('/predict/hybrid')[0].status_code, 200)

    def test_deletions(self):
        _, record = self.post('/scans/deleted', json={'count': 1, 'fabric_type': 'cotton'})
        record.assert_called_once_with(USER, 'delete_scan', 'Scanning',
                                       'Deleted a saved cotton scan from their device.')
        _, record = self.post('/scans/deleted', json={'count': 4, 'cleared': True})
        record.assert_called_once_with(USER, 'clear_scan_history', 'Scanning',
                                       'Cleared the scan history on their device (4 scans).')

    def test_bad_or_signed_out_deletions_are_refused(self):
        for body in ({}, {'count': 0}, {'count': True}, {'count': '2'}, {'count': 1, 'fabric_type': 'x' * 41}, []):
            response, record = self.post('/scans/deleted', json=body)
            self.assertEqual(response.status_code, 400, body)
            record.assert_not_called()
        self.assertEqual(self.post('/scans/deleted', user=None, json={'count': 1})[0].status_code, 401)


if __name__ == '__main__':
    unittest.main()
