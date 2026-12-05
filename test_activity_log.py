"""Roles and the activity log: who may read it, what gets recorded, and that failures stay quiet."""
import unittest
from unittest.mock import MagicMock, patch

from flask import Flask
from werkzeug.security import generate_password_hash

from activity_log import log_activity
from admin_routes import admin_bp
from auth_routes import _user_row_to_dict, auth_bp

ADMIN = {'id': 1, 'full_name': 'Ada Admin', 'email': 'ada@example.com', 'phone': '', 'location': '',
         'created_at': 1, 'role': 'admin'}
MEMBER = {**ADMIN, 'id': 2, 'full_name': 'Uma User', 'email': 'uma@example.com', 'role': 'user'}


def fake_connection(fetchone=(), fetchall=()):
    """A get_connection() stand-in whose cursor returns the given rows in order."""
    cursor = MagicMock()
    cursor.fetchone.side_effect = list(fetchone)
    cursor.fetchall.side_effect = list(fetchall)
    conn = MagicMock()
    conn.cursor.return_value = cursor
    manager = MagicMock()
    manager.__enter__.return_value = conn
    return manager, cursor


class RoleTests(unittest.TestCase):
    def test_role_defaults_to_user_for_old_rows(self):
        self.assertEqual(_user_row_to_dict((1, 'A', 'a@x', '', '', 1))['role'], 'user')
        self.assertEqual(_user_row_to_dict((1, 'A', 'a@x', '', '', 1, None))['role'], 'user')
        self.assertEqual(_user_row_to_dict((1, 'A', 'a@x', '', '', 1, 'admin'))['role'], 'admin')


class LogActivityTests(unittest.TestCase):
    def test_records_user_snapshot(self):
        manager, cursor = fake_connection()
        app = Flask(__name__)
        with patch('activity_log.get_connection', return_value=manager), \
                app.test_request_context(headers={'X-Forwarded-For': '203.0.113.9, 10.0.0.1'}):
            log_activity(MEMBER, 'login', 'Authentication', 'Signed in.')
        params = cursor.execute.call_args.args[1]
        self.assertEqual(params[:8], (2, 'Uma User', 'uma@example.com', 'user', 'login',
                                      'Authentication', 'Signed in.', 'success'))
        self.assertEqual(params[8], '203.0.113.9')

    def test_anonymous_attempt_keeps_the_email(self):
        manager, cursor = fake_connection()
        with patch('activity_log.get_connection', return_value=manager):
            log_activity(None, 'login', 'Authentication', 'Unknown email.', 'failed', email='x@example.com')
        params = cursor.execute.call_args.args[1]
        self.assertEqual((params[0], params[2], params[3], params[7]), (None, 'x@example.com', '', 'failed'))

    def test_database_failure_does_not_raise(self):
        with patch('activity_log.get_connection', side_effect=RuntimeError('down')):
            log_activity(MEMBER, 'login', 'Authentication')


class LoginLoggingTests(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.register_blueprint(auth_bp)
        self.client = app.test_client()
        row = (2, 'Uma User', 'uma@example.com', '', '', 1, 'user', True, False,
               generate_password_hash('right'), None)
        self.manager, _ = fake_connection(fetchone=[row])

    def login(self, password):
        with patch('auth_routes.get_connection', return_value=self.manager), \
                patch('auth_routes._create_token', return_value='tok'), \
                patch('auth_routes.log_activity') as record:
            response = self.client.post('/auth/login', json={'email': 'uma@example.com', 'password': password})
        return response, record

    def test_successful_login_returns_role_and_is_logged(self):
        response, record = self.login('right')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['user']['role'], 'user')
        self.assertEqual(record.call_args.args[1], 'login')
        self.assertEqual(len(record.call_args.args), 4)  # no status argument: success is the default

    def test_wrong_password_is_logged_as_failed(self):
        response, record = self.login('wrong')
        self.assertEqual(response.status_code, 401)
        self.assertEqual(record.call_args.args[4], 'failed')


class AdminLogAccessTests(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.register_blueprint(admin_bp)
        self.client = app.test_client()

    def get(self, user, query=''):
        manager, cursor = fake_connection(
            fetchone=[(1,)],
            fetchall=[[(5, 2, 'Uma User', 'uma@example.com', 'user', 'login', 'Authentication',
                        'Signed in.', 'success', '', 1700)], [('login',)], [('Authentication',)]])
        with patch('auth_routes._auth_user', return_value=(user, 'tok')), \
                patch('admin_routes.get_connection', return_value=manager):
            response = self.client.get('/admin/activity-logs' + query)
        return response, cursor

    def test_signed_out_is_refused(self):
        response, _ = self.get(None)
        self.assertEqual(response.status_code, 401)

    def test_regular_user_is_refused(self):
        response, cursor = self.get(MEMBER)
        self.assertEqual(response.status_code, 403)
        cursor.execute.assert_not_called()

    def test_admin_gets_logs_and_filter_options(self):
        response, _ = self.get(ADMIN)
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual(body['total'], 1)
        self.assertEqual(body['logs'][0]['user_name'], 'Uma User')
        self.assertEqual(body['actions'], ['login'])
        self.assertEqual(body['modules'], ['Authentication'])

    def test_filters_are_bound_parameters(self):
        response, cursor = self.get(ADMIN, "?q=O'Brien&module=Account&status=failed&from=10&limit=999")
        self.assertEqual(response.status_code, 200)
        sql, params = cursor.execute.call_args_list[1].args
        self.assertNotIn("O'Brien", sql)
        self.assertIn("%o'brien%", params)
        self.assertEqual(params[-2:], (200, 0))  # limit capped at 200
        self.assertIn('Account', params)
        self.assertIn(10, params)

    def test_bad_number_is_a_validation_error(self):
        response, _ = self.get(ADMIN, '?from=yesterday')
        self.assertEqual(response.status_code, 400)


if __name__ == '__main__':
    unittest.main()
