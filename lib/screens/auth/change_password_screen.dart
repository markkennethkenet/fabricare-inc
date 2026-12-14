import 'package:flutter/material.dart';

import '../../services/auth_service.dart';
import 'auth_widgets.dart';

/// Change the account password. With [forced], this is the only screen an
/// account on an administrator's temporary password can use (the server
/// refuses everything else until it's done).
class ChangePasswordScreen extends StatefulWidget {
  const ChangePasswordScreen({super.key, this.forced = false});

  final bool forced;

  @override
  State<ChangePasswordScreen> createState() => _ChangePasswordScreenState();
}

class _ChangePasswordScreenState extends State<ChangePasswordScreen> {
  final _form = GlobalKey<FormState>();
  final _current = TextEditingController();
  final _password = TextEditingController();
  final _confirm = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    for (final c in [_current, _password, _confirm]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_form.currentState!.validate()) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await AuthService.instance.changePassword(_current.text, _password.text);
      if (!mounted) return;
      if (!widget.forced) {
        Navigator.of(context).pop();
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(
            content: Text('Password changed. Other devices were signed out.')));
      }
      // When forced, AuthGate swaps this screen for home on its own.
    } on AuthException catch (e) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = e.message;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return PopScope(
      canPop: !widget.forced,
      child: AuthPage(
        showBack: !widget.forced,
        title: widget.forced ? 'Set your own password' : 'Change password',
        subtitle: widget.forced
            ? 'Your account was created by an administrator. Replace the '
                'temporary password from your email to start using FabriCare.'
            : 'Other devices signed in to your account will be signed out.',
        actions: [
          if (widget.forced)
            TextButton(
              onPressed: _busy ? null : AuthService.instance.logout,
              child: const Text('Sign out'),
            ),
        ],
        child: Form(
          key: _form,
          child: AutofillGroup(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                PasswordField(
                  controller: _current,
                  label:
                      widget.forced ? 'Temporary password' : 'Current password',
                  enabled: !_busy,
                ),
                const SizedBox(height: 14),
                PasswordField(
                  controller: _password,
                  label: 'New password',
                  enabled: !_busy,
                  newPassword: true,
                  validator: (v) =>
                      passwordProblem(v) ??
                      (v == _current.text
                          ? 'Choose a password different from the current one.'
                          : null),
                ),
                const SizedBox(height: 14),
                PasswordField(
                  controller: _confirm,
                  label: 'Confirm new password',
                  enabled: !_busy,
                  newPassword: true,
                  textInputAction: TextInputAction.done,
                  onSubmitted: (_) => _submit(),
                  validator: (v) =>
                      v == _password.text ? null : "The passwords don't match.",
                ),
                const SizedBox(height: 22),
                BusyButton(
                    label:
                        widget.forced ? 'Save and continue' : 'Change password',
                    busy: _busy,
                    onPressed: _submit),
                if (_error != null) FormMessage(_error!),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
