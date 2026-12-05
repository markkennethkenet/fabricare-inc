"""Notifications: who hears about which activity, ownership checks, tickets, the stream and the cron job."""
import unittest
from unittest.mock import MagicMock, call, patch

from flask import Flask

import notifications
from notifications import notifications_bp

USER = {'id': 2, 'full_name': 'Uma User', 'email': 'uma@example.com', 'role': 'user'}


def fake_connection(fetchone=(), fetchall=(), rowcount=1):
    cursor = MagicMock()
    cursor.fetchone.side_effect = list(fetchone)
    cursor.fetchall.side_effect = list(fetchall)
    cursor.rowcount = rowcount
    conn = MagicMock()
    conn.cursor.return_value = cursor
    manager = MagicMock()
    manager.__enter__.return_value = conn
    return manager, cursor


class ActivityRuleTests(unittest.TestCase):
    def run_rule(self, action, status='success', user=USER, failures=1):
        with patch('notifications.create_notification') as create, \
                patch('notifications.notify_admins') as admins, \
                patch('notifications._recent_failed_sign_ins', return_value=failures):
            notifications.notify_for_activity(41, user, action, status)
        return create, admins

    def test_registration_welcomes_the_user_and_tells_admins(self):
        create, admins = self.run_rule('register')
        self.assertEqual(create.call_args.args[:2], (2, 'welcome'))
        self.assertEqual(create.call_args.args[4], 41)  # linked to the activity log entry
        self.assertEqual(admins.call_args.args[0], 'new_user')
        self.assertEqual(admins.call_args.kwargs['exclude'], 2)

    def test_sign_in_is_a_security_notice(self):
        create, admins = self.run_rule('login')
        self.assertEqual(create.call_args.args[2], 'New sign-in to your account')
        admins.assert_not_called()

    def test_third_failed_sign_in_alerts_admins_once(self):
        _, admins = self.run_rule('login', 'failed', failures=2)
        admins.assert_not_called()
        _, admins = self.run_rule('login', 'failed', failures=3)
        self.assertEqual(admins.call_args.args[0], 'security_alert')
        _, admins = self.run_rule('login', 'failed', failures=4)
        admins.assert_not_called()

    def test_anonymous_and_quiet_actions_notify_nobody(self):
        for user, action in ((None, 'login'), (USER, 'logout'), ({'id': None}, 'send_care_reminders')):
            with self.subTest(action=action):
                create, admins = self.run_rule(action, user=user)
                create.assert_not_called()
                admins.assert_not_called()

    def test_failures_never_raise(self):
        with patch('notifications._notify_for_activity', side_effect=RuntimeError('db down')):
            notifications.notify_for_activity(1, USER, 'login', 'success')


class ApiTests(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.register_blueprint(notifications_bp)
        self.client = app.test_client()

    def call(self, method, path, user=USER, manager=None, **kwargs):
        manager = manager or fake_connection()[0]
        with patch('auth_routes._auth_user', return_value=(user, 'tok')), \
                patch('notifications.get_connection', return_value=manager):
            return getattr(self.client, method)(path, **kwargs)

    def test_signed_out_is_refused(self):
        for method, path in (('get', '/notifications'), ('get', '/notifications/unread-count'),
                             ('patch', '/notifications/1'), ('post', '/notifications/read-all'),
                             ('post', '/notifications/stream-ticket')):
            with self.subTest(path=path):
                self.assertEqual(self.call(method, path, user=None, json={'read': True}).status_code, 401)

    def test_list_returns_rows_unread_count_and_paging(self):
        row = (9, 'security', 'New sign-in', 'Body', 41, 0, 1700, None)
        manager, cursor = fake_connection(fetchall=[[row, row]], fetchone=[(1,)])
        response = self.call('get', '/notifications?limit=1&before=20', manager=manager)
        body = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(body['notifications']), 1)
        self.assertIs(body['notifications'][0]['is_read'], False)
        self.assertTrue(body['has_more'])
        self.assertEqual(body['unread_count'], 1)
        self.assertEqual(cursor.execute.call_args_list[0].args[1], (2, 20, 2))  # owner, before, limit+1

    def test_marking_only_changes_the_owners_notification(self):
        manager, cursor = fake_connection(fetchone=[(3,)])
        response = self.call('patch', '/notifications/9', manager=manager, json={'read': False})
        self.assertEqual(response.get_json(), {'id': 9, 'is_read': False, 'unread_count': 3})
        sql, params = cursor.execute.call_args_list[0].args
        self.assertIn('user_id = %s', sql)
        self.assertEqual(params, (False, None, 9, 2))

    def test_someone_elses_notification_is_not_found(self):
        manager, _ = fake_connection(fetchone=[(0,)], rowcount=0)
        response = self.call('patch', '/notifications/9', manager=manager, json={'read': True})
        self.assertEqual(response.status_code, 404)

    def test_read_flag_must_be_boolean(self):
        response = self.call('patch', '/notifications/9', json={'read': 'yes'})
        self.assertEqual(response.status_code, 400)


class StreamTests(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.register_blueprint(notifications_bp)
        self.client = app.test_client()

    def test_ticket_round_trip_and_rejections(self):
        with patch('auth_routes._auth_user', return_value=(USER, 'tok')):
            ticket = self.client.post('/notifications/stream-ticket').get_json()['ticket']
        self.assertEqual(notifications.user_id_from_ticket(ticket), 2)
        self.assertIsNone(notifications.user_id_from_ticket(ticket + 'x'))
        self.assertIsNone(notifications.user_id_from_ticket(''))
        with patch('itsdangerous.timed.time.time', return_value=10 ** 10):
            self.assertIsNone(notifications.user_id_from_ticket(ticket))

    def test_stream_requires_a_ticket(self):
        self.assertEqual(self.client.get('/notifications/stream').status_code, 401)

    def test_stream_sends_new_notifications_and_the_unread_count(self):
        ticket = notifications._serializer().dumps({'uid': 2})
        row = {'id': 12, 'type': 'security', 'title': 'New sign-in', 'body': '', 'activity_log_id': 41,
               'is_read': False, 'created_at': 1700, 'read_at': None}
        with patch('notifications._poll', side_effect=[([row], 1), ([], 1)]) as poll, \
                patch('notifications.STREAM_SECONDS', 0), patch('notifications.time.sleep'):
            response = self.client.get(f'/notifications/stream?ticket={ticket}',
                                       headers={'Last-Event-ID': '11'})
            text = response.get_data(as_text=True)
        self.assertEqual(response.mimetype, 'text/event-stream')
        poll.assert_called_once_with(2, 11)  # resumes after the last event the client saw
        self.assertIn('id: 12\nevent: notification\ndata: {"id":12', text)
        self.assertIn('event: unread\ndata: {"unread_count":1}', text)


class CronTests(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.register_blueprint(notifications_bp)
        self.client = app.test_client()

    @patch.dict('os.environ', {'CRON_SECRET': 'cron-secret'})
    def test_cron_needs_the_secret(self):
        with patch('notifications.send_care_reminders', return_value=3) as job:
            self.assertEqual(self.client.get('/notifications/cron/care-reminders').status_code, 404)
            wrong = self.client.get('/notifications/cron/care-reminders',
                                    headers={'Authorization': 'Bearer nope'})
            self.assertEqual(wrong.status_code, 404)
            ok = self.client.get('/notifications/cron/care-reminders',
                                 headers={'Authorization': 'Bearer cron-secret'})
        self.assertEqual(ok.get_json(), {'sent': 3})
        job.assert_called_once()

    @patch.dict('os.environ', {}, clear=True)
    def test_cron_is_off_without_a_secret(self):
        response = self.client.get('/notifications/cron/care-reminders', headers={'Authorization': 'Bearer '})
        self.assertEqual(response.status_code, 404)

    def test_reminders_go_to_idle_users_and_are_logged(self):
        manager, _ = fake_connection(fetchall=[[(2,), (5,)]])
        with patch('notifications.get_connection', return_value=manager), \
                patch('notifications.create_notification') as create, \
                patch('activity_log.log_activity') as record:
            self.assertEqual(notifications.send_care_reminders(), 2)
        self.assertEqual([c.args[:2] for c in create.call_args_list], [(2, 'care_reminder'), (5, 'care_reminder')])
        self.assertIn('Sent 2', record.call_args.args[3])


if __name__ == '__main__':
    unittest.main()
