import 'dart:async';

import 'package:flutter/material.dart';

import '../../services/auth_api_service.dart';
import '../../services/auth_service.dart';
import 'auth_gate.dart';
import 'auth_widgets.dart';

/// Enter the 6-digit code emailed at sign-up. A correct code verifies the
/// address and signs the new account in.
class VerifyEmailScreen extends StatefulWidget {
  const VerifyEmailScreen(
      {super.key,
      required this.email,
      this.intro,
      this.emailSent = true,
      this.sendOnOpen = false});

  final String email;
  final String? intro;

  /// False when the account was created but its code could not be emailed.
  final bool emailSent;

  /// Ask for a fresh code as the screen opens (e.g. from a blocked sign-in).
  final bool sendOnOpen;

  @override
  State<VerifyEmailScreen> createState() => _VerifyEmailScreenState();
}

class _VerifyEmailScreenState extends State<VerifyEmailScreen> {
  final _form = GlobalKey<FormState>();
  final _code = TextEditingController();
  bool _busy = false;
  bool _sending = false;
  late bool _sent = widget.emailSent;
  String? _error;
  String? _notice;
  int _wait = 0;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    if (_sent) {
      _notice = widget.intro;
    } else {
      _error = widget.intro;
    }
    if (widget.sendOnOpen) {
      _resend();
    } else {
      _startCountdown(60);
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    _code.dispose();
    super.dispose();
  }

  void _startCountdown(int seconds) {
    _timer?.cancel();
    setState(() => _wait = seconds);
    _timer = Timer.periodic(const Duration(seconds: 1), (t) {
      if (!mounted) return t.cancel();
      setState(() => _wait = _wait > 0 ? _wait - 1 : 0);
      if (_wait == 0) t.cancel();
    });
  }

  Future<void> _verify() async {
    if (!_form.currentState!.validate()) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await AuthService.instance.verifyEmail(widget.email, _code.text);
      if (mounted) AuthGate.enter(context);
    } on AuthApiException catch (e) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = e.message;
        });
      }
    }
  }

  Future<void> _resend() async {
    if (_sending) return;
    setState(() {
      _sending = true;
      _error = null;
    });
    try {
      final message =
          await AuthApiService.instance.resendVerification(widget.email);
      if (!mounted) return;
      setState(() {
        _sent = true;
        _notice = message;
      });
      _startCountdown(60);
    } on AuthApiException catch (e) {
      if (!mounted) return;
      if (e.retryAfter != null) {
        _startCountdown(e.retryAfter!);
      } else {
        setState(() {
          _sent = false;
          _notice = null;
          _error = e.message;
        });
      }
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return AuthPage(
      title: 'Check your email',
      subtitle: _sent
          ? 'Enter the 6-digit code we sent to ${widget.email}. '
              'It expires in 15 minutes.'
          : 'We could not send a code to ${widget.email} yet.',
      child: Form(
        key: _form,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (_notice != null) ...[
              FormMessage(_notice!, success: true),
              const SizedBox(height: 14),
            ],
            CodeField(
                controller: _code,
                enabled: !_busy,
                onSubmitted: (_) => _verify()),
            const SizedBox(height: 18),
            BusyButton(label: 'Verify email', busy: _busy, onPressed: _verify),
            if (_error != null) FormMessage(_error!),
            const SizedBox(height: 10),
            TextButton(
              onPressed: _busy || _sending || _wait > 0 ? null : _resend,
              child: Text(_wait > 0
                  ? 'Resend code in $_wait s'
                  : "Didn't get it? Resend code"),
            ),
            const Text(
              'Check your spam folder if the email is not in your inbox.',
              textAlign: TextAlign.center,
              style: TextStyle(fontSize: 12.5),
            ),
          ],
        ),
      ),
    );
  }
}
