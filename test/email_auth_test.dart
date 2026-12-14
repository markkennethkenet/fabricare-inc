import 'package:fabricare/models/managed_user.dart';
import 'package:fabricare/models/user.dart';
import 'package:fabricare/screens/auth/auth_widgets.dart';
import 'package:fabricare/screens/auth/change_password_screen.dart';
import 'package:fabricare/screens/auth/register_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('password rules match the server', () {
    expect(passwordProblem('short1'), isNotNull);
    expect(passwordProblem('lettersonly'), isNotNull);
    expect(passwordProblem('12345678'), isNotNull);
    expect(passwordProblem('garden2024'), isNull);
    expect(emailProblem('not-an-email'), isNotNull);
    expect(emailProblem(' uma@example.com '), isNull);
  });

  test('user flags default safely for older servers', () {
    final old = User.fromJson(
        {'id': 1, 'full_name': 'A', 'email': 'a@x', 'created_at': 1});
    expect(old.emailVerified, isTrue);
    expect(old.mustChangePassword, isFalse);
    final temp = User.fromJson({
      'id': 1, 'full_name': 'A', 'email': 'a@x', 'created_at': 1,
      'email_verified': true, 'must_change_password': true,
    });
    expect(temp.mustChangePassword, isTrue);
  });

  test('managed user knows when its temporary password expired', () {
    final user = ManagedUser.fromJson({
      'id': 3, 'full_name': 'Nia', 'email': 'nia@x', 'role': 'admin',
      'email_verified': true, 'must_change_password': true,
      'temp_password_expires_at': 1, 'created_at': 1,
    });
    expect(user.isAdmin, isTrue);
    expect(user.temporaryPasswordExpired, isTrue);
  });

  testWidgets('sign-up form checks fields before sending', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: RegisterScreen()));
    await tester.ensureVisible(find.text('Create account').last);
    await tester.tap(find.text('Create account').last);
    await tester.pump();
    expect(find.text('Enter your full name.'), findsOneWidget);
    expect(find.text('Enter your email.'), findsOneWidget);

    final fields = find.byType(TextFormField);
    await tester.enterText(fields.at(0), 'Uma User');
    await tester.enterText(fields.at(1), 'uma@example.com');
    await tester.enterText(fields.at(2), 'garden2024');
    await tester.enterText(fields.at(3), 'garden2025');
    await tester.ensureVisible(find.text('Create account').last);
    await tester.tap(find.text('Create account').last);
    await tester.pump();
    expect(find.text("The passwords don't match."), findsOneWidget);
  });

  testWidgets('forced password change cannot be left with Back', (tester) async {
    await tester.pumpWidget(const MaterialApp(
        home: ChangePasswordScreen(forced: true)));
    expect(find.text('Set your own password'), findsOneWidget);
    expect(find.byTooltip('Back'), findsNothing);
    expect(find.text('Sign out'), findsOneWidget);
    expect(find.text('Temporary password'), findsOneWidget);
  });
}
