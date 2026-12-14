import 'package:flutter/material.dart';

import '../../services/auth_service.dart';
import '../home/home_shell.dart';
import '../onboarding/onboarding_screen.dart';
import 'change_password_screen.dart';

/// Routes to home when a session exists, otherwise onboarding/login flow.
/// An account still on an administrator's temporary password must replace it
/// before anything else.
class AuthGate extends StatelessWidget {
  const AuthGate({super.key});

  /// Replace the whole navigation stack with the gate (after signing in).
  static void enter(BuildContext context) {
    Navigator.of(context).pushAndRemoveUntil(
      MaterialPageRoute(builder: (_) => const AuthGate()),
      (_) => false,
    );
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: AuthService.instance,
      builder: (context, _) {
        final user = AuthService.instance.currentUser;
        if (user == null) return const OnboardingScreen();
        if (user.mustChangePassword) {
          return const ChangePasswordScreen(forced: true);
        }
        return const HomeShell();
      },
    );
  }
}
