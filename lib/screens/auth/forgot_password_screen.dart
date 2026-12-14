import 'package:flutter/material.dart';

import '../../services/auth_api_service.dart';
import 'auth_widgets.dart';
import 'email_sign_in_screen.dart';

/// Two steps: ask for a reset code, then enter it with a new password.
class ForgotPasswordScreen extends StatefulWidget {
  const ForgotPasswordScreen({super.key, this.email = ''});

  final String email;

  @override
  State<ForgotPasswordScreen> createState() => _ForgotPasswordScreenState();
}

class _ForgotPasswordScreenState extends State<ForgotPasswordScreen> {
  final _form = GlobalKey<FormState>();
  late final _email = TextEditingController(text: widget.email);
  final _code = TextEditingController();
  final _password = TextEditingController();
  final _confirm = TextEditingController();
  bool _codeSent = false;
  bool _busy = false;
  String? _error;
  String? _notice;

  @override
  void dispose() {
    for (final c in [_email, _code, _password, _confirm]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _run(Future<void> Function() action) async {
    if (!_form.currentState!.validate()) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await action();
    } on AuthApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _sendCode() => _run(() async {
        final message = await AuthApiService.instance
            .forgotPassword(_email.text.trim().toLowerCase());
        if (mounted) {
          setState(() {
            _codeSent = true;
            _notice = message;
          });
        }
      });

  Future<void> _reset() => _run(() async {
        final email = _email.text.trim().toLowerCase();
        final message = await AuthApiService.instance.resetPassword(
            email: email, code: _code.text.trim(), newPassword: _password.text);
        if (!mounted) return;
        Navigator.of(context).pushReplacement(MaterialPageRoute<void>(
          builder: (_) => EmailSignInScreen(email: email, notice: message),
        ));
      });

  @override
  Widget build(BuildContext context) {
    return AuthPage(
      title: _codeSent ? 'Choose a new password' : 'Reset your password',
      subtitle: _codeSent
          ? 'Enter the code from the email and your new password.'
          : "Enter your account's email and we'll send you a 6-digit reset code.",
      child: Form(
        key: _form,
        child: AutofillGroup(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (_notice != null) ...[
                FormMessage(_notice!, success: true),
                const SizedBox(height: 14),
              ],
              EmailField(
                  controller: _email,
                  enabled: !_busy && !_codeSent,
                  autofocus: widget.email.isEmpty),
              if (_codeSent) ...[
                const SizedBox(height: 14),
                CodeField(controller: _code, enabled: !_busy),
                const SizedBox(height: 14),
                PasswordField(
                  controller: _password,
                  label: 'New password',
                  enabled: !_busy,
                  newPassword: true,
                  validator: passwordProblem,
                ),
                const SizedBox(height: 14),
                PasswordField(
                  controller: _confirm,
                  label: 'Confirm new password',
                  enabled: !_busy,
                  newPassword: true,
                  textInputAction: TextInputAction.done,
                  onSubmitted: (_) => _reset(),
                  validator: (v) =>
                      v == _password.text ? null : "The passwords don't match.",
                ),
              ],
              const SizedBox(height: 22),
              BusyButton(
                label: _codeSent ? 'Reset password' : 'Send reset code',
                busy: _busy,
                onPressed: _codeSent ? _reset : _sendCode,
              ),
              if (_error != null) FormMessage(_error!),
              if (_codeSent)
                TextButton(
                  onPressed: _busy
                      ? null
                      : () => setState(() {
                            _codeSent = false;
                            _notice = null;
                            _error = null;
                          }),
                  child: const Text('Use a different email or get a new code'),
                ),
            ],
          ),
        ),
      ),
    );
  }
}
