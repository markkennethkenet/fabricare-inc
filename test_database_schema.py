import threading
import time
import unittest
from unittest.mock import MagicMock, patch

import database


class DelayedSchemaTests(unittest.TestCase):
    def setUp(self):
        for patcher in (patch.multiple(database, _schema_pending=False, _schema_running=False, _schema_retry_at=0.0),
                        patch.object(database.DbConfig, 'postgres_dsn', '')):
            patcher.start()
            self.addCleanup(patcher.stop)

    @staticmethod
    def use():
        with database.get_connection():
            pass

    def test_normal_start_never_repeats_the_setup(self):
        with patch.object(database, '_connect', return_value=MagicMock()), \
                patch.object(database, 'init_schema') as init:
            self.use()
        init.assert_not_called()

    def test_setup_runs_once_when_the_database_returns(self):
        def init():
            self.use()  # the real setup opens its own connections

        database.defer_schema()
        with patch.object(database, '_connect', return_value=MagicMock()), \
                patch.object(database, 'init_schema', side_effect=init) as setup:
            self.use()
            self.use()
        setup.assert_called_once()

    def test_failed_setup_is_retried_after_a_pause(self):
        database.defer_schema()
        with patch.object(database, '_connect', return_value=MagicMock()), \
                patch.object(database, 'init_schema', side_effect=[ConnectionError('down'), None]) as setup:
            with self.assertRaises(ConnectionError):
                self.use()
            self.use()
            self.assertEqual(setup.call_count, 1)
            database._schema_retry_at = 0.0
            self.use()
            self.use()
        self.assertEqual(setup.call_count, 2)

    def test_other_requests_wait_for_the_setup(self):
        order = []

        def init():
            time.sleep(0.2)
            order.append('setup')

        def request():
            self.use()
            order.append('request')

        database.defer_schema()
        with patch.object(database, '_connect', return_value=MagicMock()), \
                patch.object(database, 'init_schema', side_effect=init):
            threads = [threading.Thread(target=request) for _ in range(4)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(order, ['setup'] + ['request'] * 4)


if __name__ == '__main__':
    unittest.main()
