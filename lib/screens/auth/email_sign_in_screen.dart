import 'package:flutter/material.dart';

import '../../services/auth_api_service.dart';
import '../../services/auth_service.dart';
import 'auth_gate.dart';
import 'auth_widgets.dart';
import 'forgot_password_screen.dart';
import 'register_screen.dart';
import 'verify_email_screen.dart';

class EmailSignInScreen extends StatefulWidget {
  const EmailSignInScreen({super.key, this.email, this.notice});

  final String? email;

  /// A confirmation to show above the form (e.g. after a password reset).
  final String? notice;

  @override
  State<EmailSignInScreen> createState() => _EmailSignInScreenState();
}

class _EmailSignInScreenState extends State<EmailSignInScreen> {
  final _form = GlobalKey<FormState>();
  late final _email = TextEditingController(text: widget.email);
  final _password = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _email.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_form.currentState!.validate()) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await AuthService.instance.signInWithEmail(_email.text, _password.text);
      if (mounted) AuthGate.enter(context);
    } on AuthApiException catch (e) {
      if (!mounted) return;
      if (e.verificationRequired) {
        setState(() => _busy = false);
        Navigator.of(context).push<void>(MaterialPageRoute(
          builder: (_) => VerifyEmailScreen(
              email: e.email ?? _email.text.trim().toLowerCase(),
              intro: e.message,
              sendOnOpen: true),
        ));
        return;
      }
      setState(() {
        _busy = false;
        _error = e.message;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return AuthPage(
      title: 'Sign in with email',
      subtitle: 'Use the email and password for your FabriCare account.',
      child: Form(
        key: _form,
        child: AutofillGroup(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (widget.notice != null) ...[
                FormMessage(widget.notice!, success: true),
                const SizedBox(height: 14),
              ],
              EmailField(
                  controller: _email,
                  enabled: !_busy,
                  autofocus: widget.email == null),
              const SizedBox(height: 14),
              PasswordField(
                controller: _password,
                label: 'Password',
                enabled: !_busy,
                textInputAction: TextInputAction.done,
                onSubmitted: (_) => _submit(),
              ),
              Align(
                alignment: Alignment.centerRight,
                child: TextButton(
                  onPressed: _busy
                      ? null
                      : () => Navigator.of(context).push<void>(
                          MaterialPageRoute(
                              builder: (_) => ForgotPasswordScreen(
                                  email: _email.text.trim()))),
                  child: const Text('Forgot password?'),
                ),
              ),
              BusyButton(label: 'Sign in', busy: _busy, onPressed: _submit),
              if (_error != null) FormMessage(_error!),
              const SizedBox(height: 18),
              Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  const Text('New to FabriCare?'),
                  TextButton(
                    onPressed: _busy
                        ? null
                        : () => Navigator.of(context).push<void>(
                            MaterialPageRoute(
                                builder: (_) => const RegisterScreen())),
                    child: const Text('Create an account'),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}
