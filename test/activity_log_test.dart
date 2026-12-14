import 'package:fabricare/models/activity_log.dart';
import 'package:fabricare/models/user.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('users without a role from older servers are regular users', () {
    final user = User.fromJson(
        {'id': 1, 'full_name': 'A', 'email': 'a@x', 'created_at': 1});
    expect(user.role, 'user');
    expect(user.isAdmin, isFalse);
    expect(User.fromJson({'id': 1, 'full_name': 'A', 'email': 'a@x', 'created_at': 1, 'role': 'admin'}).isAdmin,
        isTrue);
  });

  test('activity log page parses entries and filter options', () {
    final page = ActivityLogPage.fromJson({
      'logs': [
        {'id': 5, 'user_id': null, 'user_name': '', 'user_email': 'x@example.com', 'user_role': '',
         'action': 'change_password', 'module': 'Account', 'description': 'Wrong password.',
         'status': 'failed', 'ip_address': '', 'created_at': 1700000000000},
      ],
      'total': 1,
      'actions': ['change_password'],
      'modules': ['Account'],
    });
    final entry = page.logs.single;
    expect(entry.actionLabel, 'Change password');
    expect(entry.who, 'x@example.com');
    expect(entry.failed, isTrue);
    expect(page.modules, ['Account']);
  });
}
