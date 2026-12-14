import 'package:flutter/material.dart';

import '../../services/auth_api_service.dart';
import 'auth_widgets.dart';
import 'verify_email_screen.dart';

class RegisterScreen extends StatefulWidget {
  const RegisterScreen({super.key});

  @override
  State<RegisterScreen> createState() => _RegisterScreenState();
}

class _RegisterScreenState extends State<RegisterScreen> {
  final _form = GlobalKey<FormState>();
  final _name = TextEditingController();
  final _email = TextEditingController();
  final _password = TextEditingController();
  final _confirm = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    for (final c in [_name, _email, _password, _confirm]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_form.currentState!.validate()) return;
    final email = _email.text.trim().toLowerCase();
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final result = await AuthApiService.instance.register(
          fullName: _name.text.trim(), email: email, password: _password.text);
      if (!mounted) return;
      setState(() => _busy = false);
      Navigator.of(context).pushReplacement(MaterialPageRoute<void>(
        builder: (_) => VerifyEmailScreen(
            email: email, intro: result.message, emailSent: result.emailSent),
      ));
    } on AuthApiException catch (e) {
      if (!mounted) return;
      setState(() => _busy = false);
      if (e.verificationRequired) {
        Navigator.of(context).pushReplacement(MaterialPageRoute<void>(
          builder: (_) => VerifyEmailScreen(email: email, intro: e.message),
        ));
        return;
      }
      setState(() => _error = e.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    return AuthPage(
      title: 'Create your account',
      subtitle: "We'll email you a 6-digit code to confirm it's your address.",
      child: Form(
        key: _form,
        child: AutofillGroup(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              TextFormField(
                controller: _name,
                enabled: !_busy,
                autofocus: true,
                autofillHints: const [AutofillHints.name],
                textCapitalization: TextCapitalization.words,
                textInputAction: TextInputAction.next,
                validator: (v) =>
                    (v ?? '').trim().isEmpty ? 'Enter your full name.' : null,
                decoration: const InputDecoration(
                  labelText: 'Full name',
                  prefixIcon: Icon(Icons.person_outline_rounded),
                ),
              ),
              const SizedBox(height: 14),
              EmailField(controller: _email, enabled: !_busy),
              const SizedBox(height: 14),
              PasswordField(
                controller: _password,
                label: 'Password',
                enabled: !_busy,
                newPassword: true,
                validator: passwordProblem,
              ),
              const SizedBox(height: 14),
              PasswordField(
                controller: _confirm,
                label: 'Confirm password',
                enabled: !_busy,
                newPassword: true,
                textInputAction: TextInputAction.done,
                onSubmitted: (_) => _submit(),
                validator: (v) =>
                    v == _password.text ? null : "The passwords don't match.",
              ),
              const SizedBox(height: 22),
              BusyButton(
                  label: 'Create account', busy: _busy, onPressed: _submit),
              if (_error != null) FormMessage(_error!),
            ],
          ),
        ),
      ),
    );
  }
}
